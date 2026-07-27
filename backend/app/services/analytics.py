from __future__ import annotations

from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AttendanceRecord, EvaluationRun
from app.services.forecasting import history_frame


def build_evaluation_response(
    run: EvaluationRun, details: list[dict[str, Any]]
) -> dict[str, Any]:
    coverage = round(
        (run.evaluated_rows - run.excluded_zero_rows) / run.evaluated_rows * 100, 2
    )
    largest_errors = sorted(
        details, key=lambda item: item["absolute_error"], reverse=True
    )[:20]
    by_hour: dict[int, list[float]] = {}
    for row in details:
        by_hour.setdefault(row["hour_start"].hour, []).append(row["absolute_error"])
    return {
        "id": run.id,
        "model_type": run.model_type,
        "mape": run.mape,
        "mae": run.mae,
        "rmse": run.rmse,
        "evaluated_rows": run.evaluated_rows,
        "excluded_zero_rows": run.excluded_zero_rows,
        "mape_coverage_percent": coverage,
        "train_start": run.train_start,
        "train_end": run.train_end,
        "test_start": run.test_start,
        "test_end": run.test_end,
        "details": details,
        "largest_errors": largest_errors,
        "errors_by_hour": [
            {"hour": hour, "mae": round(float(np.mean(values)), 2)}
            for hour, values in sorted(
                by_hour.items(), key=lambda item: np.mean(item[1]), reverse=True
            )
        ],
    }


def summary(db: Session, point_id: int) -> dict[str, Any]:
    rows = db.scalars(
        select(AttendanceRecord)
        .where(AttendanceRecord.point_id == point_id)
        .order_by(AttendanceRecord.hour_start)
    ).all()
    if not rows:
        return {
            "total_records": 0,
            "total_visitors": 0,
            "average_visitors": None,
            "maximum_visitors": None,
            "busiest_day": None,
            "busiest_hour": None,
            "date_from": None,
            "date_to": None,
            "latest_mape": None,
        }
    frame = history_frame(rows)
    by_day = frame.groupby("date")["visitors"].sum()
    by_hour = frame.groupby("hour")["visitors"].mean()
    latest = db.scalar(
        select(EvaluationRun)
        .where(EvaluationRun.point_id == point_id)
        .order_by(EvaluationRun.created_at.desc())
    )
    return {
        "total_records": len(frame),
        "total_visitors": int(frame["visitors"].sum()),
        "average_visitors": round(float(frame["visitors"].mean()), 2),
        "maximum_visitors": int(frame["visitors"].max()),
        "busiest_day": str(by_day.idxmax()),
        "busiest_hour": int(by_hour.idxmax()),
        "date_from": frame.iloc[0]["hour_start"].to_pydatetime(),
        "date_to": frame.iloc[-1]["hour_start"].to_pydatetime(),
        "latest_mape": latest.mape if latest else None,
    }


def mape_status(mape: float | None) -> str | None:
    if mape is None:
        return None
    if mape <= 15:
        return "good"
    if mape <= 25:
        return "warning"
    return "critical"


def heatmap(
    db: Session,
    point_id: int,
    hour_from: int | None = None,
    hour_to: int | None = None,
) -> list[dict[str, int | float]]:
    records = db.scalars(
        select(AttendanceRecord).where(AttendanceRecord.point_id == point_id)
    ).all()
    frame = history_frame(records)
    if frame.empty:
        return []
    if hour_from is not None:
        frame = frame[frame["hour"] >= hour_from]
    if hour_to is not None:
        frame = frame[frame["hour"] <= hour_to]
    values = frame.groupby(["day_of_week", "hour"])["visitors"].mean()
    return [
        {
            "day_of_week": int(day),
            "hour": int(hour),
            "average_visitors": round(float(average), 2),
        }
        for (day, hour), average in values.items()
    ]


def insights(db: Session, point_id: int) -> dict[str, Any]:
    records = db.scalars(
        select(AttendanceRecord).where(AttendanceRecord.point_id == point_id)
    ).all()
    frame = history_frame(records)
    working = frame[frame["hour"].between(9, 21)] if not frame.empty else frame
    latest = db.scalar(
        select(EvaluationRun)
        .where(EvaluationRun.point_id == point_id)
        .order_by(EvaluationRun.created_at.desc(), EvaluationRun.id.desc())
    )
    if working.empty:
        return {
            "days_count": 0,
            "average_visitors_per_day": 0,
            "overload_hours_percent": 0,
            "latest_mape": latest.mape if latest else None,
            "latest_mape_status": mape_status(latest.mape if latest else None),
            "top_hours": [],
        }
    daily = working.groupby("date")["visitors"]
    totals = daily.sum()
    peaks = daily.max().to_dict()
    overload = working[
        working.apply(lambda row: row["visitors"] >= 0.8 * peaks[row["date"]], axis=1)
    ]
    hours = (
        working.groupby("hour")["visitors"]
        .agg(["mean", "max"])
        .sort_values(["mean", "max"], ascending=False)
        .head(5)
    )
    global_peak = float(working["visitors"].max())
    top_hours = []
    for hour, row in hours.iterrows():
        ratio = float(row["mean"]) / global_peak if global_peak else 0
        level = "high" if ratio >= 0.8 else "low" if ratio <= 0.3 else "normal"
        top_hours.append(
            {
                "hour": int(hour),
                "average_visitors": round(float(row["mean"]), 2),
                "maximum_visitors": int(row["max"]),
                "load_level": level,
            }
        )
    return {
        "days_count": len(totals),
        "average_visitors_per_day": round(float(totals.mean()), 2),
        "overload_hours_percent": round(len(overload) / len(working) * 100, 2),
        "latest_mape": latest.mape if latest else None,
        "latest_mape_status": mape_status(latest.mape if latest else None),
        "top_hours": top_hours,
    }
