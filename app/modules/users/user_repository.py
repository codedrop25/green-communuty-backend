"""User DB 접근.

Repository 규칙:
    - 쿼리와 `flush()` 까지만 담당한다.
    - `commit()` / `rollback()` 은 호출하지 않는다. 트랜잭션 경계는 Service 의 책임이다.
"""

from collections.abc import Sequence

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.common.pagination import PageParams
from app.modules.users.user_model import User
from app.modules.users.user_withdrawals_model import UserWithdrawal, WithdrawalType


class UserRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def get_by_id(self, user_id: int) -> User | None:
        return self._db.get(User, user_id)

    def get_by_email(self, user_email: str) -> User | None:
        statement = select(User).where(User.user_email == user_email)
        return self._db.scalars(statement).one_or_none()

    def exists_by_email(self, user_email: str) -> bool:
        """존재 여부만 필요할 때 행 전체를 가져오지 않는다."""
        statement = select(func.count()).select_from(User).where(User.user_email == user_email)
        return bool(self._db.scalar(statement))

    def list_paginated(self, params: PageParams) -> tuple[list[User], int]:
        """목록과 전체 건수를 함께 돌려준다.

        `total` 은 페이지네이션 응답에 필요하므로 별도 COUNT 쿼리로 계산한다.
        """
        total = self._db.scalar(select(func.count()).select_from(User)) or 0
        statement = (
            select(User).order_by(User.user_id.desc()).offset(params.offset).limit(params.limit)
        )
        return list(self._db.scalars(statement).all()), total

    def add(self, user: User) -> User:
        """영속화하고 DB 가 채운 값(id, created_at)을 반영한다.

        `flush()` 는 INSERT 를 보내되 트랜잭션은 열어 둔다.
        덕분에 Service 가 이어지는 작업에서 `user.user_id` 를 쓸 수 있으면서도
        최종 commit 전까지는 롤백 가능한 상태가 유지된다.
        """
        self._db.add(user)
        self._db.flush()
        self._db.refresh(user)
        return user

    def flush(self) -> None:
        """수정된 엔티티의 변경사항을 DB 로 내보낸다 (commit 아님)."""
        self._db.flush()

    def get_user_withdrawal(self, user_id: int) -> UserWithdrawal | None:
        """회원 탈퇴 이력 조회."""
        statement = select(UserWithdrawal).where(UserWithdrawal.user_id == user_id)
        return self._db.scalar(statement)

    def get_withdrawals_by_email(self, user_email: str) -> Sequence[UserWithdrawal]:
        """동일 이메일의 전체 탈퇴 이력 조회."""
        statement = select(UserWithdrawal).where(UserWithdrawal.user_withdrawal_email == user_email)
        return self._db.scalars(statement).all()

    def exists_banned_email(self, user_email: str) -> bool:
        """제재 탈퇴된 이메일인지 확인."""
        statement = select(
            exists().where(
                UserWithdrawal.user_withdrawal_email == user_email,
                UserWithdrawal.user_withdrawal_type == WithdrawalType.BANNED,
            )
        )
        return bool(self._db.scalar(statement))

    def get_by_id_for_update(self, user_id: int) -> User | None:
        """회원 조회 및 행 잠금.
        SELECT *
        FROM users
        WHERE user_id = 1
        FOR UPDATE;"""
        statement = select(User).where(User.user_id == user_id).with_for_update()
        return self._db.scalars(statement).one_or_none()
