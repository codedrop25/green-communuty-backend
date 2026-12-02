"""이메일 인증 비즈니스 로직."""

import secrets

from redis import Redis
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, ConflictError
from app.core.security import hash_token
from app.modules.users.user_repository import UserRepository


class EmailVerificationService:
    def __init__(self, db: Session, redis: Redis) -> None:
        self._redis = redis
        self._users = UserRepository(db)

    def send_code(self, email: str) -> None:
        """이메일 인증번호 발급 및 재발송."""

        # 이메일 중복 검사
        if self._users.exists_by_email(email):
            raise ConflictError("이미 사용 중인 이메일입니다.")

        # 랜덤 인증번호 6자리 생성
        code = f"{secrets.randbelow(1000000):06d}"

        # Redis 저장에 사용할 Key 생성
        key = f"email:code:{email}"

        # 인증번호를 해시값으로 변환하여 Redis에 저장
        self._redis.set(key, hash_token(code), ex=300)

        # 개발 환경 테스트용 인증번호 출력
        print(f"이메일 인증번호: {code}")

    def verify_code(self, email: str, code: str) -> None:
        """이메일 인증번호 검증."""

        # Redis 저장 Key 생성
        key = f"email:code:{email}"

        # Redis에 저장된 인증번호 조회
        saved_code = self._redis.get(key)

        # 인증번호 존재 여부 확인
        if saved_code is None:
            raise BadRequestError("인증번호가 만료되었습니다.")

        # 입력한 인증번호를 해시값으로 변환하여 비교
        if saved_code != hash_token(code):
            raise BadRequestError("인증번호가 일치하지 않습니다.")

        # 인증 성공 시 사용한 인증번호 삭제
        self._redis.delete(key)
