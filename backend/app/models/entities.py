from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("login", name="uq_users_login"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    login: Mapped[str] = mapped_column(String(50), index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)

    points: Mapped[list[BusinessPoint]] = relationship(back_populates="owner")
    sessions: Mapped[list[AuthSession]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_auth_sessions_token_hash"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    user: Mapped[User] = relationship(back_populates="sessions")


class BusinessPoint(Base):
    __tablename__ = "business_points"
    __table_args__ = (
        CheckConstraint(
            "rain_coefficient BETWEEN 0.5 AND 2.0",
            name="ck_business_points_rain_coefficient",
        ),
        CheckConstraint(
            "hot_coefficient BETWEEN 0.5 AND 2.0",
            name="ck_business_points_hot_coefficient",
        ),
        CheckConstraint(
            "event_coefficient BETWEEN 0.5 AND 2.0",
            name="ck_business_points_event_coefficient",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    timezone: Mapped[str] = mapped_column(String(100), default="Europe/Moscow")
    visitors_per_employee: Mapped[float] = mapped_column(Float, default=15)
    minimum_staff: Mapped[int] = mapped_column(Integer, default=1)
    rain_coefficient: Mapped[float] = mapped_column(Float, default=0.85)
    hot_coefficient: Mapped[float] = mapped_column(Float, default=1.05)
    event_coefficient: Mapped[float] = mapped_column(Float, default=1.25)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)

    attendance: Mapped[list[AttendanceRecord]] = relationship(
        cascade="all, delete-orphan"
    )
    day_contexts: Mapped[list[AttendanceDayContext]] = relationship(
        cascade="all, delete-orphan"
    )
    owner: Mapped[User] = relationship(back_populates="points")


class ImportBatch(Base):
    __tablename__ = "import_batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    point_id: Mapped[int] = mapped_column(ForeignKey("business_points.id"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(30))
    total_rows: Mapped[int] = mapped_column(default=0)
    accepted_rows: Mapped[int] = mapped_column(default=0)
    rejected_rows: Mapped[int] = mapped_column(default=0)
    aggregated_rows: Mapped[int] = mapped_column(default=0)
    error_message: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AttendanceRecord(Base):
    __tablename__ = "attendance_records"
    __table_args__ = (
        UniqueConstraint("point_id", "hour_start", name="uq_attendance_point_hour"),
        Index("ix_attendance_point_hour", "point_id", "hour_start"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    point_id: Mapped[int] = mapped_column(ForeignKey("business_points.id"), index=True)
    hour_start: Mapped[datetime] = mapped_column(DateTime, index=True)
    visitors: Mapped[int] = mapped_column(Integer)
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class AttendanceDayContext(Base):
    __tablename__ = "attendance_day_contexts"
    __table_args__ = (
        UniqueConstraint("point_id", "day_date", name="uq_attendance_day_context"),
        CheckConstraint(
            "day_type IN ('auto', 'weekday', 'weekend', 'event')",
            name="ck_attendance_day_context_day_type",
        ),
        CheckConstraint(
            "weather IN ('normal', 'rain', 'hot')",
            name="ck_attendance_day_context_weather",
        ),
        CheckConstraint(
            "source IN ('csv', 'manual', 'demo', 'forecast')",
            name="ck_attendance_day_context_source",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    point_id: Mapped[int] = mapped_column(ForeignKey("business_points.id"), index=True)
    day_date: Mapped[date] = mapped_column(Date, index=True)
    day_type: Mapped[str] = mapped_column(String(20), default="auto")
    weather: Mapped[str] = mapped_column(String(20), default="normal")
    source: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class ForecastRecord(Base):
    __tablename__ = "forecast_records"
    __table_args__ = (
        UniqueConstraint(
            "point_id",
            "forecast_for",
            "model_type",
            name="uq_forecast_point_time_model",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    point_id: Mapped[int] = mapped_column(ForeignKey("business_points.id"), index=True)
    forecast_for: Mapped[datetime] = mapped_column(DateTime, index=True)
    predicted_visitors: Mapped[float] = mapped_column(Float)
    model_type: Mapped[str] = mapped_column(String(30))
    base_value: Mapped[float] = mapped_column(Float)
    month_coefficient: Mapped[float] = mapped_column(Float, default=1)
    trend_coefficient: Mapped[float] = mapped_column(Float, default=1)
    holiday_coefficient: Mapped[float] = mapped_column(Float, default=1)
    weekend_coefficient: Mapped[float] = mapped_column(Float, default=1)
    weather_coefficient: Mapped[float] = mapped_column(Float, default=1)
    event_coefficient: Mapped[float] = mapped_column(Float, default=1)
    is_weekend: Mapped[bool] = mapped_column(Boolean)
    is_holiday: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    point_id: Mapped[int] = mapped_column(ForeignKey("business_points.id"), index=True)
    model_type: Mapped[str] = mapped_column(String(30))
    train_start: Mapped[datetime] = mapped_column(DateTime)
    train_end: Mapped[datetime] = mapped_column(DateTime)
    test_start: Mapped[datetime] = mapped_column(DateTime)
    test_end: Mapped[datetime] = mapped_column(DateTime)
    mape: Mapped[float | None] = mapped_column(Float, nullable=True)
    mae: Mapped[float] = mapped_column(Float)
    rmse: Mapped[float] = mapped_column(Float)
    evaluated_rows: Mapped[int] = mapped_column(Integer)
    excluded_zero_rows: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
