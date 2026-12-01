from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.exceptions import AppError, NotFoundError
from app.modules.users.user_model import User
from app.modules.users.user_repository import UserRepository
from app.modules.users.user_schemas import UserWithdrawRequest
from app.modules.users.user_withdrawals_model import UserWithdrawal, WithdrawalType


class UserWithdrawalService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._repository = UserRepository(db)

    def withdraw_me(self, user_id: int, payload: UserWithdrawRequest) -> User:
        """회원 탈퇴 처리(탈퇴유예 기간으로 변경)."""

        # 1. 기존 users TABLE 에서 조회
        user = self._get_user_id(user_id)
        # 2. exc) 해당 회원이 비활성화 상태라면 오류 출력
        if user.user_status >= 8:
            raise AppError("이미 비활성화된 회원입니다.")
        # 3. 탈퇴 확정 예정일 계산
        now = datetime.now(UTC).replace(tzinfo=None)

        try:
            # 3. 탈퇴 유예 상태로 변경
            user.user_status = 8
            # 5. 탈퇴 예정일 및 사유 저장
            user.withdrawal_scheduled_at = now + timedelta(days=30)
            user.withdrawal_reason = payload.user_withdrawal_reason
            self._db.commit()
        except Exception as exc:
            self._db.rollback()
            raise AppError("회원 탈퇴 처리 중 오류가 발생했습니다.") from exc

        return user

    def finalize_withdrawal(self, user_id: int) -> UserWithdrawal:
        """탈퇴 유예기간 만료 후 회원 탈퇴 확정.
        users TABLE 의 email, nickname, password_hash 는 NULL 값으로 UPDATE
        user_withdrawals TABLE 에 새로 INSERT."""

        # 1. 회원 조회
        user = self._get_user_id(user_id)
        now = datetime.now(UTC).replace(tzinfo=None)

        # 2. 탈퇴 확정 가능 여부 확인
        if user.user_status != 8:
            raise AppError("탈퇴 유예 상태의 회원이 아닙니다.")
        if user.withdrawal_scheduled_at is None or user.withdrawal_scheduled_at > now:
            raise AppError("탈퇴 유예기간이 만료되지 않았습니다.")

        # 3. 데이터 보존 및 재가입 제한일 계산
        retention_until, rejoin_blocked_until = self._calculate_withdrawal_dates(
            WithdrawalType.NORMAL
        )

        # 4. 탈퇴 기록 객체 생성
        user_withdrawal = UserWithdrawal(
            user_id=user.user_id,
            user_withdrawal_email=user.user_email,
            user_withdrawal_nickname=user.user_nickname,
            user_role=user.user_role,
            user_withdrawal_type=WithdrawalType.NORMAL,
            user_withdrawal_reason=user.withdrawal_reason,
            retention_until=retention_until,
            rejoin_blocked_until=rejoin_blocked_until,
        )

        try:
            user.user_status = 9  # 5. 기존 회원 정보 제거
            user.user_email = None
            user.user_nickname = None
            user.user_password_hash = None
            user.withdrawal_scheduled_at = None  # 6. 탈퇴 관련 임시 데이터 초기화
            user.withdrawal_reason = None
            user.deleted_at = now  # 7. 실제 탈퇴 완료 시각 기록
            self._db.add(user_withdrawal)  # 8. 탈퇴 기록 INSERT
            self._db.commit()  # 9. 트랜잭션 확정
        except Exception as exc:
            self._db.rollback()
            raise AppError("회원 탈퇴 확정 처리 중 오류가 발생했습니다.") from exc

        return user_withdrawal

    def get_withdrawal(self, user_id: int) -> UserWithdrawal:
        """탈퇴 이력 조회."""
        user_withdrawal = self._get_user_withdrawal_id(user_id)
        return user_withdrawal

    # --------------------------------------------------------------- 내부 메서드
    def _get_user_id(self, user_id: int) -> User:
        """회원 조회용 공통 내부 메서드."""
        # DB에서 회원 조회
        user = self._repository.get_by_id(user_id)
        # 해당 회원이 존재하지 않다면 오류 출력
        if user is None:
            raise NotFoundError("회원을 찾을 수 없습니다.")
        return user

    def _get_user_withdrawal_id(self, user_id: int) -> UserWithdrawal:
        """회원 탈퇴이력 조회용 공통 내부 메서드."""
        # DB에서 회원 탈퇴이력 조회
        user_withdrawal = self._repository.get_user_withdrawal(user_id)
        # 해당 회원 탈퇴이력이 존재하지 않다면 오류 출력
        if user_withdrawal is None:
            raise NotFoundError("회원 탈퇴 이력을 찾을 수 없습니다.")
        return user_withdrawal

    def _calculate_withdrawal_dates(
        self,
        withdrawal_type: WithdrawalType,
    ) -> tuple[datetime | None, datetime | None]:
        """탈퇴 유형별 보관 만료일 및 재가입 제한일 계산."""

        now = datetime.now(UTC).replace(tzinfo=None)

        # 탈퇴 기록 보관 기간: 일반 탈퇴 - 5년(임시) / 제재 탈퇴 - 영구
        # datetime.timedelta(): 두 날짜의 차이를 계산하는 함수
        retention_until = (
            now + timedelta(days=365 * 5) if withdrawal_type == WithdrawalType.NORMAL else None
        )
        # 재가입 기간 제한: 일반 탈퇴 - 30일 / 제재 탈퇴 - 영구
        rejoin_blocked_until = now if withdrawal_type == WithdrawalType.NORMAL else None

        return retention_until, rejoin_blocked_until
