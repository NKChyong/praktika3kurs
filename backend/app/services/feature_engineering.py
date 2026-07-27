from datetime import datetime
from zoneinfo import ZoneInfo

import holidays

from app.core.config import get_settings

MONTH_NAMES = [
    "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
]
DAY_NAMES = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]


def local_datetime(value: datetime, timezone: str) -> datetime:
    zone = ZoneInfo(timezone)
    if value.tzinfo is None:
        return value.replace(tzinfo=zone)
    return value.astimezone(zone)


def calendar_features(value: datetime, timezone: str = "Europe/Moscow") -> dict[str, object]:
    local = local_datetime(value, timezone)
    country_holidays = holidays.country_holidays(get_settings().holiday_country, years=[local.year])
    return {
        "year": local.year,
        "month": local.month,
        "day": local.day,
        "day_of_week": local.weekday(),
        "hour": local.hour,
        "is_weekend": local.weekday() >= 5,
        "is_holiday": local.date() in country_holidays,
        "week_of_year": local.isocalendar().week,
        "day_of_year": local.timetuple().tm_yday,
        "month_name": MONTH_NAMES[local.month - 1],
        "day_name": DAY_NAMES[local.weekday()],
    }
