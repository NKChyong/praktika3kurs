from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AttendanceRecord, BusinessPoint, ForecastRecord
from app.schemas.api import ModelType
from app.services.forecasting import active_hours, history_frame


def load_category(value: float, quartiles: tuple[float, float, float]) -> str:
    q25, q75, q90 = quartiles
    if value <= q25:
        return "low"
    if value <= q75:
        return "normal"
    if value <= q90:
        return "high"
    return "critical"


def recommendations(
    db: Session,
    point: BusinessPoint,
    date_from: date,
    date_to: date,
    model_type: ModelType = "calendar_adjusted",
    active_only: bool = True,
) -> list[dict[str, Any]]:
    if date_to < date_from:
        raise ValueError("Дата окончания раньше даты начала.")
    start = datetime.combine(date_from, time.min)
    end = datetime.combine(date_to + timedelta(days=1), time.min)
    forecasts = db.scalars(
        select(ForecastRecord)
        .where(
            ForecastRecord.point_id == point.id,
            ForecastRecord.model_type == model_type,
            ForecastRecord.forecast_for >= start,
            ForecastRecord.forecast_for < end,
        )
        .order_by(ForecastRecord.forecast_for)
    ).all()
    history = db.scalars(
        select(AttendanceRecord).where(AttendanceRecord.point_id == point.id)
    ).all()
    frame = history_frame(history)
    active = active_hours(frame)
    quartiles = (
        tuple(float(value) for value in np.percentile(frame["visitors"], [25, 75, 90]))
        if not frame.empty
        else (0.0, 0.0, 0.0)
    )
    result = []
    for forecast in forecasts:
        is_active = forecast.forecast_for.hour in active
        if active_only and not is_active:
            continue
        recommended = math.ceil(
            forecast.predicted_visitors / point.visitors_per_employee
        )
        if is_active:
            recommended = max(point.minimum_staff, recommended)
        result.append(
            {
                "forecast_for": forecast.forecast_for,
                "predicted_visitors": forecast.predicted_visitors,
                "is_active": is_active,
                "load_category": load_category(forecast.predicted_visitors, quartiles),
                "recommended_staff": recommended,
            }
        )
    return result


def day_plan(
    db: Session,
    point: BusinessPoint,
    plan_date: date,
    model_type: ModelType = "calendar_adjusted",
) -> dict[str, Any]:
    rows = recommendations(
        db, point, plan_date, plan_date, model_type, active_only=False
    )
    working = [row for row in rows if 9 <= row["forecast_for"].hour <= 21]
    if not working:
        raise ValueError("Для выбранной даты и модели нет сохранённого прогноза.")
    peak = max((float(row["predicted_visitors"]) for row in working), default=0)
    hourly = []
    utilizations = []
    for row in working:
        visitors = float(row["predicted_visitors"])
        staff = int(row["recommended_staff"])
        utilization = (
            min(100.0, visitors / (staff * point.visitors_per_employee) * 100)
            if staff > 0
            else 0.0
        )
        utilizations.append(utilization)
        ratio = visitors / peak if peak else 0
        action = (
            "strengthen"
            if ratio >= 0.8
            else "reduce"
            if visitors > 0 and ratio <= 0.3
            else "standard"
        )
        hourly.append(
            {
                **row,
                "hour": row["forecast_for"].hour,
                "utilization_percent": round(utilization, 2),
                "action": action,
            }
        )
    person_hours = sum(row["recommended_staff"] for row in hourly)
    flat_person_hours = max(
        (row["recommended_staff"] for row in hourly), default=0
    ) * len(hourly)
    savings = flat_person_hours - person_hours
    recommendations_cards = []
    strengthen = [row["hour"] for row in hourly if row["action"] == "strengthen"]
    reduce = [row["hour"] for row in hourly if row["action"] == "reduce"]
    if strengthen:
        recommendations_cards.append(
            {
                "type": "strengthen",
                "title": "Усилить смену",
                "hours": strengthen,
            }
        )
    if reduce:
        recommendations_cards.append(
            {"type": "reduce", "title": "Сократить смену", "hours": reduce}
        )
    return {
        "date": plan_date,
        "model_type": model_type,
        "total_visitors": round(sum(row["predicted_visitors"] for row in hourly), 2),
        "person_hours": person_hours,
        "flat_person_hours": flat_person_hours,
        "savings_person_hours": savings,
        "savings_percent": (
            round(savings / flat_person_hours * 100, 2) if flat_person_hours else 0
        ),
        "average_utilization_percent": round(float(np.mean(utilizations)), 2),
        "hourly": hourly,
        "chart": [
            {
                "hour": row["hour"],
                "visitors": row["predicted_visitors"],
                "staff": row["recommended_staff"],
                "flat_staff": flat_person_hours // len(hourly),
            }
            for row in hourly
        ],
        "recommendations": recommendations_cards,
    }
