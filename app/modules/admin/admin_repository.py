"""관리자 페이지 레포지토리 영역."""

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.admin.admin_logs_model import AdminLog
from app.modules.admin.admin_schemas import (
    PostStatus,
    ReportResolutionStatus,
    UserSanctionType,
)
from app.modules.posts.post_model import Post
from app.modules.reports.report_model import Report
from app.modules.users.user_model import User
from app.modules.users.user_sanctions_model import UserSanction


class AdminRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    # --------------------------------------------------------------- 회원 관리

    def list_users(
        self,
        page: int = 1,
        size: int = 20,
        keyword: str | None = None,
    ) -> list[User]:
        """전체 회원 목록을 페이지별로 조회한다."""

        statement = select(User)

        if keyword:
            # 닉네임에 검색어가 포함된 회원을 찾는다.
            statement = statement.where(User.user_nickname.contains(keyword))

        statement = statement.order_by(User.user_id.desc()).offset((page - 1) * size).limit(size)
        return list(self._db.scalars(statement).all())

    def count_users(self, keyword: str | None = None) -> int:
        """회원 목록과 같은 검색 조건으로 전체 건수를 조회한다."""

        statement = select(func.count()).select_from(User)

        if keyword:
            statement = statement.where(User.user_nickname.contains(keyword))

        return self._db.scalar(statement) or 0

    def get_user(self, user_id: int) -> User | None:
        """회원 ID로 단일 회원을 조회한다."""

        statement = select(User).where(User.user_id == user_id)
        return self._db.scalar(statement)

    # --------------------------------------------------------------- 제재 관리

    def list_sanctions(self, user_id: int) -> list[UserSanction]:
        """대상 회원의 제재 이력을 최신 등록순으로 조회한다."""

        statement = (
            select(UserSanction)
            .where(UserSanction.reported_user_id == user_id)
            .order_by(UserSanction.user_sanction_id.desc())
        )
        return list(self._db.scalars(statement).all())

    def add_sanction(
        self,
        user_id: int,
        admin_id: int,
        report_id: int,
        user_sanction_type: UserSanctionType,
        user_sanction_reason: str,
        expires_at: datetime | None,
    ) -> UserSanction:
        """신규 제재 기록과 활동 로그를 세션에 추가한다."""

        # 시간대가 포함된 만료 시각은 UTC로 변환한 뒤 시간대 정보를 제거한다.
        if expires_at is not None and expires_at.utcoffset() is not None:
            expires_at = expires_at.astimezone(UTC).replace(tzinfo=None)

        sanction = UserSanction(
            reported_user_id=user_id,
            report_id=report_id,
            user_sanction_type=user_sanction_type,
            user_sanction_reason=user_sanction_reason,
            expires_at=expires_at,
        )
        self._db.add(sanction)
        self._add_log(admin_id, "sanction.create", "user", user_id)
        return sanction

    def revoke_sanction(
        self,
        user_sanction_id: int,
        admin_id: int,
    ) -> UserSanction | None:
        """제재를 해제하고 해제 시각과 관리자 ID를 기록한다."""

        # 동시에 해제를 요청해도 최초 해제 정보를 보존한다.
        statement = (
            select(UserSanction)
            .where(UserSanction.user_sanction_id == user_sanction_id)
            .with_for_update()
        )
        sanction = self._db.scalar(statement)

        if sanction is None or sanction.revoked_at is not None:
            return sanction

        sanction.revoked_at = datetime.now(UTC).replace(tzinfo=None)
        sanction.revoked_by_id = admin_id

        self._add_log(admin_id, "sanction.revoke", "user_sanction", user_sanction_id)
        return sanction

    # --------------------------------------------------------------- 신고 관리

    def list_reports(self, page: int, size: int) -> list[Report]:
        """신고 목록을 최신 등록순으로 페이지 조회한다."""
        statement = (
            select(Report).order_by(Report.report_id.desc()).offset((page - 1) * size).limit(size)
        )
        return list(self._db.scalars(statement).all())

    def get_report(self, report_id: int) -> Report | None:
        """신고 ID로 단일 신고를 조회한다."""
        statement = select(Report).where(Report.report_id == report_id)
        return self._db.scalar(statement)

    def resolve_report(
        self,
        report_id: int,
        admin_id: int,
        report_status: ReportResolutionStatus,
    ) -> Report | None:
        """신고 상태와 처리 관리자, 처리 시각을 기록한다."""

        statement = select(Report).where(Report.report_id == report_id).with_for_update()
        report = self._db.scalar(statement)

        # 이미 처리한 신고는 최초 처리 결과를 유지한다.
        if report is None or report.report_status != "PENDING":
            return report

        report.report_status = report_status
        report.reviewer_user_id = admin_id
        report.processed_at = datetime.now(UTC).replace(tzinfo=None)

        self._add_log(admin_id, "report.resolve", "report", report_id)
        return report

    # --------------------------------------------------------------- 게시글 관리

    def list_posts(self, page: int, size: int) -> list[Post]:
        """관리자용 게시글 목록을 최신 등록순으로 조회한다."""

        # 상태 조건을 걸지 않아 숨김과 삭제 상태도 조회 대상에 포함한다.
        statement = select(Post).order_by(Post.post_id.desc()).offset((page - 1) * size).limit(size)
        return list(self._db.scalars(statement).all())

    def update_post_status(
        self,
        post_id: int,
        admin_id: int,
        post_status: PostStatus,
    ) -> Post | None:
        """게시글 상태를 변경한다."""

        statement = select(Post).where(Post.post_id == post_id).with_for_update()
        post = self._db.scalar(statement)

        if post is None or post.post_status == post_status:
            return post

        post.post_status = post_status
        self._add_log(admin_id, "post.update_status", "post", post_id)
        return post

    def update_post_notice(
        self,
        post_id: int,
        admin_id: int,
        post_is_notice: bool,
    ) -> Post | None:
        """기존 게시글을 공지로 지정하거나 해제한다."""

        statement = select(Post).where(Post.post_id == post_id).with_for_update()
        post = self._db.scalar(statement)

        if post is None or post.post_is_notice == post_is_notice:
            return post

        post.post_is_notice = post_is_notice
        action = "notice.mark" if post_is_notice else "notice.unmark"
        self._add_log(admin_id, action, "post", post_id)
        return post

    # --------------------------------------------------------------- 공지 관리

    def list_notices(self, page: int, size: int) -> list[Post]:
        """공지로 지정된 게시글을 최신 등록순으로 조회한다."""

        statement = (
            select(Post)
            .where(Post.post_is_notice.is_(True))
            .order_by(Post.post_id.desc())
            .offset((page - 1) * size)
            .limit(size)
        )
        return list(self._db.scalars(statement).all())

    def add_notice(
        self,
        admin_id: int,
        post_title: str,
        post_content: str,
    ) -> Post:
        """로그인한 관리자를 작성자로 지정해 공지를 등록한다."""

        notice = Post(
            author_id=admin_id,
            post_title=post_title,
            post_content=post_content,
            post_is_notice=True,
        )
        self._db.add(notice)

        # INSERT를 실행해 발급된 게시글 ID를 활동 로그에 기록한다.
        self._db.flush()
        self._add_log(admin_id, "notice.create", "post", notice.post_id)
        return notice

    def update_notice(
        self,
        post_id: int,
        admin_id: int,
        changes: dict[str, object],
    ) -> Post | None:
        """공지의 제목, 본문, 상태 중 전달된 필드를 변경한다."""

        statement = (
            select(Post)
            .where(
                Post.post_id == post_id,
                Post.post_is_notice.is_(True),
            )
            .with_for_update()
        )
        notice = self._db.scalar(statement)

        if notice is None:
            return None

        # 서비스가 검증한 PATCH 데이터에서 수정 가능한 필드만 반영한다.
        for field in ("post_title", "post_content", "post_status"):
            if field in changes:
                setattr(notice, field, changes[field])

        self._add_log(admin_id, "notice.update", "post", post_id)
        return notice

    # --------------------------------------------------------------- 로그 관리

    def list_logs(self, page: int, size: int) -> list[AdminLog]:
        """관리자 활동 로그를 최신 등록순으로 조회한다."""

        statement = (
            select(AdminLog).order_by(AdminLog.log_id.desc()).offset((page - 1) * size).limit(size)
        )
        return list(self._db.scalars(statement).all())

    # --------------------------------------------------------------- 내부 메서드

    def _add_log(
        self,
        admin_id: int,
        action: str,
        target_type: str,
        target_id: int,
    ) -> None:
        """변경 작업과 같은 트랜잭션에 활동 로그를 추가한다."""

        self._db.add(
            AdminLog(
                admin_id=admin_id,
                action=action,
                target_type=target_type,
                target_id=target_id,
            )
        )
