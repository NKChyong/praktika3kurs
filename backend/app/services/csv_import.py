from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import date, datetime

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AttendanceDayContext, AttendanceRecord, ImportBatch
from app.services.derived_data import invalidate_derived_data

TIMESTAMP_ALIASES = {"timestamp", "datetime", "date_time", "дата", "время"}
VISITORS_ALIASES = {"visitors", "attendance", "count", "customers", "посетители"}
WEATHER_ALIASES = {"weather", "погода"}
DAY_TYPE_ALIASES = {"day_type", "daytype", "тип_дня"}
WEATHER_VALUES = {
    "normal": "normal",
    "обычно": "normal",
    "обычная": "normal",
    "rain": "rain",
    "дождь": "rain",
    "hot": "hot",
    "жара": "hot",
}
DAY_TYPE_VALUES = {
    "auto": "auto",
    "авто": "auto",
    "weekday": "weekday",
    "рабочий": "weekday",
    "будний": "weekday",
    "weekend": "weekend",
    "выходной": "weekend",
    "event": "event",
    "событие": "event",
}


class CsvImportError(ValueError):
    def __init__(
        self, message: str, *, code: str = "invalid_csv", batch_id: int | None = None
    ):
        super().__init__(message)
        self.code = code
        self.batch_id = batch_id


@dataclass
class ParsedCsv:
    rows: list[dict[str, object]]
    day_contexts: dict[date, dict[str, str]]
    total_rows: int
    accepted_rows: int
    rejected_rows: int
    errors: list[str]
    date_from: datetime | None
    date_to: datetime | None


def _decode(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1251"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise CsvImportError("Не удалось определить кодировку файла.")


def _normalize_column(value: object) -> str:
    return str(value).strip().lower().replace(" ", "_")


def _optional_value(
    row: pd.Series,
    column: str | None,
    values: dict[str, str],
    default: str,
) -> str | None:
    if column is None or pd.isna(row[column]) or not str(row[column]).strip():
        return default
    return values.get(str(row[column]).strip().lower())


def parse_csv(content: bytes) -> ParsedCsv:
    text = _decode(content)
    first_line = text.splitlines()[0] if text.splitlines() else ""
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    try:
        frame = pd.read_csv(io.StringIO(text), sep=delimiter, dtype=str)
    except (pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise CsvImportError("Не удалось прочитать структуру CSV.") from exc
    frame.columns = [_normalize_column(column) for column in frame.columns]
    timestamp_column = next((c for c in frame.columns if c in TIMESTAMP_ALIASES), None)
    visitors_column = next((c for c in frame.columns if c in VISITORS_ALIASES), None)
    weather_column = next((c for c in frame.columns if c in WEATHER_ALIASES), None)
    day_type_column = next((c for c in frame.columns if c in DAY_TYPE_ALIASES), None)
    has_context_columns = weather_column is not None or day_type_column is not None
    if timestamp_column is None:
        raise CsvImportError("В файле отсутствует столбец timestamp.")
    if visitors_column is None:
        raise CsvImportError("В файле отсутствует столбец visitors.")

    accepted: list[tuple[datetime, int]] = []
    day_contexts: dict[date, dict[str, str]] = {}
    errors: list[str] = []
    for index, row in frame.iterrows():
        row_number = int(index) + 2
        timestamp = pd.to_datetime(row[timestamp_column], errors="coerce")
        numeric = pd.to_numeric(row[visitors_column], errors="coerce")
        weather = _optional_value(row, weather_column, WEATHER_VALUES, "normal")
        day_type = _optional_value(row, day_type_column, DAY_TYPE_VALUES, "auto")
        reason = None
        if pd.isna(timestamp):
            reason = "некорректная дата"
        elif pd.isna(numeric):
            reason = "посещаемость не является числом"
        elif float(numeric) < 0:
            reason = "отрицательная посещаемость"
        elif not float(numeric).is_integer():
            reason = "посещаемость должна быть целым числом"
        elif weather is None:
            reason = "неизвестная погода"
        elif day_type is None:
            reason = "неизвестный тип дня"
        if reason:
            if len(errors) < 20:
                errors.append(f"Строка {row_number}: {reason}.")
            continue
        hour = timestamp.to_pydatetime().replace(
            minute=0, second=0, microsecond=0, tzinfo=None
        )
        if has_context_columns:
            context = {"day_type": day_type, "weather": weather}
            existing_context = day_contexts.get(hour.date())
            if existing_context is not None and existing_context != context:
                if len(errors) < 20:
                    errors.append(
                        f"Строка {row_number}: контекст отличается от других "
                        "строк этого дня."
                    )
                continue
            day_contexts[hour.date()] = context
        accepted.append((hour, int(numeric)))

    aggregated: dict[datetime, int] = {}
    for hour, visitors in accepted:
        aggregated[hour] = aggregated.get(hour, 0) + visitors
    rows = [
        {"hour_start": hour, "visitors": visitors}
        for hour, visitors in sorted(aggregated.items())
    ]
    dates = list(aggregated)
    return ParsedCsv(
        rows=rows,
        day_contexts=day_contexts,
        total_rows=len(frame),
        accepted_rows=len(accepted),
        rejected_rows=len(frame) - len(accepted),
        errors=errors,
        date_from=min(dates) if dates else None,
        date_to=max(dates) if dates else None,
    )


def import_csv(
    db: Session, point_id: int, filename: str, content: bytes
) -> tuple[ImportBatch, ParsedCsv]:
    parsed = parse_csv(content)
    if not parsed.rows:
        batch = ImportBatch(
            point_id=point_id,
            filename=filename,
            status="failed",
            total_rows=parsed.total_rows,
            accepted_rows=0,
            rejected_rows=parsed.rejected_rows,
            aggregated_rows=0,
            error_message="; ".join(parsed.errors) or "В файле нет корректных строк.",
        )
        db.add(batch)
        db.commit()
        db.refresh(batch)
        raise CsvImportError(
            "Все строки файла отклонены; данные не импортированы.",
            code="all_rows_invalid",
            batch_id=batch.id,
        )
    try:
        batch = ImportBatch(
            point_id=point_id,
            filename=filename,
            status="completed",
            total_rows=parsed.total_rows,
            accepted_rows=parsed.accepted_rows,
            rejected_rows=parsed.rejected_rows,
            aggregated_rows=len(parsed.rows),
            error_message="; ".join(parsed.errors) or None,
        )
        db.add(batch)
        db.flush()
        for row in parsed.rows:
            existing = db.scalar(
                select(AttendanceRecord).where(
                    AttendanceRecord.point_id == point_id,
                    AttendanceRecord.hour_start == row["hour_start"],
                )
            )
            if existing:
                existing.visitors = int(row["visitors"])
                existing.import_batch_id = batch.id
            else:
                db.add(
                    AttendanceRecord(point_id=point_id, import_batch_id=batch.id, **row)
                )
        for day, values in parsed.day_contexts.items():
            context = db.scalar(
                select(AttendanceDayContext).where(
                    AttendanceDayContext.point_id == point_id,
                    AttendanceDayContext.day_date == day,
                )
            )
            if context is None:
                context = AttendanceDayContext(point_id=point_id, day_date=day)
                db.add(context)
            context.day_type = values["day_type"]
            context.weather = values["weather"]
            context.source = "csv"
        invalidate_derived_data(db, point_id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(batch)
    return batch, parsed
