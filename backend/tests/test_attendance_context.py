from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from app.api.routes.auth import password_hasher
from app.models import (
    AttendanceDayContext,
    AttendanceRecord,
    BusinessPoint,
    EvaluationRun,
    ForecastRecord,
    ImportBatch,
    User,
)
from app.schemas.api import AttendanceDayInput
from app.services.attendance_days import replace_day
from app.services.csv_import import import_csv
from sqlalchemy import func, select


def create_point(client, **extra) -> int:
    response = client.post("/api/v1/points", json={"name": "Кофейня", **extra})
    assert response.status_code == 201
    return response.json()["id"]


def create_service_point(db) -> BusinessPoint:
    owner = User(
        login="service-test",
        password_hash=password_hasher.hash("strong-password"),
    )
    db.add(owner)
    db.flush()
    point = BusinessPoint(name="Точка", owner_id=owner.id)
    db.add(point)
    db.commit()
    return point


def hours(value: int = 10, peak_hour: int | None = None) -> list[dict[str, int]]:
    return [
        {"hour": hour, "visitors": value * 2 if hour == peak_hour else value}
        for hour in range(9, 22)
    ]


def put_day(client, point_id: int, day: str, **extra):
    return client.put(
        f"/api/v1/points/{point_id}/attendance/days/{day}",
        json={"day_type": "auto", "weather": "normal", "hours": hours(), **extra},
    )


def add_dummy_derived(db, point_id: int) -> None:
    db.add(
        ForecastRecord(
            point_id=point_id,
            forecast_for=datetime(2026, 12, 1, 12),
            predicted_visitors=10,
            model_type="baseline",
            base_value=10,
            month_coefficient=1,
            trend_coefficient=1,
            holiday_coefficient=1,
            weekend_coefficient=1,
            weather_coefficient=1,
            event_coefficient=1,
            is_weekend=False,
            is_holiday=False,
        )
    )
    db.add(
        EvaluationRun(
            point_id=point_id,
            model_type="baseline",
            train_start=datetime(2026, 1, 1),
            train_end=datetime(2026, 2, 1),
            test_start=datetime(2026, 2, 2),
            test_end=datetime(2026, 2, 3),
            mape=10,
            mae=1,
            rmse=1,
            evaluated_rows=24,
            excluded_zero_rows=0,
        )
    )
    db.commit()


def assert_derived_removed(db, point_id: int) -> None:
    assert (
        db.scalar(
            select(func.count(ForecastRecord.id)).where(
                ForecastRecord.point_id == point_id
            )
        )
        == 0
    )
    assert (
        db.scalar(
            select(func.count(EvaluationRun.id)).where(
                EvaluationRun.point_id == point_id
            )
        )
        == 0
    )


def test_point_context_coefficients_defaults(client):
    body = client.post("/api/v1/points", json={"name": "Точка"}).json()
    assert body["rain_coefficient"] == 0.85
    assert body["hot_coefficient"] == 1.05
    assert body["event_coefficient"] == 1.25


@pytest.mark.parametrize(
    "field", ["rain_coefficient", "hot_coefficient", "event_coefficient"]
)
def test_point_coefficient_validation(client, field):
    response = client.post("/api/v1/points", json={"name": "Точка", field: 2.1})
    assert response.status_code == 422


def test_manual_day_full_replace(client, db):
    point_id = create_point(client)
    assert put_day(client, point_id, "2026-06-01").status_code == 200
    response = put_day(client, point_id, "2026-06-01", weather="rain", hours=hours(7))
    assert response.status_code == 200
    assert response.json()["total"] == 91
    assert db.scalar(select(func.count(AttendanceRecord.id))) == 13
    assert db.scalar(select(func.count(ImportBatch.id))) == 2


def test_manual_day_requires_every_work_hour(client):
    point_id = create_point(client)
    response = client.put(
        f"/api/v1/points/{point_id}/attendance/days/2026-06-01",
        json={"hours": hours()[:-1]},
    )
    assert response.status_code == 422


def test_days_history_pagination_and_context(client):
    point_id = create_point(client)
    put_day(client, point_id, "2026-06-01")
    put_day(client, point_id, "2026-06-02", day_type="event")
    body = client.get(
        f"/api/v1/points/{point_id}/attendance/days",
        params={"limit": 1, "offset": 0},
    ).json()
    assert body["total"] == 2
    assert body["items"][0]["date"] == "2026-06-02"
    assert body["items"][0]["context"]["day_type"] == "event"
    assert body["items"][0]["day_of_week"] == date(2026, 6, 2).weekday()


def test_days_history_can_filter_by_calendar_date(client):
    point_id = create_point(client)
    put_day(client, point_id, "2026-06-01")
    put_day(client, point_id, "2026-06-02", day_type="event")

    response = client.get(
        f"/api/v1/points/{point_id}/attendance/days",
        params={"day": "2026-06-01"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert [item["date"] for item in body["items"]] == ["2026-06-01"]


def test_csv_day_context_fallback(client):
    point_id = create_point(client)
    client.post(
        f"/api/v1/points/{point_id}/attendance/upload",
        files={
            "file": (
                "data.csv",
                b"timestamp,visitors\n2026-06-01 09:00:00,5\n",
                "text/csv",
            )
        },
    )
    context = client.get(f"/api/v1/points/{point_id}/attendance/days").json()["items"][
        0
    ]["context"]
    assert context == {"day_type": "auto", "weather": "normal", "source": "csv"}


def test_csv_import_saves_optional_day_context(client):
    point_id = create_point(client)
    response = client.post(
        f"/api/v1/points/{point_id}/attendance/upload",
        files={
            "file": (
                "context.csv",
                (
                    b"timestamp,visitors,weather,day_type\n"
                    b"2026-06-01 09:00:00,5,rain,event\n"
                    b"2026-06-01 10:00:00,7,rain,event\n"
                ),
                "text/csv",
            )
        },
    )
    assert response.status_code == 200
    day = client.get(f"/api/v1/points/{point_id}/attendance/days").json()["items"][
        0
    ]
    assert day["context"] == {
        "day_type": "event",
        "weather": "rain",
        "source": "csv",
    }


def test_csv_day_history_returns_midnight_and_late_hours(client):
    point_id = create_point(client)
    upload = client.post(
        f"/api/v1/points/{point_id}/attendance/upload",
        files={
            "file": (
                "data.csv",
                (b"timestamp,visitors\n2026-06-01 00:00:00,3\n2026-06-01 23:00:00,7\n"),
                "text/csv",
            )
        },
    )
    assert upload.status_code == 200
    response = client.get(f"/api/v1/points/{point_id}/attendance/days")
    assert response.status_code == 200
    assert response.json()["items"][0]["hours"] == [
        {"hour": 0, "visitors": 3},
        {"hour": 23, "visitors": 7},
    ]


def test_delete_one_day(client):
    point_id = create_point(client)
    put_day(client, point_id, "2026-06-01")
    response = client.delete(f"/api/v1/points/{point_id}/attendance/days/2026-06-01")
    assert response.json() == {"deleted_records": 13, "deleted_contexts": 1}


def test_reset_requires_explicit_confirmation(client):
    point_id = create_point(client)
    assert client.delete(f"/api/v1/points/{point_id}/attendance").status_code == 422
    response = client.delete(
        f"/api/v1/points/{point_id}/attendance", params={"confirm": False}
    )
    assert response.json()["error"]["code"] == "confirmation_required"


def test_reset_deletes_records_and_contexts(client):
    point_id = create_point(client)
    put_day(client, point_id, "2026-06-01")
    response = client.delete(
        f"/api/v1/points/{point_id}/attendance", params={"confirm": True}
    )
    assert response.json() == {"deleted_records": 13, "deleted_contexts": 1}


def test_demo_creates_thirty_days(client, db):
    point_id = create_point(client)
    body = client.post(f"/api/v1/points/{point_id}/attendance/demo").json()
    assert body["days_created"] == 30
    assert body["records_created"] == 390
    assert db.scalar(select(func.count(AttendanceDayContext.id))) == 30


def test_demo_is_deterministic_on_repeat(client):
    point_id = create_point(client)
    first = client.post(f"/api/v1/points/{point_id}/attendance/demo").json()
    second = client.post(f"/api/v1/points/{point_id}/attendance/demo").json()
    assert first["total_visitors"] == second["total_visitors"]
    page = client.get(
        f"/api/v1/points/{point_id}/attendance/days", params={"limit": 100}
    ).json()
    assert page["total"] == 30


def forecast_after_demo(client, point_id: int, model: str, override=None):
    demo = client.post(f"/api/v1/points/{point_id}/attendance/demo").json()
    start = date.fromisoformat(demo["date_to"]) + timedelta(days=1)
    payload = {"start_date": str(start), "horizon_days": 1, "model_type": model}
    if override:
        payload["day_overrides"] = [{"date": str(start), **override}]
    response = client.post(f"/api/v1/points/{point_id}/forecasts", json=payload)
    assert response.status_code == 200
    return start, response.json()


def test_baseline_ignores_context_coefficients(client):
    point_id = create_point(
        client, rain_coefficient=0.5, hot_coefficient=2, event_coefficient=2
    )
    _, rows = forecast_after_demo(
        client, point_id, "baseline", {"weather": "hot", "day_type": "event"}
    )
    assert {row["weather_coefficient"] for row in rows} == {1}
    assert {row["event_coefficient"] for row in rows} == {1}


def test_calendar_forecast_applies_rain_coefficient(client):
    point_id = create_point(client, rain_coefficient=0.6)
    _, rows = forecast_after_demo(
        client, point_id, "calendar_adjusted", {"weather": "rain"}
    )
    assert {row["weather_coefficient"] for row in rows} == {0.6}


def test_calendar_forecast_applies_event_coefficient(client):
    point_id = create_point(client, event_coefficient=1.7)
    _, rows = forecast_after_demo(
        client, point_id, "calendar_adjusted", {"day_type": "event"}
    )
    assert {row["event_coefficient"] for row in rows} == {1.7}
    assert not any(row["is_holiday"] for row in rows)


def test_forecast_override_is_persisted(client, db):
    point_id = create_point(client)
    start, _ = forecast_after_demo(
        client, point_id, "calendar_adjusted", {"weather": "hot"}
    )
    context = db.scalar(
        select(AttendanceDayContext).where(
            AttendanceDayContext.point_id == point_id,
            AttendanceDayContext.day_date == start,
        )
    )
    assert context.source == "forecast"
    assert context.weather == "hot"


def test_forecast_rerun_without_overrides_resets_forecast_context(client, db):
    point_id = create_point(client, rain_coefficient=0.6, event_coefficient=1.7)
    start, first = forecast_after_demo(
        client,
        point_id,
        "calendar_adjusted",
        {"weather": "rain", "day_type": "event"},
    )
    assert {row["weather_coefficient"] for row in first} == {0.6}
    assert {row["event_coefficient"] for row in first} == {1.7}

    response = client.post(
        f"/api/v1/points/{point_id}/forecasts",
        json={
            "start_date": str(start),
            "horizon_days": 1,
            "model_type": "calendar_adjusted",
        },
    )
    assert response.status_code == 200
    assert {row["weather_coefficient"] for row in response.json()} == {1}
    assert {row["event_coefficient"] for row in response.json()} == {1}
    assert (
        db.scalar(
            select(AttendanceDayContext).where(
                AttendanceDayContext.point_id == point_id,
                AttendanceDayContext.day_date == start,
            )
        )
        is None
    )


def test_forecast_rerun_preserves_manual_context(client, db):
    point_id = create_point(client, rain_coefficient=0.6)
    put_day(
        client,
        point_id,
        "2026-12-01",
        weather="rain",
        day_type="event",
    )
    response = client.post(
        f"/api/v1/points/{point_id}/forecasts",
        json={
            "start_date": "2026-12-01",
            "horizon_days": 1,
            "model_type": "calendar_adjusted",
        },
    )
    assert response.status_code == 200
    context = db.scalar(
        select(AttendanceDayContext).where(
            AttendanceDayContext.point_id == point_id,
            AttendanceDayContext.day_date == date(2026, 12, 1),
        )
    )
    assert context.source == "manual"


def test_forecast_override_must_be_inside_horizon(client):
    point_id = create_point(client)
    demo = client.post(f"/api/v1/points/{point_id}/attendance/demo").json()
    start = date.fromisoformat(demo["date_to"]) + timedelta(days=1)
    response = client.post(
        f"/api/v1/points/{point_id}/forecasts",
        json={
            "start_date": str(start),
            "horizon_days": 1,
            "day_overrides": [{"date": str(start + timedelta(days=1))}],
        },
    )
    assert response.status_code == 422


def test_weekday_override_changes_flags_without_event(client):
    point_id = create_point(client)
    _, rows = forecast_after_demo(
        client, point_id, "calendar_adjusted", {"day_type": "weekday"}
    )
    assert not any(row["is_weekend"] for row in rows)
    assert {row["event_coefficient"] for row in rows} == {1}


@pytest.mark.parametrize(
    ("mape", "status"), [(10, "good"), (20, "warning"), (30, "critical")]
)
def test_dashboard_mape_status(client, db, mape, status):
    point_id = create_point(client)
    put_day(client, point_id, "2026-06-01")
    db.add(
        EvaluationRun(
            point_id=point_id,
            model_type="baseline",
            train_start=datetime(2026, 1, 1),
            train_end=datetime(2026, 2, 1),
            test_start=datetime(2026, 2, 2),
            test_end=datetime(2026, 2, 3),
            mape=mape,
            mae=1,
            rmse=1,
            evaluated_rows=24,
            excluded_zero_rows=0,
        )
    )
    db.commit()
    body = client.get(
        f"/api/v1/points/{point_id}/dashboard", params={"date": "2026-06-01"}
    ).json()
    assert body["latest_mape_status"] == status
    assert body["daily_total"] == 130
    assert len(body["hourly"]) == 13


def test_dashboard_defaults_to_latest_attendance_date(client):
    point_id = create_point(client)
    put_day(client, point_id, "2026-06-01")
    put_day(client, point_id, "2026-06-03")
    assert (
        client.get(f"/api/v1/points/{point_id}/dashboard").json()["date"]
        == "2026-06-03"
    )


def test_dashboard_builds_recommendations_from_future_forecast(client):
    point_id = create_point(
        client,
        visitors_per_employee=5,
        minimum_staff=1,
    )
    tomorrow = date.today() + timedelta(days=1)
    history_day = tomorrow - timedelta(days=1)
    response = client.put(
        f"/api/v1/points/{point_id}/attendance/days/{history_day}",
        json={
            "day_type": "auto",
            "weather": "normal",
            "hours": hours(value=10, peak_hour=18),
        },
    )
    assert response.status_code == 200
    response = client.post(
        f"/api/v1/points/{point_id}/forecasts",
        json={
            "start_date": tomorrow.isoformat(),
            "horizon_days": 1,
            "model_type": "calendar_adjusted",
        },
    )
    assert response.status_code == 200

    body = client.get(
        f"/api/v1/points/{point_id}/dashboard",
        params={"date": tomorrow.isoformat()},
    ).json()

    recommendations = {item["title"]: item["message"] for item in body["recommendations"]}
    assert "Ожидаемый пик" in recommendations
    assert "18:00" in recommendations["Ожидаемый пик"]
    assert "4 чел." in recommendations["Ожидаемый пик"]
    assert "Усилить смену" in recommendations


def test_dashboard_explains_missing_future_forecast(client):
    point_id = create_point(client)
    tomorrow = date.today() + timedelta(days=1)

    body = client.get(
        f"/api/v1/points/{point_id}/dashboard",
        params={"date": tomorrow.isoformat()},
    ).json()

    assert body["recommendations"] == [
        {
            "type": "missing_forecast",
            "title": "Прогноз не построен",
            "message": "Постройте прогноз для выбранной будущей даты.",
        }
    ]


def test_insights_empty(client):
    point_id = create_point(client)
    body = client.get(f"/api/v1/points/{point_id}/analytics/insights").json()
    assert body["days_count"] == 0
    assert body["top_hours"] == []


def test_insights_formulas(client):
    point_id = create_point(client)
    put_day(client, point_id, "2026-06-01", hours=hours(10, 14))
    put_day(client, point_id, "2026-06-02", hours=hours(10))
    body = client.get(f"/api/v1/points/{point_id}/analytics/insights").json()
    assert body["days_count"] == 2
    assert body["average_visitors_per_day"] == 135
    assert body["overload_hours_percent"] == round(14 / 26 * 100, 2)
    assert body["top_hours"][0]["hour"] == 14


def test_heatmap_hour_filter(client):
    point_id = create_point(client)
    put_day(client, point_id, "2026-06-01")
    body = client.get(
        f"/api/v1/points/{point_id}/analytics/heatmap",
        params={"hour_from": 12, "hour_to": 14},
    ).json()
    assert {row["hour"] for row in body} == {12, 13, 14}


def test_heatmap_invalid_hour_filter(client):
    point_id = create_point(client)
    response = client.get(
        f"/api/v1/points/{point_id}/analytics/heatmap",
        params={"hour_from": 18, "hour_to": 9},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_hour_range"


def test_staffing_day_plan(client):
    point_id = create_point(client, visitors_per_employee=10, minimum_staff=1)
    target, _ = forecast_after_demo(client, point_id, "baseline")
    body = client.get(
        f"/api/v1/points/{point_id}/staffing/day-plan",
        params={"date": str(target), "model_type": "baseline"},
    ).json()
    assert body["person_hours"] <= body["flat_person_hours"]
    assert body["savings_percent"] >= 0
    assert len(body["hourly"]) == 13
    assert {row["action"] for row in body["hourly"]} <= {
        "strengthen",
        "reduce",
        "standard",
    }


def test_staffing_day_plan_missing_forecast(client):
    point_id = create_point(client)
    response = client.get(
        f"/api/v1/points/{point_id}/staffing/day-plan",
        params={"date": "2026-06-01"},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "forecast_not_found"


def test_manual_replace_rolls_back_on_commit_error(db, monkeypatch):
    point = create_service_point(db)
    payload = AttendanceDayInput(hours=hours())
    original_commit = db.commit

    def fail_commit():
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(db, "commit", fail_commit)
    with pytest.raises(RuntimeError):
        replace_day(db, point.id, date(2026, 6, 1), payload)
    monkeypatch.setattr(db, "commit", original_commit)
    assert db.scalar(select(func.count(AttendanceRecord.id))) == 0


@pytest.mark.parametrize("operation", ["manual", "delete", "demo", "clear"])
def test_attendance_mutations_invalidate_derived(client, db, operation):
    point_id = create_point(client)
    put_day(client, point_id, "2026-06-01")
    add_dummy_derived(db, point_id)
    if operation == "manual":
        put_day(client, point_id, "2026-06-02")
    elif operation == "delete":
        client.delete(f"/api/v1/points/{point_id}/attendance/days/2026-06-01")
    elif operation == "demo":
        client.post(f"/api/v1/points/{point_id}/attendance/demo")
    else:
        client.delete(f"/api/v1/points/{point_id}/attendance", params={"confirm": True})
    assert_derived_removed(db, point_id)


def test_csv_import_invalidates_derived_but_preserves_forecast_context(client, db):
    point_id = create_point(client)
    context = AttendanceDayContext(
        point_id=point_id,
        day_date=date(2026, 12, 1),
        day_type="event",
        weather="rain",
        source="forecast",
    )
    db.add(context)
    db.commit()
    add_dummy_derived(db, point_id)
    response = client.post(
        f"/api/v1/points/{point_id}/attendance/upload",
        files={
            "file": (
                "data.csv",
                b"timestamp,visitors\n2026-06-01 09:00:00,5\n",
                "text/csv",
            )
        },
    )
    assert response.status_code == 200
    assert_derived_removed(db, point_id)
    db.refresh(context)
    assert context.source == "forecast"


def test_attendance_invalidation_rolls_back_with_history(db, monkeypatch):
    point = create_service_point(db)
    add_dummy_derived(db, point.id)
    payload = AttendanceDayInput(hours=hours())
    original_commit = db.commit

    def fail_commit():
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(db, "commit", fail_commit)
    with pytest.raises(RuntimeError):
        replace_day(db, point.id, date(2026, 6, 1), payload)
    monkeypatch.setattr(db, "commit", original_commit)
    assert db.scalar(select(func.count(AttendanceRecord.id))) == 0
    assert db.scalar(select(func.count(ForecastRecord.id))) == 1
    assert db.scalar(select(func.count(EvaluationRun.id))) == 1


def test_csv_invalidation_rolls_back_with_import(db, monkeypatch):
    point = create_service_point(db)
    add_dummy_derived(db, point.id)
    original_commit = db.commit

    def fail_commit():
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(db, "commit", fail_commit)
    with pytest.raises(RuntimeError):
        import_csv(
            db,
            point.id,
            "data.csv",
            b"timestamp,visitors\n2026-06-01 09:00:00,5\n",
        )
    monkeypatch.setattr(db, "commit", original_commit)
    assert db.scalar(select(func.count(AttendanceRecord.id))) == 0
    assert db.scalar(select(func.count(ForecastRecord.id))) == 1
    assert db.scalar(select(func.count(EvaluationRun.id))) == 1


def test_forecast_records_store_new_coefficients(client, db):
    point_id = create_point(client, hot_coefficient=1.2)
    forecast_after_demo(client, point_id, "calendar_adjusted", {"weather": "hot"})
    row = db.scalar(select(ForecastRecord).where(ForecastRecord.point_id == point_id))
    assert row.weather_coefficient == 1.2
    assert row.event_coefficient == 1
