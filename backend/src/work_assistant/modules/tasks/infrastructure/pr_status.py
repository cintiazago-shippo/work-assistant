"""GitHub's view of a step's PR (S3.7, M3-D4): state, CI and review, read-only, through
the integrations platform's ``GITHUB`` facade (my ``gh`` login)."""

import re
from datetime import datetime

from work_assistant.modules.tasks.domain.steps import (
    PrState,
    PrSync,
    ci_state,
    review_state,
)
from work_assistant.platform.integrations.api import GITHUB
from work_assistant.shared_kernel.application.facades import FacadeNotAvailable, FacadeRegistry
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation

PR_URL = re.compile(r"https://[^/]+/([^/]+)/([^/]+)/pull/(\d+)")


class GitHubPullRequestStatus:
    """Implements ``PullRequestStatus``."""

    def __init__(self, facades: FacadeRegistry) -> None:
        self._facades = facades

    async def read(self, url: str, at: datetime) -> PrSync:
        found = PR_URL.match(url)
        if found is None:
            raise InvalidValue(f"not a GitHub pull request link: {url}")
        owner, repo, number = found.group(1), found.group(2), int(found.group(3))
        try:
            github = self._facades.get(GITHUB)
        except FacadeNotAvailable:
            raise InvariantViolation("GitHub isn't connected") from None
        pr = await github.pull_request(owner, repo, number)
        state = PrState(pr.state) if pr.state in {s.value for s in PrState} else PrState.OPEN
        checks = await github.checks(owner, repo, number) if state is PrState.OPEN else []
        reviews = await github.reviews(owner, repo, number) if state is PrState.OPEN else []
        return PrSync(
            state=state,
            ci=ci_state([(c.status, c.conclusion) for c in checks]),
            review=review_state([(r.author, r.state) for r in reviews]),
            base=pr.base,
            synced_at=at,
            merged_at=at if state is PrState.MERGED else None,
        )
