import pytest
from fastapi.testclient import TestClient
from app.settings import settings

LINE_REVENUE = "rl.quantity * rl.unit_price - rl.discount_amount"
MONTHLY_REVENUE = f"""
    SELECT date_trunc('month', r.issued_at) AS month, sum({LINE_REVENUE}) AS revenue
    FROM retail.receipt AS r
    JOIN retail.receipt_line AS rl ON rl.receipt_id = r.receipt_id
    GROUP BY 1
    ORDER BY 1
"""
REGION_REVENUE = f"""
    SELECT rg.name AS region, sum({LINE_REVENUE}) AS revenue
    FROM retail.receipt_line AS rl
    JOIN retail.receipt AS r ON r.receipt_id = rl.receipt_id
    JOIN retail.store AS s ON s.store_id = r.store_id
    JOIN retail.city AS c ON c.city_id = s.city_id
    JOIN retail.region AS rg ON rg.region_id = c.region_id
    GROUP BY rg.name
    ORDER BY revenue DESC
"""
PAYMENT_TOTALS = "SELECT count(*) AS payments, avg(amount) AS average_amount, max(amount) AS largest_amount FROM retail.payment"

def run(client: TestClient, connection_id: int, sql: str, **extra: str) -> dict:
    response = client.post("/queries/run", json={"connection_id": connection_id, "sql": sql} | extra)
    assert response.status_code == 200, response.text
    return response.json()

def test_monthly_revenue_is_a_line_chart(client: TestClient, retail_connection: dict) -> None:
    analysis = run(client, retail_connection["connection_id"], MONTHLY_REVENUE)["analysis"]
    assert [column["role"] for column in analysis["columns"]] == ["time", "measure"]
    assert analysis["chart"]["type"] == "line"
    assert analysis["chart"]["title"] == "Revenue by month"
    labels = [kpi["label"] for kpi in analysis["kpis"]]
    assert labels[:2] == ["Rows", "Change in revenue"]
    assert analysis["time_metrics"][0]["measure"] == "revenue"
    assert analysis["time_metrics"][0]["first_period"] == "Jan 2025"
    assert analysis["findings"][0].startswith("Revenue changed by")

def test_turkish_request_gets_turkish_analysis(client: TestClient, retail_connection: dict) -> None:
    analysis = run(client, retail_connection["connection_id"], MONTHLY_REVENUE, language="tr")["analysis"]
    assert analysis["chart"]["title"] == "Month bazında revenue"
    assert [kpi["label"] for kpi in analysis["kpis"]][:2] == ["Satır", "Revenue değişimi"]
    assert analysis["time_metrics"][0]["first_period"] == "Oca 2025"
    assert " arasında " in analysis["findings"][0]

def test_unknown_language_is_rejected(client: TestClient, retail_connection: dict) -> None:
    payload = {"connection_id": retail_connection["connection_id"], "sql": MONTHLY_REVENUE, "language": "de"}
    assert client.post("/queries/run", json=payload).status_code == 422

def test_region_revenue_is_a_bar_chart(client: TestClient, retail_connection: dict) -> None:
    analysis = run(client, retail_connection["connection_id"], REGION_REVENUE)["analysis"]
    assert analysis["chart"]["type"] == "bar"
    shares = analysis["category_shares"]
    assert (shares["label_column"], shares["measure"], shares["category_count"]) == ("region", "revenue", 4)
    assert sum(category["share"] for category in shares["categories"]) == pytest.approx(1)
    top = next(kpi for kpi in analysis["kpis"] if kpi["label"] == "Top region")
    assert top["detail"] == shares["categories"][0]["category"]

def test_single_row_aggregate_shows_kpis(client: TestClient, retail_connection: dict) -> None:
    analysis = run(client, retail_connection["connection_id"], PAYMENT_TOTALS)["analysis"]
    assert analysis["chart"] is None
    assert "chart_message" not in analysis
    assert [kpi["label"] for kpi in analysis["kpis"]] == ["Payments", "Average amount", "Largest amount"]
    assert analysis["findings"] == []

def test_empty_result_has_no_chart(client: TestClient, retail_connection: dict) -> None:
    analysis = run(client, retail_connection["connection_id"], "SELECT name FROM retail.region WHERE false")["analysis"]
    assert (analysis["row_count"], analysis["chart"], analysis["kpis"]) == (0, None, [])

def test_truncated_result_is_reported_once_by_the_row_limit_check(client: TestClient, retail_connection: dict) -> None:
    body = run(client, retail_connection["connection_id"], "SELECT * FROM retail.receipt_line")
    analysis = body["analysis"]
    assert (analysis["truncated"], analysis["row_count"]) == (True, settings.max_rows)
    findings = analysis["findings"]
    assert len(findings) == 2
    assert findings[0].startswith("Outliers detected in Discount amount (")
    assert findings[1].startswith("Strongly right-skewed: Discount amount (")
    assert [check["passed"] for check in body["validations"] if check["rule_code"] == "row_limit"] == [False]

def test_rejected_and_failed_queries_have_no_analysis(client: TestClient, retail_connection: dict) -> None:
    connection_id = retail_connection["connection_id"]
    rejected = run(client, connection_id, "DROP TABLE retail.region")
    failed = run(client, connection_id, "SELECT 1 / (count(*) - count(*)) FROM retail.region")
    assert (rejected["status"], rejected["analysis"]) == ("rejected", None)
    assert (failed["status"], failed["analysis"]) == ("failed", None)

def test_history_detail_has_no_analysis(client: TestClient, retail_connection: dict) -> None:
    body = run(client, retail_connection["connection_id"], REGION_REVENUE)
    assert "analysis" not in client.get(f"/history/{body['query_history_id']}").json()
