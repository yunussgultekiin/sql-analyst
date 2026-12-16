import re
import pandas as pd

PERCENT = 100
NEGATIVE_ZERO = "-0"
ZERO = "0"
NAME_SEPARATOR = re.compile(r"[\W_]+")
CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
NAME_SUFFIXES = frozenset({"name", "adi", "adı"})
WORD_SEPARATOR = " "
MONTH_LABEL = "{month} {year}"

def format_number(value: float) -> str:
    text = f"{value:,.2f}".rstrip("0").rstrip(".")
    return ZERO if text == NEGATIVE_ZERO else text

def format_count(value: int) -> str:
    return f"{value:,}"

def format_change(change_pct: float) -> str:
    return f"{change_pct:+,.1f}%"

def format_share(share: float) -> str:
    return f"{share * PERCENT:,.1f}%"

def format_month(moment: pd.Timestamp, month_names: tuple[str, ...]) -> str:
    return MONTH_LABEL.format(month=month_names[moment.month - 1], year=moment.year)

def format_period(period: pd.Timestamp) -> str:
    if period == period.normalize():
        return period.date().isoformat()
    return period.isoformat()

def name_words(name: str) -> list[str]:
    words = [word.lower() for token in NAME_SEPARATOR.split(name) for word in CAMEL_BOUNDARY.split(token) if word]
    if len(words) > 1 and words[-1] in NAME_SUFFIXES:
        return words[:-1]
    return words

def phrase(name: str) -> str:
    return WORD_SEPARATOR.join(name_words(name)) or name

def capitalized(text: str) -> str:
    return text[:1].upper() + text[1:]

def display_name(name: str) -> str:
    return capitalized(phrase(name))
