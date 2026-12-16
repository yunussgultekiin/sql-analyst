from typing import Literal
from pydantic import BaseModel

Role = Literal["id", "unknown", "time", "measure", "label"]
ChartType = Literal["line", "bar", "grouped_bar", "heatmap", "scatter", "correlation_heatmap", "histogram"]
ChartFormat = Literal["svg", "png"]

class ColumnProfile(BaseModel):
    name: str
    role: Role
    null_ratio: float
    distinct_count: int
    mean: float | None = None
    median: float | None = None
    std: float | None = None
    q1: float | None = None
    q3: float | None = None
    outlier_count: int | None = None
    skewness: float | None = None

class PeriodValue(BaseModel):
    period: str
    value: float

class PeriodChange(BaseModel):
    from_period: str
    to_period: str
    change_pct: float

class TimeMetric(BaseModel):
    measure: str
    first_period: str
    last_period: str
    change_pct: float | None
    peak: PeriodValue | None
    trough: PeriodValue | None
    largest_increase: PeriodChange | None
    largest_decrease: PeriodChange | None

class CategoryShare(BaseModel):
    category: str
    share: float

class CategoryShares(BaseModel):
    label_column: str
    measure: str | None
    categories: list[CategoryShare]
    category_count: int
    top3_share: float | None

class Correlation(BaseModel):
    first_column: str
    second_column: str
    pearson: float
    spearman: float

class KpiCard(BaseModel):
    label: str
    value: str
    detail: str | None

class Chart(BaseModel):
    type: ChartType
    title: str
    format: ChartFormat
    content: str
    note: str | None

class AnalysisResult(BaseModel):
    row_count: int
    truncated: bool
    columns: list[ColumnProfile]
    time_metrics: list[TimeMetric]
    category_shares: CategoryShares | None
    correlation: Correlation | None
    kpis: list[KpiCard]
    findings: list[str]
    chart: Chart | None
