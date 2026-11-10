"""Comment DB 접근."""

from datetime import datetime

from sqlalchemy import Select, case, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.common.pagination import PageParams
from app.modules.comments.comment_model import Comment
from app.modules.users.user_model import User


class CommentRepository:
    """댓글 데이터 조회 및 저장을 담당하는 Repository."""

    def __init__(self, db: Session) -> None:
        # DB 연결 객체 저장
        self._db = db

    # 삭제 상태가 아닌 댓글 조회
    @staticmethod
    def _active() -> Select[tuple[Comment]]:
        return select(Comment).where(Comment.deleted_at.is_(None))

    # 댓글 정렬 기준
    @staticmethod
    def _comment_sort_key(
        comment: Comment,
    ) -> tuple[datetime, int]:
        return (
            comment.created_at,
            comment.comment_id,
        )

        # 댓글 번호로 댓글 1개 조회
    def get_by_id(
        self,
        comment_id: int,
    ) -> Comment | None:
        stmt = self._active().where(Comment.comment_id == comment_id)

        # 댓글이 있으면 반환, 없으면 None
        return self._db.scalars(stmt).one_or_none()

    # 삭제 여부와 관계없이 댓글 번호로 조회
    # 삭제된 부모 댓글의 기존 답글 조회에 사용
    def get_any_by_id(
        self,
        comment_id: int,
    ) -> Comment | None:
        stmt = select(Comment).where(
            Comment.comment_id == comment_id,
        )

        # 삭제된 댓글도 포함하여 반환
        return self._db.scalars(stmt).one_or_none()

    # 게시글 댓글 목록 조회
    def list_by_post(
        self,
        post_id: int,
        params: PageParams,
    ) -> tuple[list[Comment], int, dict[int, int]]:
        """게시글의 댓글을 페이지네이션해 조회한다."""

        # 일반 댓글과 답글을 구분하기 위한 comment 별칭
        reply = aliased(Comment)

        # 삭제되지 않은 답글 존재 여부 확인
        has_active_replies = (
            select(reply.comment_id)
            .where(
                #현재 일반 댓글에 달린 답글인지 확인
                reply.parent_comment_id == Comment.comment_id,
                # 삭제 상태가 아닌 답글만 조회
                reply.deleted_at.is_(None),
            )
            .exists()
        )

        # 일반 댓글 노출 조건
        # 삭제되지 않은 일반 댓글
        # 삭제되었지만 답글이 존재하는 일반 댓글
        visible_comments_condition = or_(
            Comment.deleted_at.is_(None),
            has_active_replies,
        )

                # 해당 게시글의 일반 댓글 노출 조건
        filters = [
            Comment.post_id == post_id,
            Comment.parent_comment_id.is_(None),
            visible_comments_condition,
        ]

        # 화면에 표시할 전체 일반 댓글 개수 조회
        total = (
            self._db.scalar(
                select(func.count())
                .select_from(Comment)
                .where(*filters)
            )
            or 0
        )

        # 해당 게시글의 일반 댓글 목록 조회
        stmt = select(Comment).where(*filters)

        # 댓글 목록 가져오기
        comments = list(self._db.scalars(stmt).all())

        # 댓글 등록 시간 순서로 정렬
        # 작성 시간이 같으면 댓글 번호 순서대로 정렬
        # order by, desc 연산이 많이 되어서 가지고 와서 로직으로 풀어라 효율 많이 떨어짐
        # 데이터가 많지 않으니까 서버 내에서 정렬 로직 돌려도 아무 문제 없음
        # DB마다 정렬 기본 설정 값이 있음 데이터를 미리 desc를 한 후에 조회 처리
        comments.sort(
            # 댓글 정렬 기준 함수 사용
            key=self._comment_sort_key,
            # 최신 댓글부터 나오게 정렬
            reverse=True,
        )

        # 현재 페이지에서 보여줄 댓글 목록 가져오기
        # 한 페이지에 보여줄 댓글 개수만큼 목록 노출
        comments = comments[params.offset : params.offset + params.limit]

        # 현재 페이지의 댓글 번호 목록
        comment_ids: list[int] = []

        for comment in comments:
            # 댓글 번호 목록에 추가
            comment_ids.append(comment.comment_id)

        # 각 댓글에 달린 답글 개수 조회
        reply_counts = self.count_replies_by_parents(comment_ids)

        # 댓글 목록, 전체 댓글 개수, 답글 개수 반환
        return (
            comments,
            total,
            reply_counts,
        )

    # 게시글 댓글들의 답글 개수 조회
    def count_replies_by_parents(
        self,
        parent_comment_ids: list[int],
    ) -> dict[int, int]:
        # 조회할 댓글이 없으면 빈 값 반환
        if not parent_comment_ids:
            return {}

        # 댓글별 답글 개수 조회
        stmt = (
            select(
                Comment.parent_comment_id,
                func.count(Comment.comment_id),
            )
            .where(
                # 현재 페이지의 댓글에 달린 답글만 조회
                Comment.parent_comment_id.in_(parent_comment_ids),
                # 삭제 상태가 아닌 답글만 조회
                Comment.deleted_at.is_(None),
            )
            # 댓글 번호별로 답글 개수 묶기
            .group_by(Comment.parent_comment_id)
        )

        # 답글 개수 조회
        rows = self._db.execute(stmt).all()

        # 댓글 번호와 답글 개수 저장
        reply_counts: dict[int, int] = {}

        for parent_comment_id, reply_count in rows:
            # 부모 댓글 번호가 있는 경우 저장
            if parent_comment_id is not None:
                reply_counts[parent_comment_id] = reply_count

        # 댓글별 답글 개수 반환
        return reply_counts

    # 답글 작성 시 기존 댓글 조회
    def get_parent_comment(
        self,
        parent_comment_id: int,
    ) -> Comment | None:
        stmt = self._active().where(Comment.comment_id == parent_comment_id)

        # 기존 댓글이 있으면 반환, 없으면 None
        return self._db.scalars(stmt).one_or_none()

    # 댓글에 달린 답글 목록 조회
    def list_by_parent(
        self,
        parent_comment_id: int,
    ) -> list[Comment]:
        stmt = self._active().where(Comment.parent_comment_id == parent_comment_id)

        # 답글 목록 반환
        return list(self._db.scalars(stmt).all())

    # 멘션 사용자 검색
    # @ 입력 시 현재 게시글 댓글 또는 답글 참여자 추천
    # @닉네임 입력 시 현재 게시글 참여자 중 닉네임 검색
    #
    # 최근 멘션 사용자 추천 기능 추후 추가 (Redis 적용 검토)
    # - 로그인 사용자가 최근 멘션한 사용자 기록 관리
    # - 최근 멘션 사용자 최대 5명 추천
    # - Redis 기록이 없으면 현재 게시글 참여자 추천
    # - 댓글 등록 완료 시 최근 멘션 기록 갱신
    # - 현재 게시글 참여자만 멘션 가능하도록 제한 유지
    #
    # 회원가입 및 프로필 수정 시 닉네임 중복 방지 정책 확인
    # - 멘션은 닉네임으로 사용자를 찾으므로 닉네임 고유성 필요
    def search_mention_users(
        self,
        post_id: int,
        user_nickname: str,
    ) -> list[User]:
        # 현재 게시글에 댓글 또는 답글을 작성한 사용자 ID 조회
        participant_ids = (
            select(Comment.author_id)
            .where(
                # 현재 게시글에 작성된 댓글만 조회
                Comment.post_id == post_id,
                # 삭제되지 않은 댓글만 조회
                Comment.deleted_at.is_(None),
            )
            # 동일 사용자가 댓글 여러 개 작성해도 중복 제거
            .distinct()
        )

        # 현재 게시글 참여자 중 활성 사용자만 조회
        stmt = select(User).where(
            # 위에서 추출한 댓글 작성자만 검색
            User.user_id.in_(participant_ids),
            # 활성 상태인 사용자만 조회
            User.user_is_active.is_(True),
        )

        # 닉네임을 입력한 경우 (@김, @김나눔 등)
        if user_nickname:
            # 입력한 닉네임이 포함된 사용자만 검색
            stmt = stmt.where(User.user_nickname.contains(user_nickname))

            # 추천 우선순위 적용
            stmt = stmt.order_by(
                case(
                    # 닉네임 완전 일치 우선
                    (User.user_nickname == user_nickname, 1),
                    # 입력한 글자로 시작하는 닉네임
                    (User.user_nickname.startswith(user_nickname), 2),
                    # 닉네임 중간에 입력한 글자가 포함된 경우
                    else_=3,
                ),
                # 같은 우선순위에서는 닉네임순
                User.user_nickname.asc(),
                # 닉네임까지 같으면 사용자 번호순
                User.user_id.asc(),
            )

        else:
            # @만 입력한 경우 사용자 번호순으로 추천
            stmt = stmt.order_by(User.user_id.asc())

        # 최대 5명만 추천
        stmt = stmt.limit(5)

        # 추천 사용자 목록 반환
        return list(self._db.scalars(stmt).all())

    # 멘션 대상 사용자 닉네임 정확히 조회
    # 현재 게시글에 댓글 또는 답글을 작성한 사용자만 멘션 허용
    def get_user_by_nickname(
        self,
        post_id: int,
        user_nickname: str,
    ) -> User | None:
        # 현재 게시글에 댓글 또는 답글을 작성한 사용자 ID 조회
        participant_ids = (
            select(Comment.author_id)
            .where(
                Comment.post_id == post_id,
                Comment.deleted_at.is_(None),
            )
            .distinct()
        )

        # 현재 게시글 참여자 중 정확히 일치하는 닉네임 조회
        stmt = (
            select(User)
            .where(
                # 현재 게시글 참여자만 허용
                User.user_id.in_(participant_ids),
                # 닉네임 정확히 일치
                User.user_nickname == user_nickname,
                # 활성 사용자만 허용
                User.user_is_active.is_(True),
            )
            .limit(1)
        )

        # 멘션 가능한 사용자 반환, 없으면 None
        return self._db.scalars(stmt).first()

    # 댓글 등록
    def add(
        self,
        comment: Comment,
    ) -> Comment:
        # 새 댓글을 DB 저장 대상으로 등록
        self._db.add(comment)

        # 현재 변경 내용을 DB에 먼저 반영
        self._db.flush()

        # DB에 저장된 최신 댓글 정보 다시 조회
        self._db.refresh(comment)

        # 저장된 댓글 반환
        return comment

    # 변경 내용 DB 반영
    def flush(self) -> None:
        self._db.flush()
