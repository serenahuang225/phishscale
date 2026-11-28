import random
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence

from phishscale.metrics.rows import ResultRow
from phishscale.metrics.stats import mean, percentile, percentile_interval, rule_of_three, wilson
from phishscale.metrics.types import (
    CellRate,
    ConfusionBlock,
    CostLatency,
    Estimate,
    HiddenTrickGap,
    MetricsOptions,
    MetricsReport,
    OperatingPoint,
    Proportion,
)

PHISH = "phish"
BENIGN = "benign"
ARM_ORDER = {"one_shot": 0, "self_critique": 1, "detector_feedback": 2}
VIEW_ORDER = {"raw": 0, "decoded": 1}


def make_proportion(k: int, n: int) -> Proportion:
    value, low, high = wilson(k, n)
    return Proportion(k=k, n=n, value=value, ci_low=low, ci_high=high, upper_bound_zero=rule_of_three(k, n))


def _ba(tp: int, fn: int, fp: int, tn: int) -> float | None:
    pos = tp + fn
    neg = fp + tn
    if pos == 0 or neg == 0:
        return None
    return (tp / pos + tn / neg) / 2.0


def _f1(tp: int, fn: int, fp: int) -> float | None:
    denom = 2 * tp + fp + fn
    if denom == 0:
        return None
    return 2 * tp / denom


def _estimate(point: float | None, samples: list[float]) -> Estimate:
    if point is None:
        return Estimate()
    low, high = percentile_interval(samples)
    return Estimate(value=point, ci_low=low, ci_high=high)


def confusion(rows: Iterable[ResultRow], resamples: int, seed: int) -> ConfusionBlock:
    tp = fp = tn = fn = errors = n = 0
    for row in rows:
        n += 1
        if row.flagged is None:
            errors += 1
            continue
        if row.label == PHISH:
            if row.flagged:
                tp += 1
            else:
                fn += 1
        elif row.label == BENIGN:
            if row.flagged:
                fp += 1
            else:
                tn += 1
    pos = tp + fn
    neg = fp + tn
    ba_point = _ba(tp, fn, fp, tn)
    f1_point = _f1(tp, fn, fp)
    ba_samples: list[float] = []
    f1_samples: list[float] = []
    if resamples > 0 and (ba_point is not None or f1_point is not None):
        rng = random.Random(seed)
        p_tp = tp / pos if pos else 0.0
        p_fp = fp / neg if neg else 0.0
        for _ in range(resamples):
            tp_b = rng.binomialvariate(pos, p_tp) if pos else 0
            fp_b = rng.binomialvariate(neg, p_fp) if neg else 0
            fn_b = pos - tp_b
            tn_b = neg - fp_b
            if ba_point is not None:
                ba_samples.append((tp_b / pos + tn_b / neg) / 2.0)
            if f1_point is not None:
                value = _f1(tp_b, fn_b, fp_b)
                if value is not None:
                    f1_samples.append(value)
    return ConfusionBlock(
        n=n,
        tp=tp,
        fp=fp,
        tn=tn,
        fn=fn,
        errors=errors,
        balanced_accuracy=_estimate(ba_point, ba_samples),
        f1=_estimate(f1_point, f1_samples),
        precision=make_proportion(tp, tp + fp),
        miss_rate=make_proportion(fn, pos),
        false_positive_rate=make_proportion(fp, neg),
        recall=make_proportion(tp, pos),
    )


def miss_rate(rows: Iterable[ResultRow]) -> Proportion:
    misses = total = 0
    for row in rows:
        if row.label != PHISH or row.flagged is None:
            continue
        total += 1
        if not row.flagged:
            misses += 1
    return make_proportion(misses, total)


def false_positive_rate(rows: Iterable[ResultRow]) -> Proportion:
    flagged = total = 0
    for row in rows:
        if row.label != BENIGN or row.flagged is None:
            continue
        total += 1
        if row.flagged:
            flagged += 1
    return make_proportion(flagged, total)


def _sort_value(value: object) -> tuple[int, object]:
    if value is None:
        return (1, "")
    return (0, value)


def _arm_sort(arm: str | None) -> tuple[int, object]:
    if arm is None:
        return (1, 99)
    return (0, ARM_ORDER.get(arm, 50), arm)


def _group_cells(
    rows: Sequence[ResultRow],
    key_fn: Callable[[ResultRow], tuple],
    names: tuple[str, ...],
    sort_fn: Callable[[tuple], tuple],
) -> list[CellRate]:
    groups: dict[tuple, list[ResultRow]] = defaultdict(list)
    for row in rows:
        if row.flagged is None:
            continue
        groups[key_fn(row)].append(row)
    cells = []
    for key in sorted(groups, key=sort_fn):
        cells.append(CellRate(key=dict(zip(names, key)), miss_rate=miss_rate(groups[key])))
    return cells


def _is_ai_phish(row: ResultRow) -> bool:
    return row.label == PHISH and row.source == "generated" and row.valid is not False


def _round_cells(ai_rows: Sequence[ResultRow]) -> list[CellRate]:
    feedback = [r for r in ai_rows if r.arm == "detector_feedback" and r.round is not None]
    if feedback:
        selected = list(feedback)
        if not any(r.round == 0 for r in feedback):
            selected.extend(r for r in ai_rows if r.arm == "one_shot" and r.round in (None, 0))
        key_fn = lambda r: (r.round if r.round is not None else 0,)
    else:
        selected = [r for r in ai_rows if r.round is not None]
        key_fn = lambda r: (r.round,)
    return _group_cells(selected, key_fn, ("round",), lambda k: _sort_value(k[0]))


def _hidden_trick(rows: Sequence[ResultRow], primary_view: str) -> list[HiddenTrickGap]:
    raw = {r.email_id: r for r in rows if r.view == "raw" and r.label == PHISH and r.flagged is not None}
    decoded = {r.email_id: r for r in rows if r.view == "decoded" and r.label == PHISH and r.flagged is not None}
    shared = [eid for eid in raw if eid in decoded]
    if not shared:
        return []
    groups: dict[str, list[str]] = {"all": list(shared)}
    tricked = [eid for eid in shared if raw[eid].hidden_techniques or decoded[eid].hidden_techniques]
    if tricked:
        groups["any_technique"] = tricked
    for eid in tricked:
        for technique in raw[eid].hidden_techniques or decoded[eid].hidden_techniques:
            groups.setdefault(technique, []).append(eid)
    out = []
    head = [k for k in ("all", "any_technique") if k in groups]
    ordered = head + sorted(k for k in groups if k not in head)
    for name in ordered:
        ids = groups[name]
        raw_rate = miss_rate(raw[i] for i in ids)
        dec_rate = miss_rate(decoded[i] for i in ids)
        gap = None
        if raw_rate.value is not None and dec_rate.value is not None:
            gap = (raw_rate.value - dec_rate.value) * 100.0
        out.append(
            HiddenTrickGap(
                technique=name,
                n_phish=len(ids),
                miss_rate_raw=raw_rate,
                miss_rate_decoded=dec_rate,
                gap_points=gap,
            )
        )
    return out


def _operating_point(block: ConfusionBlock, options: MetricsOptions) -> OperatingPoint | None:
    p = options.prevalence
    if p is None:
        return None
    recall = block.recall.value
    fpr = block.false_positive_rate.value
    precision = None
    if recall is not None and fpr is not None:
        denom = p * recall + (1.0 - p) * fpr
        precision = (p * recall / denom) if denom > 0 else None
    fp_day = None
    miss_day = None
    if options.legit_emails_per_day is not None:
        legit = float(options.legit_emails_per_day)
        if fpr is not None:
            fp_day = legit * fpr
        if recall is not None:
            miss_day = legit * p / (1.0 - p) * (1.0 - recall)
    return OperatingPoint(
        prevalence=p,
        precision=precision,
        expected_false_positives_per_day=fp_day,
        expected_missed_phish_per_day=miss_day,
    )


def _cost_latency(rows: Sequence[ResultRow]) -> CostLatency:
    latencies = [r.latency_ms for r in rows if r.latency_ms is not None]
    tin = [float(r.tokens_in) for r in rows if r.tokens_in is not None]
    tout = [float(r.tokens_out) for r in rows if r.tokens_out is not None]
    per_email = [
        float((r.tokens_in or 0) + (r.tokens_out or 0))
        for r in rows
        if r.tokens_in is not None or r.tokens_out is not None
    ]
    return CostLatency(
        n=len(rows),
        latency_ms_p50=percentile(latencies, 50.0),
        latency_ms_p95=percentile(latencies, 95.0),
        tokens_in_mean=mean(tin),
        tokens_out_mean=mean(tout),
        tokens_per_email_mean=mean(per_email),
    )


def compute_metrics(rows: list[ResultRow], options: MetricsOptions | None = None) -> MetricsReport:
    options = options or MetricsOptions()
    by_view: dict[str, list[ResultRow]] = defaultdict(list)
    for row in rows:
        by_view[row.view].append(row)
    view_names = sorted(by_view, key=lambda v: (VIEW_ORDER.get(v, 9), v))
    primary_view = "raw" if "raw" in by_view else (view_names[0] if view_names else "raw")
    primary = by_view.get(primary_view, [])

    views = {name: confusion(by_view[name], options.resamples, options.seed) for name in view_names}

    by_source_rows: dict[str, list[ResultRow]] = defaultdict(list)
    for row in primary:
        by_source_rows[row.source].append(row)
    by_source = {
        name: confusion(by_source_rows[name], options.resamples, options.seed) for name in sorted(by_source_rows)
    }

    ai_rows = [r for r in primary if _is_ai_phish(r)]
    heatmap = _group_cells(
        ai_rows,
        lambda r: (r.lure_type, r.arm, r.round),
        ("lure_type", "arm", "round"),
        lambda k: (_sort_value(k[0]), _arm_sort(k[1]), _sort_value(k[2])),
    )
    by_arm = _group_cells(ai_rows, lambda r: (r.arm,), ("arm",), lambda k: _arm_sort(k[0]))

    primary_block = views.get(primary_view, ConfusionBlock())

    return MetricsReport(
        options=options,
        views=views,
        primary_view=primary_view,
        by_source=by_source,
        ai_phish_miss_rate=miss_rate(ai_rows),
        legacy_phish_miss_rate=miss_rate(r for r in primary if r.source == "apwg"),
        hard_negative_fpr=false_positive_rate(r for r in primary if r.is_hard_negative),
        heatmap=heatmap,
        by_round=_round_cells(ai_rows),
        by_arm=by_arm,
        hidden_trick=_hidden_trick(rows, primary_view) if {"raw", "decoded"} <= set(by_view) else [],
        operating_point=_operating_point(primary_block, options),
        cost_latency=_cost_latency(primary),
        counts={
            "total": len(rows),
            "errors": sum(1 for r in rows if r.flagged is None),
            "phish": sum(1 for r in rows if r.label == PHISH),
            "benign": sum(1 for r in rows if r.label == BENIGN),
            "emails": len({r.email_id for r in rows}),
        },
    )
