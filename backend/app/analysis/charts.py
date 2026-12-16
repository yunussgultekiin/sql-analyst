import base64
from collections.abc import Callable
from functools import partial
from io import BytesIO
import matplotlib
import numpy as np
import pandas as pd
import seaborn as sns
from matplotlib import rc_context
from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.dates import AutoDateLocator, ConciseDateFormatter, date2num, num2date
from matplotlib.figure import Figure
from matplotlib.ticker import FixedLocator, FuncFormatter
from .columns import RoleColumn, category_names, columns_with_role, is_monthly, varying_labels
from .formatting import capitalized, display_name, format_number, phrase
from .schemas import Chart, ChartFormat, ChartType
from .texts import Texts

MATPLOTLIB_BACKEND = "Agg"
FIGURE_SIZE = (10.0, 6.0)
FIGURE_DPI = 100
THEME_COLOR = "#0B6E69"
INK_COLOR = "#1B1F24"
MUTED_COLOR = "#57606A"
LINE_COLOR = "#D8DEE4"
GRID_COLOR = "#EEF1F4"
HEATMAP_LOW_COLOR = "#FFFFFF"
PALETTE = (THEME_COLOR, "#E69F00", "#56B4E9", "#CC79A7", "#D55E00", "#0072B2", "#F0E442", "#000000")
SEQUENTIAL_COLORMAP = LinearSegmentedColormap.from_list("theme", [HEATMAP_LOW_COLOR, THEME_COLOR])
DIVERGING_COLORMAP = "RdBu"
RC_PARAMS = {
    "svg.hashsalt": "sql-analyst",
    "svg.fonttype": "path",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.edgecolor": LINE_COLOR,
    "axes.labelcolor": INK_COLOR,
    "axes.facecolor": "none",
    "axes.grid": True,
    "axes.axisbelow": True,
    "grid.color": GRID_COLOR,
    "text.color": INK_COLOR,
    "xtick.color": MUTED_COLOR,
    "ytick.color": MUTED_COLOR,
    "legend.frameon": False,
    "figure.facecolor": "none",
    "savefig.transparent": True
}
SVG_METADATA = {"Date": None}
PNG_METADATA = {"Software": None}
CONTENT_ENCODING = "ascii"
MAX_LINE_MEASURES = 4
MAX_LINE_CATEGORIES = 5
MAX_BAR_ROWS = 15
MAX_GROUPED_MEASURES = 4
MAX_SECOND_LABEL_CATEGORIES = 4
MAX_HEATMAP_CATEGORIES = 20
MIN_PAIR_DENSITY = 0.75
MIN_MEASURE_SCALE = 0.05
MAX_SVG_SCATTER_POINTS = 2000
MAX_CORRELATION_MEASURES = 8
HEATMAP_LABEL_COUNT = 2
SCATTER_MEASURE_COUNT = 2
GROUP_HEIGHT = 0.8
MARKER_SIZE = 12
SCATTER_ALPHA = 0.6
HISTOGRAM_BINS = "auto"
CORRELATION_RANGE = (-1.0, 1.0)
CORRELATION_FORMAT = ".2f"
NOTE_SEPARATOR = ". "
MEASURE_SEPARATOR = ", "
PAIR_VALUE = "{first} / {second}"
MONTH_WITH_YEAR = "{month}\n{year}"
MONTHS_PER_YEAR = 12
MAX_MONTH_TICKS = 12
MONTH_TICK_STEPS = (1, 2, 3, 4, 6, 12)
MONTH_START = "MS"
JANUARY = 1

matplotlib.use(MATPLOTLIB_BACKEND)

def number_formatter() -> FuncFormatter:
    return FuncFormatter(lambda value, _: format_number(value))

def render_chart(chart_type: ChartType, title: str, note: str | None, draw: Callable[[Axes], None], image_format: ChartFormat = "svg") -> Chart:
    buffer = BytesIO()
    with rc_context(RC_PARAMS):
        figure = Figure(figsize=FIGURE_SIZE, dpi=FIGURE_DPI, layout="constrained")
        FigureCanvasAgg(figure)
        axes = figure.add_subplot()
        draw(axes)
        figure.savefig(buffer, format=image_format, metadata=SVG_METADATA if image_format == "svg" else PNG_METADATA)
    content = base64.b64encode(buffer.getvalue()).decode(CONTENT_ENCODING)
    return Chart(type=chart_type, title=title, format=image_format, content=content, note=note)

def joined_names(columns: list[RoleColumn]) -> str:
    return MEASURE_SEPARATOR.join(display_name(column.name) for column in columns)

def joined_phrases(columns: list[RoleColumn]) -> str:
    return MEASURE_SEPARATOR.join(phrase(column.name) for column in columns)

def by_title(texts: Texts, values: list[RoleColumn], dimension: RoleColumn) -> str:
    return texts.by_title.format(
        values=capitalized(joined_phrases(values)),
        values_phrase=joined_phrases(values),
        dimension=display_name(dimension.name),
        dimension_phrase=phrase(dimension.name)
    )

def by_two_title(texts: Texts, values: RoleColumn, first: RoleColumn, second: RoleColumn) -> str:
    return texts.by_two_title.format(
        values=display_name(values.name),
        values_phrase=phrase(values.name),
        first=display_name(first.name),
        first_phrase=phrase(first.name),
        second_phrase=phrase(second.name)
    )

def ranked_categories(categories: pd.Series, weights: pd.Series) -> list[str]:
    totals = weights.groupby(categories, sort=False).sum()
    return totals.sort_values(ascending=False, kind="stable").index.tolist()

def month_label(month_names: tuple[str, ...], value: float, position: int | None) -> str:
    moment = num2date(value)
    month = month_names[moment.month - 1]
    return MONTH_WITH_YEAR.format(month=month, year=moment.year) if position == 0 or moment.month == JANUARY else month

def month_ticks(times: pd.Series) -> list[float]:
    months = pd.date_range(times.min(), times.max(), freq=MONTH_START)
    step = next(step for step in MONTH_TICK_STEPS if len(months) <= step * MAX_MONTH_TICKS or step == MONTH_TICK_STEPS[-1])
    return [date2num(month) for month in months if (month.month - JANUARY) % step == 0]

def format_time_axis(axes: Axes, times: pd.Series, month_names: tuple[str, ...]) -> None:
    if is_monthly(times):
        axes.xaxis.set_major_locator(FixedLocator(month_ticks(times.dropna())))
        axes.xaxis.set_major_formatter(FuncFormatter(partial(month_label, month_names)))
        return
    locator = AutoDateLocator()
    axes.xaxis.set_major_locator(locator)
    axes.xaxis.set_major_formatter(ConciseDateFormatter(locator))

def draw_measure_lines(frame: pd.DataFrame, time_name: str, measure_names: list[str], month_names: tuple[str, ...], axes: Axes) -> None:
    for color, name in zip(PALETTE, measure_names):
        axes.plot(frame[time_name], frame[name], marker="o", color=color, label=display_name(name))
    format_time_axis(axes, frame[time_name], month_names)
    axes.yaxis.set_major_formatter(number_formatter())
    axes.set_xlabel(display_name(time_name))
    axes.set_ylabel(MEASURE_SEPARATOR.join(display_name(name) for name in measure_names))
    if len(measure_names) > 1:
        axes.legend()

def draw_category_lines(
    frame: pd.DataFrame,
    time_name: str,
    measure_name: str,
    label_name: str,
    categories: list[str],
    month_names: tuple[str, ...],
    axes: Axes
) -> None:
    for color, category in zip(PALETTE, categories):
        subset = frame[frame[label_name] == category]
        axes.plot(subset[time_name], subset[measure_name], marker="o", color=color, label=category)
    format_time_axis(axes, frame[time_name], month_names)
    axes.yaxis.set_major_formatter(number_formatter())
    axes.set_xlabel(display_name(time_name))
    axes.set_ylabel(display_name(measure_name))
    axes.legend(title=display_name(label_name))

def line_chart(time_column: RoleColumn, measures: list[RoleColumn], labels: list[RoleColumn], texts: Texts) -> Chart:
    frame = pd.DataFrame({time_column.name: time_column.values})
    if not labels:
        shown = measures[:MAX_LINE_MEASURES]
        for measure in shown:
            frame[measure.name] = measure.values
        frame = frame.dropna(subset=[time_column.name]).sort_values(time_column.name, kind="stable")
        names = [measure.name for measure in shown]
        draw = partial(draw_measure_lines, frame, time_column.name, names, texts.month_names)
        return render_chart("line", by_title(texts, shown, time_column), None, draw)
    measure, label = measures[0], labels[0]
    frame[measure.name] = measure.values
    frame[label.name] = category_names(label)
    frame = frame.dropna(subset=[time_column.name]).sort_values(time_column.name, kind="stable")
    ranked = ranked_categories(frame[label.name], frame[measure.name])
    cut = len(ranked) > MAX_LINE_CATEGORIES
    note = texts.categories_note.format(limit=MAX_LINE_CATEGORIES, total=len(ranked)) if cut else None
    draw = partial(draw_category_lines, frame, time_column.name, measure.name, label.name, ranked[:MAX_LINE_CATEGORIES], texts.month_names)
    return render_chart("line", by_two_title(texts, measure, time_column, label), note, draw)

def draw_horizontal_bars(table: pd.DataFrame, value_label: str, category_label: str, axes: Axes) -> None:
    positions = np.arange(len(table.index))
    height = GROUP_HEIGHT / len(table.columns)
    starts = np.arange(len(table.columns)) * height
    for start, color, name in zip(starts - starts.mean(), PALETTE, table.columns):
        axes.barh(positions + start, table[name], height=height, color=color, label=display_name(str(name)))
    axes.set_yticks(positions, [str(category) for category in table.index])
    axes.invert_yaxis()
    axes.grid(visible=False, axis="y")
    axes.xaxis.set_major_formatter(number_formatter())
    axes.set_xlabel(value_label)
    axes.set_ylabel(display_name(category_label))
    if len(table.columns) > 1:
        axes.legend()

def has_repeated_categories(label: RoleColumn) -> bool:
    names = category_names(label)
    return len(set(names)) < len(names)

def comparable_measures(measures: list[RoleColumn]) -> list[RoleColumn]:
    first, *others = measures
    largest = first.values.abs().max()
    if not largest > 0:
        return measures
    return [first, *(measure for measure in others if measure.values.abs().max() >= MIN_MEASURE_SCALE * largest)]

def bar_note(measures: list[RoleColumn], shown: list[RoleColumn], row_count: int, texts: Texts) -> str | None:
    shown_names = {measure.name for measure in shown}
    hidden = [measure for measure in measures if measure.name not in shown_names]
    notes = [texts.rows_note.format(limit=MAX_BAR_ROWS, total=row_count)] if row_count > MAX_BAR_ROWS else []
    if hidden:
        first = shown[0].name
        notes.append(texts.small_measures_note.format(first=display_name(first), first_phrase=phrase(first), names=joined_names(hidden)))
    return NOTE_SEPARATOR.join(notes) or None

def bar_chart(label: RoleColumn, measures: list[RoleColumn], row_count: int, texts: Texts) -> Chart | None:
    if has_repeated_categories(label):
        return None
    candidates = measures[:MAX_GROUPED_MEASURES]
    shown = comparable_measures(candidates)
    table = pd.DataFrame({measure.name: measure.values for measure in shown})
    table.index = category_names(label)
    table = table.sort_values(shown[0].name, ascending=False, na_position="last", kind="stable").head(MAX_BAR_ROWS)
    note = bar_note(candidates, shown, row_count, texts)
    chart_type: ChartType = "bar" if len(shown) == 1 else "grouped_bar"
    return render_chart(chart_type, by_title(texts, shown, label), note, partial(draw_horizontal_bars, table, joined_names(shown), label.name))

def draw_heatmap(table: pd.DataFrame, axes: Axes) -> None:
    sns.heatmap(table, ax=axes, cmap=SEQUENTIAL_COLORMAP, cbar_kws={"format": number_formatter()})
    axes.grid(visible=False)
    axes.set_xlabel(display_name(str(table.columns.name)))
    axes.set_ylabel(display_name(str(table.index.name)))

def paired_labels(first: RoleColumn, second: RoleColumn, texts: Texts) -> RoleColumn:
    raw = tuple(PAIR_VALUE.format(first=one, second=other) for one, other in zip(category_names(first), category_names(second)))
    name = phrase(first.name) + texts.and_separator + phrase(second.name)
    return RoleColumn(name=name, role="label", raw=raw, values=pd.Series(raw, dtype=object))

def two_label_chart(first: RoleColumn, second: RoleColumn, measure: RoleColumn, row_count: int, texts: Texts) -> Chart | None:
    frame = pd.DataFrame({first.name: category_names(first), second.name: category_names(second), measure.name: measure.values})
    title = by_two_title(texts, measure, first, second)
    first_ranked = ranked_categories(frame[first.name], frame[measure.name])
    second_ranked = ranked_categories(frame[second.name], frame[measure.name])
    pair_count = len(frame[[first.name, second.name]].drop_duplicates())
    if pair_count < MIN_PAIR_DENSITY * len(first_ranked) * len(second_ranked):
        return bar_chart(paired_labels(first, second, texts), [measure], row_count, texts)
    if len(first_ranked) <= MAX_HEATMAP_CATEGORIES and len(second_ranked) <= MAX_HEATMAP_CATEGORIES:
        table = frame.pivot_table(index=first.name, columns=second.name, values=measure.name, aggfunc="mean")
        return render_chart("heatmap", title, None, partial(draw_heatmap, table))
    first_shown = first_ranked[:MAX_BAR_ROWS]
    second_shown = second_ranked[:MAX_SECOND_LABEL_CATEGORIES]
    table = frame.pivot_table(index=first.name, columns=second.name, values=measure.name, aggfunc="mean").reindex(
        index=first_shown,
        columns=second_shown
    )
    note = texts.two_label_note.format(
        first_limit=len(first_shown),
        first_total=len(first_ranked),
        first_phrase=phrase(first.name),
        second_limit=len(second_shown),
        second_total=len(second_ranked),
        second_phrase=phrase(second.name)
    )
    cut = len(first_shown) < len(first_ranked) or len(second_shown) < len(second_ranked)
    draw = partial(draw_horizontal_bars, table, display_name(measure.name), first.name)
    return render_chart("grouped_bar", title, note if cut else None, draw)

def draw_scatter(frame: pd.DataFrame, axes: Axes) -> None:
    x_name, y_name = frame.columns
    axes.scatter(frame[x_name], frame[y_name], s=MARKER_SIZE, alpha=SCATTER_ALPHA, color=PALETTE[0])
    axes.xaxis.set_major_formatter(number_formatter())
    axes.yaxis.set_major_formatter(number_formatter())
    axes.set_xlabel(display_name(x_name))
    axes.set_ylabel(display_name(y_name))

def scatter_chart(x_column: RoleColumn, y_column: RoleColumn, texts: Texts) -> Chart:
    frame = pd.DataFrame({x_column.name: x_column.values, y_column.name: y_column.values}).dropna()
    image_format: ChartFormat = "png" if len(frame) > MAX_SVG_SCATTER_POINTS else "svg"
    title = texts.scatter_title.format(y=display_name(y_column.name), x_phrase=phrase(x_column.name))
    return render_chart("scatter", title, None, partial(draw_scatter, frame), image_format)

def draw_correlation_heatmap(table: pd.DataFrame, axes: Axes) -> None:
    minimum, maximum = CORRELATION_RANGE
    sns.heatmap(table, ax=axes, cmap=DIVERGING_COLORMAP, vmin=minimum, vmax=maximum, center=0, annot=True, fmt=CORRELATION_FORMAT)
    axes.grid(visible=False)

def correlation_chart(measures: list[RoleColumn], texts: Texts) -> Chart:
    shown = measures[:MAX_CORRELATION_MEASURES]
    table = pd.DataFrame({display_name(measure.name): measure.values for measure in shown}).corr(method="pearson")
    return render_chart("correlation_heatmap", texts.correlation_title, None, partial(draw_correlation_heatmap, table))

def draw_histogram(values: np.ndarray, measure_name: str, count_label: str, axes: Axes) -> None:
    axes.hist(values, bins=np.histogram_bin_edges(values, bins=HISTOGRAM_BINS), color=PALETTE[0], edgecolor="white")
    axes.xaxis.set_major_formatter(number_formatter())
    axes.set_xlabel(display_name(measure_name))
    axes.set_ylabel(count_label)

def histogram_chart(measure: RoleColumn, texts: Texts) -> Chart:
    values = measure.values.dropna().to_numpy()
    title = texts.histogram_title.format(name=display_name(measure.name), phrase=phrase(measure.name))
    return render_chart("histogram", title, None, partial(draw_histogram, values, measure.name, texts.count_axis))

def build_chart(columns: list[RoleColumn], row_count: int, texts: Texts) -> Chart | None:
    times = columns_with_role(columns, "time")
    labels = varying_labels(columns)
    measures = columns_with_role(columns, "measure")
    if times and measures:
        return line_chart(times[0], measures, labels, texts)
    if times or not measures:
        return None
    if len(labels) == 1:
        return bar_chart(labels[0], measures, row_count, texts)
    if len(labels) == HEATMAP_LABEL_COUNT and len(measures) == 1:
        return two_label_chart(labels[0], labels[1], measures[0], row_count, texts)
    if labels:
        return None
    if len(measures) == 1:
        return histogram_chart(measures[0], texts)
    if len(measures) == SCATTER_MEASURE_COUNT:
        return scatter_chart(measures[0], measures[1], texts)
    return correlation_chart(measures, texts)
