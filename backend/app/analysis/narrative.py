from dataclasses import dataclass
from .columns import RoleColumn
from .formatting import display_name, format_change, format_count, format_number, format_share, phrase
from .schemas import CategoryShares, ColumnProfile, Correlation, KpiCard, TimeMetric
from .texts import Texts

NAMED_VALUE = "{name} ({value})"
STRONG_CORRELATION = 0.7
MODERATE_CORRELATION = 0.4
STRONG_SKEWNESS = 1
MISSING_VALUES_THRESHOLD = 0.2
COLUMN_SEPARATOR = ", "
SKEWNESS_FORMAT = "{:.2f}"

def single_row_kpis(measures: list[RoleColumn]) -> list[KpiCard]:
    return [KpiCard(label=display_name(measure.name), value=format_number(measure.values.iloc[0]), detail=None) for measure in measures]

def time_kpis(metric: TimeMetric, texts: Texts) -> list[KpiCard]:
    names = {"name": display_name(metric.measure), "phrase": phrase(metric.measure)}
    kpis = []
    if metric.change_pct is not None:
        period_range = texts.period_range.format(first=metric.first_period, last=metric.last_period)
        kpis.append(KpiCard(label=texts.change_label.format(**names), value=format_change(metric.change_pct), detail=period_range))
    if metric.peak is not None:
        kpis.append(KpiCard(label=texts.peak_label.format(**names), value=format_number(metric.peak.value), detail=metric.peak.period))
    return kpis

def share_kpis(shares: CategoryShares, texts: Texts) -> list[KpiCard]:
    top = shares.categories[0]
    label = texts.top_category_label.format(name=display_name(shares.label_column), phrase=phrase(shares.label_column))
    kpis = [KpiCard(label=label, value=format_share(top.share), detail=top.category)]
    if shares.top3_share is not None:
        kpis.append(KpiCard(label=texts.top_three_label, value=format_share(shares.top3_share), detail=None))
    return kpis

def build_kpis(row_count: int, time_metrics: list[TimeMetric], shares: CategoryShares | None, texts: Texts) -> list[KpiCard]:
    kpis = [KpiCard(label=texts.rows_label, value=format_count(row_count), detail=None)]
    if time_metrics:
        kpis += time_kpis(time_metrics[0], texts)
    if shares is not None:
        kpis += share_kpis(shares, texts)
    return kpis

def time_findings(time_metrics: list[TimeMetric], texts: Texts) -> list[str]:
    changes = [
        texts.change_finding.format(
            name=display_name(metric.measure),
            change=format_change(metric.change_pct),
            first=metric.first_period,
            last=metric.last_period
        )
        for metric in time_metrics
        if metric.change_pct is not None
    ]
    peaks = [
        texts.peak_finding.format(
            name=display_name(metric.measure),
            peak_period=metric.peak.period,
            peak_value=format_number(metric.peak.value),
            trough_period=metric.trough.period,
            trough_value=format_number(metric.trough.value)
        )
        for metric in time_metrics
        if metric.peak is not None and metric.trough is not None
    ]
    increases = [
        texts.increase_finding.format(
            name=display_name(metric.measure),
            phrase=phrase(metric.measure),
            from_period=metric.largest_increase.from_period,
            to_period=metric.largest_increase.to_period,
            change=format_change(metric.largest_increase.change_pct)
        )
        for metric in time_metrics
        if metric.largest_increase is not None
    ]
    return changes + peaks + increases

def share_findings(shares: CategoryShares | None, texts: Texts) -> list[str]:
    if shares is None:
        return []
    basis = texts.rows_basis if shares.measure is None else texts.measure_basis.format(phrase=phrase(shares.measure))
    top = shares.categories[0]
    findings = [texts.top_category_finding.format(category=top.category, share=format_share(top.share), basis=basis)]
    if shares.top3_share is not None:
        findings.append(texts.top_three_finding.format(phrase=phrase(shares.label_column), share=format_share(shares.top3_share), basis=basis))
    return findings

def correlation_findings(correlation: Correlation | None, texts: Texts) -> list[str]:
    if correlation is None or abs(correlation.pearson) < MODERATE_CORRELATION:
        return []
    return [
        texts.correlation_finding.format(
            first=display_name(correlation.first_column),
            second_phrase=phrase(correlation.second_column),
            strength=texts.strong if abs(correlation.pearson) >= STRONG_CORRELATION else texts.moderate,
            direction=texts.positive if correlation.pearson > 0 else texts.negative,
            pearson=correlation.pearson,
            spearman=correlation.spearman
        )
    ]

@dataclass(frozen=True)
class RankedColumn:
    name: str
    rank: float
    display: str

def grouped_finding(template: str, ranked: list[RankedColumn]) -> list[str]:
    if not ranked:
        return []
    ordered = sorted(ranked, key=lambda column: -column.rank)
    columns = COLUMN_SEPARATOR.join(NAMED_VALUE.format(name=display_name(column.name), value=column.display) for column in ordered)
    return [template.format(columns=columns)]

def profile_findings(measure_profiles: list[ColumnProfile], profiles: list[ColumnProfile], texts: Texts) -> list[str]:
    outliers = [
        RankedColumn(profile.name, profile.outlier_count, format_count(profile.outlier_count))
        for profile in measure_profiles
        if profile.outlier_count
    ]
    skewed = [
        RankedColumn(profile.name, profile.skewness, SKEWNESS_FORMAT.format(profile.skewness))
        for profile in measure_profiles
        if profile.skewness is not None and abs(profile.skewness) >= STRONG_SKEWNESS
    ]
    right = [column for column in skewed if column.rank > 0]
    left = [RankedColumn(column.name, -column.rank, column.display) for column in skewed if column.rank < 0]
    missing = [
        RankedColumn(profile.name, profile.null_ratio, format_share(profile.null_ratio))
        for profile in profiles
        if profile.null_ratio > MISSING_VALUES_THRESHOLD
    ]
    return (
        grouped_finding(texts.outlier_finding, outliers)
        + grouped_finding(texts.right_skew_finding, right)
        + grouped_finding(texts.left_skew_finding, left)
        + grouped_finding(texts.missing_finding, missing)
    )

def build_findings(
    profiles: list[ColumnProfile],
    measure_profiles: list[ColumnProfile],
    time_metrics: list[TimeMetric],
    shares: CategoryShares | None,
    correlation: Correlation | None,
    texts: Texts
) -> list[str]:
    findings = time_findings(time_metrics, texts) + share_findings(shares, texts) + correlation_findings(correlation, texts)
    return findings + profile_findings(measure_profiles, profiles, texts)
