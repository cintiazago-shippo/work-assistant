"""What I did on GitHub in a day, through the GITHUB facade (M4-D4, S4.1)."""

from datetime import UTC, datetime, timedelta

import pytest

from work_assistant.modules.performance.application.ports import GitHubUnavailable
from work_assistant.modules.performance.infrastructure.day_sources import GitHubDayReader
from work_assistant.platform.integrations.api import (
    GITHUB,
    GitHubNotConnected,
    GitHubUser,
    PullRequestSummary,
    Review,
)
from work_assistant.shared_kernel.application.facades import FacadeRegistry

START = datetime(2026, 12, 16, 7, tzinfo=UTC)
END = START + timedelta(days=1)
IN_DAY = START + timedelta(hours=5)


def pr(
    number: int, *, author: str = "cintia", merged: datetime | None = None
) -> PullRequestSummary:
    return PullRequestSummary(
        owner="goshippo",
        repo="rating",
        number=number,
        title=f"PR {number}",
        author=author,
        url=f"https://github.com/goshippo/rating/pull/{number}",
        draft=False,
        updated_at=IN_DAY,
        created_at=IN_DAY,
        merged_at=merged,
    )


class Gateway:
    def __init__(self) -> None:
        self.queries: list[tuple[str, int]] = []
        self.signed_in = True

    async def whoami(self) -> GitHubUser:
        return GitHubUser("cintia", "Cintia")

    async def search_pull_requests(self, query: str, limit: int = 100) -> list[PullRequestSummary]:
        if not self.signed_in:
            raise GitHubNotConnected("gh isn't logged in to GitHub: run `gh auth login`")
        self.queries.append((query, limit))
        if "is:merged" in query:
            return [pr(412, merged=IN_DAY)]
        if "reviewed-by" in query:
            return [pr(405, author="ana"), pr(409, author="bob")]
        return [pr(413)]

    async def reviews(self, owner: str, repo: str, number: int) -> list[Review]:
        if number == 405:
            return [
                Review("cintia", "COMMENTED", IN_DAY),
                Review("cintia", "APPROVED", IN_DAY + timedelta(hours=1)),
                Review("dan", "APPROVED", IN_DAY),
                Review("cintia", "PENDING", None),
            ]
        return [Review("cintia", "APPROVED", START - timedelta(hours=1))]  # the day before


@pytest.fixture
def gateway() -> Gateway:
    return Gateway()


def reader(gateway: Gateway) -> GitHubDayReader:
    facades = FacadeRegistry()
    facades.register(GITHUB, gateway)
    return GitHubDayReader(facades, ["goshippo"])


async def test_m4_d4_merged_opened_and_my_reviews_in_the_day(gateway: Gateway) -> None:
    rows = await reader(gateway).read(START, END)

    assert [(p.repo, p.number, p.at) for p in rows.merged] == [("goshippo/rating", 412, IN_DAY)]
    assert [p.number for p in rows.opened] == [413]
    (review,) = rows.reviews  # #409's only review was the day before
    assert (review.number, review.author, review.states) == (405, "ana", ("COMMENTED", "APPROVED"))
    assert review.at == IN_DAY + timedelta(hours=1)

    span = "2026-12-16T07:00:00+00:00..2026-12-17T07:00:00+00:00"
    assert gateway.queries == [
        (f"is:pr is:merged author:@me org:goshippo merged:{span}", 100),
        (f"is:pr author:@me org:goshippo created:{span}", 100),
        (f"is:pr reviewed-by:@me -author:@me org:goshippo updated:{span}", 30),
    ]


async def test_results_are_cached_unless_fresh(gateway: Gateway) -> None:
    day = reader(gateway)
    await day.read(START, END)
    await day.read(START, END)
    assert len(gateway.queries) == 3
    await day.read(START, END, fresh=True)
    assert len(gateway.queries) == 6


async def test_signed_out_is_unavailable(gateway: Gateway) -> None:
    gateway.signed_in = False
    with pytest.raises(GitHubUnavailable, match="gh auth login"):
        await reader(gateway).read(START, END)
