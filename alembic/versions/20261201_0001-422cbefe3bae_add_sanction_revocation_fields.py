"""add sanction revocation fields

Revision ID: 422cbefe3bae
Revises: 826915b9df17
Create Date: 2026-12-01 00:01:31.172602
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "422cbefe3bae"
down_revision: str | Sequence[str] | None = "826915b9df17"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """제재 해제 시각과 해제 관리자 ID를 추가한다."""

    op.add_column(
        "user_sanctions",
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
    )
    op.add_column(
        "user_sanctions",
        sa.Column("revoked_by_id", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    """제재 해제 시각과 해제 관리자 ID 컬럼을 제거한다."""

    op.drop_column("user_sanctions", "revoked_by_id")
    op.drop_column("user_sanctions", "revoked_at")
