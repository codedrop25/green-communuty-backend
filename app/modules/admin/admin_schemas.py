from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.modules.users.user_model import UserRole


class AdminUserResponse(BaseModel):
    """관리자용 회원 조회 응답."""

    # SQLAlchemy 의 User 객체를 Pydantic 응답 모델로 변환한다.
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    user_email: str | None


# 회원 한 명의 응답 구조와, 회원 목록의 응답구조를 분리.
class AdminUserListResponse(BaseModel):
    """관리자용 회원 목록 응답."""

    items: list[AdminUserResponse]
    total: int
    page: int
    size: int
    total_pages: int


class AdminUserDetailResponse(BaseModel):
    """관리자용 회원 단일 조회 응답."""

    # SQLAlchemy 의 User 객체를 Pydantic 응답 모델로 변환한다.
    model_config = ConfigDict(from_attributes=True)
    user_id: int
    user_email: EmailStr | None
    user_nickname: str | None
    user_role: UserRole
    user_status: int


class AdminUserStatusRequest(BaseModel):
    """회원 상태 수정용 요청."""

    user_status: Literal[0, 1, 2, 3, 8, 9]


UserSanctionType = Literal["WARNING", "SUSPENDED", "BANNED"]


class AdminSanctionCreateRequest(BaseModel):
    """관리자용 회원 제재 등록 요청."""

    report_id: int = Field(gt=0)
    user_sanction_type: UserSanctionType
    user_sanction_reason: str = Field(min_length=1, max_length=500)
    expires_at: datetime | None = None


class AdminSanctionResponse(BaseModel):
    """관리자용 회원 제재 정보 응답."""

    model_config = ConfigDict(from_attributes=True)
    user_sanction_id: int
    reported_user_id: int
    user_sanction_type: UserSanctionType
    user_sanction_reason: str
    report_id: int
    expires_at: datetime | None
    revoked_at: datetime | None
    revoked_by_id: int | None
    created_at: datetime
    updated_at: datetime


# --------------------------------------------------------------- 신고 관리

ReportResolutionStatus = Literal["ACCEPTED", "REJECTED"]


class AdminReportResponse(BaseModel):
    """관리자용 신고 목록 및 상세 조회 응답."""

    model_config = ConfigDict(from_attributes=True)

    report_id: int
    reporter_user_id: int | None
    report_content_type: Literal["POST", "COMMENT", "USER"]

    post_id: int | None
    post_title: str | None
    post_content: str | None
    comment_id: int | None
    comment_content: str | None

    reported_user_id: int
    report_category: str
    report_reason: str | None
    report_status: Literal["PENDING", "ACCEPTED", "REJECTED"]

    user_sanction_type: Literal["WARNING", "SUSPENDED", "BANNED"] | None
    reviewer_user_id: int | None
    processed_at: datetime | None
    created_at: datetime


class AdminReportResolveRequest(BaseModel):
    """신고 승인 또는 반려 요청."""

    report_status: ReportResolutionStatus


# --------------------------------------------------------------- 게시글 관리

PostStatus = Literal["PUBLISHED", "HIDDEN", "DELETED"]


class AdminPostResponse(BaseModel):
    """관리자용 게시글 조회 및 변경 응답."""

    model_config = ConfigDict(from_attributes=True)
    post_id: int
    author_id: int
    post_title: str
    post_status: PostStatus
    post_is_notice: bool
    created_at: datetime
    updated_at: datetime


class AdminPostStatusRequest(BaseModel):
    """관리자용 게시글 상태 변경 요청."""

    post_status: PostStatus


# --------------------------------------------------------------- 공지 관리
class AdminPostNoticeRequest(BaseModel):
    """기존 게시글의 공지 지정 및 해제 요청."""

    post_is_notice: bool


class AdminNoticeResponse(AdminPostResponse):
    """관리자용 공지 조회 및 변경 응답."""

    post_content: str


class AdminNoticeCreateRequest(BaseModel):
    """신규 공지 등록 요청."""

    post_title: str = Field(min_length=1, max_length=200)
    post_content: str = Field(min_length=1)


class AdminNoticeUpdateRequest(BaseModel):
    """공지 제목, 본문, 상태의 일부 수정 요청."""

    post_title: str | None = Field(default=None, min_length=1, max_length=200)
    post_content: str | None = Field(default=None, min_length=1)
    post_status: PostStatus | None = None


# --------------------------------------------------------------- 로그 관리


class AdminLogResponse(BaseModel):
    """관리자용 활동 로그 조회 응답."""

    model_config = ConfigDict(from_attributes=True)

    log_id: int
    admin_id: int
    action: str

    # 특정 회원이나 게시글에 대한 작업이면 대상도 기록한다.
    target_type: str | None
    target_id: int | None

    created_at: datetime
