from __future__ import annotations

import math

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AttendanceRecord, BusinessPoint, EvaluationRun
from app.services.forecasting import add_calendar_flags, calculate_one, history_frame


def evaluate_model(db: Session, point: BusinessPoint, model_type: str) -> tuple[EvaluationRun, list[dict[str, object]]]:
    records = db.scalars(
        select(AttendanceRecord).where(AttendanceRecord.point_id == point.id).order_by(AttendanceRecord.hour_start)
    ).all()
    frame = add_calendar_flags(history_frame(records), point.timezone)
    if len(frame) < 24:
        raise ValueError("Для оценки прогноза требуется не менее 24 почасовых записей.")
    span_days = (frame.iloc[-1]["hour_start"] - frame.iloc[0]["hour_start"]).days + 1
    if span_days >= 60:
        boundary = frame.iloc[-1]["hour_start"] - np.timedelta64(14, "D")
        test = frame[frame["hour_start"] > boundary]
        train = frame[frame["hour_start"] <= boundary]
    else:
        split = max(1, int(len(frame) * 0.8))
        train, test = frame.iloc[:split], frame.iloc[split:]
    if len(test) < 24 or train.empty:
        raise ValueError("Для оценки прогноза требуется не менее 24 тестовых записей.")

    details = []
    for row in test.itertuples():
        forecast = calculate_one(train, row.hour_start.to_pydatetime(), model_type, point.timezone)
        actual = float(row.visitors)
        predicted = float(forecast["predicted_visitors"])
        details.append(
            {
                "hour_start": row.hour_start.to_pydatetime(),
                "actual": actual,
                "predicted": predicted,
                "absolute_error": round(abs(actual - predicted), 2),
            }
        )
    actuals = np.array([row["actual"] for row in details])
    predictions = np.array([row["predicted"] for row in details])
    errors = actuals - predictions
    positive = actuals > 0
    mape = float(np.mean(np.abs(errors[positive]) / actuals[positive]) * 100) if positive.any() else None
    run = EvaluationRun(
        point_id=point.id,
        model_type=model_type,
        train_start=train.iloc[0]["hour_start"].to_pydatetime(),
        train_end=train.iloc[-1]["hour_start"].to_pydatetime(),
        test_start=test.iloc[0]["hour_start"].to_pydatetime(),
        test_end=test.iloc[-1]["hour_start"].to_pydatetime(),
        mape=round(mape, 2) if mape is not None else None,
        mae=round(float(np.mean(np.abs(errors))), 2),
        rmse=round(math.sqrt(float(np.mean(errors**2))), 2),
        evaluated_rows=len(test),
        excluded_zero_rows=int((~positive).sum()),
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run, details
