from __future__ import annotations

import logging
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.api.routes.auth import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.models import AttendanceRecord, BusinessPoint, ForecastRecord, ImportBatch
from app.schemas.api import (
    AnalyticsInsights,
    AnalyticsSummary,
    AttendanceDayInput,
    AttendanceDayRead,
    AttendanceDaysPage,
    AttendanceRead,
    DashboardResponse,
    DeleteResponse,
    DemoAttendanceResponse,
    EvaluationRequest,
    EvaluationResponse,
    ForecastRead,
    ForecastRequest,
    HeatmapCell,
    ImportResponse,
    ModelType,
    PointCreate,
    PointRead,
    PointUpdate,
    StaffingDayPlan,
    StaffingRecommendation,
)
from app.services.analytics import build_evaluation_response, insights, summary
from app.services.analytics import heatmap as build_heatmap
from app.services.attendance_days import (
    create_demo,
    delete_all,
    delete_day,
    list_days,
    replace_day,
)
from app.services.csv_import import CsvImportError, import_csv
from app.services.dashboard import dashboard as build_dashboard
from app.services.evaluation import evaluate_model
from app.services.forecasting import create_forecast
from app.services.staffing import day_plan, recommendations
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api/v1", dependencies=[Depends(get_current_user)])
logger = logging.getLogger("dzmainor.api")


def get_point(point_id: int, db: Session) -> BusinessPoint:
    point = db.scalar(
        select(BusinessPoint).where(
            BusinessPoint.id == point_id,
            BusinessPoint.owner_id == db.info.get("current_user_id"),
        )
    )
    if not point:
        raise HTTPException(
            404,
            detail={"code": "point_not_found", "message": "Бизнес-точка не найдена."},
        )
    return point


def check_timezone(value: str) -> None:
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:
        raise HTTPException(
            422,
            detail={"code": "invalid_timezone", "message": "Неизвестный часовой пояс."},
        ) from exc


def check_period(
    date_from: date | datetime | None, date_to: date | datetime | None
) -> None:
    if date_from is not None and date_to is not None and date_to < date_from:
        raise HTTPException(
            422,
            detail={
                "code": "invalid_period",
                "message": "Дата окончания раньше даты начала.",
            },
        )


@router.post("/points", response_model=PointRead, status_code=201, tags=["Точки"])
def create_point(payload: PointCreate, db: Session = Depends(get_db)):
    check_timezone(payload.timezone)
    point = BusinessPoint(
        **payload.model_dump(), owner_id=db.info["current_user_id"]
    )
    db.add(point)
    db.commit()
    db.refresh(point)
    return point


@router.get("/points", response_model=list[PointRead], tags=["Точки"])
def list_points(db: Session = Depends(get_db)):
    return db.scalars(
        select(BusinessPoint)
        .where(BusinessPoint.owner_id == db.info["current_user_id"])
        .order_by(BusinessPoint.id)
    ).all()


@router.get("/points/{point_id}", response_model=PointRead, tags=["Точки"])
def read_point(point_id: int, db: Session = Depends(get_db)):
    return get_point(point_id, db)


@router.patch("/points/{point_id}", response_model=PointRead, tags=["Точки"])
def update_point(point_id: int, payload: PointUpdate, db: Session = Depends(get_db)):
    point = get_point(point_id, db)
    changes = payload.model_dump(exclude_unset=True)
    if "timezone" in changes:
        check_timezone(changes["timezone"])
    for key, value in changes.items():
        setattr(point, key, value)
    db.commit()
    db.refresh(point)
    return point


@router.post(
    "/points/{point_id}/attendance/upload",
    response_model=ImportResponse,
    tags=["Посещаемость"],
)
async def upload_attendance(
    point_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)
):
    get_point(point_id, db)
    content = await file.read(get_settings().max_upload_size_mb * 1024 * 1024 + 1)
    if len(content) > get_settings().max_upload_size_mb * 1024 * 1024:
        raise HTTPException(
            413,
            detail={
                "code": "file_too_large",
                "message": "Размер файла превышает допустимый лимит.",
            },
        )
    try:
        batch, parsed = import_csv(
            db, point_id, file.filename or "attendance.csv", content
        )
    except CsvImportError as exc:
        if exc.batch_id is None:
            batch = ImportBatch(
                point_id=point_id,
                filename=file.filename or "attendance.csv",
                status="failed",
                error_message=str(exc),
            )
            db.add(batch)
            db.commit()
        raise HTTPException(
            422, detail={"code": exc.code, "message": str(exc)}
        ) from exc
    logger.info(
        "Импорт завершён: point_id=%s batch_id=%s rows=%s",
        point_id,
        batch.id,
        len(parsed.rows),
    )
    return {
        "batch_id": batch.id,
        "status": batch.status,
        "filename": batch.filename,
        "total_rows": parsed.total_rows,
        "accepted_rows": parsed.accepted_rows,
        "rejected_rows": parsed.rejected_rows,
        "aggregated_rows": len(parsed.rows),
        "date_from": parsed.date_from,
        "date_to": parsed.date_to,
        "errors": parsed.errors,
        "preview": parsed.rows[:20],
    }


@router.get(
    "/points/{point_id}/attendance",
    response_model=list[AttendanceRead],
    tags=["Посещаемость"],
)
def list_attendance(
    point_id: int,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = Query(default=1000, ge=1, le=10000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    get_point(point_id, db)
    check_period(date_from, date_to)
    query = select(AttendanceRecord).where(AttendanceRecord.point_id == point_id)
    if date_from:
        query = query.where(AttendanceRecord.hour_start >= date_from)
    if date_to:
        query = query.where(AttendanceRecord.hour_start <= date_to)
    return db.scalars(
        query.order_by(AttendanceRecord.hour_start).limit(limit).offset(offset)
    ).all()


@router.put(
    "/points/{point_id}/attendance/days/{day}",
    response_model=AttendanceDayRead,
    tags=["Посещаемость"],
)
def put_attendance_day(
    point_id: int,
    day: date,
    payload: AttendanceDayInput,
    db: Session = Depends(get_db),
):
    get_point(point_id, db)
    return replace_day(db, point_id, day, payload)


@router.get(
    "/points/{point_id}/attendance/days",
    response_model=AttendanceDaysPage,
    tags=["Посещаемость"],
)
def attendance_days(
    point_id: int,
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    day: date | None = Query(default=None),
    db: Session = Depends(get_db),
):
    get_point(point_id, db)
    return list_days(db, point_id, limit, offset, day)


@router.delete(
    "/points/{point_id}/attendance/days/{day}",
    response_model=DeleteResponse,
    tags=["Посещаемость"],
)
def remove_attendance_day(point_id: int, day: date, db: Session = Depends(get_db)):
    get_point(point_id, db)
    return delete_day(db, point_id, day)


@router.delete(
    "/points/{point_id}/attendance",
    response_model=DeleteResponse,
    tags=["Посещаемость"],
)
def reset_attendance(
    point_id: int,
    confirm: bool = Query(...),
    db: Session = Depends(get_db),
):
    get_point(point_id, db)
    if not confirm:
        raise HTTPException(
            422,
            detail={
                "code": "confirmation_required",
                "message": "Для удаления всех данных передайте confirm=true.",
            },
        )
    return delete_all(db, point_id)


@router.post(
    "/points/{point_id}/attendance/demo",
    response_model=DemoAttendanceResponse,
    tags=["Посещаемость"],
)
def generate_demo_attendance(point_id: int, db: Session = Depends(get_db)):
    return create_demo(db, get_point(point_id, db))


@router.post(
    "/points/{point_id}/forecasts", response_model=list[ForecastRead], tags=["Прогноз"]
)
def run_forecast(
    point_id: int, payload: ForecastRequest, db: Session = Depends(get_db)
):
    point = get_point(point_id, db)
    try:
        result = create_forecast(
            db,
            point,
            payload.start_date,
            payload.horizon_days,
            payload.model_type,
            payload.day_overrides,
        )
    except ValueError as exc:
        raise HTTPException(
            422, detail={"code": "insufficient_history", "message": str(exc)}
        ) from exc
    logger.info(
        "Прогноз построен: point_id=%s model=%s rows=%s",
        point_id,
        payload.model_type,
        len(result),
    )
    return result


@router.get(
    "/points/{point_id}/forecasts", response_model=list[ForecastRead], tags=["Прогноз"]
)
def list_forecasts(
    point_id: int,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    model_type: ModelType | None = None,
    db: Session = Depends(get_db),
):
    get_point(point_id, db)
    check_period(date_from, date_to)
    query = select(ForecastRecord).where(ForecastRecord.point_id == point_id)
    if date_from:
        query = query.where(ForecastRecord.forecast_for >= date_from)
    if date_to:
        query = query.where(ForecastRecord.forecast_for <= date_to)
    if model_type:
        query = query.where(ForecastRecord.model_type == model_type)
    return db.scalars(query.order_by(ForecastRecord.forecast_for)).all()


@router.post(
    "/points/{point_id}/evaluation",
    response_model=EvaluationResponse,
    tags=["Аналитика"],
)
def evaluate(point_id: int, payload: EvaluationRequest, db: Session = Depends(get_db)):
    point = get_point(point_id, db)
    try:
        run, details = evaluate_model(db, point, payload.model_type)
    except ValueError as exc:
        raise HTTPException(
            422, detail={"code": "insufficient_history", "message": str(exc)}
        ) from exc
    return build_evaluation_response(run, details)


@router.get(
    "/points/{point_id}/analytics/summary",
    response_model=AnalyticsSummary,
    tags=["Аналитика"],
)
def analytics_summary(point_id: int, db: Session = Depends(get_db)):
    get_point(point_id, db)
    return summary(db, point_id)


@router.get(
    "/points/{point_id}/analytics/heatmap",
    response_model=list[HeatmapCell],
    tags=["Аналитика"],
)
def heatmap(
    point_id: int,
    hour_from: int | None = Query(default=None, ge=0, le=23),
    hour_to: int | None = Query(default=None, ge=0, le=23),
    db: Session = Depends(get_db),
):
    get_point(point_id, db)
    if hour_from is not None and hour_to is not None and hour_to < hour_from:
        raise HTTPException(
            422,
            detail={
                "code": "invalid_hour_range",
                "message": "Конечный час раньше начального.",
            },
        )
    return build_heatmap(db, point_id, hour_from, hour_to)


@router.get(
    "/points/{point_id}/analytics/insights",
    response_model=AnalyticsInsights,
    tags=["Аналитика"],
)
def analytics_insights(point_id: int, db: Session = Depends(get_db)):
    get_point(point_id, db)
    return insights(db, point_id)


@router.get(
    "/points/{point_id}/dashboard",
    response_model=DashboardResponse,
    tags=["Аналитика"],
)
def dashboard(
    point_id: int,
    requested_date: date | None = Query(default=None, alias="date"),
    db: Session = Depends(get_db),
):
    return build_dashboard(db, get_point(point_id, db), requested_date)


@router.get(
    "/points/{point_id}/staffing/recommendations",
    response_model=list[StaffingRecommendation],
    tags=["Персонал"],
)
def staffing(
    point_id: int,
    date_from: date,
    date_to: date,
    model_type: ModelType = "calendar_adjusted",
    active_only: bool = True,
    db: Session = Depends(get_db),
):
    point = get_point(point_id, db)
    try:
        return recommendations(db, point, date_from, date_to, model_type, active_only)
    except ValueError as exc:
        raise HTTPException(
            422,
            detail={"code": "invalid_period", "message": str(exc)},
        ) from exc


@router.get(
    "/points/{point_id}/staffing/day-plan",
    response_model=StaffingDayPlan,
    tags=["Персонал"],
)
def staffing_day_plan(
    point_id: int,
    plan_date: date = Query(alias="date"),
    model_type: ModelType = "calendar_adjusted",
    db: Session = Depends(get_db),
):
    point = get_point(point_id, db)
    try:
        return day_plan(db, point, plan_date, model_type)
    except ValueError as exc:
        raise HTTPException(
            404,
            detail={"code": "forecast_not_found", "message": str(exc)},
        ) from exc
