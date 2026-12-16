import math
from collections import Counter
from typing import Any
import numpy as np
import pandas as pd
from scipy import stats
from .columns import RoleColumn, category_names, is_monthly, is_year_list
from .formatting import PERCENT, format_month, format_period
from .schemas import CategoryShare, CategoryShares, ColumnProfile, Correlation, PeriodChange, PeriodValue, TimeMetric

FIRST_QUARTILE = 25
THIRD_QUARTILE = 75
OUTLIER_IQR_FACTOR = 1.5
SAMPLE_DDOF = 1
MIN_DISTRIBUTION_VALUES = 20
MIN_CORRELATION_PAIRS = 3
MIN_DISTINCT_VALUES = 2
TOP_CATEGORY_LIMIT = 5
TOP_SHARE_COUNT = 3
UNHASHABLE_TYPES = (dict, list, bytearray, memoryview)

def finite(value: float) -> float | None:
    return float(value) if math.isfinite(value) else None

def distinct_key(value: Any) -> Any:
    return repr(value) if isinstance(value, UNHASHABLE_TYPES) else value

def measure_profile(column: RoleColumn, null_ratio: float, distinct_count: int) -> ColumnProfile:
    values = column.values.dropna().to_numpy()
    q1, q3 = np.percentile(values, [FIRST_QUARTILE, THIRD_QUARTILE])
    spread = q3 - q1
    outliers = (values < q1 - OUTLIER_IQR_FACTOR * spread) | (values > q3 + OUTLIER_IQR_FACTOR * spread)
    std = finite(np.std(values, ddof=SAMPLE_DDOF)) if len(values) > SAMPLE_DDOF else None
    described = len(values) >= MIN_DISTRIBUTION_VALUES
    return ColumnProfile(
        name=column.name,
        role=column.role,
        null_ratio=null_ratio,
        distinct_count=distinct_count,
        mean=finite(np.mean(values)),
        median=finite(np.median(values)),
        std=std,
        q1=finite(q1),
        q3=finite(q3),
        outlier_count=int(outliers.sum()) if described else None,
        skewness=finite(stats.skew(values)) if described and std else None
    )

def profile_column(column: RoleColumn) -> ColumnProfile:
    present = [value for value in column.raw if value is not None]
    null_ratio = 1 - len(present) / len(column.raw)
    distinct_count = len({distinct_key(value) for value in present})
    if column.role == "measure":
        return measure_profile(column, null_ratio, distinct_count)
    return ColumnProfile(name=column.name, role=column.role, null_ratio=null_ratio, distinct_count=distinct_count)

def change_pct(previous: float | None, current: float | None) -> float | None:
    if previous is None or current is None or previous == 0:
        return None
    return finite((current - previous) / abs(previous) * PERCENT)

def optional_values(series: pd.Series) -> list[float | None]:
    return [None if math.isnan(value) else float(value) for value in series]

def time_order(time_column: RoleColumn) -> pd.Index | None:
    if time_column.values.isna().any() or not time_column.values.is_unique:
        return None
    return time_column.values.sort_values(kind="stable").index

def period_changes(periods: list[str], values: list[float | None]) -> list[PeriodChange]:
    changes: list[PeriodChange] = []
    for position in range(1, len(values)):
        change = change_pct(values[position - 1], values[position])
        if change is not None:
            changes.append(PeriodChange(from_period=periods[position - 1], to_period=periods[position], change_pct=change))
    return changes

def period_names(time_column: RoleColumn, order: pd.Index, month_names: tuple[str, ...]) -> list[str]:
    if is_year_list(time_column.raw):
        return [str(time_column.raw[position]) for position in order]
    periods = time_column.values.loc[order]
    if is_monthly(periods):
        return [format_month(period, month_names) for period in periods]
    return [format_period(period) for period in periods]

def time_metric(measure: RoleColumn, periods: list[str], order: pd.Index) -> TimeMetric:
    values = optional_values(measure.values.loc[order])
    present = [PeriodValue(period=period, value=value) for period, value in zip(periods, values) if value is not None]
    changes = period_changes(periods, values)
    increases = [change for change in changes if change.change_pct > 0]
    decreases = [change for change in changes if change.change_pct < 0]
    return TimeMetric(
        measure=measure.name,
        first_period=periods[0],
        last_period=periods[-1],
        change_pct=change_pct(values[0], values[-1]),
        peak=max(present, key=lambda item: item.value, default=None),
        trough=min(present, key=lambda item: item.value, default=None),
        largest_increase=max(increases, key=lambda change: change.change_pct, default=None),
        largest_decrease=min(decreases, key=lambda change: change.change_pct, default=None)
    )

def time_metrics(time_column: RoleColumn, measures: list[RoleColumn], month_names: tuple[str, ...]) -> list[TimeMetric]:
    order = time_order(time_column)
    if order is None:
        return []
    periods = period_names(time_column, order, month_names)
    return [time_metric(measure, periods, order) for measure in measures]

def measure_weights(categories: list[str], measure: RoleColumn | None) -> dict[str, float] | None:
    if measure is None or len(set(categories)) != len(categories):
        return None
    values = measure.values
    if values.isna().any() or (values < 0).any() or values.sum() <= 0:
        return None
    return dict(zip(categories, values.tolist()))

def category_shares(label: RoleColumn, measure: RoleColumn | None) -> CategoryShares | None:
    categories = category_names(label)
    if measure is None and len(set(categories)) == len(categories):
        return None
    weights = measure_weights(categories, measure)
    totals = weights if weights is not None else dict(Counter(categories))
    grand_total = sum(totals.values())
    ranked = sorted(((name, total / grand_total) for name, total in totals.items()), key=lambda item: -item[1])
    return CategoryShares(
        label_column=label.name,
        measure=None if weights is None else measure.name,
        categories=[CategoryShare(category=name, share=share) for name, share in ranked[:TOP_CATEGORY_LIMIT]],
        category_count=len(ranked),
        top3_share=sum(share for _, share in ranked[:TOP_SHARE_COUNT]) if len(ranked) > TOP_SHARE_COUNT else None
    )

def correlation(first: RoleColumn, second: RoleColumn) -> Correlation | None:
    paired = pd.DataFrame({"first": first.values, "second": second.values}).dropna()
    if len(paired) < MIN_CORRELATION_PAIRS or (paired.nunique() < MIN_DISTINCT_VALUES).any():
        return None
    return Correlation(
        first_column=first.name,
        second_column=second.name,
        pearson=float(stats.pearsonr(paired["first"], paired["second"]).statistic),
        spearman=float(stats.spearmanr(paired["first"], paired["second"]).statistic)
    )
