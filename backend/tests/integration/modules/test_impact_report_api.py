"""The Impact page in one call and my curation, end to end (S3.5.4): a fake GitHub → Refresh →
the scripted rater → ``/impact/report`` (deliveries, complexity, groups, reviews) → pin and note
(IMP-FR-12 to IMP-FR-17, IMP-NFR-02, M3.5-D20, D23)."""

from datetime import timedelta

import httpx

from tests.integration.modules.test_impact_api import ME, first_of_last_month, item, refreshed
from tests.integration.modules.test_impact_rating_api import (  # noqa: F401 - fixtures
    API,
    app,
    client,
    fake,
    the_pr,
)
from tests.support.fake_github import FakeGitHubState


async def test_imp_fr_12_17_the_page_in_one_call_and_curation(
    client: httpx.AsyncClient,  # noqa: F811
    fake: FakeGitHubState,  # noqa: F811
) -> None:
    month = first_of_last_month()
    last = (month.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    merged = (month + timedelta(days=9)).isoformat()
    fake.search = {"merged": [item(233, ME, merged)], "reviewed": [item(9, "ana", merged)]}
    fake.pulls[233] = {"state": "merged", "author": ME, "files": ["src/a.py"], "conversation": []}
    fake.pulls[9] = {"state": "merged", "author": "ana", "reviews": ["COMMENTED"]}
    await refreshed(client)
    await the_pr(client, until="rated")

    query = f"from={month}&to={last}"
    page = (await client.get(f"{API}/report?{query}")).json()

    [d] = page["deliveries"]
    assert (d["kind"], d["ref"], d["group_kind"], d["group_key"]) == (
        "pr",
        "goshippo/rating#233",
        "repo",
        "goshippo/rating",
    )
    assert (d["rating"]["level"], d["pinned"], d["hidden"], d["note"]) == (
        "medium",
        False,
        False,
        None,
    )
    assert [p["external_id"] for p in d["prs"]] == ["goshippo/rating#233"]
    c = page["complexity"]
    assert (c["weighted"], c["deliveries"], c["unrated"], c["prs"]["medium"]) == (2, 1, 0, 1)
    assert (c["previous_weighted"], c["previous_deliveries"]) == (0, 0)
    assert [(g["kind"], g["title"], g["weighted"]) for g in page["epics"]] == [
        ("repo", "No ticket · goshippo/rating", 2)
    ]
    reviews = page["reviews"]
    assert reviews["prs"] == sum(r["prs"] for r in reviews["by_author"])

    # Pin and note it (IMP-FR-14); hidden stays in the numbers (M3.5-D23)
    pinned = await client.put(
        f"{API}/deliveries/{d['id']}/curation",
        json={"pinned": True, "note": "Cut p95 latency", "version": d["version"]},
    )
    assert pinned.status_code == 200, pinned.text
    assert (pinned.json()["pinned"], pinned.json()["note"]) == (True, "Cut p95 latency")
    stale = await client.put(
        f"{API}/deliveries/{d['id']}/curation", json={"hidden": True, "version": d["version"]}
    )
    assert stale.status_code == 412
    hidden = await client.put(f"{API}/deliveries/{d['id']}/curation", json={"hidden": True})
    assert hidden.status_code == 200
    too_long = await client.put(f"{API}/deliveries/{d['id']}/curation", json={"note": "x" * 281})
    assert too_long.status_code == 422

    page = (await client.get(f"{API}/report?{query}&compare=false")).json()
    [d] = page["deliveries"]
    assert (d["pinned"], d["hidden"], d["note"]) == (True, True, "Cut p95 latency")
    assert page["complexity"]["weighted"] == 2
    assert page["complexity"]["previous_weighted"] is None
