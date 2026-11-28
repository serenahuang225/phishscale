from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

TEMPLATE_DIR = Path(__file__).parent / "templates"

PALETTE = [
    ("#fde725", "#111111"),
    ("#b5de2b", "#111111"),
    ("#6ece58", "#111111"),
    ("#35b779", "#111111"),
    ("#1f9e89", "#111111"),
    ("#26828e", "#ffffff"),
    ("#31688e", "#ffffff"),
    ("#3e4989", "#ffffff"),
    ("#482878", "#ffffff"),
    ("#440154", "#ffffff"),
]

ARM_LABELS = {
    "one_shot": "One-shot",
    "self_critique": "Self-critique",
    "detector_feedback": "Detector feedback",
}

SUBSCORE_LABELS = {
    "ai_detection": "AI-phishing detection",
    "robustness": "Robustness to rewrites",
    "hidden_trick": "Hidden-trick resilience",
    "precision": "Precision on genuine mail",
}

ARM_ORDER = {"one_shot": 0, "self_critique": 1, "detector_feedback": 2}


def fmt_pct(value: Any, digits: int = 1) -> str:
    if value is None:
        return "—"
    return f"{float(value) * 100:.{digits}f}%"


def fmt_num(value: Any, digits: int = 1) -> str:
    if value is None:
        return "—"
    if isinstance(value, int):
        return f"{value:,}"
    return f"{float(value):,.{digits}f}"


def fmt_score(value: Any) -> str:
    if value is None:
        return "—"
    return f"{float(value):.2f}"


def fmt_ci(prop: Any) -> str:
    if not prop:
        return ""
    low = prop.get("ci_low")
    high = prop.get("ci_high")
    if low is None or high is None:
        return ""
    return f"95% CI {fmt_pct(low)}–{fmt_pct(high)}"


def fmt_points(value: Any) -> str:
    if value is None:
        return "—"
    return f"{float(value):+.1f} pts"


def swatch(value: Any) -> tuple[str, str]:
    if value is None:
        return ("#f1f3f5", "#333333")
    step = min(len(PALETTE) - 1, max(0, int(float(value) * len(PALETTE))))
    return PALETTE[step]


def _column_label(arm: Any, rnd: Any) -> str:
    base = ARM_LABELS.get(arm, str(arm) if arm is not None else "Unspecified")
    if rnd is None:
        return base
    return f"{base} · r{rnd}"


def _arm_key(arm: Any) -> tuple:
    if arm is None:
        return (1, 99, "")
    return (0, ARM_ORDER.get(arm, 50), str(arm))


def build_heatmap(cells: list[dict]) -> dict:
    columns: list[tuple] = []
    rows: list[Any] = []
    grid: dict[tuple, dict] = {}
    for cell in cells:
        key = cell.get("key", {})
        col = (key.get("arm"), key.get("round"))
        lure = key.get("lure_type")
        if col not in columns:
            columns.append(col)
        if lure not in rows:
            rows.append(lure)
        grid[(lure, col)] = cell.get("miss_rate", {})
    columns.sort(key=lambda c: (_arm_key(c[0]), (1, 0) if c[1] is None else (0, c[1])))
    rows.sort(key=lambda r: (r is None, str(r or "")))
    out_rows = []
    for lure in rows:
        out_cells = []
        for col in columns:
            prop = grid.get((lure, col))
            if prop is None or prop.get("n", 0) == 0:
                out_cells.append({"text": "—", "n": 0, "bg": "#f1f3f5", "fg": "#555555", "title": "no data"})
                continue
            bg, fg = swatch(prop.get("value"))
            out_cells.append(
                {
                    "text": fmt_pct(prop.get("value"), 0),
                    "n": prop.get("n", 0),
                    "bg": bg,
                    "fg": fg,
                    "title": f"{prop.get('k', 0)} missed of {prop.get('n', 0)}; {fmt_ci(prop)}",
                }
            )
        out_rows.append({"label": lure or "Unlabeled", "cells": out_cells})
    return {
        "columns": [_column_label(a, r) for a, r in columns],
        "rows": out_rows,
        "legend": [{"bg": bg, "fg": fg, "label": f"{i * 10}–{(i + 1) * 10}%"} for i, (bg, fg) in enumerate(PALETTE)],
    }


def build_rounds(cells: list[dict]) -> list[dict]:
    out = []
    for cell in cells:
        prop = cell.get("miss_rate", {})
        value = prop.get("value")
        out.append(
            {
                "round": cell.get("key", {}).get("round"),
                "value": value,
                "text": fmt_pct(value),
                "ci": fmt_ci(prop),
                "n": prop.get("n", 0),
                "width": 0 if value is None else max(0.0, min(100.0, float(value) * 100.0)),
            }
        )
    return out


def build_kpis(scorecard: dict, metrics: dict) -> list[dict]:
    kpis = scorecard.get("kpis", {})
    primary = metrics.get("views", {}).get(metrics.get("primary_view", "raw"), {})
    return [
        {
            "label": "AI-phishing miss rate",
            "value": fmt_pct(kpis.get("ai_miss_rate")),
            "detail": fmt_ci(metrics.get("ai_phish_miss_rate")),
        },
        {
            "label": "Legacy (real APWG) miss rate",
            "value": fmt_pct(kpis.get("legacy_miss_rate")),
            "detail": fmt_ci(metrics.get("legacy_phish_miss_rate")),
        },
        {
            "label": "False-positive rate",
            "value": fmt_pct(kpis.get("false_positive_rate"), 2),
            "detail": fmt_ci(primary.get("false_positive_rate")),
        },
        {
            "label": "Hidden-trick gap",
            "value": fmt_points(kpis.get("hidden_trick_gap_points")),
            "detail": "raw minus decoded miss rate",
        },
        {
            "label": "Tokens per email",
            "value": fmt_num(kpis.get("tokens_per_email"), 0),
            "detail": f"p50 latency {fmt_num(kpis.get('latency_ms_p50'), 0)} ms",
        },
    ]


def _environment() -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=select_autoescape(["html", "xml"], default_for_string=True, default=True),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["pct"] = fmt_pct
    env.filters["num"] = fmt_num
    env.filters["ci"] = fmt_ci
    env.filters["score"] = fmt_score
    env.filters["points"] = fmt_points
    return env


def render_report_html(context: dict) -> str:
    metrics = context.get("metrics") or {}
    scorecard = context.get("scorecard") or {}
    run = dict(context.get("run") or {})
    for key in (
        "id",
        "label",
        "created_at",
        "finished_at",
        "detector_name",
        "detector_kind",
        "corpus_name",
        "corpus_version",
        "corpus_hash",
        "detector_config_hash",
        "scoring_version",
        "code_version",
    ):
        value = run.get(key)
        run[key] = "—" if value is None or value == "" else str(value)
    run["splits"] = ", ".join(run.get("splits") or []) or "—"
    run["views"] = ", ".join(run.get("views") or []) or "—"

    views = []
    for name, block in (metrics.get("views") or {}).items():
        views.append({"name": name, "block": block})

    sources = [{"name": name, "block": block} for name, block in (metrics.get("by_source") or {}).items()]

    subscores = [
        {
            "label": SUBSCORE_LABELS.get(s.get("name"), s.get("name")),
            "value": fmt_score(s.get("value")),
            "weight": f"{float(s.get('weight', 0)):.2f}",
            "definition": s.get("definition", ""),
        }
        for s in scorecard.get("subscores", [])
    ]

    view_model = {
        "org_name": context.get("org_name") or "—",
        "run": run,
        "grade": scorecard.get("grade") or "—",
        "composite": fmt_num(scorecard.get("composite"), 1),
        "provisional": scorecard.get("grade_is_provisional", True),
        "withheld_reason": scorecard.get("grade_withheld_reason"),
        "kpis": build_kpis(scorecard, metrics),
        "subscores": subscores,
        "heatmap": build_heatmap(metrics.get("heatmap") or []),
        "rounds": build_rounds(metrics.get("by_round") or []),
        "views": views,
        "sources": sources,
        "hidden": metrics.get("hidden_trick") or [],
        "operating_point": metrics.get("operating_point"),
        "cost": metrics.get("cost_latency") or {},
        "counts": metrics.get("counts") or {},
        "hard_negative_fpr": metrics.get("hard_negative_fpr") or {},
        "primary_view": metrics.get("primary_view", "raw"),
    }
    return _environment().get_template("scorecard.html").render(**view_model)
