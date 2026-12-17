"""``GitHubReader`` over the integrations ``GITHUB`` facade: my ``gh`` login, GET only."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from datetime import date

from work_assistant.modules.impact.application.ports import (
    FileDiff,
    GitHubUnavailable,
    PrComment,
    PrDetail,
    PrDiff,
    PrRef,
    PrReview,
)
from work_assistant.platform.integrations.api import (
    GITHUB,
    GitHubGateway,
    GitHubNotConnected,
    GitHubRateLimited,
    PullRequestSummary,
)
from work_assistant.shared_kernel.application.facades import FacadeRegistry

#: The search API answers at most 1,000 results per query: one month at a time stays under.
SEARCH_LIMIT = 1000


class FacadeGitHubReader:
    """Implements ``GitHubReader``."""

    def __init__(self, facades: FacadeRegistry, orgs: Sequence[str]) -> None:
        self._facades = facades
        self._orgs = " ".join(f"org:{o}" for o in orgs if o)

    @property
    def _github(self) -> GitHubGateway:
        return self._facades.get(GITHUB)

    async def me(self) -> str:
        return (await _guard(self._github.whoami)).login

    async def merged_by_me(self, first: date, last: date) -> list[PrRef]:
        query = f"is:pr is:merged author:@me {self._orgs} merged:{first}..{last}"
        return [_ref(p) for p in await _guard(lambda: self._search(query))]

    async def reviewed_by_me(self, first: date, last: date) -> list[PrRef]:
        query = f"is:pr reviewed-by:@me -author:@me {self._orgs} updated:{first}..{last}"
        return [_ref(p) for p in await _guard(lambda: self._search(query))]

    async def merged_detail(self, ref: PrRef) -> PrDetail:
        gh, o, r, n = self._github, ref.owner, ref.repo, ref.number
        pr = await _guard(lambda: gh.pull_request(o, r, n))
        files, commits, reviews, comments = await asyncio.gather(
            _guard(lambda: gh.pull_request_files(o, r, n)),
            _guard(lambda: gh.pull_request_commits(o, r, n)),
            _guard(lambda: gh.reviews(o, r, n)),
            _guard(lambda: gh.pull_request_comments(o, r, n)),
        )
        return PrDetail(
            ref=ref,
            base=pr.base,
            default_branch=pr.default_branch,
            additions=pr.additions,
            deletions=pr.deletions,
            changed_files=pr.changed_files,
            files=[f.path for f in files],
            commits=[(c.authored_at, c.committed_at) for c in commits],
            reviews=[
                PrReview(v.author, v.state, v.submitted_at, v.author_is_bot)
                for v in reviews
                if v.submitted_at is not None
            ],
            comments=[PrComment(c.author, c.author_is_bot, c.kind) for c in comments],
            head_ref=pr.head,
            body=pr.body,
        )

    async def pr_text(self, owner: str, repo: str, number: int) -> tuple[str, str]:
        pr = await _guard(lambda: self._github.pull_request(owner, repo, number))
        return pr.head, pr.body

    async def pr_diff(self, owner: str, repo: str, number: int) -> PrDiff:
        gh = self._github
        pr, files = await asyncio.gather(
            _guard(lambda: gh.pull_request(owner, repo, number)),
            _guard(lambda: gh.pull_request_files(owner, repo, number)),
        )
        return PrDiff(
            body=pr.body,
            files=[FileDiff(f.path, f.additions, f.deletions, f.patch) for f in files],
        )

    async def review_detail(self, ref: PrRef) -> PrDetail:
        gh, o, r, n = self._github, ref.owner, ref.repo, ref.number
        reviews, comments = await asyncio.gather(
            _guard(lambda: gh.reviews(o, r, n)),
            _guard(lambda: gh.pull_request_comments(o, r, n)),
        )
        return PrDetail(
            ref=ref,
            base="",
            default_branch="",
            additions=0,
            deletions=0,
            changed_files=0,
            reviews=[
                PrReview(v.author, v.state, v.submitted_at, v.author_is_bot)
                for v in reviews
                if v.submitted_at is not None
            ],
            comments=[PrComment(c.author, c.author_is_bot, c.kind) for c in comments],
        )

    async def _search(self, query: str) -> list[PullRequestSummary]:
        return await self._github.search_pull_requests(query, limit=SEARCH_LIMIT)


def _ref(pr: PullRequestSummary) -> PrRef:
    return PrRef(
        owner=pr.owner,
        repo=pr.repo,
        number=pr.number,
        title=pr.title,
        url=pr.url,
        author=pr.author,
        author_is_bot=pr.author_is_bot,
        created_at=pr.created_at or pr.updated_at,
        updated_at=pr.updated_at,
        merged_at=pr.merged_at,
        state="merged" if pr.merged_at else (pr.state or "open"),
    )


async def _guard[T](call: Callable[[], Awaitable[T]]) -> T:
    """GitHub's errors → ``GitHubUnavailable`` (the import stops and keeps what it has).
    ``NotFound`` (a PR gone or out of reach) passes through: the importer skips that PR."""
    try:
        return await call()
    except GitHubRateLimited as error:
        raise GitHubUnavailable(
            f"GitHub rate limit — continues at {error.reset_at:%H:%M} UTC"
            if error.reset_at
            else "GitHub rate limit — try again later",
            error.reset_at,
        ) from None
    except GitHubNotConnected as error:
        raise GitHubUnavailable(f"{error}. Sign in with `gh auth login`") from None
