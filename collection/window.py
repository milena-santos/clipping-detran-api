from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

SAO_PAULO = ZoneInfo("America/Sao_Paulo")


def search_window(lookback_days, now, on=None):
    if on is None:
        today = now.astimezone(SAO_PAULO).date()
        end = now
    if on is not None:
        today = on
        end = datetime(on.year, on.month, on.day, tzinfo=SAO_PAULO) + timedelta(days=1)
    start_day = today - timedelta(days=lookback_days)
    start = datetime(start_day.year, start_day.month, start_day.day, tzinfo=SAO_PAULO)
    return start, end, today
