import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
import numpy as np
import pandas as pd
from .schemas import Role

ID_COLUMN_NAME = "id"
ID_COLUMN_SUFFIX = "_id"
YEAR_NAME_PATTERN = re.compile(r"(^|_)(year|yil|yıl)$")
LABEL_NAME_PATTERN = re.compile(r"(^|_)(year|yil|yıl|code|kod|kodu)$")
DATE_PART_NAME_PATTERN = re.compile(r"(^|_)(month|quarter|week|day|ay|ceyrek|çeyrek|hafta|gun|gün)(_(number|num|no|numarasi|numarası))?$")
YEAR_PATTERN = re.compile(r"^\d{4}$")
YEAR_FORMAT = "%Y"
ISO_PERIOD_PATTERN = re.compile(r"^\d{4}-\d{2}(-\d{2})?([ T].*)?$")
ISO_FORMAT = "ISO8601"
NULL_CATEGORY = "(null)"
UNSUPPORTED_TYPES = (bytes, bytearray, memoryview, dict, list)

@dataclass(frozen=True)
class RoleColumn:
    name: str
    role: Role
    raw: tuple[Any, ...]
    values: pd.Series

def is_number(value: Any) -> bool:
    return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)

def parse_times(values: list[Any], text: bool) -> pd.Series:
    series = pd.Series(values, dtype=object)
    if text:
        return pd.to_datetime(series, format=ISO_FORMAT, errors="coerce", utc=True).dt.tz_convert(None)
    return pd.to_datetime(series, errors="coerce", utc=True).dt.tz_convert(None)

def is_year_list(values: tuple[Any, ...] | list[Any]) -> bool:
    return all((is_number(value) or isinstance(value, str)) and YEAR_PATTERN.match(str(value)) for value in values)

def is_iso_text(values: list[Any]) -> bool:
    if not all(isinstance(value, str) and ISO_PERIOD_PATTERN.match(value) for value in values):
        return False
    return bool(parse_times(values, text=True).notna().all())

def detect_role(name: str, raw: tuple[Any, ...]) -> Role:
    lowered = name.lower()
    if lowered == ID_COLUMN_NAME or lowered.endswith(ID_COLUMN_SUFFIX):
        return "id"
    present = [value for value in raw if value is not None]
    if present and YEAR_NAME_PATTERN.search(lowered) and is_year_list(present):
        return "time"
    if LABEL_NAME_PATTERN.search(lowered):
        return "label"
    if not present or any(isinstance(value, UNSUPPORTED_TYPES) for value in present):
        return "unknown"
    if all(isinstance(value, date) for value in present) or is_iso_text(present):
        return "time"
    if all(is_number(value) for value in present):
        return "label" if DATE_PART_NAME_PATTERN.search(lowered) else "measure"
    return "label"

def column_values(role: Role, raw: tuple[Any, ...]) -> pd.Series:
    if role == "measure":
        return pd.Series([np.nan if value is None else float(value) for value in raw], dtype=float)
    if role == "time" and is_year_list([value for value in raw if value is not None]):
        return pd.to_datetime(pd.Series([None if value is None else str(value) for value in raw], dtype=object), format=YEAR_FORMAT, errors="coerce")
    if role == "time":
        return parse_times(list(raw), text=any(isinstance(value, str) for value in raw))
    return pd.Series(raw, dtype=object)

def build_columns(names: list[str], rows: list[tuple[Any, ...]]) -> list[RoleColumn]:
    columns: list[RoleColumn] = []
    for position, name in enumerate(names):
        raw = tuple(row[position] for row in rows)
        role = detect_role(name, raw)
        columns.append(RoleColumn(name=name, role=role, raw=raw, values=column_values(role, raw)))
    return columns

def is_monthly(times: pd.Series) -> bool:
    present = times.dropna()
    if len(present) < 2 or present.dt.month.nunique() < 2:
        return False
    return bool((present.dt.day == 1).all() and (present == present.dt.normalize()).all())

def columns_with_role(columns: list[RoleColumn], role: Role) -> list[RoleColumn]:
    return [column for column in columns if column.role == role]

def category_names(column: RoleColumn) -> list[str]:
    return [NULL_CATEGORY if value is None else str(value) for value in column.raw]

def varying_labels(columns: list[RoleColumn]) -> list[RoleColumn]:
    return [column for column in columns_with_role(columns, "label") if len(set(category_names(column))) > 1]
