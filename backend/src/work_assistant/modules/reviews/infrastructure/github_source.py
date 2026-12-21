"""``ReviewSource`` over the integrations ``GITHUB`` facade: my ``gh`` login, GET only (S5.1).

Each sync reads every PR in the queue in full (about five calls a PR: details, checks,
timeline, PRs on its branch), well within GitHub's 5,000 calls an hour.
"""

import time
from collections.abc import Awaitable, Callable, Sequence

from work_assistant.modules.reviews.application.ports import (
    FoundPr,
    PrForReview,
    ReviewFile,
    SourceUnavailable,
)
from work_assistant.modules.reviews.domain.review_request import Ci, PrFacts, PrRef
from work_assistant.platform.integrations.api import (
    GITHUB,
    Check,
    GitHubGateway,
    GitHubNotConnected,
    GitHubRateLimited,
)
from work_assistant.shared_kernel.application.facades import FacadeRegistry
from work_assistant.shared_kernel.domain.errors import NotFound

#: How long my team list is kept (it rarely changes).
TEAMS_TTL_S = 24 * 3600.0
FAILED = {"failure", "timed_out", "cancelled", "action_required", "error", "startup_failure"}
#: GitHub's search answers at most 100 a page; a review queue is far smaller.
SEARCH_LIMIT = 100


class FacadeReviewSource:
    """Implements ``ReviewSource``."""

    def __init__(self, facades: FacadeRegistry, orgs: Sequence[str]) -> None:
        self._facades = facades
        self._orgs = " ".join(f"org:{o}" for o in orgs if o)
        self._teams: tuple[frozenset[str] | None, float] | None = None

    @property
    def _github(self) -> GitHubGateway:
        return self._facades.get(GITHUB)

    async def waiting_on_me(self) -> list[PrRef]:
        query = f"is:pr is:open archived:false review-requested:@me {self._orgs}".strip()
        found = await _guard(lambda: self._github.search_pull_requests(query, SEARCH_LIMIT))
        return [PrRef(p.owner, p.repo, p.number) for p in found]

    async def details(self, pr: PrRef) -> FoundPr | None:
        gh, o, r, n = self._github, pr.owner, pr.repo, pr.number
        try:
            data = await _guard(lambda: gh.pull_request(o, r, n))
        except NotFound:
            return None
        me = (await _guard(gh.whoami)).login
        requested = [x.lower() for x in data.requested_reviewers]
        to_me = me.lower() in requested
        slugs = [x[1:] for x in requested if x.startswith("@")]
        mine = await self._my_teams()
        teams = tuple(f"{o}/{s}" for s in slugs if mine is None or f"{o.lower()}/{s}" in mine)
        requested_at = await _guard(
            lambda: gh.review_requested_at(
                o, r, n, users=[me], teams=[t.split("/", 1)[1] for t in teams]
            )
        )
        checks = await _guard(lambda: gh.checks(o, r, n))
        stacked = await _guard(lambda: gh.open_pulls_on_base(o, r, data.head))
        facts = PrFacts(
            url=data.url,
            title=data.title,
            author=data.author,
            author_is_bot=data.author_is_bot,
            draft=data.draft,
            labels=data.labels,
            additions=data.additions,
            deletions=data.deletions,
            changed_files=data.changed_files,
            head_sha=data.head_sha,
            head_branch=data.head,
            ci=ci_state(checks),
            stacked=stacked,
            to_me=to_me,
            teams=teams,
        )
        return FoundPr(pr, facts, requested_at or data.created_at or data.updated_at)

    async def for_review(self, pr: PrRef) -> PrForReview:
        gh, o, r, n = self._github, pr.owner, pr.repo, pr.number
        data = await _guard(lambda: gh.pull_request(o, r, n))
        files = await _guard(lambda: gh.pull_request_files(o, r, n))
        return PrForReview(
            title=data.title,
            author=data.author,
            url=data.url,
            body=data.body,
            base=data.base,
            head=data.head,
            head_sha=data.head_sha,
            labels=data.labels,
            files=tuple(
                ReviewFile(f.path, f.status, f.additions, f.deletions, f.patch) for f in files
            ),
        )

    async def login(self) -> str:
        return (await _guard(self._github.whoami)).login

    async def _my_teams(self) -> frozenset[str] | None:
        """``org/slug`` in lower case; None when the token can't read them (no read:org):
        then every requested team is shown."""
        if self._teams and self._teams[1] > time.monotonic():
            return self._teams[0]
        try:
            teams: frozenset[str] | None = frozenset(
                t.lower() for t in await self._github.my_teams()
            )
        except (GitHubNotConnected, NotFound):
            teams = None
        except GitHubRateLimited as error:
            raise SourceUnavailable("GitHub is rate limiting", error.reset_at) from None
        self._teams = (teams, time.monotonic() + TEAMS_TTL_S)
        return teams


def ci_state(checks: Sequence[Check]) -> Ci:
    if not checks:
        return Ci.NONE
    if any(c.conclusion in FAILED for c in checks):
        return Ci.FAILING
    if any(c.status != "completed" for c in checks):
        return Ci.RUNNING
    return Ci.PASSING


async def _guard[T](call: Callable[[], Awaitable[T]]) -> T:
    try:
        return await call()
    except GitHubRateLimited as error:
        raise SourceUnavailable("GitHub is rate limiting", error.reset_at) from None
    except GitHubNotConnected as error:
        raise SourceUnavailable(str(error)) from None
