from datetime import date, datetime, timedelta

import pandas as pd
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.auth import password_hasher
from app.models import AttendanceRecord, BusinessPoint, ImportBatch, User
from app.services.csv_import import CsvImportError, import_csv, parse_csv
from app.services.evaluation import evaluate_model
from app.services.feature_engineering import calendar_features
from app.services.forecasting import (
    active_hours,
    add_calendar_flags,
    baseline_components,
    calendar_adjusted_components,
    history_frame,
)
from scripts.generate_demo_data import generate


def add_history(db: Session, point: BusinessPoint, count: int, start: datetime, value=10):
    batch = ImportBatch(point_id=point.id, filename="test.csv", status="completed")
    db.add(batch)
    db.flush()
    for index in range(count):
        visitors = value(index) if callable(value) else value
        db.add(
            AttendanceRecord(
                point_id=point.id,
                import_batch_id=batch.id,
                hour_start=start + timedelta(hours=index),
                visitors=visitors,
            )
        )
    db.commit()


def make_point(db: Session) -> BusinessPoint:
    owner = db.scalar(select(User))
    if owner is None:
        owner = User(
            login="service-test",
            password_hash=password_hasher.hash("strong-password"),
        )
        db.add(owner)
        db.flush()
    point = BusinessPoint(name="Тест", owner_id=owner.id)
    db.add(point)
    db.commit()
    db.refresh(point)
    return point


def test_valid_csv():
    parsed = parse_csv(b"timestamp,visitors\n2026-01-01 08:15:00,10\n")
    assert parsed.accepted_rows == 1
    assert parsed.rows[0]["hour_start"].minute == 0


def test_semicolon_csv():
    parsed = parse_csv(b"timestamp;visitors\n2026-01-01 08:00:00;7\n")
    assert parsed.rows[0]["visitors"] == 7


def test_russian_columns_cp1251():
    content = "Дата;Посетители\n2026-01-01 08:00:00;9\n".encode("cp1251")
    assert parse_csv(content).accepted_rows == 1


def test_optional_weather_and_day_type_columns():
    parsed = parse_csv(
        (
            "timestamp,visitors,weather,day_type\n"
            "2026-01-01 08:00:00,9,rain,event\n"
        ).encode()
    )
    assert parsed.accepted_rows == 1
    assert parsed.day_contexts == {
        date(2026, 1, 1): {"weather": "rain", "day_type": "event"}
    }


def test_russian_weather_and_day_type_values():
    parsed = parse_csv(
        (
            "Дата;Посетители;Погода;Тип дня\n"
            "2026-01-01 08:00:00;9;Дождь;Выходной\n"
        ).encode("cp1251")
    )
    assert parsed.day_contexts[date(2026, 1, 1)] == {
        "weather": "rain",
        "day_type": "weekend",
    }


def test_invalid_optional_context_is_rejected():
    parsed = parse_csv(
        b"timestamp,visitors,weather,day_type\n2026-01-01,9,snow,weekday\n"
    )
    assert parsed.rejected_rows == 1
    assert "погода" in parsed.errors[0]


def test_invalid_date_is_rejected():
    parsed = parse_csv(b"timestamp,visitors\nbad,3\n")
    assert parsed.rejected_rows == 1
    assert "дата" in parsed.errors[0]


def test_negative_visitors_is_rejected():
    parsed = parse_csv(b"timestamp,visitors\n2026-01-01,-1\n")
    assert parsed.rejected_rows == 1


def test_duplicate_hour_is_aggregated():
    parsed = parse_csv(
        b"timestamp,visitors\n2026-01-01 08:10:00,2\n2026-01-01 08:50:00,3\n"
    )
    assert len(parsed.rows) == 1
    assert parsed.rows[0]["visitors"] == 5


def test_upsert_replaces_old_hour(db):
    point = make_point(db)
    import_csv(db, point.id, "one.csv", b"timestamp,visitors\n2026-01-01 08:00:00,2\n")
    import_csv(db, point.id, "two.csv", b"timestamp,visitors\n2026-01-01 08:00:00,9\n")
    rows = db.scalars(select(AttendanceRecord)).all()
    assert len(rows) == 1
    assert rows[0].visitors == 9


def test_missing_column_has_russian_error():
    with pytest.raises(CsvImportError, match="visitors"):
        parse_csv(b"timestamp,value\n2026-01-01,2\n")


def test_baseline_slot_and_fallback():
    frame = pd.DataFrame(
        [
            {"hour_start": pd.Timestamp("2026-01-05 08:00"), "visitors": 10},
            {"hour_start": pd.Timestamp("2026-01-06 09:00"), "visitors": 30},
        ]
    )
    frame["date"] = frame.hour_start.dt.date
    frame["hour"] = frame.hour_start.dt.hour
    frame["day_of_week"] = frame.hour_start.dt.dayofweek
    assert baseline_components(frame, datetime(2026, 1, 12, 8))["predicted_visitors"] == 10
    assert baseline_components(frame, datetime(2026, 1, 7, 9))["predicted_visitors"] == 30
    assert baseline_components(frame, datetime(2026, 1, 7, 11))["predicted_visitors"] == 20


def test_calendar_adjusted_short_history():
    rows = [
        {"hour_start": pd.Timestamp("2026-01-05 08:00") + pd.Timedelta(days=i * 7), "visitors": 10 + i}
        for i in range(2)
    ]
    frame = add_calendar_flags(history_frame(type("R", (), row)() for row in rows), "Europe/Moscow")
    result = calendar_adjusted_components(frame, datetime(2026, 2, 2, 8), "Europe/Moscow")
    assert result["predicted_visitors"] >= 0
    assert result["month_coefficient"] == 1


def test_coefficients_are_limited():
    rows = []
    start = datetime(2025, 1, 1)
    for index in range(42 * 24):
        moment = start + timedelta(hours=index)
        visitors = 10 if index < 28 * 24 else 100
        rows.append(type("R", (), {"hour_start": moment, "visitors": visitors})())
    frame = add_calendar_flags(history_frame(rows), "Europe/Moscow")
    result = calendar_adjusted_components(frame, datetime(2026, 1, 1, 8), "Europe/Moscow")
    assert result["month_coefficient"] <= 1.25
    assert result["trend_coefficient"] == 1.2
    assert 0.7 <= result["weekend_coefficient"] <= 1.3


def test_evaluation_has_no_future_leakage(db, monkeypatch):
    point = make_point(db)
    add_history(db, point, 120, datetime(2026, 1, 1), 10)
    seen = []

    def fake_calculate(frame, target, model_type, timezone):
        seen.append((frame["hour_start"].max().to_pydatetime(), target))
        return {"predicted_visitors": 10}

    monkeypatch.setattr("app.services.evaluation.calculate_one", fake_calculate)
    evaluate_model(db, point, "baseline")
    assert all(train_end < target for train_end, target in seen)


def test_mape_excludes_zero_actuals(db):
    point = make_point(db)
    add_history(db, point, 120, datetime(2026, 1, 1), lambda i: 0 if i >= 96 else 10)
    run, _ = evaluate_model(db, point, "baseline")
    assert run.excluded_zero_rows == 24
    assert run.mape is None


def test_active_hours_threshold():
    rows = []
    for day in range(20):
        rows.append(type("R", (), {"hour_start": datetime(2026, 1, 1) + timedelta(days=day, hours=8), "visitors": 3})())
        rows.append(type("R", (), {"hour_start": datetime(2026, 1, 1) + timedelta(days=day, hours=2), "visitors": 1 if day == 0 else 0})())
    frame = history_frame(rows)
    assert 8 in active_hours(frame)
    assert 2 not in active_hours(frame)


def test_active_hours_use_days_where_hour_was_observed():
    rows = [
        type(
            "R",
            (),
            {
                "hour_start": datetime(2026, 1, 1) + timedelta(days=day, hours=8),
                "visitors": 3,
            },
        )()
        for day in range(10)
    ]
    rows.extend(
        type(
            "R",
            (),
            {
                "hour_start": datetime(2026, 1, 1) + timedelta(days=day, hours=12),
                "visitors": 5,
            },
        )()
        for day in range(100)
    )
    assert 8 in active_hours(history_frame(rows))


def test_demo_generator_is_deterministic_and_has_expected_active_hours(tmp_path):
    first_demo, first_invalid = generate(tmp_path / "first")
    second_demo, second_invalid = generate(tmp_path / "second")
    assert first_demo.read_bytes() == second_demo.read_bytes()
    assert first_invalid.read_bytes() == second_invalid.read_bytes()

    raw = pd.read_csv(first_demo, parse_dates=["timestamp"])
    raw_hours = raw["timestamp"].dt.floor("h")
    assert raw["timestamp"].dt.date.nunique() == 120
    assert raw["timestamp"].dt.date.min().isoformat() == "2026-01-01"
    assert raw["timestamp"].dt.date.max().isoformat() == "2026-04-30"
    assert raw_hours.nunique() < 120 * 24
    assert raw_hours.duplicated().any()

    parsed = parse_csv(first_demo.read_bytes())
    frame = history_frame(type("R", (), row)() for row in parsed.rows)
    assert active_hours(frame) == set(range(8, 23))

    night = frame[~frame["hour"].between(8, 22)]
    positive_days = night[night["visitors"] > 0].groupby("hour")["date"].nunique()
    assert all(positive_days.get(hour, 0) < 12 for hour in (*range(8), 23))
    assert night["visitors"].max() == 1


def test_calendar_features():
    features = calendar_features(datetime(2026, 1, 1, 8), "Europe/Moscow")
    assert features["day_of_week"] == 3
    assert features["is_holiday"] is True
    assert features["month_name"] == "Январь"


def test_create_point_api(client):
    response = client.post("/api/v1/points", json={"name": "Кофейня"})
    assert response.status_code == 201
    assert response.json()["visitors_per_employee"] == 15


def test_upload_csv_api(client):
    point_id = client.post("/api/v1/points", json={"name": "Кофейня"}).json()["id"]
    response = client.post(
        f"/api/v1/points/{point_id}/attendance/upload",
        files={"file": ("data.csv", b"timestamp,visitors\n2026-01-01 08:00:00,5\n", "text/csv")},
    )
    assert response.status_code == 200
    assert response.json()["aggregated_rows"] == 1


def test_forecast_api(client, db):
    point_id = client.post("/api/v1/points", json={"name": "Кофейня"}).json()["id"]
    point = db.get(BusinessPoint, point_id)
    add_history(db, point, 7 * 24, datetime(2026, 1, 1), 10)
    response = client.post(
        f"/api/v1/points/{point_id}/forecasts",
        json={"start_date": "2026-01-08", "horizon_days": 1, "model_type": "calendar_adjusted"},
    )
    assert response.status_code == 200
    assert len(response.json()) == 24


def test_forecast_contains_only_hours_observed_in_history(client, db):
    point_id = client.post("/api/v1/points", json={"name": "Кофейня"}).json()["id"]
    point = db.get(BusinessPoint, point_id)
    batch = ImportBatch(point_id=point.id, filename="working-hours.csv", status="completed")
    db.add(batch)
    db.flush()
    for day in range(7):
        for hour in range(9, 22):
            db.add(
                AttendanceRecord(
                    point_id=point.id,
                    import_batch_id=batch.id,
                    hour_start=datetime(2026, 1, 1) + timedelta(days=day, hours=hour),
                    visitors=10,
                )
            )
    db.commit()

    response = client.post(
        f"/api/v1/points/{point_id}/forecasts",
        json={"start_date": "2026-01-08", "horizon_days": 2, "model_type": "calendar_adjusted"},
    )

    assert response.status_code == 200
    rows = response.json()
    assert len(rows) == 2 * 13
    assert {datetime.fromisoformat(row["forecast_for"]).hour for row in rows} == set(
        range(9, 22)
    )


def test_staffing_api(client, db):
    point_id = client.post(
        "/api/v1/points", json={"name": "Кофейня", "visitors_per_employee": 10, "minimum_staff": 2}
    ).json()["id"]
    point = db.get(BusinessPoint, point_id)
    add_history(db, point, 7 * 24, datetime(2026, 1, 1), 20)
    client.post(
        f"/api/v1/points/{point_id}/forecasts",
        json={"start_date": "2026-01-08", "horizon_days": 1, "model_type": "baseline"},
    )
    response = client.get(
        f"/api/v1/points/{point_id}/staffing/recommendations",
        params={
            "date_from": "2026-01-08",
            "date_to": "2026-01-08",
            "model_type": "baseline",
        },
    )
    assert response.status_code == 200
    assert response.json()[0]["recommended_staff"] == 2


def test_structured_validation_error(client):
    response = client.post("/api/v1/points", json={"name": "", "visitors_per_employee": 0})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
