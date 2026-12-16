from ..adapters.protocol import QueryResult
from .charts import build_chart
from .columns import build_columns, columns_with_role, varying_labels
from .narrative import build_findings, build_kpis, single_row_kpis
from .schemas import AnalysisResult
from .statistics import category_shares, correlation, profile_column, time_metrics
from .texts import DEFAULT_LANGUAGE, TEXTS, Language

MAX_ANALYZED_MEASURES = 4
CORRELATED_MEASURE_COUNT = 2

def analyze_result(result: QueryResult, language: Language = DEFAULT_LANGUAGE) -> AnalysisResult:
    texts = TEXTS[language]
    row_count = len(result.rows)
    columns = build_columns([column.name for column in result.columns], result.rows)
    empty = AnalysisResult(
        row_count=row_count,
        truncated=result.truncated,
        columns=[],
        time_metrics=[],
        category_shares=None,
        correlation=None,
        kpis=[],
        findings=[],
        chart=None
    )
    measures = columns_with_role(columns, "measure")
    if row_count == 0:
        return empty
    if row_count == 1:
        return empty.model_copy(update={"kpis": single_row_kpis(measures)})
    times = columns_with_role(columns, "time")
    labels = varying_labels(columns)
    profiles = [profile_column(column) for column in columns]
    analyzed = measures[:MAX_ANALYZED_MEASURES]
    metrics = time_metrics(times[0], analyzed, texts.month_names) if times else []
    shares = category_shares(labels[0], measures[0] if measures else None) if labels else None
    paired = correlation(*measures[:CORRELATED_MEASURE_COUNT]) if len(measures) >= CORRELATED_MEASURE_COUNT else None
    measure_profiles = [profile for column, profile in zip(columns, profiles) if column.role == "measure"][:MAX_ANALYZED_MEASURES]
    return empty.model_copy(update={
        "columns": profiles,
        "time_metrics": metrics,
        "category_shares": shares,
        "correlation": paired,
        "kpis": build_kpis(row_count, metrics, shares, texts),
        "findings": build_findings(profiles, measure_profiles, metrics, shares, paired, texts),
        "chart": build_chart(columns, row_count, texts)
    })
