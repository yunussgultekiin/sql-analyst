import logging
from dataclasses import dataclass
from pathlib import Path
from .database import Database, SeedDumper
from .er_diagram import ErDiagramRenderer, SchemaIntrospector
from .model import RetailDataset, column_names, row_values
from .raw_export import RawExporter, RawTable
from .sampling import RandomStreams
from .settings import Settings
from .simulation import RetailSimulator

RAW_SCHEMA = "raw"
RAW_SCHEMA_STEP = "01_raw.sql"
NORMALIZATION_STEPS = (
    "02_first_normal_form.sql",
    "03_second_normal_form.sql",
    "04_third_normal_form.sql",
    "05_constraints_and_indexes.sql",
    "06_roles_and_grants.sql"
)
RECONCILIATION_CHECK = "01_reconciliation.sql"
REALISM_CHECK = "02_realism.sql"
RECONCILIATION_SCHEMA = "reconciliation"
ER_DIAGRAMS = (("raw", "1_raw"), ("nf1", "2_first_normal_form"), ("nf2", "3_second_normal_form"), ("retail", "4_retail"))
BYTES_PER_MIB = 1024 * 1024
logger = logging.getLogger(__name__)

@dataclass(frozen=True)
class CheckResult:
    name: str
    detail: str
    passed: bool

class ReconciliationCheck:
    def __init__(self, database: Database, dataset: RetailDataset, query_path: Path) -> None:
        self._database = database
        self._dataset = dataset
        self._query_path = query_path

    def run(self) -> list[CheckResult]:
        self._database.execute(f"CREATE SCHEMA {RECONCILIATION_SCHEMA}")
        try:
            self._load_ground_truth()
            rows = self._database.fetch_all(self._query_path.read_text(encoding="utf-8"))
        finally:
            self._database.execute(f"DROP SCHEMA {RECONCILIATION_SCHEMA} CASCADE")
        return [self._result(row) for row in rows]

    def _load_ground_truth(self) -> None:
        for table, (row_type, rows) in self._dataset.tables().items():
            columns = column_names(row_type)
            self._database.execute(f"CREATE TABLE {RECONCILIATION_SCHEMA}.{table} (LIKE retail.{table})")
            self._database.copy_rows(RECONCILIATION_SCHEMA, table, columns, (row_values(row, columns) for row in rows))

    def _result(self, row: dict[str, object]) -> CheckResult:
        detail = f"truth={row['truth_rows']} retail={row['retail_rows']} missing={row['missing_rows']} extra={row['extra_rows']}"
        return CheckResult(f"reconciliation.{row['table_name']}", detail, row["missing_rows"] == 0 and row["extra_rows"] == 0)

class RealismCheck:
    def __init__(self, database: Database, query_path: Path) -> None:
        self._database = database
        self._query_path = query_path

    def run(self) -> list[CheckResult]:
        rows = self._database.fetch_all(self._query_path.read_text(encoding="utf-8"))
        return [self._result(row) for row in rows]

    def _result(self, row: dict[str, object]) -> CheckResult:
        detail = f"{row['actual_value']} within [{row['minimum_value']}, {row['maximum_value']}]"
        return CheckResult(f"realism.{row['check_name']}", detail, bool(row["passed"]))

class SeedBuildPipeline:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def run(self) -> None:
        streams = RandomStreams.from_seed(self._settings.simulation.seed)
        dataset = RetailSimulator(self._settings.simulation, streams).simulate()
        logger.info("simulated %s", ", ".join(f"{table}={len(rows)}" for table, (_, rows) in dataset.tables().items()))
        raw_tables = RawExporter(dataset, streams.anomalies).export()
        with Database(self._settings.database) as database:
            self._build_schemas(database, raw_tables)
            self._verify(database, dataset)
            seed_size = SeedDumper(self._settings.database, self._settings.seed_path).dump()
            logger.info("wrote %s (%.1f MiB)", self._settings.seed_path, seed_size / BYTES_PER_MIB)
            self._render_diagrams(database)

    def _build_schemas(self, database: Database, raw_tables: list[RawTable]) -> None:
        database.execute_file(self._settings.sql_directory / RAW_SCHEMA_STEP)
        for table in raw_tables:
            database.copy_rows(RAW_SCHEMA, table.name, table.columns, table.rows)
            logger.info("loaded %s.%s (%d rows)", RAW_SCHEMA, table.name, len(table.rows))
        for step in NORMALIZATION_STEPS:
            database.execute_file(self._settings.sql_directory / step)
            logger.info("ran sql/%s", step)

    def _verify(self, database: Database, dataset: RetailDataset) -> None:
        checks_directory = self._settings.checks_directory
        results = ReconciliationCheck(database, dataset, checks_directory / RECONCILIATION_CHECK).run()
        results += RealismCheck(database, checks_directory / REALISM_CHECK).run()
        for result in results:
            logger.info("%s %s: %s", "PASS" if result.passed else "FAIL", result.name, result.detail)
        failed = [result.name for result in results if not result.passed]
        if failed:
            raise SystemExit(f"{len(failed)} check(s) failed: {', '.join(failed)}; the seed was not written")
        logger.info("all %d checks passed", len(results))

    def _render_diagrams(self, database: Database) -> None:
        renderer = ErDiagramRenderer(SchemaIntrospector(database), self._settings.er_directory)
        for schema, file_stem in ER_DIAGRAMS:
            renderer.render(schema, file_stem)
            logger.info("rendered er/%s.svg and er/%s.png", file_stem, file_stem)
