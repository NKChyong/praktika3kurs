from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, time, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import (
    AttendanceDayContext,
    AttendanceRecord,
    BusinessPoint,
    ForecastRecord,
)
from app.schemas.api import DayOverride
from app.services.feature_engineering import calendar_features

SUPPORTED_MODELS = {"baseline", "calendar_adjusted"}


def history_frame(records: Iterable[AttendanceRecord]) -> pd.DataFrame:
    rows = [
        {"hour_start": item.hour_start, "visitors": item.visitors} for item in records
    ]
    frame = pd.DataFrame(rows)
    if frame.empty:
        return pd.DataFrame(
            columns=[
                "hour_start",
                "visitors",
                "date",
                "hour",
                "day_of_week",
                "month",
                "is_weekend",
                "is_holiday",
            ]
        )
    frame["hour_start"] = pd.to_datetime(frame["hour_start"])
    frame = frame.sort_values("hour_start").reset_index(drop=True)
    frame["date"] = frame["hour_start"].dt.date
    frame["hour"] = frame["hour_start"].dt.hour
    frame["day_of_week"] = frame["hour_start"].dt.dayofweek
    frame["month"] = frame["hour_start"].dt.month
    return frame


def add_calendar_flags(frame: pd.DataFrame, timezone: str) -> pd.DataFrame:
    frame = frame.copy()
    flags = frame["hour_start"].map(
        lambda value: calendar_features(value.to_pydatetime(), timezone)
    )
    frame["is_weekend"] = flags.map(lambda value: value["is_weekend"])
    frame["is_holiday"] = flags.map(lambda value: value["is_holiday"])
    return frame


def active_hours(frame: pd.DataFrame) -> set[int]:
    if frame.empty:
        return set()
    observed_days = frame.groupby("hour")["date"].nunique()
    positive_days = frame[frame["visitors"] > 0].groupby("hour")["date"].nunique()
    return {
        int(hour)
        for hour, count in positive_days.items()
        if count / observed_days[hour] >= 0.10
    }


def _clip(value: float, minimum: float, maximum: float) -> float:
    return float(np.clip(value, minimum, maximum))


def _weighted_mean(values: pd.Series) -> float | None:
    if values.empty:
        return None
    values = values.tail(8)
    weights = np.arange(1, len(values) + 1)
    return float(np.average(values, weights=weights))


def baseline_components(
    frame: pd.DataFrame, target: datetime
) -> dict[str, float | bool]:
    available = frame[frame["hour_start"] < target]
    slot = available[
        (available["day_of_week"] == target.weekday())
        & (available["hour"] == target.hour)
    ]
    hour = available[available["hour"] == target.hour]
    if not slot.empty:
        base = float(slot["visitors"].mean())
    elif not hour.empty:
        base = float(hour["visitors"].mean())
    else:
        base = float(available["visitors"].mean()) if not available.empty else 0.0
    return {
        "predicted_visitors": round(max(0.0, base), 2),
        "base_value": round(max(0.0, base), 2),
        "month_coefficient": 1.0,
        "trend_coefficient": 1.0,
        "holiday_coefficient": 1.0,
        "weekend_coefficient": 1.0,
    }


def _trend_coefficient(frame: pd.DataFrame) -> float:
    dates = sorted(frame["date"].unique(), reverse=True)
    if len(dates) < 42:
        return 1.0
    recent_dates = set(dates[:14])
    previous_dates = set(dates[14:42])
    recent = frame[frame["date"].isin(recent_dates)]["visitors"].mean()
    previous = frame[frame["date"].isin(previous_dates)]["visitors"].mean()
    if pd.isna(recent) or pd.isna(previous) or previous == 0:
        return 1.0
    return _clip(float(recent / previous), 0.80, 1.20)


def _target_flags(
    target: datetime, timezone: str, day_type: str = "auto"
) -> dict[str, object]:
    flags = calendar_features(target, timezone)
    if day_type == "weekday":
        flags["is_weekend"] = False
        flags["is_holiday"] = False
    elif day_type == "weekend":
        flags["is_weekend"] = True
        flags["is_holiday"] = False
    elif day_type == "event":
        # Событие имеет отдельный множитель и не дублирует праздничный.
        flags["is_holiday"] = False
    return flags


def calendar_adjusted_components(
    frame: pd.DataFrame,
    target: datetime,
    timezone: str,
    day_type: str = "auto",
) -> dict[str, float | bool]:
    available = frame[frame["hour_start"] < target]
    if available.empty:
        return baseline_components(available, target)
    target_flags = _target_flags(target, timezone, day_type)
    slot = available[
        (available["day_of_week"] == target.weekday())
        & (available["hour"] == target.hour)
    ]
    reliable_slot = len(slot) >= 4
    components: list[tuple[float, float]] = []
    if reliable_slot:
        components.append((0.50, float(slot["visitors"].mean())))
    recent_slot = _weighted_mean(slot["visitors"])
    if recent_slot is not None:
        components.append((0.30, recent_slot))
    hour_rows = available[available["hour"] == target.hour]
    if not hour_rows.empty:
        components.append((0.20, float(hour_rows["visitors"].mean())))
    if components:
        total_weight = sum(weight for weight, _ in components)
        base = sum(weight * value for weight, value in components) / total_weight
    else:
        base = float(available["visitors"].mean())

    overall = float(available["visitors"].mean())
    weekend_coefficient = 1.0
    if not reliable_slot and overall > 0:
        same_type = available[available["is_weekend"] == target_flags["is_weekend"]]
        if not same_type.empty:
            weekend_coefficient = _clip(
                float(same_type["visitors"].mean() / overall), 0.70, 1.30
            )

    month_coefficient = 1.0
    month_rows = available[available["month"] == target.month]
    if len(month_rows) >= 168 and overall > 0:
        month_coefficient = _clip(
            float(month_rows["visitors"].mean() / overall), 0.75, 1.25
        )

    holiday_coefficient = 1.0
    if target_flags["is_holiday"]:
        holiday_rows = available[
            (available["is_holiday"]) & (available["hour"] == target.hour)
        ]
        comparable = available[
            (available["is_weekend"])
            & (~available["is_holiday"])
            & (available["hour"] == target.hour)
        ]
        if (
            len(holiday_rows) >= 3
            and len(comparable) >= 3
            and comparable["visitors"].mean() > 0
        ):
            holiday_coefficient = _clip(
                float(holiday_rows["visitors"].mean() / comparable["visitors"].mean()),
                0.60,
                1.40,
            )

    trend_coefficient = _trend_coefficient(available)
    predicted = max(
        0.0,
        base
        * month_coefficient
        * trend_coefficient
        * holiday_coefficient
        * weekend_coefficient,
    )
    return {
        "predicted_visitors": round(predicted, 2),
        "base_value": round(max(0.0, base), 2),
        "month_coefficient": round(month_coefficient, 2),
        "trend_coefficient": round(trend_coefficient, 2),
        "holiday_coefficient": round(holiday_coefficient, 2),
        "weekend_coefficient": round(weekend_coefficient, 2),
    }


def calculate_one(
    frame: pd.DataFrame,
    target: datetime,
    model_type: str,
    timezone: str,
    *,
    context: AttendanceDayContext | None = None,
    point: BusinessPoint | None = None,
) -> dict[str, object]:
    day_type = context.day_type if context else "auto"
    if model_type == "baseline":
        values = baseline_components(frame, target)
    elif model_type == "calendar_adjusted":
        values = calendar_adjusted_components(frame, target, timezone, day_type)
        weather_coefficient = 1.0
        event_coefficient = 1.0
        if context is not None and point is not None:
            if context.weather == "rain":
                weather_coefficient = point.rain_coefficient
            elif context.weather == "hot":
                weather_coefficient = point.hot_coefficient
            if context.day_type == "event":
                event_coefficient = point.event_coefficient
        values["weather_coefficient"] = round(weather_coefficient, 2)
        values["event_coefficient"] = round(event_coefficient, 2)
        values["predicted_visitors"] = round(
            float(values["predicted_visitors"])
            * weather_coefficient
            * event_coefficient,
            2,
        )
    else:
        raise ValueError("Поддерживаются модели baseline и calendar_adjusted.")
    values.setdefault("weather_coefficient", 1.0)
    values.setdefault("event_coefficient", 1.0)
    values.update(_target_flags(target, timezone, day_type))
    values["forecast_for"] = target
    values["model_type"] = model_type
    return values


def create_forecast(
    db: Session,
    point: BusinessPoint,
    start_date: date,
    horizon_days: int,
    model_type: str,
    day_overrides: list[DayOverride] | None = None,
) -> list[ForecastRecord]:
    records = db.scalars(
        select(AttendanceRecord)
        .where(AttendanceRecord.point_id == point.id)
        .order_by(AttendanceRecord.hour_start)
    ).all()
    frame = add_calendar_flags(history_frame(records), point.timezone)
    if frame.empty:
        raise ValueError("Для прогноза необходимо загрузить исторические данные.")
    observed_hours = sorted(int(hour) for hour in frame["hour"].unique())
    start = datetime.combine(start_date, time.min)
    end = start + timedelta(days=horizon_days)
    try:
        db.execute(
            delete(AttendanceDayContext).where(
                AttendanceDayContext.point_id == point.id,
                AttendanceDayContext.day_date >= start_date,
                AttendanceDayContext.day_date < end.date(),
                AttendanceDayContext.source == "forecast",
            )
        )
        for override in day_overrides or []:
            context = db.scalar(
                select(AttendanceDayContext).where(
                    AttendanceDayContext.point_id == point.id,
                    AttendanceDayContext.day_date == override.date,
                )
            )
            if context is None:
                context = AttendanceDayContext(
                    point_id=point.id,
                    day_date=override.date,
                    source="forecast",
                )
                db.add(context)
            context.day_type = override.day_type
            context.weather = override.weather
            context.source = "forecast"
        db.flush()
        contexts = {
            row.day_date: row
            for row in db.scalars(
                select(AttendanceDayContext).where(
                    AttendanceDayContext.point_id == point.id,
                    AttendanceDayContext.day_date >= start_date,
                    AttendanceDayContext.day_date < end.date(),
                )
            ).all()
        }
        db.execute(
            delete(ForecastRecord).where(
                ForecastRecord.point_id == point.id,
                ForecastRecord.model_type == model_type,
                ForecastRecord.forecast_for >= start,
                ForecastRecord.forecast_for < end,
            )
        )
        result = []
        for day_offset in range(horizon_days):
            day_start = start + timedelta(days=day_offset)
            for hour in observed_hours:
                target = day_start + timedelta(hours=hour)
                values = calculate_one(
                    frame,
                    target,
                    model_type,
                    point.timezone,
                    context=contexts.get(target.date()),
                    point=point,
                )
                row = ForecastRecord(
                    point_id=point.id,
                    forecast_for=target,
                    predicted_visitors=values["predicted_visitors"],
                    model_type=model_type,
                    base_value=values["base_value"],
                    month_coefficient=values["month_coefficient"],
                    trend_coefficient=values["trend_coefficient"],
                    holiday_coefficient=values["holiday_coefficient"],
                    weekend_coefficient=values["weekend_coefficient"],
                    weather_coefficient=values["weather_coefficient"],
                    event_coefficient=values["event_coefficient"],
                    is_weekend=values["is_weekend"],
                    is_holiday=values["is_holiday"],
                )
                db.add(row)
                result.append(row)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return result
