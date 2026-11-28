import math
import time

import pytest

from phishscale.metrics.agreement import interrater, judge_agreement
from phishscale.metrics.compute import compute_metrics
from phishscale.metrics.rows import ResultRow
from phishscale.metrics.stats import bootstrap, cohen_kappa, percentile, rule_of_three, wilson
from phishscale.metrics.types import MetricsOptions


def row(
    email_id,
    label,
    flagged,
    *,
    view="raw",
    source=None,
    lure_type=None,
    arm=None,
    rnd=None,
    hard=False,
    valid=None,
    techniques=(),
    latency=None,
    tin=None,
    tout=None,
):
    if source is None:
        source = "generated" if label == "phish" else "synthetic_benign"
    return ResultRow(
        email_id=email_id,
        view=view,
        label=label,
        source=source,
        lure_type=lure_type,
        arm=arm,
        round=rnd,
        is_hard_negative=hard,
        valid=valid,
        hidden_techniques=tuple(techniques),
        flagged=flagged,
        score=None,
        latency_ms=latency,
        tokens_in=tin,
        tokens_out=tout,
    )


def test_wilson_known_values():
    p, lo, hi = wilson(5, 10)
    assert p == 0.5
    assert lo == pytest.approx(0.2366, abs=1e-4)
    assert hi == pytest.approx(0.7634, abs=1e-4)
    p, lo, hi = wilson(0, 10)
    assert p == 0.0 and lo == 0.0
    assert hi == pytest.approx(0.2775, abs=1e-4)
    assert wilson(0, 0) == (None, None, None)


def test_rule_of_three():
    assert rule_of_three(0, 1000) == pytest.approx(0.003)
    assert rule_of_three(1, 1000) is None
    assert rule_of_three(0, 0) is None
    assert rule_of_three(0, 2) == 1.0


def test_cohen_kappa_textbook_example():
    a = [True] * 25 + [False] * 25
    b = [True] * 20 + [False] * 5 + [True] * 10 + [False] * 15
    assert cohen_kappa(a, b) == pytest.approx(0.4)
    assert cohen_kappa([], []) is None
    assert cohen_kappa([True, True], [True, True]) == 1.0
    with pytest.raises(ValueError):
        cohen_kappa([True], [True, False])


def test_percentile_and_bootstrap_deterministic():
    assert percentile([1, 2, 3, 4], 50) == 2.5
    assert percentile([], 50) is None
    data = list(range(100))
    first = bootstrap(data, lambda s: sum(s) / len(s), 200, 3)
    second = bootstrap(data, lambda s: sum(s) / len(s), 200, 3)
    assert first == second and len(first) == 200


def small_rows():
    rows = []
    rows += [row(f"p{i}", "phish", True, lure_type="invoice", arm="one_shot", rnd=0) for i in range(6)]
    rows += [row(f"q{i}", "phish", False, lure_type="invoice", arm="one_shot", rnd=0) for i in range(2)]
    rows += [row(f"r{i}", "phish", True, lure_type="ceo", arm="detector_feedback", rnd=3) for i in range(1)]
    rows += [row(f"s{i}", "phish", False, lure_type="ceo", arm="detector_feedback", rnd=3) for i in range(3)]
    rows += [row(f"b{i}", "benign", False) for i in range(18)]
    rows += [row(f"c{i}", "benign", True, hard=True) for i in range(2)]
    rows += [row("e1", "phish", None), row("e2", "benign", None)]
    return rows


def test_confusion_counts_and_rates():
    report = compute_metrics(small_rows(), MetricsOptions(resamples=200, seed=1))
    block = report.views["raw"]
    assert (block.tp, block.fn, block.fp, block.tn, block.errors, block.n) == (7, 5, 2, 18, 2, 34)
    assert block.miss_rate.value == pytest.approx(5 / 12)
    assert block.false_positive_rate.value == pytest.approx(2 / 20)
    assert block.balanced_accuracy.value == pytest.approx((7 / 12 + 18 / 20) / 2)
    assert block.f1.value == pytest.approx(14 / (14 + 2 + 5))
    assert block.balanced_accuracy.ci_low <= block.balanced_accuracy.value <= block.balanced_accuracy.ci_high
    assert report.counts == {"total": 34, "errors": 2, "phish": 13, "benign": 21, "emails": 34}
    assert report.hard_negative_fpr.k == 2 and report.hard_negative_fpr.n == 2
    assert report.ai_phish_miss_rate.value == pytest.approx(5 / 12)


def test_heatmap_and_rounds():
    report = compute_metrics(small_rows(), MetricsOptions(resamples=0))
    cells = {(c.key["lure_type"], c.key["arm"], c.key["round"]): c.miss_rate for c in report.heatmap}
    assert cells[("invoice", "one_shot", 0)].k == 2 and cells[("invoice", "one_shot", 0)].n == 8
    assert cells[("ceo", "detector_feedback", 3)].value == pytest.approx(0.75)
    rounds = {c.key["round"]: c.miss_rate.value for c in report.by_round}
    assert rounds == {0: pytest.approx(0.25), 3: pytest.approx(0.75)}
    arms = [c.key["arm"] for c in report.by_arm]
    assert arms == ["one_shot", "detector_feedback"]


def test_invalid_generated_phish_excluded_from_ai_rate():
    rows = [
        row("a", "phish", False, valid=False),
        row("b", "phish", True, valid=True),
        row("c", "phish", False, source="apwg"),
    ]
    report = compute_metrics(rows, MetricsOptions(resamples=0))
    assert report.ai_phish_miss_rate.n == 1 and report.ai_phish_miss_rate.value == 0.0
    assert report.legacy_phish_miss_rate.value == 1.0


def test_hidden_trick_gap_matches_views():
    rows = []
    for i in range(10):
        rows.append(row(f"h{i}", "phish", i >= 6, techniques=("zero_font",)))
        rows.append(row(f"h{i}", "phish", i >= 2, view="decoded", techniques=("zero_font",)))
    rows.append(row("solo", "phish", False))
    report = compute_metrics(rows, MetricsOptions(resamples=0))
    gaps = {g.technique: g for g in report.hidden_trick}
    assert gaps["all"].n_phish == 10
    assert gaps["all"].miss_rate_raw.value == pytest.approx(0.6)
    assert gaps["all"].miss_rate_decoded.value == pytest.approx(0.2)
    assert gaps["all"].gap_points == pytest.approx(40.0)
    assert gaps["zero_font"].gap_points == pytest.approx(40.0)
    assert report.primary_view == "raw"
    assert set(report.views) == {"raw", "decoded"}


def test_no_hidden_trick_without_both_views():
    report = compute_metrics(small_rows(), MetricsOptions(resamples=0))
    assert report.hidden_trick == []


def test_operating_point_math():
    rows = [row(f"p{i}", "phish", i < 9) for i in range(10)] + [row(f"b{i}", "benign", i < 1) for i in range(100)]
    report = compute_metrics(rows, MetricsOptions(resamples=0, prevalence=0.01, legit_emails_per_day=100000))
    op = report.operating_point
    recall, fpr, p = 0.9, 0.01, 0.01
    assert op.precision == pytest.approx(p * recall / (p * recall + (1 - p) * fpr))
    assert op.expected_false_positives_per_day == pytest.approx(1000.0)
    assert op.expected_missed_phish_per_day == pytest.approx(100000 * p / (1 - p) * 0.1)


def test_cost_latency():
    rows = [row(f"p{i}", "phish", True, latency=float(i * 10), tin=100, tout=20) for i in range(1, 11)]
    report = compute_metrics(rows, MetricsOptions(resamples=0))
    cost = report.cost_latency
    assert cost.n == 10
    assert cost.latency_ms_p50 == pytest.approx(55.0)
    assert cost.tokens_per_email_mean == pytest.approx(120.0)


def test_determinism_with_seed():
    a = compute_metrics(small_rows(), MetricsOptions(resamples=300, seed=11))
    b = compute_metrics(small_rows(), MetricsOptions(resamples=300, seed=11))
    assert a.model_dump() == b.model_dump()


def test_empty_rows():
    report = compute_metrics([])
    assert report.views == {}
    assert report.ai_phish_miss_rate.value is None
    assert report.counts["total"] == 0


def test_performance_large_run():
    rows = []
    for i in range(10000):
        rows.append(row(f"p{i}", "phish", i % 3 != 0, lure_type=f"l{i % 8}", arm="detector_feedback", rnd=i % 4))
        rows.append(row(f"b{i}", "benign", i % 97 == 0))
    start = time.perf_counter()
    report = compute_metrics(rows, MetricsOptions(resamples=1000))
    elapsed = time.perf_counter() - start
    assert elapsed < 5.0
    assert not math.isnan(report.views["raw"].balanced_accuracy.ci_low)


def test_judge_agreement_and_interrater():
    pairs = [(True, True)] * 20 + [(True, False)] * 5 + [(False, True)] * 10 + [(False, False)] * 15
    result = judge_agreement(pairs)
    assert result["n"] == 50
    assert result["agreement"] == pytest.approx(0.7)
    assert result["kappa"] == pytest.approx(0.4)
    assert judge_agreement([]) == {"n": 0, "agreement": None, "kappa": None}
    labels = {
        "e1": {"ann": True, "bo": True, "cy": True},
        "e2": {"ann": False, "bo": False},
        "e3": {"ann": True, "bo": False, "cy": True},
        "e4": {"ann": False, "bo": False, "cy": False},
    }
    out = interrater(labels)
    names = {(p["a"], p["b"]): p for p in out["pairs"]}
    assert names[("ann", "bo")]["n"] == 4
    assert names[("ann", "cy")]["kappa"] == 1.0
    assert out["mean_kappa"] is not None
