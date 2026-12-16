from datetime import date, datetime
from decimal import Decimal
from typing import Any
import numpy as np
import pytest
from scipy import stats
from app.adapters.protocol import QueryResult, ResultColumn
from app.analysis.analyzer import analyze_result
from app.analysis.columns import build_columns
from app.analysis.formatting import display_name
from app.analysis.schemas import AnalysisResult, KpiCard
from app.analysis.texts import Language

MONTHS = [date(2024, month, 1) for month in range(1, 13)]

def analyze(names: list[str], rows: list[tuple[Any, ...]], truncated: bool = False, language: Language = "en") -> AnalysisResult:
    columns = [ResultColumn(name=name, data_type=None) for name in names]
    return analyze_result(QueryResult(columns=columns, rows=rows, truncated=truncated), language)

def kpi_tuples(kpis: list[KpiCard]) -> list[tuple[str, str, str | None]]:
    return [(kpi.label, kpi.value, kpi.detail) for kpi in kpis]

def roles(names: list[str], rows: list[tuple[Any, ...]]) -> list[str]:
    return [column.role for column in build_columns(names, rows)]

def single_column_role(values: list[Any], name: str = "value") -> str:
    return roles([name], [(value,) for value in values])[0]

@pytest.mark.parametrize(("values", "role"), [
    ([date(2024, 1, 1), date(2024, 2, 1)], "time"),
    ([datetime(2024, 1, 1, 10, 30), None, datetime(2024, 1, 2, 8)], "time"),
    (["2024-01", "2024-02"], "time"),
    (["2024-01-05", "2024-01-06 10:00:00", "2024-01-07T11:00:00+03:00"], "time"),
    (["2024-13-01", "2024-01-01"], "label"),
    (["1", "2"], "label"),
    ([Decimal("1.50"), 2, 3.25], "measure"),
    ([True, False], "label"),
    ([None, None], "unknown"),
    ([b"\x00", b"\x01"], "unknown"),
    ([{"a": 1}, {"a": 2}], "unknown"),
    ([1, "a"], "label")
])
def test_detects_roles_from_values(values: list[Any], role: str) -> None:
    assert single_column_role(values) == role

@pytest.mark.parametrize("name", ["id", "ID", "customer_id", "Region_Id"])
def test_id_columns_are_detected_by_name(name: str) -> None:
    assert single_column_role([1, 2], name) == "id"

@pytest.mark.parametrize("name", ["year", "order_year", "yıl"])
@pytest.mark.parametrize("values", [[2024, 2025], ["2024", "2025"], [Decimal("2024"), None]])
def test_year_columns_are_time(name: str, values: list[Any]) -> None:
    assert single_column_role(values, name) == "time"

@pytest.mark.parametrize("name", ["store_code", "posta_kodu", "kod"])
def test_code_columns_are_labels(name: str) -> None:
    assert single_column_role([2024, 2025], name) == "label"

def test_year_columns_without_years_stay_labels() -> None:
    assert single_column_role(["FY24", "FY25"], "year") == "label"

def test_year_columns_report_years_as_periods() -> None:
    result = analyze(["year", "revenue"], [(2025, 150.0), (2024, 100.0)])
    metric = result.time_metrics[0]
    assert (metric.first_period, metric.last_period, metric.change_pct) == ("2024", "2025", 50.0)

@pytest.mark.parametrize("name", ["month", "month_number", "order_month_no", "quarter", "week", "day", "ay", "ay_numarası", "çeyrek", "gün"])
def test_numbered_date_parts_are_labels(name: str) -> None:
    assert single_column_role([1, 2, 12], name) == "label"

def test_month_columns_with_dates_stay_time() -> None:
    assert single_column_role(MONTHS[:2], "month") == "time"

@pytest.mark.parametrize("name", ["yearly_revenue", "barcode_count", "years", "months", "monthly_sales", "days_open", "today_count"])
def test_similar_names_stay_measures(name: str) -> None:
    assert single_column_role([2024, 2025], name) == "measure"

def test_roles_follow_select_order() -> None:
    names = ["city", "region", "orders", "revenue"]
    rows = [("Bursa", "Marmara", 1, 10.0), ("Izmir", "Ege", 2, 20.0), ("Van", "Dogu", 3, 15.0)]
    result = analyze(names, rows)
    assert roles(names, rows) == ["label", "label", "measure", "measure"]
    assert result.category_shares.label_column == "city"
    assert result.category_shares.measure == "orders"
    assert (result.correlation.first_column, result.correlation.second_column) == ("orders", "revenue")

def test_measure_statistics_match_numpy_and_scipy() -> None:
    values = [*range(1, 20), 100, None]
    present = np.array(values[:-1], dtype=float)
    profile = analyze(["amount"], [(value,) for value in values]).columns[0]
    q1, q3 = np.percentile(present, [25, 75])
    assert profile.null_ratio == pytest.approx(1 / 21)
    assert profile.distinct_count == 20
    assert profile.mean == pytest.approx(np.mean(present))
    assert profile.median == pytest.approx(np.median(present))
    assert profile.std == pytest.approx(np.std(present, ddof=1))
    assert (profile.q1, profile.q3) == (pytest.approx(q1), pytest.approx(q3))
    assert profile.outlier_count == 1
    assert profile.skewness == pytest.approx(stats.skew(present))

def test_few_rows_have_no_outliers_or_skewness() -> None:
    values = [*range(1, 19), 100]
    result = analyze(["amount"], [(value,) for value in values])
    profile = result.columns[0]
    assert (profile.outlier_count, profile.skewness) == (None, None)
    assert profile.std == pytest.approx(np.std(values, ddof=1))
    assert result.findings == []

def test_non_measure_columns_only_have_null_ratio_and_distinct() -> None:
    profiles = analyze(["customer_id", "name"], [(1, "a"), (2, "a"), (3, None)]).columns
    assert [(profile.role, profile.distinct_count) for profile in profiles] == [("id", 3), ("label", 1)]
    assert profiles[1].null_ratio == pytest.approx(1 / 3)
    assert profiles[0].mean is None and profiles[0].outlier_count is None

def test_time_metrics() -> None:
    revenue = [100, 150, 120, 300, 210]
    rows = [(MONTHS[index], value) for index, value in reversed(list(enumerate(revenue)))]
    metric = analyze(["month", "revenue"], rows).time_metrics[0]
    assert (metric.first_period, metric.last_period) == ("Jan 2024", "May 2024")
    assert metric.change_pct == pytest.approx(110.0)
    assert (metric.peak.period, metric.peak.value) == ("Apr 2024", 300)
    assert (metric.trough.period, metric.trough.value) == ("Jan 2024", 100)
    increase = metric.largest_increase
    assert (increase.from_period, increase.to_period, increase.change_pct) == ("Mar 2024", "Apr 2024", pytest.approx(150.0))
    decrease = metric.largest_decrease
    assert (decrease.from_period, decrease.to_period, decrease.change_pct) == ("Apr 2024", "May 2024", pytest.approx(-30.0))

def test_daily_periods_keep_iso_dates() -> None:
    rows = [(date(2024, 1, day), day * 10) for day in (1, 2, 3)]
    metric = analyze(["day", "revenue"], rows).time_metrics[0]
    assert (metric.first_period, metric.last_period) == ("2024-01-01", "2024-01-03")

def test_monthly_periods_use_the_question_language() -> None:
    metric = analyze(["month", "revenue"], [(MONTHS[0], 1), (MONTHS[1], 2), (MONTHS[7], 3)], language="tr").time_metrics[0]
    assert (metric.first_period, metric.peak.period) == ("Oca 2024", "Ağu 2024")

def test_change_is_none_when_first_value_is_zero() -> None:
    metric = analyze(["month", "revenue"], [(MONTHS[0], 0), (MONTHS[1], 50), (MONTHS[2], 75)]).time_metrics[0]
    assert metric.change_pct is None
    assert metric.largest_increase.from_period == "Feb 2024"

def test_repeated_periods_skip_time_metrics() -> None:
    assert analyze(["month", "revenue"], [(MONTHS[0], 1), (MONTHS[0], 2), (MONTHS[1], 3)]).time_metrics == []

def test_time_metrics_cover_first_four_measures() -> None:
    names = ["month", "a", "b", "c", "d", "e"]
    rows = [(month, 1, 2, 3, 4, 5) for month in MONTHS[:3]]
    assert [metric.measure for metric in analyze(names, rows).time_metrics] == ["a", "b", "c", "d"]

def test_category_shares_by_measure() -> None:
    rows = [("north", 50), ("south", 30), ("east", 10), ("west", 10)]
    shares = analyze(["region", "revenue"], rows).category_shares
    assert shares.measure == "revenue"
    assert [(item.category, item.share) for item in shares.categories] == [("north", 0.5), ("south", 0.3), ("east", 0.1), ("west", 0.1)]
    assert shares.category_count == 4
    assert shares.top3_share == pytest.approx(0.9)

def test_category_shares_by_frequency_for_repeated_labels() -> None:
    shares = analyze(["region", "revenue"], [("north", 1), ("north", 2), ("south", 3), ("north", 4)]).category_shares
    assert shares.measure is None
    assert [(item.category, item.share) for item in shares.categories] == [("north", 0.75), ("south", 0.25)]
    assert shares.top3_share is None

def test_month_numbers_are_categories_not_measures() -> None:
    rows = [("Marmara", month, "M", 100.0 + month) for month in range(1, 13)]
    result = analyze(["region", "month_number", "month_name", "net_sales"], rows)
    assert [column.role for column in result.columns] == ["label", "label", "label", "measure"]
    assert (result.category_shares.label_column, result.category_shares.measure) == ("month_number", "net_sales")
    assert result.correlation is None
    assert result.chart.title == "Net sales by month number"

def test_labels_with_one_value_are_not_analysed() -> None:
    result = analyze(["region", "month", "net_sales"], [("Marmara", month, 100.0 + index) for index, month in enumerate(MONTHS)])
    assert result.category_shares is None
    assert result.chart.title == "Net sales by month"
    assert all("Marmara" not in finding for finding in result.findings)

def test_negative_measure_falls_back_to_frequency() -> None:
    shares = analyze(["region", "profit"], [("north", 10), ("south", -5), ("east", 5)]).category_shares
    assert shares.measure is None
    assert [item.share for item in shares.categories] == pytest.approx([1 / 3] * 3)

def test_correlation_matches_scipy() -> None:
    first, second = [1, 2, 3, 4, 5], [2, 4, 5, 4, 5]
    correlation = analyze(["a", "b"], list(zip(first, second))).correlation
    assert correlation.pearson == pytest.approx(stats.pearsonr(first, second).statistic)
    assert correlation.spearman == pytest.approx(stats.spearmanr(first, second).statistic)

@pytest.mark.parametrize("rows", [[(1, 5), (2, 5), (3, 5)], [(1, 1), (2, None), (3, 3)]])
def test_correlation_needs_three_pairs_and_variation(rows: list[tuple[Any, ...]]) -> None:
    assert analyze(["a", "b"], rows).correlation is None

def test_empty_result() -> None:
    result = analyze(["revenue"], [])
    assert (result.row_count, result.columns, result.kpis, result.findings, result.chart) == (0, [], [], [], None)

def test_single_row_shows_kpi_per_measure() -> None:
    result = analyze(["region", "revenue", "orders"], [("north", Decimal("1234567.891"), 12)])
    assert kpi_tuples(result.kpis) == [("Revenue", "1,234,567.89", None), ("Orders", "12", None)]
    assert (result.columns, result.time_metrics, result.findings, result.chart) == ([], [], [], None)

def test_kpis_for_time_series() -> None:
    result = analyze(["month", "revenue"], [(MONTHS[0], 1000), (MONTHS[1], 1500.5), (MONTHS[2], 1200)])
    assert kpi_tuples(result.kpis) == [
        ("Rows", "3", None),
        ("Change in revenue", "+20.0%", "Jan 2024 → Mar 2024"),
        ("Peak revenue", "1,500.5", "Feb 2024")
    ]

def test_kpis_for_categories() -> None:
    rows = [("north", 50), ("south", 30), ("east", 10), ("west", 10)]
    assert kpi_tuples(analyze(["region_name", "net_revenue"], rows).kpis) == [
        ("Rows", "4", None),
        ("Top region", "50.0%", "north"),
        ("Top 3 share", "90.0%", None)
    ]

def test_kpis_in_turkish() -> None:
    result = analyze(["month", "net_revenue"], [(MONTHS[0], 1000), (MONTHS[1], 1500.5), (MONTHS[2], 1200)], language="tr")
    assert kpi_tuples(result.kpis) == [
        ("Satır", "3", None),
        ("Net revenue değişimi", "+20.0%", "Oca 2024 → Mar 2024"),
        ("En yüksek net revenue", "1,500.5", "Şub 2024")
    ]

def test_findings_for_time_series_and_categories() -> None:
    rows = [(MONTHS[0], "north", 100), (MONTHS[1], "south", 150), (MONTHS[2], "east", 120), (MONTHS[3], "west", 130)]
    assert analyze(["month", "region", "revenue"], rows).findings == [
        "Revenue changed by +30.0% from Jan 2024 to Apr 2024.",
        "Revenue peaked in Feb 2024 (150) and was lowest in Jan 2024 (100).",
        "Largest period-over-period increase in revenue: Jan 2024 → Feb 2024 (+50.0%).",
        "south accounts for 30.0% of the revenue of the returned rows.",
        "The top 3 region values account for 80.0% of the revenue of the returned rows."
    ]

def test_findings_in_turkish() -> None:
    rows = [(MONTHS[0], "kuzey", 100), (MONTHS[1], "güney", 150), (MONTHS[2], "doğu", 120), (MONTHS[3], "batı", 130)]
    assert analyze(["ay", "bolge", "ciro"], rows, language="tr").findings == [
        "Ciro, Oca 2024 ile Nis 2024 arasında +30.0% değişti.",
        "Ciro en yüksek Şub 2024 döneminde (150), en düşük Oca 2024 döneminde (100) oldu.",
        "Ciro için dönemler arası en büyük artış: Oca 2024 → Şub 2024 (+50.0%).",
        "güney, dönen satırlardaki toplam ciro değerinin 30.0% kadarını oluşturuyor.",
        "İlk 3 bolge değeri, dönen satırlardaki toplam ciro değerinin 80.0% kadarını oluşturuyor."
    ]

def test_frequency_share_names_the_returned_rows() -> None:
    assert analyze(["region"], [("north",), ("north",), ("south",)]).findings == ["north accounts for 66.7% of the returned rows."]

def test_distinct_labels_without_measure_have_no_shares() -> None:
    result = analyze(["region"], [("north",), ("south",), ("east",), ("west",)])
    assert (result.category_shares, result.findings) == (None, [])
    assert [kpi.label for kpi in result.kpis] == ["Rows"]

def test_findings_for_measures() -> None:
    rows = [(value, value * 2.0) for value in range(1, 16)] + [(value, None) for value in (16, 17, 18, 19, 100)]
    assert analyze(["quantity", "price"], rows).findings == [
        "Quantity and price show a strong positive correlation (Pearson 1.00, Spearman 1.00).",
        "Outliers detected in Quantity (1).",
        "Strongly right-skewed: Quantity (3.66).",
        "Missing values: Price (25.0%)."
    ]

def test_moderate_negative_correlation_and_left_skew() -> None:
    first = [1, 2, 3, 4, 5, 6, 7, 8]
    second = [5, 9, 2, 7, 1, 4, 3, 2]
    findings = analyze(["a", "b"], list(zip(first, second))).findings
    pearson = stats.pearsonr(first, second).statistic
    assert 0.4 <= abs(pearson) < 0.7
    assert findings[0].startswith("A and b show a moderate negative correlation")
    skewed = analyze(["score"], [(value,) for value in [100, 99, 98, 97, 99] * 4 + [10]]).findings
    assert skewed[-1].startswith("Strongly left-skewed: Score (-")

def test_weak_patterns_are_not_reported() -> None:
    rows = [(1, 3), (2, 1), (3, 4), (4, 1), (5, 5), (6, 2)]
    assert analyze(["a", "b"], rows).findings == []

def test_truncated_result_is_flagged_without_a_finding() -> None:
    result = analyze(["amount"], [(1,), (2,), (3,)], truncated=True)
    assert (result.truncated, result.findings) == (True, [])

def test_profile_findings_are_merged_and_ranked() -> None:
    columns = ([0] * 19 + [100], [0] * 18 + [50, 100], [5] * 19 + [9], [10] * 19 + [0], [None] * 6 + ["note"] * 14)
    findings = analyze(["a", "b", "c", "d", "comment"], list(zip(*columns))).findings
    assert findings[-4:] == [
        "Outliers detected in B (2), A (1), C (1), D (1).",
        "Strongly right-skewed: A (4.13), C (4.13), B (3.17).",
        "Strongly left-skewed: D (-4.13).",
        "Missing values: Comment (30.0%)."
    ]

@pytest.mark.parametrize(("name", "expected"), [
    ("net_sales_amount", "Net sales amount"),
    ("region_name", "Region"),
    ("netSalesAmount", "Net sales amount"),
    ("TOTAL_SALES", "Total sales"),
    ("q1_revenue", "Q1 revenue"),
    ("müşteri_sayısı", "Müşteri sayısı"),
    ("magaza_adi", "Magaza"),
    ("name", "Name")
])
def test_display_name(name: str, expected: str) -> None:
    assert display_name(name) == expected
