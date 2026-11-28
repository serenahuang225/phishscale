import pytest

from phishscale.metrics.compute import compute_metrics
from phishscale.metrics.rows import ResultRow
from phishscale.metrics.scoring import SCORING_VERSION, grade_for, score_run
from phishscale.metrics.types import CellRate, ConfusionBlock, MetricsOptions, MetricsReport, Proportion, ScoringWeights
from phishscale.reports.render import render_report_html


def row(email_id, label, flagged, *, view="raw", lure_type=None, arm=None, rnd=None, techniques=()):
    return ResultRow(
        email_id=email_id,
        view=view,
        label=label,
        source="generated" if label == "phish" else "synthetic_benign",
        lure_type=lure_type,
        arm=arm,
        round=rnd,
        is_hard_negative=False,
        valid=True if label == "phish" else None,
        hidden_techniques=tuple(techniques),
        flagged=flagged,
        score=None,
        latency_ms=120.0,
        tokens_in=400,
        tokens_out=12,
    )


@pytest.mark.parametrize(
    "composite,grade",
    [
        (100.0, "A+"),
        (95.0, "A+"),
        (92.0, "A"),
        (85.0, "A-"),
        (84.9, "B+"),
        (80.0, "B+"),
        (77.0, "B"),
        (70.0, "B-"),
        (62.0, "C"),
        (55.0, "C-"),
        (69.0, "C+"),
        (40.0, "D-"),
        (39.9, "F"),
        (0.0, "F"),
        (None, None),
    ],
)
def test_grade_bands(composite, grade):
    assert grade_for(composite) == grade


def test_robustness_ratio_and_renormalization():
    report = MetricsReport(
        by_round=[
            CellRate(key={"round": 0}, miss_rate=Proportion(k=2, n=10, value=0.2)),
            CellRate(key={"round": 3}, miss_rate=Proportion(k=6, n=10, value=0.6)),
        ],
        ai_phish_miss_rate=Proportion(k=4, n=20, value=0.4),
    )
    card = score_run(report)
    values = {s.name: s.value for s in card.subscores}
    assert values["robustness"] == pytest.approx(0.4 / 0.8)
    assert values["ai_detection"] == pytest.approx(0.6)
    assert values["hidden_trick"] is None
    assert values["precision"] is None
    assert card.composite is None and card.grade is None
    assert "benign emails" in card.grade_withheld_reason
    assert card.scoring_version == SCORING_VERSION
    assert card.grade_is_provisional is True

    with_benign = report.model_copy(
        update={"views": {"raw": ConfusionBlock(false_positive_rate=Proportion(k=1, n=1000, value=0.001))}}
    )
    card = score_run(with_benign)
    expected = 100 * (0.45 * 0.6 + 0.20 * 0.5 + 0.20 * 0.8) / (0.45 + 0.20 + 0.20)
    assert card.composite == pytest.approx(round(expected, 1))
    assert card.grade_withheld_reason is None


def test_grade_withheld_without_ai_phishing():
    report = MetricsReport(views={"raw": ConfusionBlock(false_positive_rate=Proportion(k=0, n=240, value=0.0))})
    card = score_run(report)
    assert card.composite is None and card.grade is None
    assert "AI-generated phishing" in card.grade_withheld_reason


def test_precision_and_hidden_normalizers():
    rows = [row(f"p{i}", "phish", True) for i in range(10)]
    rows += [row(f"b{i}", "benign", i == 0) for i in range(1000)]
    for i in range(10):
        rows.append(row(f"h{i}", "phish", i >= 3, techniques=("zero_font",)))
        rows.append(row(f"h{i}", "phish", True, view="decoded", techniques=("zero_font",)))
    report = compute_metrics(rows, MetricsOptions(resamples=0, fp_normalizer=0.005, hidden_gap_normalizer_points=50))
    card = score_run(report)
    values = {s.name: s.value for s in card.subscores}
    assert values["precision"] == pytest.approx(1 - 0.001 / 0.005)
    assert values["hidden_trick"] == pytest.approx(1 - 30.0 / 50.0)
    assert card.kpis["hidden_trick_gap_points"] == pytest.approx(30.0)
    assert card.kpis["tokens_per_email"] == pytest.approx(412.0)


def test_custom_weights_and_no_scores():
    card = score_run(MetricsReport(), ScoringWeights(ai_detection=1, robustness=0, hidden_trick=0, precision=0))
    assert card.composite is None and card.grade is None


def build_context():
    rows = []
    for i in range(12):
        rows.append(row(f"a{i}", "phish", i % 4 != 0, lure_type="Invoice/Payment", arm="one_shot", rnd=0))
        rows.append(row(f"d{i}", "phish", i % 2 == 0, lure_type="CEO Impersonation", arm="detector_feedback", rnd=3))
    rows += [row(f"b{i}", "benign", i == 0) for i in range(50)]
    for i in range(6):
        rows.append(row(f"a{i}", "phish", i % 4 != 0, view="decoded", lure_type="Invoice/Payment", arm="one_shot", rnd=0))
    metrics = compute_metrics(rows, MetricsOptions(resamples=100, prevalence=0.01, legit_emails_per_day=50000))
    card = score_run(metrics)
    return {
        "org_name": "Acme <Financial>",
        "run": {
            "id": "run123",
            "label": "Q4 2026 Test",
            "created_at": "2026-11-23T10:00:00Z",
            "finished_at": None,
            "detector_name": "Qwen3-8B",
            "detector_kind": "llm",
            "corpus_name": "bench",
            "corpus_version": "v1",
            "corpus_hash": "abc",
            "detector_config_hash": "def",
            "scoring_version": card.scoring_version,
            "code_version": "0.1.0",
            "splits": ["test"],
            "views": ["raw", "decoded"],
        },
        "metrics": metrics.model_dump(),
        "scorecard": card.model_dump(),
    }, card


def test_render_report_html():
    context, card = build_context()
    html = render_report_html(context)
    assert html.startswith("<!doctype html>")
    assert "{{" not in html and "{%" not in html
    assert card.grade in html
    assert "Acme &lt;Financial&gt;" in html
    assert "Invoice/Payment" in html and "CEO Impersonation" in html
    assert ">25%<" in html and ">50%<" in html
    assert "n=12" in html
    assert "Provisional" in html
    assert "Synthetic benchmark" in html
    assert "Hidden-trick gap" in html
    assert "At your mail volume" in html


def test_render_minimal_context():
    html = render_report_html({"org_name": None, "run": {}, "metrics": MetricsReport().model_dump(), "scorecard": score_run(MetricsReport()).model_dump()})
    assert "No AI-written phishing results" in html
    assert "—" in html
