"""``ReviewWriter`` over the integrations ``GITHUB_REVIEW_WRITER`` facade: my ``gh`` login, the
only GitHub writes in the app (S5.5, SEC-NFR-16)."""

from collections.abc import Awaitable, Callable

from work_assistant.modules.reviews.application.ports import LineComment, ReviewPostFailed
from work_assistant.modules.reviews.domain.review_request import PrRef
from work_assistant.platform.integrations.api import (
    GITHUB_REVIEW_WRITER,
    GitHubNotConnected,
    GitHubRateLimited,
    GitHubReviewWriter,
    ReviewLineComment,
)
from work_assistant.shared_kernel.application.facades import FacadeRegistry
from work_assistant.shared_kernel.domain.errors import InvalidValue, NotFound


class FacadeReviewWriter:
    """Implements ``ReviewWriter``."""

    def __init__(self, facades: FacadeRegistry) -> None:
        self._facades = facades

    @property
    def _writer(self) -> GitHubReviewWriter:
        return self._facades.get(GITHUB_REVIEW_WRITER)

    async def submit(
        self, pr: PrRef, *, commit_id: str, event: str, body: str, comments: list[LineComment]
    ) -> str:
        posted = await _guard(
            lambda: self._writer.submit_review(
                pr.owner,
                pr.repo,
                pr.number,
                commit_id=commit_id,
                event=event,
                body=body,
                comments=[
                    ReviewLineComment(
                        c.file, c.line, "LEFT" if c.side == "old" else "RIGHT", c.body
                    )
                    for c in comments
                ],
            )
        )
        return posted.url

    async def file_comment(self, pr: PrRef, *, commit_id: str, file: str, body: str) -> None:
        await _guard(
            lambda: self._writer.file_comment(
                pr.owner, pr.repo, pr.number, commit_id=commit_id, path=file, body=body
            )
        )


async def _guard[T](call: Callable[[], Awaitable[T]]) -> T:
    try:
        return await call()
    except (GitHubNotConnected, GitHubRateLimited, NotFound, InvalidValue) as error:
        raise ReviewPostFailed(str(error)) from None
