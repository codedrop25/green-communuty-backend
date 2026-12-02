"""관리자 페이지의 컨트롤러 영역."""

from fastapi import APIRouter, Depends, Query

from app.common.dependencies import CurrentUser, DbSession, get_admin_user
from app.core.exceptions import ForbiddenError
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
    AdminUserDetailResponse,
    AdminUserListResponse,
    AdminUserResponse,
    AdminUserStatusRequest,
)
from app.modules.admin.admin_service import AdminService

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(get_admin_user)],
)


# --------------------------------------------------------------- 회원 관리
# ge: >= / le: <=
# admin: AdminUser 를 사용하지 않음에도 계속 넣는 이유는?
#        관리자 권한을 검사하기 위해 넣은 의존성으로
#        FastAPI 가 요청을 처리하기 전에 자동으로 실행.
#        -> router 에서 의존성 추가로 빼서 지금은 생략 가능.
@router.get("/users", response_model=AdminUserListResponse)
def list_users(
    db: DbSession,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None),
) -> AdminUserListResponse:
    """관리자용 전체 회원 목록 조회."""

    service = AdminService(db)
    users = service.list_users(page=page, size=size, keyword=keyword)
    total = service.count_users(keyword=keyword)  # 전체 회원 수 조회
    total_pages = (total + size - 1) // size  # 전체 페이지 수 계산

    return AdminUserListResponse(
        items=[AdminUserResponse.model_validate(user) for user in users],
        total=total,
        page=page,
        size=size,
        total_pages=total_pages,
    )


# 구현 완료.


@router.get("/users/{user_id}", response_model=AdminUserDetailResponse)
def get_user(user_id: int, db: DbSession) -> AdminUserDetailResponse:
    """관리자용 회원 상세 조회."""

    service = AdminService(db)
    user = service.get_user(user_id)

    return AdminUserDetailResponse.model_validate(user)


@router.patch("/users/{user_id}/update", response_model=AdminUserDetailResponse)
def update_user_status(
    user_id: int,
    current_user: CurrentUser,
    data: AdminUserStatusRequest,
    db: DbSession,
) -> AdminUserDetailResponse:
    """관리자용 회원 상태(0,1,2,3,8,9) 변경.
    회원 탈퇴용, 소프트 딜리트 역할을 대신한다."""

    if user_id == current_user.user_id:
        raise ForbiddenError("본인의 이용 상태는 변경할 수 없습니다.")
    service = AdminService(db)
    user = service.update_user_status(user_id, data.user_status)

    return AdminUserDetailResponse.model_validate(user)


# --------------------------------------------------------------- 제재 관리


@router.get("/sanctions/{user_id}", response_model=list[AdminSanctionResponse])
def get_sanctions(
    user_id: int,
    current_user: CurrentUser,
    db: DbSession,
) -> list[AdminSanctionResponse]:
    """대상 회원의 제재 이력을 조회한다."""

    return AdminService(db).get_sanctions(user_id=user_id)


@router.post(
    "/sanctions/{user_id}",
    response_model=AdminSanctionResponse,
    status_code=201,
)
def add_sanction(
    user_id: int,
    current_user: CurrentUser,
    data: AdminSanctionCreateRequest,
    db: DbSession,
) -> AdminSanctionResponse:
    """대상 회원에게 제재를 등록한다."""

    return AdminService(db).add_sanction(
        user_id=user_id,
        admin_id=current_user.user_id,
        data=data,
    )


@router.patch("/sanctions/{user_sanction_id}/revoke", response_model=AdminSanctionResponse)
def revoke_sanction(
    user_sanction_id: int,
    current_user: CurrentUser,
    db: DbSession,
) -> AdminSanctionResponse:
    """관리자용 회원 제재 해제."""

    service = AdminService(db)
    sanction = service.revoke_sanction(
        user_sanction_id=user_sanction_id,
        admin_id=current_user.user_id,
    )
    return AdminSanctionResponse.model_validate(sanction)


# --------------------------------------------------------------- 신고 관리


@router.get("/reports", response_model=list[AdminReportResponse])
def list_reports(
    db: DbSession,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
) -> list[AdminReportResponse]:
    """관리자용 신고 목록 조회."""

    service = AdminService(db)
    # 목록은 페이지 단위로 조회한다.
    reports = service.list_reports(page=page, size=size)
    return [AdminReportResponse.model_validate(report) for report in reports]


@router.get("/reports/{report_id}", response_model=AdminReportResponse)
def get_report(
    report_id: int,
    db: DbSession,
) -> AdminReportResponse:
    """관리자용 신고 상세 조회."""

    service = AdminService(db)
    # URL에서 받은 신고 ID로 상세 정보를 조회한다.
    report = service.get_report(report_id)
    return AdminReportResponse.model_validate(report)


@router.patch("/reports/{report_id}/resolve", response_model=AdminReportResponse)
def resolve_report(
    report_id: int,
    current_user: CurrentUser,
    data: AdminReportResolveRequest,
    db: DbSession,
) -> AdminReportResponse:
    """관리자용 신고 처리."""

    service = AdminService(db)
    # 신고 ID와 처리한 관리자 ID를 함께 넘겨 처리 이력을 남긴다.
    report = service.resolve_report(
        report_id=report_id,
        admin_id=current_user.user_id,
        data=data,
    )
    return AdminReportResponse.model_validate(report)


# --------------------------------------------------------------- 게시글 관리


@router.get("/posts", response_model=list[AdminPostResponse])
def list_posts(
    db: DbSession,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
) -> list[AdminPostResponse]:
    """관리자용 게시글 목록 조회."""

    service = AdminService(db)
    # 관리자 조회 조건에는 숨김 및 소프트 삭제된 게시글도 포함한다.
    posts = service.list_posts(page=page, size=size)
    return [AdminPostResponse.model_validate(post) for post in posts]


@router.patch("/posts/{post_id}", response_model=AdminPostResponse)
def update_post(
    post_id: int,
    current_user: CurrentUser,
    data: AdminPostStatusRequest,
    db: DbSession,
) -> AdminPostResponse:
    """관리자용 게시글 상태 변경."""

    service = AdminService(db)
    # 서비스에서 상태 전이를 검증하고 소프트 삭제 또는 복구를 처리한다.
    post = service.update_post_status(
        post_id=post_id,
        admin_id=current_user.user_id,
        data=data,
    )
    return AdminPostResponse.model_validate(post)


@router.patch("/posts/{post_id}/notice", response_model=AdminPostResponse)
def update_post_notice(
    post_id: int,
    current_user: CurrentUser,
    data: AdminPostNoticeRequest,
    db: DbSession,
) -> AdminPostResponse:
    """기존 게시글을 공지로 지정하거나 해제한다."""

    return AdminService(db).update_post_notice(
        post_id=post_id,
        admin_id=current_user.user_id,
        data=data,
    )


# --------------------------------------------------------------- 공지 관리


@router.get("/notices", response_model=list[AdminNoticeResponse])
def list_notices(
    db: DbSession,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
) -> list[AdminNoticeResponse]:
    """관리자용 공지 목록 조회."""

    service = AdminService(db)
    # 공지로 분류된 게시글만 조회한다.
    notices = service.list_notices(page=page, size=size)
    return [AdminNoticeResponse.model_validate(notice) for notice in notices]


@router.post("/notices", response_model=AdminNoticeResponse, status_code=201)
def add_notice(
    current_user: CurrentUser,
    data: AdminNoticeCreateRequest,
    db: DbSession,
) -> AdminNoticeResponse:
    """관리자용 신규 공지 작성."""

    service = AdminService(db)
    # 로그인한 관리자를 작성자로 사용하고 공지 분류는 서비스에서 지정한다.
    notice = service.add_notice(
        admin_id=current_user.user_id,
        data=data,
    )
    return AdminNoticeResponse.model_validate(notice)


@router.patch("/notices/{post_id}", response_model=AdminNoticeResponse)
def update_notice(
    post_id: int,
    current_user: CurrentUser,
    data: AdminNoticeUpdateRequest,
    db: DbSession,
) -> AdminNoticeResponse:
    """관리자용 공지 수정 및 소프트 삭제."""

    service = AdminService(db)
    # 공지인지 확인한 뒤 요청에 포함된 필드만 변경한다.
    notice = service.update_notice(
        post_id=post_id,
        admin_id=current_user.user_id,
        data=data,
    )
    return AdminNoticeResponse.model_validate(notice)


# --------------------------------------------------------------- 로그 관리


@router.get("/logs", response_model=list[AdminLogResponse])
def list_logs(
    db: DbSession,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
) -> list[AdminLogResponse]:
    """관리자용 활동 로그 목록 조회."""

    service = AdminService(db)
    # 최신 활동부터 조회하도록 서비스의 정렬 조건을 지정한다.
    logs = service.list_logs(page=page, size=size)
    return [AdminLogResponse.model_validate(log) for log in logs]
