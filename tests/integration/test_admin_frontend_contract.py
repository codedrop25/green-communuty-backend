"""Frontend administration contracts against an isolated MySQL schema."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.reports.report_model import Report
from app.modules.users.user_model import User, UserRole
from tests.integration.conftest import API

pytestmark = pytest.mark.integration


@pytest.fixture
def admin_context(
    signup: Callable[..., dict[str, str]], db_session: Session
) -> tuple[dict[str, str], User, User]:
    headers = signup("admin-contract@example.com", "관리자계약")
    signup("member-contract@example.com", "회원계약")
    admin = db_session.scalar(select(User).where(User.user_email == "admin-contract@example.com"))
    member = db_session.scalar(select(User).where(User.user_email == "member-contract@example.com"))
    assert admin is not None and member is not None
    admin.user_role = UserRole.ADMIN
    db_session.commit()
    return headers, admin, member


def test_member_routes_use_target_id_and_numeric_status(
    client: TestClient, admin_context: tuple[dict[str, str], User, User], db_session: Session
) -> None:
    headers, admin, member = admin_context
    path = f"{API}/admin/users/{member.user_id}"
    detail = client.get(path, headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["user_id"] == member.user_id
    updated = client.patch(f"{path}/update", headers=headers, json={"user_status": 8})
    assert updated.status_code == 200, updated.text
    assert updated.json()["user_status"] == 8
    db_session.refresh(admin)
    assert admin.user_status == 1
    assert (
        client.patch(
            f"{API}/admin/users/{admin.user_id}/update", headers=headers, json={"user_status": 8}
        ).status_code
        == 403
    )
    assert (
        client.patch(f"{path}/update", headers=headers, json={"user_status": 7}).status_code == 422
    )
    member.user_email = None
    member.user_nickname = None
    member.user_status = 9
    db_session.commit()
    assert client.get(path, headers=headers).json()["user_email"] is None
    assert client.get(f"{API}/admin/users", headers=headers).status_code == 200


def test_post_notice_and_log_contracts(
    client: TestClient, admin_context: tuple[dict[str, str], User, User]
) -> None:
    headers, admin, _member = admin_context
    created = client.post(
        f"{API}/admin/notices",
        headers=headers,
        json={"post_title": "계약 테스트 공지", "post_content": "본문"},
    )
    assert created.status_code == 201, created.text
    post_id = created.json()["post_id"]
    assert created.json()["post_is_notice"] is True
    assert created.json()["author_id"] == admin.user_id
    edited = client.patch(
        f"{API}/admin/notices/{post_id}", headers=headers, json={"post_content": "수정 본문"}
    )
    assert edited.json()["post_content"] == "수정 본문"
    for status in ("HIDDEN", "DELETED", "PUBLISHED"):
        changed = client.patch(
            f"{API}/admin/posts/{post_id}", headers=headers, json={"post_status": status}
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["post_status"] == status
    unmarked = client.patch(
        f"{API}/admin/posts/{post_id}/notice", headers=headers, json={"post_is_notice": False}
    )
    assert unmarked.json()["post_is_notice"] is False
    assert client.get(f"{API}/admin/notices", headers=headers).json() == []
    assert len(client.get(f"{API}/admin/posts", headers=headers).json()) == 1
    logs = client.get(f"{API}/admin/logs", headers=headers).json()
    assert {log["action"] for log in logs} == {
        "notice.create",
        "notice.update",
        "post.update_status",
        "notice.unmark",
    }


def test_reports_are_resolved_individually_and_sanctions_can_be_revoked(
    client: TestClient, admin_context: tuple[dict[str, str], User, User], db_session: Session
) -> None:
    headers, admin, member = admin_context
    reports = [
        Report(
            reporter_user_id=admin.user_id,
            reported_user_id=member.user_id,
            report_content_type="USER",
            report_category="OTHER",
            report_reason="확인 필요",
            post_title="",
            post_content="",
            comment_content="",
        )
        for _ in range(2)
    ]
    db_session.add_all(reports)
    db_session.commit()
    report_id = reports[0].report_id
    report_path = f"{API}/admin/reports/{report_id}"
    assert client.get(report_path, headers=headers).json()["report_id"] == report_id
    response = client.patch(
        f"{report_path}/resolve", headers=headers, json={"report_status": "ACCEPTED"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["reviewer_user_id"] == admin.user_id
    listed = client.get(f"{API}/admin/reports", headers=headers).json()
    assert {item["report_status"] for item in listed} == {"PENDING", "ACCEPTED"}
    assert (
        client.patch(
            f"{report_path}/resolve", headers=headers, json={"report_status": "REJECTED"}
        ).json()["report_status"]
        == "ACCEPTED"
    )
    created = client.post(
        f"{API}/admin/sanctions/{member.user_id}",
        headers=headers,
        json={
            "report_id": report_id,
            "user_sanction_type": "WARNING",
            "user_sanction_reason": "반복 게시",
            "expires_at": None,
        },
    )
    assert created.status_code == 201, created.text
    sanction_id = created.json()["user_sanction_id"]
    assert len(client.get(f"{API}/admin/sanctions/{member.user_id}", headers=headers).json()) == 1
    revoked = client.patch(f"{API}/admin/sanctions/{sanction_id}/revoke", headers=headers)
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["revoked_by_id"] == admin.user_id
    assert revoked.json()["revoked_at"] is not None
