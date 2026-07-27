from datetime import datetime, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest
from sqlalchemy import select

from app.core import config
from app.models import AttendanceRecord, ForecastRecord, ImportBatch
from app.schemas.api import PointCreate
from app.services.forecasting import active_hours, history_frame
from app.services.staffing import load_category
from scripts.generate_demo_data import generate


def create_point(client, **values) -> int:
    payload = {"name": "Точка", **values}
    return client.post("/api/v1/points", json=payload).json()["id"]


def add_history(db, point_id: int, hours: int = 120, value: int = 10) -> None:
    batch = ImportBatch(point_id=point_id, filename="history.csv", status="completed")
    db.add(batch)
    db.flush()
    start = datetime(2026, 1, 1)
    for offset in range(hours):
        db.add(
            AttendanceRecord(
                point_id=point_id,
                import_batch_id=batch.id,
                hour_start=start + timedelta(hours=offset),
                visitors=value,
            )
        )
    db.commit()


def add_forecast(db, point_id: int, model_type: str, predicted: float) -> None:
    db.add(
        ForecastRecord(
            point_id=point_id,
            forecast_for=datetime(2026, 1, 8, 8),
            predicted_visitors=predicted,
            model_type=model_type,
            base_value=predicted,
            month_coefficient=1,
            trend_coefficient=1,
            holiday_coefficient=1,
            weekend_coefficient=1,
            is_weekend=False,
            is_holiday=False,
        )
    )
    db.commit()


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize(
    "field",
    ["name", "timezone", "visitors_per_employee", "minimum_staff"],
)
def test_point_update_rejects_explicit_null(client, field):
    point_id = create_point(client)
    response = client.patch(f"/api/v1/points/{point_id}", json={field: None})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_point_update_omitted_fields_still_work(client):
    point_id = create_point(client)
    response = client.patch(f"/api/v1/points/{point_id}", json={"name": "Новое имя"})
    assert response.status_code == 200
    assert response.json()["name"] == "Новое имя"


def test_configured_default_timezone_is_used_by_new_point(client, monkeypatch):
    monkeypatch.setattr(
        config,
        "get_settings",
        lambda: SimpleNamespace(default_timezone="Asia/Yekaterinburg"),
    )
    assert PointCreate(name="Точка").timezone == "Asia/Yekaterinburg"
    response = client.post("/api/v1/points", json={"name": "Точка"})
    assert response.status_code == 201
    assert response.json()["timezone"] == "Asia/Yekaterinburg"


def test_invalid_timezone_is_structured(client):
    response = client.post(
        "/api/v1/points", json={"name": "Точка", "timezone": "Mars/Olympus"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_timezone"


def test_utf8_sig_upload(client):
    point_id = create_point(client)
    content = "\ufefftimestamp,visitors\n2026-01-01 08:00:00,7\n".encode("utf-8")
    response = client.post(
        f"/api/v1/points/{point_id}/attendance/upload",
        files={"file": ("bom.csv", content, "text/csv")},
    )
    assert response.status_code == 200
    assert response.json()["accepted_rows"] == 1


def test_file_too_large(client, monkeypatch):
    monkeypatch.setattr(
        "app.api.routes.api.get_settings",
        lambda: SimpleNamespace(max_upload_size_mb=0),
    )
    point_id = create_point(client)
    response = client.post(
        f"/api/v1/points/{point_id}/attendance/upload",
        files={"file": ("large.csv", b"x", "text/csv")},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


def test_all_invalid_import_creates_failed_batch(client, db):
    point_id = create_point(client)
    response = client.post(
        f"/api/v1/points/{point_id}/attendance/upload",
        files={"file": ("invalid.csv", b"timestamp,visitors\nbad,-1\n", "text/csv")},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "all_rows_invalid"
    batch = db.scalar(select(ImportBatch).where(ImportBatch.point_id == point_id))
    assert batch.status == "failed"
    assert batch.accepted_rows == 0
    assert (
        db.scalar(select(AttendanceRecord).where(AttendanceRecord.point_id == point_id))
        is None
    )


def test_evaluation_api(client, db):
    point_id = create_point(client)
    add_history(db, point_id)
    response = client.post(
        f"/api/v1/points/{point_id}/evaluation",
        json={"model_type": "baseline"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["model_type"] == "baseline"
    assert body["evaluated_rows"] == 24
    assert body["mape_coverage_percent"] == 100


def test_summary_and_heatmap(client, db):
    point_id = create_point(client)
    add_history(db, point_id, hours=2, value=6)
    summary = client.get(f"/api/v1/points/{point_id}/analytics/summary")
    assert summary.status_code == 200
    assert summary.json()["total_records"] == 2
    assert summary.json()["total_visitors"] == 12
    heatmap = client.get(f"/api/v1/points/{point_id}/analytics/heatmap")
    assert heatmap.status_code == 200
    assert len(heatmap.json()) == 2


@pytest.mark.parametrize("endpoint", ["attendance", "forecasts"])
def test_get_period_validation(client, endpoint):
    point_id = create_point(client)
    response = client.get(
        f"/api/v1/points/{point_id}/{endpoint}",
        params={"date_from": "2026-02-01T00:00:00", "date_to": "2026-01-01T00:00:00"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_period"


@pytest.mark.parametrize(
    ("endpoint", "params"),
    [
        ("forecasts", {"model_type": "unknown"}),
        (
            "staffing/recommendations",
            {
                "date_from": "2026-01-01",
                "date_to": "2026-01-01",
                "model_type": "unknown",
            },
        ),
    ],
)
def test_model_type_query_validation(client, endpoint, params):
    point_id = create_point(client)
    response = client.get(f"/api/v1/points/{point_id}/{endpoint}", params=params)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_staffing_filters_mixed_models(client, db):
    point_id = create_point(client)
    add_history(db, point_id, hours=8 * 24, value=20)
    add_forecast(db, point_id, "baseline", 5)
    add_forecast(db, point_id, "calendar_adjusted", 25)
    response = client.get(
        f"/api/v1/points/{point_id}/staffing/recommendations",
        params={
            "date_from": "2026-01-08",
            "date_to": "2026-01-08",
            "model_type": "calendar_adjusted",
        },
    )
    assert response.status_code == 200
    assert [row["predicted_visitors"] for row in response.json()] == [25]


def test_load_category_boundaries_and_equal_quartiles():
    quartiles = (10, 20, 30)
    assert load_category(10, quartiles) == "low"
    assert load_category(10.01, quartiles) == "normal"
    assert load_category(20, quartiles) == "normal"
    assert load_category(20.01, quartiles) == "high"
    assert load_category(30, quartiles) == "high"
    assert load_category(30.01, quartiles) == "critical"
    assert load_category(10, (10, 10, 10)) == "low"
    assert load_category(10.01, (10, 10, 10)) == "critical"


def test_generated_demo_has_expected_active_hours():
    demo_path, _ = generate()
    frame = pd.read_csv(demo_path)
    frame["timestamp"] = pd.to_datetime(frame["timestamp"]).dt.floor("h")
    grouped = frame.groupby("timestamp", as_index=False)["visitors"].sum()
    records = [
        SimpleNamespace(
            hour_start=row.timestamp.to_pydatetime(), visitors=int(row.visitors)
        )
        for row in grouped.itertuples()
    ]
    assert active_hours(history_frame(records)) == set(range(8, 23))
