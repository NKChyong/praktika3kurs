from __future__ import annotations

import math
import random
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import (
    AttendanceDayContext,
    AttendanceRecord,
    BusinessPoint,
    ImportBatch,
)
from app.schemas.api import AttendanceDayInput
from app.services.derived_data import invalidate_derived_data


def _bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min)
    return start, start + timedelta(days=1)


def _context_dict(context: AttendanceDayContext | None) -> dict[str, str]:
    if context is None:
        return {"day_type": "auto", "weather": "normal", "source": "csv"}
    return {
        "day_type": context.day_type,
        "weather": context.weather,
        "source": context.source,
    }


def list_days(
    db: Session,
    point_id: int,
    limit: int,
    offset: int,
    selected_day: date | None = None,
) -> dict[str, object]:
    query = select(AttendanceRecord).where(AttendanceRecord.point_id == point_id)
    if selected_day is not None:
        start, end = _bounds(selected_day)
        query = query.where(
            AttendanceRecord.hour_start >= start,
            AttendanceRecord.hour_start < end,
        )
    records = db.scalars(query.order_by(AttendanceRecord.hour_start.desc())).all()
    grouped: dict[date, list[AttendanceRecord]] = {}
    for row in records:
        grouped.setdefault(row.hour_start.date(), []).append(row)
    dates = sorted(grouped, reverse=True)
    selected = dates[offset : offset + limit]
    contexts = (
        {
            row.day_date: row
            for row in db.scalars(
                select(AttendanceDayContext).where(
                    AttendanceDayContext.point_id == point_id,
                    AttendanceDayContext.day_date.in_(selected),
                )
            ).all()
        }
        if selected
        else {}
    )
    items = []
    for day in selected:
        rows = sorted(grouped[day], key=lambda row: row.hour_start)
        items.append(
            {
                "date": day,
                "day_of_week": day.weekday(),
                "total": sum(row.visitors for row in rows),
                "peak": max((row.visitors for row in rows), default=0),
                "context": _context_dict(contexts.get(day)),
                "hours": [
                    {"hour": row.hour_start.hour, "visitors": row.visitors}
                    for row in rows
                ],
            }
        )
    return {"items": items, "total": len(dates), "limit": limit, "offset": offset}


def replace_day(
    db: Session,
    point_id: int,
    day: date,
    payload: AttendanceDayInput,
) -> dict[str, object]:
    start, end = _bounds(day)
    try:
        batch = ImportBatch(
            point_id=point_id,
            filename=f"manual:{day.isoformat()}",
            status="completed",
            total_rows=13,
            accepted_rows=13,
            rejected_rows=0,
            aggregated_rows=13,
        )
        db.add(batch)
        db.flush()
        db.execute(
            delete(AttendanceRecord).where(
                AttendanceRecord.point_id == point_id,
                AttendanceRecord.hour_start >= start,
                AttendanceRecord.hour_start < end,
            )
        )
        for item in sorted(payload.hours, key=lambda row: row.hour):
            db.add(
                AttendanceRecord(
                    point_id=point_id,
                    import_batch_id=batch.id,
                    hour_start=datetime.combine(day, time(item.hour)),
                    visitors=item.visitors,
                )
            )
        context = db.scalar(
            select(AttendanceDayContext).where(
                AttendanceDayContext.point_id == point_id,
                AttendanceDayContext.day_date == day,
            )
        )
        if context is None:
            context = AttendanceDayContext(
                point_id=point_id, day_date=day, source="manual"
            )
            db.add(context)
        context.day_type = payload.day_type
        context.weather = payload.weather
        context.source = "manual"
        invalidate_derived_data(db, point_id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    page = list_days(db, point_id, 10_000, 0)
    return next(item for item in page["items"] if item["date"] == day)


def delete_day(db: Session, point_id: int, day: date) -> dict[str, int]:
    start, end = _bounds(day)
    try:
        records = db.execute(
            delete(AttendanceRecord).where(
                AttendanceRecord.point_id == point_id,
                AttendanceRecord.hour_start >= start,
                AttendanceRecord.hour_start < end,
            )
        ).rowcount
        contexts = db.execute(
            delete(AttendanceDayContext).where(
                AttendanceDayContext.point_id == point_id,
                AttendanceDayContext.day_date == day,
            )
        ).rowcount
        invalidate_derived_data(db, point_id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"deleted_records": records or 0, "deleted_contexts": contexts or 0}


def delete_all(db: Session, point_id: int) -> dict[str, int]:
    try:
        records = db.execute(
            delete(AttendanceRecord).where(AttendanceRecord.point_id == point_id)
        ).rowcount
        contexts = db.execute(
            delete(AttendanceDayContext).where(
                AttendanceDayContext.point_id == point_id
            )
        ).rowcount
        invalidate_derived_data(db, point_id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"deleted_records": records or 0, "deleted_contexts": contexts or 0}


def create_demo(db: Session, point: BusinessPoint) -> dict[str, object]:
    today = datetime.now(ZoneInfo(point.timezone)).date()
    first = today - timedelta(days=29)
    rng = random.Random(point.id * 100_003 + first.toordinal())
    total = 0
    try:
        batch = ImportBatch(
            point_id=point.id,
            filename=f"demo:{first.isoformat()}:{today.isoformat()}",
            status="completed",
            total_rows=30 * 13,
            accepted_rows=30 * 13,
            rejected_rows=0,
            aggregated_rows=30 * 13,
        )
        db.add(batch)
        db.flush()
        start, _ = _bounds(first)
        _, end = _bounds(today)
        db.execute(
            delete(AttendanceRecord).where(
                AttendanceRecord.point_id == point.id,
                AttendanceRecord.hour_start >= start,
                AttendanceRecord.hour_start < end,
            )
        )
        db.execute(
            delete(AttendanceDayContext).where(
                AttendanceDayContext.point_id == point.id,
                AttendanceDayContext.day_date >= first,
                AttendanceDayContext.day_date <= today,
            )
        )
        for day_offset in range(30):
            day = first + timedelta(days=day_offset)
            day_type = "weekend" if day.weekday() >= 5 else "weekday"
            weather = "rain" if day_offset in {4, 13, 22} else "normal"
            db.add(
                AttendanceDayContext(
                    point_id=point.id,
                    day_date=day,
                    day_type=day_type,
                    weather=weather,
                    source="demo",
                )
            )
            for hour in range(9, 22):
                curve = 8 + 22 * math.exp(-((hour - 14) ** 2) / 10)
                weekend = 1.18 if day.weekday() >= 5 else 1
                visitors = max(0, round(curve * weekend + rng.randint(-2, 2)))
                total += visitors
                db.add(
                    AttendanceRecord(
                        point_id=point.id,
                        import_batch_id=batch.id,
                        hour_start=datetime.combine(day, time(hour)),
                        visitors=visitors,
                    )
                )
        invalidate_derived_data(db, point.id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {
        "batch_id": batch.id,
        "days_created": 30,
        "records_created": 390,
        "date_from": first,
        "date_to": today,
        "total_visitors": total,
    }
