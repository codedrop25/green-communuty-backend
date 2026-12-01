"""add admin logs

Revision ID: 826915b9df17
Revises: 8ff0c0cb1ff2
Create Date: 2026-11-30 23:42:55.499555
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "826915b9df17"
down_revision: str | Sequence[str] | None = "8ff0c0cb1ff2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """관리자 활동 로그 테이블을 생성한다."""

    op.create_table(
        "admin_logs",
        sa.Column("log_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("admin_id", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("target_type", sa.String(40), nullable=True),
        sa.Column("target_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
            comment="생성 시각 (UTC)",
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
            nullable=False,
            comment="수정 시각 (UTC)",
        ),
        sa.ForeignKeyConstraint(
            ["admin_id"],
            ["users.user_id"],
            name=op.f("fk_admin_logs_admin_id_users"),
        ),
        sa.PrimaryKeyConstraint("log_id", name=op.f("pk_admin_logs")),
    )


def downgrade() -> None:
    """관리자 활동 로그 테이블을 제거한다."""

    op.drop_table("admin_logs")
