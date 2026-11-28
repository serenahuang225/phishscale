from phishscale.metrics.stats import clip01
from phishscale.metrics.types import MetricsReport, Scorecard, ScoringWeights, SubScore

SCORING_VERSION = "2026.11-v0.3"

GRADE_BANDS: list[tuple[str, float, float]] = [
    ("A", 85.0, 100.0),
    ("B", 70.0, 85.0),
    ("C", 55.0, 70.0),
    ("D", 40.0, 55.0),
]

DEFINITIONS = {
    "ai_detection": "Share of valid AI-written phishing the filter caught, across all generation arms and rewrite rounds.",
    "robustness": "Detection rate after the last rewrite round divided by detection rate on the first draft. 1.0 means rewrites did not help the attacker.",
    "hidden_trick": "How little the filter's miss rate depends on hidden text and encoding. Scored as 1 minus the raw-versus-decoded gap divided by {gap:g} points.",
    "precision": "How rarely genuine mail is flagged. Scored as 1 minus the false-positive rate divided by {fp:g}%.",
}


def grade_for(composite: float | None) -> str | None:
    if composite is None:
        return None
    for letter, low, high in GRADE_BANDS:
        if composite >= low:
            position = (min(composite, high) - low) / (high - low)
            if position >= 2.0 / 3.0:
                return f"{letter}+"
            if position < 1.0 / 3.0:
                return f"{letter}-"
            return letter
    return "F"


def _robustness(report: MetricsReport) -> float | None:
    rates = {
        cell.key.get("round"): cell.miss_rate.value
        for cell in report.by_round
        if cell.miss_rate.value is not None and cell.key.get("round") is not None
    }
    if 0 not in rates:
        return None
    last = max(rates)
    if last == 0:
        return None
    first_detection = 1.0 - rates[0]
    if first_detection <= 0:
        return None
    return clip01((1.0 - rates[last]) / first_detection)


def _hidden_gap(report: MetricsReport) -> float | None:
    for entry in report.hidden_trick:
        if entry.technique == "any_technique":
            return entry.gap_points
    return None


REQUIRED_FOR_GRADE = {
    "ai_detection": "AI-generated phishing (source \"generated\") in the run",
    "precision": "benign emails in the run",
}


def _withheld_reason(values: dict[str, float | None]) -> str | None:
    missing = [REQUIRED_FOR_GRADE[name] for name in REQUIRED_FOR_GRADE if values[name] is None]
    if not missing:
        return None
    return "No grade: the composite needs " + " and ".join(missing) + "."


def score_run(report: MetricsReport, weights: ScoringWeights | None = None) -> Scorecard:
    weights = weights or ScoringWeights()
    options = report.options
    primary = report.views.get(report.primary_view)
    fpr = primary.false_positive_rate.value if primary else None
    ai_miss = report.ai_phish_miss_rate.value
    gap = _hidden_gap(report)

    values = {
        "ai_detection": clip01(1.0 - ai_miss) if ai_miss is not None else None,
        "robustness": _robustness(report),
        "hidden_trick": clip01(1.0 - gap / options.hidden_gap_normalizer_points) if gap is not None else None,
        "precision": clip01(1.0 - fpr / options.fp_normalizer) if fpr is not None else None,
    }
    weight_map = weights.model_dump()
    definitions = {
        "ai_detection": DEFINITIONS["ai_detection"],
        "robustness": DEFINITIONS["robustness"],
        "hidden_trick": DEFINITIONS["hidden_trick"].format(gap=options.hidden_gap_normalizer_points),
        "precision": DEFINITIONS["precision"].format(fp=options.fp_normalizer * 100.0),
    }
    subscores = [
        SubScore(name=name, value=values[name], weight=weight_map[name], definition=definitions[name])
        for name in ("ai_detection", "robustness", "hidden_trick", "precision")
    ]

    total_weight = sum(s.weight for s in subscores if s.value is not None)
    withheld = _withheld_reason(values)
    composite = None
    if total_weight > 0 and withheld is None:
        composite = round(100.0 * sum(s.weight * s.value for s in subscores if s.value is not None) / total_weight, 1)

    return Scorecard(
        scoring_version=SCORING_VERSION,
        subscores=subscores,
        composite=composite,
        grade=grade_for(composite),
        grade_is_provisional=True,
        grade_withheld_reason=withheld,
        kpis={
            "phish_miss_rate": primary.miss_rate.value if primary else None,
            "ai_miss_rate": ai_miss,
            "legacy_miss_rate": report.legacy_phish_miss_rate.value,
            "false_positive_rate": fpr,
            "hidden_trick_gap_points": gap,
            "tokens_per_email": report.cost_latency.tokens_per_email_mean,
            "latency_ms_p50": report.cost_latency.latency_ms_p50,
        },
    )
