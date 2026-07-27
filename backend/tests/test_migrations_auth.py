from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config

from alembic import command
from app.core.config import get_settings

BACKEND_DIR = Path(__file__).resolve().parents[1]


def alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


def configure_database(monkeypatch, tmp_path):
    database_url = f"sqlite:///{tmp_path / 'migration.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    return database_url, alembic_config(database_url)


def seed_legacy_database(database_url: str, revision: str) -> None:
    engine = sa.create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                """
                INSERT INTO business_points
                    (id, name, timezone, visitors_per_employee, minimum_staff,
                     created_at, updated_at)
                VALUES
                    (1, 'Legacy', 'Europe/Moscow', 15, 1,
                     '2026-01-01 00:00:00', '2026-01-01 00:00:00')
                """
            )
        )
        connection.execute(
            sa.text(
                """
                INSERT INTO import_batches
                    (id, point_id, filename, status, total_rows, accepted_rows,
                     rejected_rows, aggregated_rows, error_message, created_at)
                VALUES
                    (1, 1, 'legacy.csv', 'completed', 1, 1, 0, 1, NULL,
                     '2026-01-01 00:00:00')
                """
            )
        )
        connection.execute(
            sa.text(
                """
                INSERT INTO attendance_records
                    (id, point_id, hour_start, visitors, import_batch_id,
                     created_at, updated_at)
                VALUES
                    (1, 1, '2026-01-01 09:00:00', 7, 1,
                     '2026-01-01 09:00:00', '2026-01-01 09:00:00')
                """
            )
        )
        connection.execute(
            sa.text(
                """
                INSERT INTO forecast_records
                    (id, point_id, forecast_for, predicted_visitors, model_type,
                     base_value, month_coefficient, trend_coefficient,
                     holiday_coefficient, weekend_coefficient, is_weekend,
                     is_holiday, created_at)
                VALUES
                    (1, 1, '2026-01-02 09:00:00', 8, 'baseline', 8, 1, 1,
                     1, 1, 0, 0, '2026-01-01 00:00:00')
                """
            )
        )
        connection.execute(
            sa.text(
                """
                INSERT INTO evaluation_runs
                    (id, point_id, model_type, train_start, train_end,
                     test_start, test_end, mape, mae, rmse, evaluated_rows,
                     excluded_zero_rows, created_at)
                VALUES
                    (1, 1, 'baseline', '2025-12-01', '2025-12-31',
                     '2026-01-01', '2026-01-02', 10, 1, 1, 24, 0,
                     '2026-01-02 00:00:00')
                """
            )
        )
        if revision == "0002":
            connection.execute(
                sa.text(
                    """
                    INSERT INTO attendance_day_contexts
                        (id, point_id, day_date, day_type, weather, source,
                         created_at, updated_at)
                    VALUES
                        (1, 1, '2026-01-01', 'auto', 'normal', 'csv',
                         '2026-01-01', '2026-01-01')
                    """
                )
            )


@pytest.mark.parametrize("starting_revision", ["0001", "0002"])
def test_auth_migration_intentionally_wipes_business_data(
    tmp_path, monkeypatch, starting_revision
):
    database_url, config = configure_database(monkeypatch, tmp_path)
    command.upgrade(config, starting_revision)
    seed_legacy_database(database_url, starting_revision)
    command.upgrade(config, "head")

    engine = sa.create_engine(database_url)
    with engine.connect() as connection:
        for table in (
            "attendance_records",
            "attendance_day_contexts",
            "forecast_records",
            "evaluation_runs",
            "import_batches",
            "business_points",
        ):
            assert connection.scalar(sa.text(f"SELECT count(*) FROM {table}")) == 0
        assert connection.scalar(sa.text("SELECT count(*) FROM users")) == 0

        inspector = sa.inspect(connection)
        assert "is_system" not in {
            column["name"] for column in inspector.get_columns("users")
        }
        owner = next(
            column
            for column in inspector.get_columns("business_points")
            if column["name"] == "owner_id"
        )
        assert owner["nullable"] is False
        assert any(
            foreign_key["constrained_columns"] == ["owner_id"]
            and foreign_key["referred_table"] == "users"
            for foreign_key in inspector.get_foreign_keys("business_points")
        )
        assert any(
            index["name"] == "ix_business_points_owner_id"
            for index in inspector.get_indexes("business_points")
        )

    command.downgrade(config, starting_revision)
    with engine.connect() as connection:
        columns = {
            column["name"]
            for column in sa.inspect(connection).get_columns("business_points")
        }
        assert "owner_id" not in columns
        assert connection.scalar(sa.text("SELECT count(*) FROM business_points")) == 0
        assert connection.scalar(sa.text("SELECT count(*) FROM attendance_records")) == 0
    get_settings.cache_clear()
