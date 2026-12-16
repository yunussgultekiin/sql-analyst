import base64
import re
import xml.etree.ElementTree as ElementTree
from datetime import date
from typing import Any
import matplotlib
import pytest
from app.adapters.protocol import QueryResult, ResultColumn
from app.analysis.analyzer import analyze_result
from app.analysis.charts import MUTED_COLOR, PALETTE, THEME_COLOR
from app.analysis.schemas import AnalysisResult, Chart
from app.analysis.texts import Language

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
SVG_TAG = "{http://www.w3.org/2000/svg}svg"
MONTHS = [date(2024, month, 1) for month in range(1, 13)]
MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
SVG_TEXT = re.compile(r"<!-- (.*?) -->")
REGIONS = ["north", "south", "east", "west", "central", "coast", "inland"]

def analyze(names: list[str], rows: list[tuple[Any, ...]], language: Language = "en") -> AnalysisResult:
    columns = [ResultColumn(name=name, data_type=None) for name in names]
    return analyze_result(QueryResult(columns=columns, rows=rows, truncated=False), language)

def chart_of(names: list[str], rows: list[tuple[Any, ...]], language: Language = "en") -> Chart:
    chart = analyze(names, rows, language).chart
    assert chart is not None
    return chart

def svg_text(chart: Chart) -> str:
    assert chart.format == "svg"
    return base64.b64decode(chart.content).decode()

def test_backend_is_agg() -> None:
    assert matplotlib.get_backend().lower() == "agg"

@pytest.mark.parametrize("rows", [[], [(MONTHS[0], 10)]])
def test_small_results_have_no_chart(rows: list[tuple[Any, ...]]) -> None:
    assert analyze(["month", "revenue"], rows).chart is None

def test_time_and_measures_draw_at_most_four_lines() -> None:
    names = ["month", "a", "b", "c", "d", "e"]
    chart = chart_of(names, [(month, 1, 2, 3, 4, 5) for month in MONTHS])
    assert (chart.type, chart.title, chart.note) == ("line", "A, b, c, d by month", None)
    content = svg_text(chart).lower()
    assert all(color.lower() in content for color in PALETTE[:4])
    assert PALETTE[4].lower() not in content

def test_time_with_label_draws_top_five_categories() -> None:
    rows = [(month, region, (index + 1) * 10) for month in MONTHS[:3] for index, region in enumerate(REGIONS)]
    chart = chart_of(["month", "region", "revenue"], rows)
    assert (chart.type, chart.title, chart.note) == ("line", "Revenue by month and region", "Top 5 of 7 categories")

def test_year_and_measure_draw_a_line() -> None:
    chart = chart_of(["order_year", "revenue"], [(2023, 80.0), (2024, 100.0), (2025, 150.0)])
    assert (chart.type, chart.title) == ("line", "Revenue by order year")
    assert "2024" in svg_text(chart)

def axis_texts(chart: Chart) -> list[str]:
    return SVG_TEXT.findall(svg_text(chart))

def test_monthly_line_labels_months_and_shows_the_year_once() -> None:
    texts = axis_texts(chart_of(["month", "receipts"], [(month, index) for index, month in enumerate(MONTHS)]))
    assert [text for text in texts if text in MONTH_NAMES] == MONTH_NAMES
    assert texts.count("2024") == 1
    assert "Receipts by month" not in texts

def test_monthly_axis_uses_the_question_language() -> None:
    chart = chart_of(["ay", "fis_sayisi"], [(month, index) for index, month in enumerate(MONTHS)], language="tr")
    texts = axis_texts(chart)
    assert chart.title == "Ay bazında fis sayisi"
    assert ["Oca", "Şub", "Ara"] == [text for text in texts if text in ("Oca", "Şub", "Ara")]
    assert "Jan" not in texts

def test_axes_use_display_names_and_theme_colors() -> None:
    chart = chart_of(["region_name", "net_revenue"], [("north", 5), ("south", 3)])
    texts = axis_texts(chart)
    assert {"Region", "Net revenue"} <= set(texts)
    assert MUTED_COLOR.lower() in svg_text(chart).lower()

def test_monthly_line_over_two_years_shows_each_year_once() -> None:
    months = [date(year, month, 1) for year in (2024, 2025) for month in range(1, 13)]
    texts = axis_texts(chart_of(["month", "receipts"], [(month, index) for index, month in enumerate(months)]))
    assert [text for text in texts if text in MONTH_NAMES] == ["Jan", "Mar", "May", "Jul", "Sep", "Nov"] * 2
    assert (texts.count("2024"), texts.count("2025")) == (1, 1)

def test_daily_line_keeps_date_labels() -> None:
    days = [date(2024, 1, day) for day in range(1, 29)]
    texts = axis_texts(chart_of(["day", "receipts"], [(day, index) for index, day in enumerate(days)]))
    assert not set(texts) & set(MONTH_NAMES[1:])

def test_code_and_measure_draw_bars() -> None:
    assert chart_of(["store_code", "revenue"], [(101, 80.0), (102, 100.0), (103, 150.0)]).type == "bar"

def test_label_and_measure_draw_top_fifteen_bars() -> None:
    chart = chart_of(["city", "revenue"], [(f"city {index}", index) for index in range(30)])
    assert (chart.type, chart.title, chart.note) == ("bar", "Revenue by city", "Top 15 of 30 rows")

def test_short_bar_chart_has_no_note() -> None:
    assert chart_of(["region", "revenue"], [("north", 5), ("south", 3)]).note is None

def test_single_series_uses_the_theme_color() -> None:
    bars = svg_text(chart_of(["region", "revenue"], [("north", 5), ("south", 3)])).lower()
    histogram = svg_text(chart_of(["revenue"], [(value,) for value in range(30)])).lower()
    assert THEME_COLOR.lower() in bars
    assert THEME_COLOR.lower() in histogram

def test_label_and_measures_draw_grouped_bars() -> None:
    rows = [(region, index, index * 2, index * 3, index * 4, index * 5) for index, region in enumerate(REGIONS)]
    chart = chart_of(["region", "a", "b", "c", "d", "e"], rows)
    assert (chart.type, chart.title, chart.note) == ("grouped_bar", "A, b, c, d by region", None)

def test_repeated_labels_have_no_bar_chart() -> None:
    result = analyze(["is_contactless", "amount"], [(False, 420.0), (False, 275.5), (True, 90.0)])
    assert result.chart is None

def test_much_smaller_measures_are_left_out_of_grouped_bars() -> None:
    rows = [(region, (index + 1) * 10000, index + 1, (index + 1) * 2000) for index, region in enumerate(REGIONS)]
    chart = chart_of(["region", "amount", "installment_count", "discount"], rows)
    assert (chart.type, chart.title) == ("grouped_bar", "Amount, discount by region")
    assert chart.note == "Not shown, too small next to amount: Installment count"

def test_bar_notes_are_joined() -> None:
    rows = [(f"city {index}", index * 1000, index % 3) for index in range(30)]
    chart = chart_of(["city", "revenue", "visits"], rows)
    assert (chart.type, chart.title) == ("bar", "Revenue by city")
    assert chart.note == "Top 15 of 30 rows. Not shown, too small next to revenue: Visits"

def test_two_small_labels_draw_heatmap() -> None:
    rows = [(region, channel, index) for index, (region, channel) in enumerate((r, c) for r in REGIONS for c in ("store", "online"))]
    chart = chart_of(["region", "channel", "revenue"], [*rows, ("north", "store", 100)])
    assert (chart.type, chart.title) == ("heatmap", "Revenue by region and channel")

def test_two_large_labels_draw_grouped_bars() -> None:
    rows = [(f"city {city}", f"store {store}", city * store) for city in range(25) for store in range(6)]
    chart = chart_of(["city", "store", "revenue"], rows)
    assert chart.type == "grouped_bar"
    assert chart.note == "Top 15 of 25 city values, top 4 of 6 store values"

def test_sparse_labels_draw_bars() -> None:
    rows = [(f"store {index}", "online" if index == 0 else "physical", index) for index in range(20)]
    chart = chart_of(["store", "store_type", "revenue"], rows)
    assert (chart.type, chart.title, chart.note) == ("bar", "Revenue by store and store type", "Top 15 of 20 rows")

def test_two_measures_draw_scatter() -> None:
    chart = chart_of(["quantity", "revenue"], [(index, index * 3) for index in range(20)])
    assert (chart.type, chart.title, chart.format) == ("scatter", "Revenue vs quantity", "svg")

def test_large_scatter_is_png() -> None:
    chart = chart_of(["quantity", "revenue"], [(index, index % 97) for index in range(2001)])
    assert chart.format == "png"
    assert base64.b64decode(chart.content).startswith(PNG_SIGNATURE)

def test_three_measures_draw_correlation_heatmap() -> None:
    chart = chart_of(["a", "b", "c"], [(index, index * 2, 10 - index) for index in range(10)])
    assert (chart.type, chart.title) == ("correlation_heatmap", "Correlation between measures")

def test_single_measure_draws_histogram() -> None:
    chart = chart_of(["revenue"], [(index % 13,) for index in range(100)])
    assert (chart.type, chart.title) == ("histogram", "Distribution of revenue")

@pytest.mark.parametrize(("names", "rows"), [
    (["region", "city"], [("north", "a"), ("south", "b")]),
    (["month"], [(MONTHS[0],), (MONTHS[1],)]),
    (["region", "city", "store", "revenue"], [("north", "a", "x", 1), ("south", "b", "y", 2)]),
    (["customer_id", "payload"], [(1, b"\x00"), (2, b"\x01")])
])
def test_unsuitable_results_have_no_chart(names: list[str], rows: list[tuple[Any, ...]]) -> None:
    assert analyze(names, rows).chart is None

def test_svg_is_valid_and_deterministic() -> None:
    rows = [(month, index * 10.5) for index, month in enumerate(MONTHS)]
    first = chart_of(["month", "revenue"], rows)
    second = chart_of(["month", "revenue"], rows)
    assert ElementTree.fromstring(svg_text(first)).tag == SVG_TAG
    assert first.content == second.content

def test_png_is_deterministic() -> None:
    rows = [(index, index % 89) for index in range(2500)]
    assert chart_of(["quantity", "revenue"], rows).content == chart_of(["quantity", "revenue"], rows).content
