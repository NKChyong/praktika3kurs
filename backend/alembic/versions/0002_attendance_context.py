"""Контекст дней и коэффициенты прогноза.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("business_points") as batch:
        batch.add_column(
            sa.Column(
                "rain_coefficient",
                sa.Float(),
                nullable=False,
                server_default=sa.text("0.85"),
            )
        )
        batch.add_column(
            sa.Column(
                "hot_coefficient",
                sa.Float(),
                nullable=False,
                server_default=sa.text("1.05"),
            )
        )
        batch.add_column(
            sa.Column(
                "event_coefficient",
                sa.Float(),
                nullable=False,
                server_default=sa.text("1.25"),
            )
        )
        batch.create_check_constraint(
            "ck_business_points_rain_coefficient",
            "rain_coefficient BETWEEN 0.5 AND 2.0",
        )
        batch.create_check_constraint(
            "ck_business_points_hot_coefficient",
            "hot_coefficient BETWEEN 0.5 AND 2.0",
        )
        batch.create_check_constraint(
            "ck_business_points_event_coefficient",
            "event_coefficient BETWEEN 0.5 AND 2.0",
        )

    op.create_table(
        "attendance_day_contexts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "point_id",
            sa.Integer(),
            sa.ForeignKey("business_points.id"),
            nullable=False,
        ),
        sa.Column("day_date", sa.Date(), nullable=False),
        sa.Column("day_type", sa.String(20), nullable=False),
        sa.Column("weather", sa.String(20), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("point_id", "day_date", name="uq_attendance_day_context"),
        sa.CheckConstraint(
            "day_type IN ('auto', 'weekday', 'weekend', 'event')",
            name="ck_attendance_day_context_day_type",
        ),
        sa.CheckConstraint(
            "weather IN ('normal', 'rain', 'hot')",
            name="ck_attendance_day_context_weather",
        ),
        sa.CheckConstraint(
            "source IN ('csv', 'manual', 'demo', 'forecast')",
            name="ck_attendance_day_context_source",
        ),
    )
    op.create_index(
        "ix_attendance_day_contexts_point_id",
        "attendance_day_contexts",
        ["point_id"],
    )
    op.create_index(
        "ix_attendance_day_contexts_day_date",
        "attendance_day_contexts",
        ["day_date"],
    )

    with op.batch_alter_table("forecast_records") as batch:
        batch.add_column(
            sa.Column(
                "weather_coefficient",
                sa.Float(),
                nullable=False,
                server_default=sa.text("1"),
            )
        )
        batch.add_column(
            sa.Column(
                "event_coefficient",
                sa.Float(),
                nullable=False,
                server_default=sa.text("1"),
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("forecast_records") as batch:
        batch.drop_column("event_coefficient")
        batch.drop_column("weather_coefficient")
    op.drop_table("attendance_day_contexts")
    with op.batch_alter_table("business_points") as batch:
        batch.drop_constraint("ck_business_points_event_coefficient", type_="check")
        batch.drop_constraint("ck_business_points_hot_coefficient", type_="check")
        batch.drop_constraint("ck_business_points_rain_coefficient", type_="check")
        batch.drop_column("event_coefficient")
        batch.drop_column("hot_coefficient")
        batch.drop_column("rain_coefficient")
