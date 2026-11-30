"""관리자 페이지의 서비스 영역."""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, NotFoundError
from app.modules.admin.admin_repository import AdminRepository
from app.modules.admin.admin_schemas import (
    AdminLogResponse,
    AdminNoticeCreateRequest,
    AdminNoticeResponse,
    AdminNoticeUpdateRequest,
    AdminPostNoticeRequest,
    AdminPostResponse,
    AdminPostStatusRequest,
    AdminReportResolveRequest,
    AdminReportResponse,
    AdminSanctionCreateRequest,
    AdminSanctionResponse,
)
from app.modules.users.user_model import User


# --------------------------------------------------------------- 회원 관리
class AdminService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._repository = AdminRepository(db)

    def list_users(
        self,
        page: int = 1,
        size: int = 20,
        keyword: str | None = None,
    ) -> list[User]:
        """관리자용 전체 회원 목록 조회."""

        return self._repository.list_users(page=page, size=size, keyword=keyword)

    def count_users(self, keyword: str | None = None) -> int:
        """검색 조건에 해당하는, 전체 회원 수 조회."""
        return self._repository.count_users(keyword=keyword)

    def get_user(self, user_id: int) -> User:
        """관리자용 회원 상세 조회."""
        return self._get_user_id(user_id)

    def update_user_status(
        self,
        user_id: int,
        user_status: int,
    ) -> User:
        """관리자용 회원 상태(0 / 1 / 2 / 3 / 4 / 8 / 9) 변경.
        회원 탈퇴용, 소프트 딜리트 역할을 대신한다."""

        user = self._get_user_id(user_id)
        user.user_status = user_status

        try:
            self._db.commit()
            self._db.refresh(user)

        except Exception as exc:
            self._db.rollback()
            raise AppError("회원 상태 변경 중 오류가 발생했습니다.") from exc

        return user

    # --------------------------------------------------------------- 제재 관리

    def get_sanctions(self, user_id: int) -> list[AdminSanctionResponse]:
        """관리자용 회원 제재 이력 조회."""

        # 존재하는 회원에게 제재 이력이 없으면 빈 목록을 반환한다.
        self._get_user_id(user_id)
        sanctions = self._repository.list_sanctions(user_id=user_id)
        return [AdminSanctionResponse.model_validate(item) for item in sanctions]

    def add_sanction(
        self,
        user_id: int,
        admin_id: int,
        data: AdminSanctionCreateRequest,
    ) -> AdminSanctionResponse:
        """신고를 근거로 대상 회원에게 제재를 등록한다."""

        with self._write_transaction("회원 제재 등록 중 오류가 발생했습니다."):
            self._get_user_id(user_id)

            report = self._repository.get_report(report_id=data.report_id)
            if report is None or report.reported_user_id != user_id:
                raise NotFoundError("대상 회원에 대한 신고를 찾을 수 없습니다.")

            sanction = self._repository.add_sanction(
                user_id=user_id,
                admin_id=admin_id,
                report_id=data.report_id,
                user_sanction_type=data.user_sanction_type,
                user_sanction_reason=data.user_sanction_reason,
                expires_at=data.expires_at,
            )

            self._db.flush()
            return AdminSanctionResponse.model_validate(sanction)

    def revoke_sanction(
        self,
        user_sanction_id: int,
        admin_id: int,
    ) -> AdminSanctionResponse:
        """관리자용 회원 제재 해제."""

        with self._write_transaction("회원 제재 해제 중 오류가 발생했습니다."):
            # 저장소에서 해제 시각과 해제한 관리자를 기록한다.
            sanction = self._repository.revoke_sanction(
                user_sanction_id=user_sanction_id,
                admin_id=admin_id,
            )
            if sanction is None:
                raise NotFoundError("제재 기록을 찾을 수 없습니다.")

            self._db.flush()
            return AdminSanctionResponse.model_validate(sanction)

    # --------------------------------------------------------------- 신고 관리

    def list_reports(
        self,
        page: int = 1,
        size: int = 20,
    ) -> list[AdminReportResponse]:
        """관리자용 신고 목록 조회."""

        reports = self._repository.list_reports(page=page, size=size)
        return [AdminReportResponse.model_validate(report) for report in reports]

    def get_report(self, report_id: int) -> AdminReportResponse:
        """관리자용 신고 상세 조회."""

        report = self._repository.get_report(report_id=report_id)
        if report is None:
            raise NotFoundError("신고를 찾을 수 없습니다.")

        return AdminReportResponse.model_validate(report)

    def resolve_report(
        self,
        report_id: int,
        admin_id: int,
        data: AdminReportResolveRequest,
    ) -> AdminReportResponse:
        """관리자용 신고 처리."""

        with self._write_transaction("신고 처리 중 오류가 발생했습니다."):
            # 신고 상태, 처리 사유, 처리 관리자와 처리 시각을 함께 저장한다.
            report = self._repository.resolve_report(
                report_id=report_id,
                admin_id=admin_id,
                report_status=data.report_status,
            )
            if report is None:
                raise NotFoundError("신고를 찾을 수 없습니다.")

            self._db.flush()
            return AdminReportResponse.model_validate(report)

    # --------------------------------------------------------------- 게시글 관리

    def list_posts(
        self,
        page: int = 1,
        size: int = 20,
    ) -> list[AdminPostResponse]:
        """숨김 및 소프트 삭제 상태를 포함한 관리자용 게시글 목록 조회."""

        posts = self._repository.list_posts(page=page, size=size)
        return [AdminPostResponse.model_validate(post) for post in posts]

    def update_post_status(
        self,
        post_id: int,
        admin_id: int,
        data: AdminPostStatusRequest,
    ) -> AdminPostResponse:
        """관리자용 게시글 소프트 삭제 및 복구."""

        with self._write_transaction("게시글 상태 변경 중 오류가 발생했습니다."):
            # 복구할 수 있도록 저장소는 삭제된 게시글도 조회한다.
            post = self._repository.update_post_status(
                post_id=post_id,
                admin_id=admin_id,
                post_status=data.post_status,
            )
            if post is None:
                raise NotFoundError("게시글을 찾을 수 없습니다.")

            self._db.flush()
            return AdminPostResponse.model_validate(post)

    def update_post_notice(
        self,
        post_id: int,
        admin_id: int,
        data: AdminPostNoticeRequest,
    ) -> AdminPostResponse:
        """게시글의 공지 여부를 변경한다."""

        with self._write_transaction("게시글 공지 여부 변경 중 오류가 발생했습니다."):
            post = self._repository.update_post_notice(
                post_id=post_id,
                admin_id=admin_id,
                post_is_notice=data.post_is_notice,
            )
            if post is None:
                raise NotFoundError("게시글을 찾을 수 없습니다.")

            self._db.flush()
            return AdminPostResponse.model_validate(post)

    # --------------------------------------------------------------- 공지 관리

    def list_notices(
        self,
        page: int = 1,
        size: int = 20,
    ) -> list[AdminNoticeResponse]:
        """관리자용 공지 목록 조회."""

        notices = self._repository.list_notices(page=page, size=size)
        return [AdminNoticeResponse.model_validate(notice) for notice in notices]

    def add_notice(
        self,
        admin_id: int,
        data: AdminNoticeCreateRequest,
    ) -> AdminNoticeResponse:
        """관리자용 신규 공지 작성."""

        with self._write_transaction("공지 작성 중 오류가 발생했습니다."):
            # 관리자를 작성자로 저장하고 공지 카테고리를 적용한다.
            notice = self._repository.add_notice(
                admin_id=admin_id,
                post_title=data.post_title,
                post_content=data.post_content,
            )

            self._db.flush()
            return AdminNoticeResponse.model_validate(notice)

    def update_notice(
        self,
        post_id: int,
        admin_id: int,
        data: AdminNoticeUpdateRequest,
    ) -> AdminNoticeResponse:
        """관리자용 공지 일부 수정 및 소프트 삭제."""

        # PATCH에서 실제로 전달된 필드만 꺼낸다.
        changes = data.model_dump(exclude_unset=True)
        if not changes:
            raise AppError("변경할 공지 정보를 입력해야 합니다.")
        if any(value is None for value in changes.values()):
            raise AppError("공지의 제목, 본문, 상태에 null을 지정할 수 없습니다.")

        with self._write_transaction("공지 수정 중 오류가 발생했습니다."):
            # 저장소는 공지 카테고리에 속한 게시글을 대상으로 변경한다.
            notice = self._repository.update_notice(
                post_id=post_id,
                admin_id=admin_id,
                changes=changes,
            )
            if notice is None:
                raise NotFoundError("공지를 찾을 수 없습니다.")

            self._db.flush()
            return AdminNoticeResponse.model_validate(notice)

    # --------------------------------------------------------------- 로그 관리

    def list_logs(
        self,
        page: int = 1,
        size: int = 20,
    ) -> list[AdminLogResponse]:
        """관리자용 활동 로그 목록 조회."""

        logs = self._repository.list_logs(page=page, size=size)
        return [AdminLogResponse.model_validate(log) for log in logs]

    # --------------------------------------------------------------- 내부 메서드

    @contextmanager
    def _write_transaction(self, error_message: str) -> Iterator[None]:
        """관리자 변경 작업을 커밋하고 실패하면 롤백한다."""

        try:
            yield
            self._db.commit()
        except SQLAlchemyError as exc:
            self._db.rollback()
            raise AppError(error_message) from exc
        except Exception:
            # NotFoundError 같은 기존 예외는 원래 타입으로 다시 올린다.
            self._db.rollback()
            raise

    # --------------------------------------------------------------- 내부 메서드
    def _get_user_id(self, user_id: int) -> User:
        """회원 조회용 공통 내부 메서드."""
        # DB에서 회원 조회
        user = self._repository.get_user(user_id)
        # 해당 회원이 존재하지 않다면 오류 출력
        if user is None:
            raise NotFoundError("회원을 찾을 수 없습니다.")
        return user
