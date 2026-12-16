import json
import pytest
from app.agent.errors import InvalidGenerationError
from app.agent.prompts import NO_JSON_OBJECT, PromptContext, PromptInput, build_user_prompt, parse_generation
from app.agent.schemas import PreviousTurn
from app.agent.semantic import ExampleQuery, GlossaryTerm, SemanticContext, TableCard
from app.agent.tools import ContextColumn, ContextTable
from app.catalog.schemas import CatalogForeignKey

CUSTOMER = ContextTable(
    schema_name="retail",
    table_name="customer",
    columns=[
        ContextColumn(name="customer_id", data_type="integer", nullable=False, is_primary_key=True, is_sensitive=False, values=None),
        ContextColumn(name="email", data_type="text", nullable=False, is_primary_key=False, is_sensitive=True, values=None),
        ContextColumn(name="segment", data_type="text", nullable=False, is_primary_key=False, is_sensitive=False, values=["Bireysel", "Premium"])
    ],
    foreign_keys=[
        CatalogForeignKey(
            name="customer_city_id_fkey",
            columns=["city_id"],
            referenced_schema="retail",
            referenced_table="city",
            referenced_columns=["city_id"]
        )
    ]
)
SEMANTIC = SemanticContext(
    table_cards=[TableCard(schema_name="retail", table_name="customer", summary="Registered loyalty customers.", grain="One row per customer.")],
    glossary_terms=[
        GlossaryTerm(
            term="active customer / aktif müşteri",
            definition="Customer with a receipt.",
            sql_expression="COUNT(DISTINCT receipt.customer_id)"
        )
    ],
    example_queries=[
        ExampleQuery(question="How many customers are Premium?", sql_text="SELECT COUNT(*) FROM retail.customer WHERE segment = 'Premium';")
    ]
)
EMPTY_SEMANTIC = SemanticContext(table_cards=[], glossary_terms=[], example_queries=[])

def prompt_input(semantic: SemanticContext = SEMANTIC, **overrides: object) -> PromptInput:
    values = {
        "question": "Kaç Premium müşteri var?",
        "language": "tr",
        "dialect": "postgres",
        "context": PromptContext(tables=[CUSTOMER], semantic=semantic),
        "previous_turns": [],
        "sql": None,
        "issues": []
    }
    return PromptInput(**(values | overrides))

def test_parse_generation_accepts_sql() -> None:
    generation = parse_generation(json.dumps({"kind": "sql", "sql": "SELECT 1", "tables_used": ["retail.customer"]}))
    assert (generation.kind, generation.sql, generation.tables_used) == ("sql", "SELECT 1", ["retail.customer"])

def test_parse_generation_reads_json_inside_code_fence() -> None:
    generation = parse_generation('```json\n{"kind": "refusal", "message": "Only reading is allowed."}\n```')
    assert (generation.kind, generation.message) == ("refusal", "Only reading is allowed.")

def test_parse_generation_rejects_reply_without_json() -> None:
    with pytest.raises(InvalidGenerationError) as error:
        parse_generation("SELECT 1")
    assert error.value.message == NO_JSON_OBJECT

@pytest.mark.parametrize(
    "content",
    [
        '{"kind": "sql", "sql": "SELECT 1"',
        '{"kind": "sql", "sql": "SELECT 1",}',
        '{"kind": "answer", "sql": "SELECT 1"}',
        '{"kind": "sql", "sql": "   "}',
        '{"kind": "clarification"}',
        '{"kind": "refusal", "message": ""}',
        '{"kind": "sql", "sql": "SELECT 1", "tables_used": "retail.customer"}'
    ]
)
def test_parse_generation_rejects_broken_output(content: str) -> None:
    with pytest.raises(InvalidGenerationError):
        parse_generation(content)

def test_prompt_describes_columns_keys_and_values() -> None:
    prompt = build_user_prompt(prompt_input())
    assert "SQL dialect: postgres" in prompt
    assert "Question language: Turkish" in prompt
    assert "Table retail.customer" in prompt
    assert "Description: Registered loyalty customers. Grain: One row per customer." in prompt
    assert "- customer_id integer PRIMARY KEY" in prompt
    assert "- email text SENSITIVE (never use)" in prompt
    assert "- segment text values: Bireysel, Premium" in prompt
    assert "- (city_id) -> retail.city (city_id)" in prompt

def test_prompt_includes_glossary_and_examples() -> None:
    prompt = build_user_prompt(prompt_input())
    assert "- active customer / aktif müşteri: Customer with a receipt. SQL: COUNT(DISTINCT receipt.customer_id)" in prompt
    assert "Question: How many customers are Premium?\nSQL: SELECT COUNT(*) FROM retail.customer WHERE segment = 'Premium';" in prompt
    assert prompt.endswith("Question: Kaç Premium müşteri var?")

def test_prompt_omits_empty_sections() -> None:
    prompt = build_user_prompt(prompt_input(EMPTY_SEMANTIC))
    assert "Glossary:" not in prompt
    assert "Example queries:" not in prompt
    assert "Previous turns" not in prompt
    assert "rejected" not in prompt
    assert "Description:" not in prompt

def test_prompt_includes_previous_turns_in_order() -> None:
    turns = [
        PreviousTurn(question="Kaç müşteri var?", sql="SELECT COUNT(*) FROM retail.customer;"),
        PreviousTurn(question="Ciro ne kadar?", sql=None)
    ]
    prompt = build_user_prompt(prompt_input(previous_turns=turns))
    assert "Question: Kaç müşteri var?\nSQL: SELECT COUNT(*) FROM retail.customer;\nQuestion: Ciro ne kadar?\nSQL: none" in prompt
    assert prompt.index("Previous turns of this conversation") < prompt.index("Kaç müşteri var?") < prompt.rindex("Question: ")

def test_prompt_includes_rejected_sql_and_problems() -> None:
    prompt = build_user_prompt(prompt_input(sql="SELECT total FROM retail.customer", issues=["Unknown column: total"]))
    assert "Your previous attempt was rejected." in prompt
    assert "Rejected SQL: SELECT total FROM retail.customer" in prompt
    assert "- Unknown column: total" in prompt

def test_prompt_lists_problems_without_sql_after_broken_json() -> None:
    prompt = build_user_prompt(prompt_input(issues=[NO_JSON_OBJECT]))
    assert f"- {NO_JSON_OBJECT}" in prompt
    assert "Rejected SQL" not in prompt
