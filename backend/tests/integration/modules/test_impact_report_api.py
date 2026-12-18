"""The Impact page in one call and my curation, end to end (S3.5.4): a fake GitHub → Refresh →
the scripted rater → ``/impact/report`` (deliveries, complexity, groups, reviews) → pin and note
(IMP-FR-12 to IMP-FR-17, IMP-NFR-02, M3.5-D20, D23)."""

from datetime import timedelta
from io import BytesIO

import httpx
from pptx import Presentation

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


async def test_imp_fr_20_the_deck_name_and_whats_next(
    client: httpx.AsyncClient,  # noqa: F811
    fake: FakeGitHubState,  # noqa: F811
) -> None:
    month = first_of_last_month()
    last = (month.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    merged = (month + timedelta(days=9)).isoformat()
    fake.search = {"merged": [item(233, ME, merged)], "reviewed": []}
    fake.pulls[233] = {"state": "merged", "author": ME, "files": ["src/a.py"], "conversation": []}
    await refreshed(client)
    await the_pr(client, until="rated")
    query = f"from={month}&to={last}"

    # The name on the slides: the suggestion until I set one (M3.5-D27)
    settings = (await client.get(f"{API}/settings")).json()
    assert settings["name"] is None
    assert settings["shown"] == settings["suggestion"] == "Cintia Zago"  # from GitHub
    saved = await client.put(f"{API}/settings", json={"name": " Cintia  Zago "})
    assert saved.json()["shown"] == "Cintia Zago"
    assert (await client.put(f"{API}/settings", json={"name": "x" * 81})).status_code == 422

    # What's next, per period (M3.5-D26)
    put = await client.put(f"{API}/whats-next?{query}", json={"text": "Roll out webhooks v2"})
    assert put.json() == {"text": "Roll out webhooks v2"}
    other = (await client.get(f"{API}/whats-next?from={last}&to={last}")).json()
    assert other == {"text": None}

    deck = (await client.get(f"{API}/deck?{query}")).json()
    assert deck["footer"] == "Cintia Zago · AI-assisted rating, reviewed by me"
    kinds = [s["kind"] for s in deck["slides"]]
    assert kinds == ["title", "summary", "complexity", "highlights", "epic", "closing"]
    assert deck["slides"][3]["cards"][0]["ref"] == "goshippo/rating#233"
    assert deck["slides"][-1]["whats_next"] == "Roll out webhooks v2"

    # The same deck as a PowerPoint file (IMP-FR-21, M3.5-D28)
    exported = await client.get(
        f"{API}/deck.pptx?{query}", headers={"Origin": "app://work-assistant"}
    )
    assert exported.status_code == 200, exported.text
    # the renderer is another origin: it reads the name only if CORS exposes the header
    assert "content-disposition" in exported.headers["access-control-expose-headers"].lower()
    assert exported.headers["content-type"] == (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    )
    title = deck["title"].replace("Impact · ", "")
    assert exported.headers["content-disposition"] == f'attachment; filename="Impact {title}.pptx"'
    pptx = Presentation(BytesIO(exported.content))
    assert len(pptx.slides) == len(kinds)
    assert pptx.core_properties.author == "Cintia Zago"

    # Hidden: on no slide (IMP-FR-14)
    pr_id = deck["slides"][3]["cards"][0]["id"]
    await client.put(f"{API}/deliveries/{pr_id}/curation", json={"hidden": True})
    deck = (await client.get(f"{API}/deck?{query}")).json()
    assert [s["kind"] for s in deck["slides"]] == ["title", "summary", "complexity", "closing"]
