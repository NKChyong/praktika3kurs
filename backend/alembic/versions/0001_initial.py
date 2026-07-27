"""Первоначальная схема.

Revision ID: 0001
Revises:
"""
from alembic import op
import sqlalchemy as sa


revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "business_points",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("timezone", sa.String(100), nullable=False),
        sa.Column("visitors_per_employee", sa.Float(), nullable=False),
        sa.Column("minimum_staff", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "import_batches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("point_id", sa.Integer(), sa.ForeignKey("business_points.id"), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("total_rows", sa.Integer(), nullable=False),
        sa.Column("accepted_rows", sa.Integer(), nullable=False),
        sa.Column("rejected_rows", sa.Integer(), nullable=False),
        sa.Column("aggregated_rows", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.String(1000)),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_import_batches_point_id", "import_batches", ["point_id"])
    op.create_table(
        "attendance_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("point_id", sa.Integer(), sa.ForeignKey("business_points.id"), nullable=False),
        sa.Column("hour_start", sa.DateTime(), nullable=False),
        sa.Column("visitors", sa.Integer(), nullable=False),
        sa.Column("import_batch_id", sa.Integer(), sa.ForeignKey("import_batches.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("point_id", "hour_start", name="uq_attendance_point_hour"),
    )
    op.create_index("ix_attendance_records_point_id", "attendance_records", ["point_id"])
    op.create_index("ix_attendance_records_hour_start", "attendance_records", ["hour_start"])
    op.create_index("ix_attendance_point_hour", "attendance_records", ["point_id", "hour_start"])
    op.create_table(
        "forecast_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("point_id", sa.Integer(), sa.ForeignKey("business_points.id"), nullable=False),
        sa.Column("forecast_for", sa.DateTime(), nullable=False),
        sa.Column("predicted_visitors", sa.Float(), nullable=False),
        sa.Column("model_type", sa.String(30), nullable=False),
        sa.Column("base_value", sa.Float(), nullable=False),
        sa.Column("month_coefficient", sa.Float(), nullable=False),
        sa.Column("trend_coefficient", sa.Float(), nullable=False),
        sa.Column("holiday_coefficient", sa.Float(), nullable=False),
        sa.Column("weekend_coefficient", sa.Float(), nullable=False),
        sa.Column("is_weekend", sa.Boolean(), nullable=False),
        sa.Column("is_holiday", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("point_id", "forecast_for", "model_type", name="uq_forecast_point_time_model"),
    )
    op.create_index("ix_forecast_records_point_id", "forecast_records", ["point_id"])
    op.create_index("ix_forecast_records_forecast_for", "forecast_records", ["forecast_for"])
    op.create_table(
        "evaluation_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("point_id", sa.Integer(), sa.ForeignKey("business_points.id"), nullable=False),
        sa.Column("model_type", sa.String(30), nullable=False),
        sa.Column("train_start", sa.DateTime(), nullable=False),
        sa.Column("train_end", sa.DateTime(), nullable=False),
        sa.Column("test_start", sa.DateTime(), nullable=False),
        sa.Column("test_end", sa.DateTime(), nullable=False),
        sa.Column("mape", sa.Float()),
        sa.Column("mae", sa.Float(), nullable=False),
        sa.Column("rmse", sa.Float(), nullable=False),
        sa.Column("evaluated_rows", sa.Integer(), nullable=False),
        sa.Column("excluded_zero_rows", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_evaluation_runs_point_id", "evaluation_runs", ["point_id"])


def downgrade() -> None:
    op.drop_table("evaluation_runs")
    op.drop_table("forecast_records")
    op.drop_table("attendance_records")
    op.drop_table("import_batches")
    op.drop_table("business_points")
