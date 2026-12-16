import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
SIMULATION_SEED = 2026
TARGET_RECEIPTS = 50_000
ONLINE_RECEIPT_SHARE = 0.30
CUSTOMER_POOL_SIZE = 5_000
SIMULATION_YEAR = 2025

def required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"environment variable {name} is required")
    return value

@dataclass(frozen=True)
class SimulationSettings:
    seed: int = SIMULATION_SEED
    target_receipts: int = TARGET_RECEIPTS
    online_receipt_share: float = ONLINE_RECEIPT_SHARE
    customer_pool_size: int = CUSTOMER_POOL_SIZE
    year: int = SIMULATION_YEAR

@dataclass(frozen=True)
class DatabaseSettings:
    host: str
    port: int
    name: str
    user: str
    password: str

    def connection_parameters(self) -> dict[str, str | int]:
        return {"host": self.host, "port": self.port, "dbname": self.name, "user": self.user, "password": self.password}

    def libpq_environment(self) -> dict[str, str]:
        return {"PGHOST": self.host, "PGPORT": str(self.port), "PGDATABASE": self.name, "PGUSER": self.user, "PGPASSWORD": self.password}

@dataclass(frozen=True)
class Settings:
    simulation: SimulationSettings
    database: DatabaseSettings
    seed_path: Path
    er_directory: Path
    sql_directory: Path
    checks_directory: Path

    @classmethod
    def from_environment(cls) -> Settings:
        load_dotenv()
        database = DatabaseSettings(
            host=required("BUILD_DB_HOST"),
            port=int(required("BUILD_DB_PORT")),
            name=required("BUILD_DB_NAME"),
            user=required("BUILD_DB_USER"),
            password=required("BUILD_DB_PASSWORD")
        )
        return cls(
            simulation=SimulationSettings(),
            database=database,
            seed_path=Path(required("SEED_PATH")),
            er_directory=Path(required("ER_DIRECTORY")),
            sql_directory=PACKAGE_ROOT / "sql",
            checks_directory=PACKAGE_ROOT / "checks"
        )
