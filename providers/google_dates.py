import re
from datetime import date, timedelta
from zoneinfo import ZoneInfo

SAO_PAULO = ZoneInfo("America/Sao_Paulo")
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
PORTUGUESE_MONTHS = {
    "fev": "feb",
    "abr": "apr",
    "mai": "may",
    "ago": "aug",
    "set": "sep",
    "out": "oct",
    "dez": "dec",
}
PORTUGUESE_DATE = re.compile(r"(\d{1,2})\s+de\s+(\w+)\.?\s+de\s+(\d{4})")
ENGLISH_DATE = re.compile(r"(\w+)\.?\s+(\d{1,2}),\s+(\d{4})")
RELATIVE = re.compile(r"(?:h\u00e1 )?(\d+) (minutos?|horas?|dias?|minutes?|hours?|days?)(?: ago)?")
RELATIVE_UNITS = {
    "minuto": "minutes",
    "minute": "minutes",
    "hora": "hours",
    "hour": "hours",
    "dia": "days",
    "day": "days",
}


def google_result_date(value, observed_at):
    if not isinstance(value, str):
        return None
    observed = observed_at.astimezone(SAO_PAULO)
    text = " ".join(value.casefold().split())
    try:
        indicated = parse_result_date(text, observed)
    except (ValueError, OverflowError):
        return None
    if indicated is None or indicated > observed.date():
        return None
    return indicated


def parse_result_date(text, observed):
    if text == "ontem" or text == "yesterday":
        return observed.date() - timedelta(days=1)
    relative = RELATIVE.fullmatch(text)
    if relative is not None:
        count, unit = relative.groups()
        delta = timedelta(**{RELATIVE_UNITS[unit.rstrip("s")]: int(count)})
        return (observed - delta).date()
    portuguese = PORTUGUESE_DATE.fullmatch(text)
    if portuguese is not None:
        day, month, year = portuguese.groups()
        return named_month_date(day, month, year)
    english = ENGLISH_DATE.fullmatch(text)
    if english is not None:
        month, day, year = english.groups()
        return named_month_date(day, month, year)
    return date.fromisoformat(text)


def named_month_date(day, month, year):
    prefix = month[:3]
    normalized = PORTUGUESE_MONTHS.get(prefix, prefix)
    return date(int(year), MONTHS.index(normalized) + 1, int(day))
