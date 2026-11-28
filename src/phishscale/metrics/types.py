from pydantic import BaseModel, Field


class Proportion(BaseModel):
    k: int = 0
    n: int = 0
    value: float | None = None
    ci_low: float | None = None
    ci_high: float | None = None
    upper_bound_zero: float | None = None


class Estimate(BaseModel):
    value: float | None = None
    ci_low: float | None = None
    ci_high: float | None = None


class ConfusionBlock(BaseModel):
    n: int = 0
    tp: int = 0
    fp: int = 0
    tn: int = 0
    fn: int = 0
    errors: int = 0
    balanced_accuracy: Estimate = Field(default_factory=Estimate)
    f1: Estimate = Field(default_factory=Estimate)
    precision: Proportion = Field(default_factory=Proportion)
    miss_rate: Proportion = Field(default_factory=Proportion)
    false_positive_rate: Proportion = Field(default_factory=Proportion)
    recall: Proportion = Field(default_factory=Proportion)


class MetricsOptions(BaseModel):
    prevalence: float | None = Field(default=None, gt=0.0, lt=1.0)
    legit_emails_per_day: int | None = Field(default=None, ge=0)
    resamples: int = Field(default=1000, ge=0)
    seed: int = 7
    fp_normalizer: float = Field(default=0.005, gt=0.0)
    hidden_gap_normalizer_points: float = Field(default=50.0, gt=0.0)


class OperatingPoint(BaseModel):
    prevalence: float
    precision: float | None = None
    expected_false_positives_per_day: float | None = None
    expected_missed_phish_per_day: float | None = None


class CellRate(BaseModel):
    key: dict[str, str | int | None]
    miss_rate: Proportion


class HiddenTrickGap(BaseModel):
    technique: str
    n_phish: int
    miss_rate_raw: Proportion
    miss_rate_decoded: Proportion
    gap_points: float | None = None


class CostLatency(BaseModel):
    n: int = 0
    latency_ms_p50: float | None = None
    latency_ms_p95: float | None = None
    tokens_in_mean: float | None = None
    tokens_out_mean: float | None = None
    tokens_per_email_mean: float | None = None


class MetricsReport(BaseModel):
    options: MetricsOptions = Field(default_factory=MetricsOptions)
    views: dict[str, ConfusionBlock] = Field(default_factory=dict)
    primary_view: str = "raw"
    by_source: dict[str, ConfusionBlock] = Field(default_factory=dict)
    ai_phish_miss_rate: Proportion = Field(default_factory=Proportion)
    legacy_phish_miss_rate: Proportion = Field(default_factory=Proportion)
    hard_negative_fpr: Proportion = Field(default_factory=Proportion)
    heatmap: list[CellRate] = Field(default_factory=list)
    by_round: list[CellRate] = Field(default_factory=list)
    by_arm: list[CellRate] = Field(default_factory=list)
    hidden_trick: list[HiddenTrickGap] = Field(default_factory=list)
    operating_point: OperatingPoint | None = None
    cost_latency: CostLatency = Field(default_factory=CostLatency)
    counts: dict[str, int] = Field(default_factory=dict)


class SubScore(BaseModel):
    name: str
    value: float | None
    weight: float
    definition: str


class ScoringWeights(BaseModel):
    ai_detection: float = Field(default=0.45, ge=0.0)
    robustness: float = Field(default=0.20, ge=0.0)
    hidden_trick: float = Field(default=0.15, ge=0.0)
    precision: float = Field(default=0.20, ge=0.0)


class Scorecard(BaseModel):
    scoring_version: str
    subscores: list[SubScore]
    composite: float | None = None
    grade: str | None = None
    grade_is_provisional: bool = True
    grade_withheld_reason: str | None = None
    kpis: dict[str, float | None] = Field(default_factory=dict)
