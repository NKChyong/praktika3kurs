from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal

from app.core.config import get_default_timezone
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ModelType = Literal["baseline", "calendar_adjusted"]
DayType = Literal["auto", "weekday", "weekend", "event"]
WeatherType = Literal["normal", "rain", "hot"]


class AuthCredentials(BaseModel):
    login: str = Field(min_length=3, max_length=50, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    password: str = Field(min_length=8, max_length=128)

    @field_validator("login")
    @classmethod
    def normalize_login(cls, value: str) -> str:
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{2,49}", value) is None:
            raise ValueError("Логин содержит недопустимые символы.")
        return value.lower()


class UserRead(BaseModel):
    id: int
    login: str
    is_active: bool
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class PointCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    timezone: str = Field(default_factory=get_default_timezone)
    visitors_per_employee: float = Field(default=15, gt=0)
    minimum_staff: int = Field(default=1, ge=0)
    rain_coefficient: float = Field(default=0.85, ge=0.5, le=2)
    hot_coefficient: float = Field(default=1.05, ge=0.5, le=2)
    event_coefficient: float = Field(default=1.25, ge=0.5, le=2)


class PointUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    timezone: str | None = None
    visitors_per_employee: float | None = Field(default=None, gt=0)
    minimum_staff: int | None = Field(default=None, ge=0)
    rain_coefficient: float | None = Field(default=None, ge=0.5, le=2)
    hot_coefficient: float | None = Field(default=None, ge=0.5, le=2)
    event_coefficient: float | None = Field(default=None, ge=0.5, le=2)

    @model_validator(mode="before")
    @classmethod
    def reject_explicit_nulls(cls, value: object) -> object:
        if isinstance(value, dict):
            null_fields = [
                field
                for field in cls.model_fields
                if field in value and value[field] is None
            ]
            if null_fields:
                raise ValueError(f"Поля не могут быть null: {', '.join(null_fields)}.")
        return value


class PointRead(PointCreate):
    id: int
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


class AttendanceRead(BaseModel):
    id: int
    hour_start: datetime
    visitors: int
    model_config = ConfigDict(from_attributes=True)


class PreviewRow(BaseModel):
    hour_start: datetime
    visitors: int


class ImportResponse(BaseModel):
    batch_id: int
    status: str
    filename: str
    total_rows: int
    accepted_rows: int
    rejected_rows: int
    aggregated_rows: int
    date_from: datetime | None
    date_to: datetime | None
    errors: list[str]
    preview: list[PreviewRow]


class DayOverride(BaseModel):
    date: date
    day_type: DayType = "auto"
    weather: WeatherType = "normal"


class ForecastRequest(BaseModel):
    start_date: date
    horizon_days: int = Field(default=7, ge=1, le=30)
    model_type: ModelType = "calendar_adjusted"
    day_overrides: list[DayOverride] | None = None

    @model_validator(mode="after")
    def validate_overrides(self):
        overrides = self.day_overrides or []
        dates = [item.date for item in overrides]
        if len(set(dates)) != len(dates):
            raise ValueError("Дата в day_overrides не должна повторяться.")
        end_date = self.start_date.fromordinal(
            self.start_date.toordinal() + self.horizon_days
        )
        if any(
            item.date < self.start_date or item.date >= end_date for item in overrides
        ):
            raise ValueError("Дата override должна входить в горизонт прогноза.")
        return self


class ForecastRead(BaseModel):
    id: int
    forecast_for: datetime
    predicted_visitors: float
    model_type: str
    base_value: float
    month_coefficient: float
    trend_coefficient: float
    holiday_coefficient: float
    weekend_coefficient: float
    weather_coefficient: float
    event_coefficient: float
    is_weekend: bool
    is_holiday: bool
    model_config = ConfigDict(from_attributes=True)


class EvaluationRequest(BaseModel):
    model_type: ModelType = "calendar_adjusted"


class EvaluationDetail(BaseModel):
    hour_start: datetime
    actual: float
    predicted: float
    absolute_error: float


class HourError(BaseModel):
    hour: int
    mae: float


class EvaluationResponse(BaseModel):
    id: int
    model_type: str
    mape: float | None
    mae: float
    rmse: float
    evaluated_rows: int
    excluded_zero_rows: int
    mape_coverage_percent: float
    train_start: datetime
    train_end: datetime
    test_start: datetime
    test_end: datetime
    details: list[EvaluationDetail]
    largest_errors: list[EvaluationDetail]
    errors_by_hour: list[HourError]


class AnalyticsSummary(BaseModel):
    total_records: int
    total_visitors: int
    average_visitors: float | None
    maximum_visitors: int | None
    busiest_day: str | None
    busiest_hour: int | None
    date_from: datetime | None
    date_to: datetime | None
    latest_mape: float | None


class HeatmapCell(BaseModel):
    day_of_week: int
    hour: int
    average_visitors: float


class AttendanceHourInput(BaseModel):
    hour: int = Field(ge=9, le=21)
    visitors: int = Field(ge=0)


class AttendanceHourRead(BaseModel):
    hour: int = Field(ge=0, le=23)
    visitors: int = Field(ge=0)


class AttendanceDayInput(BaseModel):
    day_type: DayType = "auto"
    weather: WeatherType = "normal"
    hours: list[AttendanceHourInput]

    @model_validator(mode="after")
    def complete_working_day(self):
        hours = [row.hour for row in self.hours]
        if len(hours) != 13 or set(hours) != set(range(9, 22)):
            raise ValueError(
                "Нужно передать каждый час с 09:00 до 21:00 ровно один раз."
            )
        return self


class AttendanceDayContextRead(BaseModel):
    day_type: DayType
    weather: WeatherType
    source: Literal["csv", "manual", "demo", "forecast"]


class AttendanceDayRead(BaseModel):
    date: date
    day_of_week: int
    total: int
    peak: int
    context: AttendanceDayContextRead
    hours: list[AttendanceHourRead]


class AttendanceDaysPage(BaseModel):
    items: list[AttendanceDayRead]
    total: int
    limit: int
    offset: int


class DemoAttendanceResponse(BaseModel):
    batch_id: int
    days_created: int
    records_created: int
    date_from: date
    date_to: date
    total_visitors: int


class DeleteResponse(BaseModel):
    deleted_records: int
    deleted_contexts: int


class DashboardResponse(BaseModel):
    model_config = ConfigDict(extra="allow")


class AnalyticsInsights(BaseModel):
    model_config = ConfigDict(extra="allow")


class StaffingDayPlan(BaseModel):
    model_config = ConfigDict(extra="allow")


class StaffingRecommendation(BaseModel):
    forecast_for: datetime
    predicted_visitors: float
    is_active: bool
    load_category: Literal["low", "normal", "high", "critical"]
    recommended_staff: int


class HealthResponse(BaseModel):
    status: Literal["ok"]


class ErrorBody(BaseModel):
    code: str
    message: str
    details: object | None = None
