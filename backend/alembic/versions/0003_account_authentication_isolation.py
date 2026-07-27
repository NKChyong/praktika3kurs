"""Account authentication and tenant isolation.

Revision ID: 0003
Revises: 0002

This migration intentionally discards all pre-authentication business data.
Its downgrade restores the old schema, but cannot restore deleted data.
"""

import sqlalchemy as sa

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("login", sa.String(50), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("login", name="uq_users_login"),
    )
    op.create_index("ix_users_login", "users", ["login"])

    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("token_hash", name="uq_auth_sessions_token_hash"),
    )
    op.create_index("ix_auth_sessions_token_hash", "auth_sessions", ["token_hash"])
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    op.create_index("ix_auth_sessions_expires_at", "auth_sessions", ["expires_at"])

    # FK-safe order; 0003 is the deliberate clean-data boundary.
    for table_name in (
        "attendance_records",
        "attendance_day_contexts",
        "forecast_records",
        "evaluation_runs",
        "import_batches",
        "business_points",
    ):
        op.execute(sa.text(f"DELETE FROM {table_name}"))

    with op.batch_alter_table("business_points") as batch:
        batch.add_column(sa.Column("owner_id", sa.Integer(), nullable=False))
        batch.create_foreign_key(
            "fk_business_points_owner_id_users",
            "users",
            ["owner_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch.create_index("ix_business_points_owner_id", ["owner_id"])


def downgrade() -> None:
    # Deleted business data cannot be reconstructed by downgrade.
    with op.batch_alter_table("business_points") as batch:
        batch.drop_index("ix_business_points_owner_id")
        batch.drop_constraint(
            "fk_business_points_owner_id_users", type_="foreignkey"
        )
        batch.drop_column("owner_id")
    op.drop_table("auth_sessions")
    op.drop_index("ix_users_login", table_name="users")
    op.drop_table("users")
