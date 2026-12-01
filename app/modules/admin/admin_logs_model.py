"""관리자 활동 로그 ORM 모델."""

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.database.base import Base
from app.infrastructure.database.mixins import TimestampMixin


class AdminLog(Base, TimestampMixin):
    """관리자가 수행한 변경 작업을 기록한다."""

    __tablename__ = "admin_logs"

    log_id: Mapped[int] = mapped_column(Integer, primary_key=True)

    # 작업을 수행한 관리자 계정의 회원 ID.
    admin_id: Mapped[int] = mapped_column(
        nullable=False,
    )

    # 예: sanction.revoke, report.resolve, notice.update
    action: Mapped[str] = mapped_column(String(80), nullable=False)

    # 회원, 게시글, 신고처럼 대상의 종류가 달라질 수 있다.
    target_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    target_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
