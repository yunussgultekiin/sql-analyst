import pytest
from app.catalog.schemas import Catalog, CatalogColumn, CatalogTable
from app.queries.validator import RuleResult, check_references, check_statement

DIALECT = "postgres"
SENSITIVE_COLUMNS = {("shop", "customer", "email")}
CATALOG = Catalog(search_path=["shop"], tables=[
    CatalogTable(
        schema_name="shop",
        table_name=table_name,
        estimated_row_count=None,
        columns=[CatalogColumn(name=name, data_type="integer", is_nullable=False, ordinal=index + 1) for index, name in enumerate(columns)],
        primary_key=[],
        unique_constraints=[],
        foreign_keys=[]
    )
    for table_name, columns in (("customer", ("customer_id", "full_name", "email")), ("orders", ("order_id", "customer_id", "amount")))
])
PUBLIC_SEARCH_PATH_CATALOG = CATALOG.model_copy(update={"search_path": ["public"]})

def validate(sql: str, source: str = "manual", catalog: Catalog = CATALOG) -> list[RuleResult]:
    statement_stage = check_statement(sql, DIALECT)
    if not statement_stage.passed:
        return statement_stage.results
    return statement_stage.results + check_references(statement_stage.statement, DIALECT, catalog, SENSITIVE_COLUMNS, source).results

def outcome(results: list[RuleResult]) -> dict[str, bool]:
    return {result.rule_code: result.passed for result in results}

@pytest.mark.parametrize("sql", [
    "SELECT full_name FROM shop.customer",
    "WITH big AS (SELECT customer_id, amount FROM shop.orders WHERE amount > 100) SELECT customer_id FROM big",
    "SELECT customer_id FROM shop.customer UNION SELECT customer_id FROM shop.orders",
    "SELECT full_name FROM shop.customer WHERE customer_id IN (SELECT customer_id FROM shop.orders)",
    "SELECT order_id, sum(amount) OVER (PARTITION BY customer_id ORDER BY order_id) FROM shop.orders",
    "WITH totals AS (SELECT customer_id, sum(amount) AS total FROM shop.orders GROUP BY customer_id) SELECT t.total FROM totals AS t",
    "SELECT o.amount FROM orders AS o"
])
def test_accepts_read_only_queries(sql: str) -> None:
    assert outcome(validate(sql)) == {"single_statement": True, "read_only": True, "known_objects": True, "sensitive_columns": True}

@pytest.mark.parametrize("sql", [
    "INSERT INTO shop.orders (order_id) VALUES (1)",
    "UPDATE shop.orders SET amount = 0",
    "DELETE FROM shop.orders",
    "MERGE INTO shop.orders AS o USING shop.customer AS c ON o.customer_id = c.customer_id WHEN MATCHED THEN DELETE",
    "CREATE TABLE shop.intruder (id integer)",
    "DROP TABLE shop.orders",
    "ALTER TABLE shop.orders ADD COLUMN note text",
    "TRUNCATE shop.orders",
    "GRANT SELECT ON shop.orders TO public",
    "REVOKE SELECT ON shop.orders FROM public",
    "CALL shop.refresh()",
    "COPY shop.orders TO '/tmp/orders.csv'",
    "SELECT * INTO shop.orders_copy FROM shop.orders",
    "SELECT * FROM shop.orders FOR UPDATE",
    "WITH removed AS (DELETE FROM shop.orders RETURNING *) SELECT * FROM removed",
    "SELECT pg_sleep(10)",
    "SELECT set_config('search_path', 'public', false)"
])
def test_rejects_statements_that_are_not_read_only(sql: str) -> None:
    results = validate(sql)
    assert outcome(results) == {"single_statement": True, "read_only": False}

@pytest.mark.parametrize("sql", ["SELECT 1; DROP TABLE x", "", "   ", "SELEC full_name FROM shop.customer", "SELECT 'unterminated"])
def test_rejects_anything_but_a_single_statement(sql: str) -> None:
    results = validate(sql)
    assert outcome(results) == {"single_statement": False}
    assert results[0].message

@pytest.mark.parametrize(("sql", "fragment"), [
    ("SELECT order_id FROM shop.invoices", "shop.invoices"),
    ("SELECT nickname FROM shop.customer", "nickname")
])
def test_rejects_unknown_objects(sql: str, fragment: str) -> None:
    results = validate(sql)
    assert outcome(results) == {"single_statement": True, "read_only": True, "known_objects": False}
    assert fragment in results[-1].message

@pytest.mark.parametrize("sql", ["SELECT c.email FROM shop.customer AS c", "SELECT * FROM shop.customer"])
def test_rejects_sensitive_columns_for_agent(sql: str) -> None:
    results = validate(sql, source="agent")
    assert outcome(results)["sensitive_columns"] is False
    assert "shop.customer.email" in results[-1].message

def test_allows_sensitive_columns_for_manual_queries() -> None:
    results = validate("SELECT email FROM shop.customer")
    assert outcome(results)["sensitive_columns"] is True
    assert results[-1].message == "Not checked for manual queries"

def test_agent_query_without_sensitive_columns_passes() -> None:
    assert outcome(validate("SELECT full_name FROM shop.customer", source="agent"))["sensitive_columns"] is True

def test_unqualified_table_outside_search_path_suggests_schema() -> None:
    results = validate("SELECT amount FROM orders", catalog=PUBLIC_SEARCH_PATH_CATALOG)
    assert outcome(results) == {"single_statement": True, "read_only": True, "known_objects": False}
    assert results[-1].message == "Table orders not found in search path; did you mean shop.orders?"

def test_qualified_table_outside_search_path_passes() -> None:
    assert outcome(validate("SELECT amount FROM shop.orders", catalog=PUBLIC_SEARCH_PATH_CATALOG))["known_objects"] is True

def test_unqualified_table_resolves_to_first_search_path_schema() -> None:
    archive_tables = [table.model_copy(update={"schema_name": "archive"}) for table in CATALOG.tables]
    catalog = Catalog(search_path=["shop", "archive"], tables=[*archive_tables, *CATALOG.tables])
    statement = check_statement("SELECT email FROM customer", DIALECT).statement
    sensitive = check_references(statement, DIALECT, catalog, SENSITIVE_COLUMNS, "agent")
    assert not sensitive.passed
    assert "shop.customer.email" in sensitive.results[-1].message

MIXED_CASE_SENSITIVE_COLUMNS = {("Sales", "Customer", "Email")}
MIXED_CASE_CATALOG = Catalog(search_path=["Sales"], tables=[
    CatalogTable(
        schema_name="Sales",
        table_name="Customer",
        estimated_row_count=None,
        columns=[
            CatalogColumn(name=name, data_type="nvarchar(100)", is_nullable=False, ordinal=index + 1)
            for index, name in enumerate(("CustomerId", "FullName", "Email"))
        ],
        primary_key=[],
        unique_constraints=[],
        foreign_keys=[]
    )
])

def validate_in(dialect: str, sql: str, source: str) -> dict[str, bool]:
    statement_stage = check_statement(sql, dialect)
    references = check_references(statement_stage.statement, dialect, MIXED_CASE_CATALOG, MIXED_CASE_SENSITIVE_COLUMNS, source)
    return outcome(statement_stage.results + references.results)

@pytest.mark.parametrize("sql", ["SELECT FullName FROM Sales.Customer", "SELECT FULLNAME FROM CUSTOMER", "SELECT [fullname] FROM [sales].[customer]"])
def test_tsql_names_are_case_insensitive(sql: str) -> None:
    assert all(validate_in("tsql", sql, "agent").values())

@pytest.mark.parametrize("sql", ["SELECT Email FROM Sales.Customer", "SELECT EMAIL FROM customer", "SELECT c.email FROM sales.CUSTOMER AS c"])
def test_tsql_sensitive_columns_match_any_case(sql: str) -> None:
    assert validate_in("tsql", sql, "agent")["sensitive_columns"] is False

def test_mysql_table_names_are_case_sensitive() -> None:
    assert validate_in("mysql", "SELECT FullName FROM Sales.Customer", "agent")["known_objects"] is True
    assert validate_in("mysql", "SELECT FullName FROM sales.customer", "agent")["known_objects"] is False

def test_mysql_column_names_are_stricter_than_server() -> None:
    assert validate_in("mysql", "SELECT FULLNAME FROM Sales.Customer", "agent")["known_objects"] is False
