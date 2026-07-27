from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AttendanceRecord, BusinessPoint, EvaluationRun, ForecastRecord
from app.services.analytics import mape_status
from app.services.forecasting import history_frame


def dashboard(
    db: Session, point: BusinessPoint, requested_date: date | None
) -> dict[str, Any]:
    if requested_date is None:
        latest = db.scalar(
            select(AttendanceRecord.hour_start)
            .where(AttendanceRecord.point_id == point.id)
            .order_by(AttendanceRecord.hour_start.desc())
        )
        if latest is None:
            latest = db.scalar(
                select(ForecastRecord.forecast_for)
                .where(ForecastRecord.point_id == point.id)
                .order_by(ForecastRecord.forecast_for.desc())
            )
        requested_date = (
            latest.date() if latest else datetime.now(ZoneInfo(point.timezone)).date()
        )
    start = datetime.combine(requested_date, time.min)
    end = start + timedelta(days=1)
    actual = db.scalars(
        select(AttendanceRecord)
        .where(
            AttendanceRecord.point_id == point.id,
            AttendanceRecord.hour_start >= start,
            AttendanceRecord.hour_start < end,
        )
        .order_by(AttendanceRecord.hour_start)
    ).all()
    forecasts = db.scalars(
        select(ForecastRecord)
        .where(
            ForecastRecord.point_id == point.id,
            ForecastRecord.forecast_for >= start,
            ForecastRecord.forecast_for < end,
        )
        .order_by(
            (ForecastRecord.model_type == "calendar_adjusted").desc(),
            ForecastRecord.forecast_for,
        )
    ).all()
    forecast_by_hour: dict[int, ForecastRecord] = {}
    for row in forecasts:
        forecast_by_hour.setdefault(row.forecast_for.hour, row)
    actual_by_hour = {row.hour_start.hour: row.visitors for row in actual}
    latest_evaluation = db.scalar(
        select(EvaluationRun)
        .where(EvaluationRun.point_id == point.id)
        .order_by(EvaluationRun.created_at.desc(), EvaluationRun.id.desc())
    )
    history = db.scalars(
        select(AttendanceRecord).where(AttendanceRecord.point_id == point.id)
    ).all()
    frame = history_frame(history)
    weekday_averages = []
    if not frame.empty:
        totals = frame.groupby(["date", "day_of_week"])["visitors"].sum().reset_index()
        averages = totals.groupby("day_of_week")["visitors"].mean()
        weekday_averages = [
            {
                "day_of_week": day,
                "average_daily_total": round(float(averages.get(day, 0)), 2),
            }
            for day in range(7)
        ]
    work_forecasts = [row for hour, row in forecast_by_hour.items() if 9 <= hour <= 21]
    person_hours = sum(
        max(
            point.minimum_staff,
            math.ceil(row.predicted_visitors / point.visitors_per_employee),
        )
        for row in work_forecasts
    )
    peak = max(actual_by_hour.values(), default=0)
    low_hours = [
        hour
        for hour, value in actual_by_hour.items()
        if value > 0 and peak > 0 and value <= peak * 0.3
    ]
    cards = []
    if actual_by_hour:
        peak_hour = max(actual_by_hour, key=actual_by_hour.get)
        cards.append(
            {
                "type": "peak",
                "title": "Пиковая нагрузка",
                "message": f"Максимум в {peak_hour:02d}:00 — {peak} посетителей.",
            }
        )
    if low_hours:
        cards.append(
            {
                "type": "low",
                "title": "Низкая нагрузка",
                "message": "Можно сократить смену в часы: "
                + ", ".join(f"{hour:02d}:00" for hour in low_hours),
            }
        )
    if not actual_by_hour and work_forecasts:
        expected_peak = max(work_forecasts, key=lambda row: row.predicted_visitors)
        peak_value = float(expected_peak.predicted_visitors)
        peak_staff = max(
            point.minimum_staff,
            math.ceil(peak_value / point.visitors_per_employee),
        )
        cards.append(
            {
                "type": "forecast_peak",
                "title": "Ожидаемый пик",
                "message": (
                    f"В {expected_peak.forecast_for.hour:02d}:00 ожидается "
                    f"{round(peak_value)} посетителей; рекомендуемый состав — "
                    f"{peak_staff} чел."
                ),
            }
        )
        strengthen_hours = [
            row.forecast_for.hour
            for row in work_forecasts
            if peak_value > 0 and row.predicted_visitors >= peak_value * 0.8
        ]
        if strengthen_hours:
            cards.append(
                {
                    "type": "strengthen",
                    "title": "Усилить смену",
                    "message": "Повышенная нагрузка ожидается в часы: "
                    + ", ".join(f"{hour:02d}:00" for hour in strengthen_hours),
                }
            )
        reduce_hours = [
            row.forecast_for.hour
            for row in work_forecasts
            if 0 < row.predicted_visitors <= peak_value * 0.3
        ]
        if reduce_hours:
            cards.append(
                {
                    "type": "low",
                    "title": "Можно сократить состав",
                    "message": "Низкая прогнозная нагрузка в часы: "
                    + ", ".join(f"{hour:02d}:00" for hour in reduce_hours),
                }
            )
    elif (
        not actual_by_hour
        and requested_date > datetime.now(ZoneInfo(point.timezone)).date()
    ):
        cards.append(
            {
                "type": "missing_forecast",
                "title": "Прогноз не построен",
                "message": "Постройте прогноз для выбранной будущей даты.",
            }
        )
    if latest_evaluation and latest_evaluation.mape is not None:
        cards.append(
            {
                "type": "mape",
                "title": "Точность прогноза",
                "message": f"MAPE последней оценки: {latest_evaluation.mape:.2f}%.",
            }
        )
    return {
        "date": requested_date,
        "daily_total": sum(actual_by_hour.values()),
        "daily_peak": peak,
        "latest_mape": latest_evaluation.mape if latest_evaluation else None,
        "latest_mape_status": mape_status(
            latest_evaluation.mape if latest_evaluation else None
        ),
        "staff_person_hours": person_hours if work_forecasts else None,
        "hourly": [
            {
                "hour": hour,
                "actual": actual_by_hour.get(hour),
                "forecast": (
                    forecast_by_hour[hour].predicted_visitors
                    if hour in forecast_by_hour
                    else None
                ),
            }
            for hour in range(9, 22)
        ],
        "weekday_averages": weekday_averages,
        "recommendations": cards,
    }
