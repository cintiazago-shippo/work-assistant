"""``GitHubGateway`` over GitHub's REST API with the ``gh`` token (S2.6)."""

import base64
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import httpx2

from work_assistant.platform.integrations.application.ports import (
    ChangedFile,
    Check,
    GitHubCli,
    GitHubFile,
    GitHubIssue,
    GitHubNotConnected,
    GitHubRateLimited,
    GitHubUser,
    PostedReview,
    PullRequest,
    PullRequestComment,
    PullRequestCommit,
    PullRequestSummary,
    Review,
    ReviewLineComment,
)
from work_assistant.platform.integrations.infrastructure.github_cli import GhTokenAuth
from work_assistant.shared_kernel.domain.errors import InvalidValue, NotFound

API_VERSION = "2022-11-28"
WHOAMI_TTL_S = 300.0
MAX_ITEMS = 100
MAX_FILE_BYTES = 1_000_000
MAX_COMMENTS = 30
MAX_CHANGED_FILES = 300
MAX_COMMITS = 250  # GitHub lists at most 250 commits of a PR
MAX_PR_COMMENTS = 300
MAX_TIMELINE_PAGES = 3


class RestGitHubGateway:
    """Implements ``GitHubGateway``."""

    def __init__(
        self,
        gh: GitHubCli,
        api_url: str = "https://api.github.com",
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._gh = gh
        self._api_url = api_url.rstrip("/")
        self._transport = transport
        self._whoami: tuple[GitHubUser, float] | None = None

    async def whoami(self) -> GitHubUser:
        if self._whoami and self._whoami[1] > time.monotonic():
            return self._whoami[0]
        data = await self._get("/user")
        user = GitHubUser(data["login"], data.get("name"))
        self._whoami = (user, time.monotonic() + WHOAMI_TTL_S)
        return user

    async def pull_request(self, owner: str, repo: str, number: int) -> PullRequest:
        data = await self._get(f"/repos/{_part(owner)}/{_part(repo)}/pulls/{int(number)}")
        state = "merged" if data.get("merged_at") else data["state"]
        return PullRequest(
            owner=owner,
            repo=repo,
            number=data["number"],
            title=data["title"],
            state=state,
            draft=bool(data.get("draft")),
            author=(data.get("user") or {}).get("login", ""),
            url=data["html_url"],
            base=data["base"]["ref"],
            head=data["head"]["ref"],
            head_sha=data["head"]["sha"],
            mergeable_state=data.get("mergeable_state"),
            requested_reviewers=tuple(
                r["login"] for r in data.get("requested_reviewers") or [] if r.get("login")
            )
            + tuple(f"@{t['slug']}" for t in data.get("requested_teams") or [] if t.get("slug")),
            additions=int(data.get("additions") or 0),
            deletions=int(data.get("deletions") or 0),
            updated_at=_time(data["updated_at"]),
            created_at=_time(data["created_at"]) if data.get("created_at") else None,
            merged_at=_time(data["merged_at"]) if data.get("merged_at") else None,
            changed_files=int(data.get("changed_files") or 0),
            default_branch=((data["base"].get("repo") or {}).get("default_branch") or ""),
            labels=tuple(str(lb["name"]) for lb in data.get("labels") or [] if lb.get("name")),
            author_is_bot=_is_bot(data.get("user")),
            body=str(data.get("body") or "")[:20_000],
        )

    async def review_requests(self) -> list[PullRequestSummary]:
        return await self.search_pull_requests("is:open review-requested:@me archived:false")

    async def my_teams(self) -> list[str]:
        teams = await self._get("/user/teams", params={"per_page": str(MAX_ITEMS)})
        return [
            f"{(t.get('organization') or {}).get('login', '')}/{t['slug']}"
            for t in teams
            if t.get("slug")
        ]

    async def review_requested_at(
        self, owner: str, repo: str, number: int, *, users: Sequence[str], teams: Sequence[str]
    ) -> datetime | None:
        wanted_users = {u.lower() for u in users}
        wanted_teams = {t.lower() for t in teams}
        latest: datetime | None = None
        for page in range(1, MAX_TIMELINE_PAGES + 1):
            events = await self._get(
                f"/repos/{_part(owner)}/{_part(repo)}/issues/{int(number)}/timeline",
                params={"per_page": str(MAX_ITEMS), "page": str(page)},
            )
            for event in events:
                if event.get("event") != "review_requested" or not event.get("created_at"):
                    continue
                user = str((event.get("requested_reviewer") or {}).get("login", "")).lower()
                team = str((event.get("requested_team") or {}).get("slug", "")).lower()
                if (user and user in wanted_users) or (team and team in wanted_teams):
                    at = _time(event["created_at"])
                    latest = at if latest is None or at > latest else latest
            if len(events) < MAX_ITEMS:
                break
        return latest

    async def open_pulls_on_base(self, owner: str, repo: str, base: str) -> int:
        pulls = await self._get(
            f"/repos/{_part(owner)}/{_part(repo)}/pulls",
            params={"state": "open", "base": base, "per_page": str(MAX_ITEMS)},
        )
        return len(pulls)

    async def search_pull_requests(self, query: str, limit: int = 100) -> list[PullRequestSummary]:
        q = query if "is:pr" in query.split() else f"is:pr {query}"
        found: list[PullRequestSummary] = []
        page = 1
        while len(found) < limit:
            data = await self._get(
                "/search/issues",
                params={
                    "q": q,
                    "sort": "updated",
                    "order": "desc",
                    "per_page": str(MAX_ITEMS),
                    "page": str(page),
                },
            )
            items = data.get("items", [])
            found.extend(_summary(item) for item in items)
            if len(items) < MAX_ITEMS or len(found) >= int(data.get("total_count") or 0):
                break
            page += 1
        return found[:limit]

    async def checks(self, owner: str, repo: str, number: int) -> list[Check]:
        pr = await self.pull_request(owner, repo, number)
        base = f"/repos/{_part(owner)}/{_part(repo)}/commits/{pr.head_sha}"
        runs = await self._get(f"{base}/check-runs", params={"per_page": str(MAX_ITEMS)})
        statuses = await self._get(f"{base}/status")
        found = [
            Check(r["name"], r["status"], r.get("conclusion"), r.get("html_url"))
            for r in runs.get("check_runs", [])
        ]
        for s in statuses.get("statuses", []):
            state = s["state"]
            found.append(
                Check(
                    s["context"],
                    "pending" if state == "pending" else "completed",
                    None if state == "pending" else state,
                    s.get("target_url"),
                )
            )
        return found

    async def reviews(self, owner: str, repo: str, number: int) -> list[Review]:
        items = await self._get(
            f"/repos/{_part(owner)}/{_part(repo)}/pulls/{number}/reviews",
            params={"per_page": str(MAX_ITEMS)},
        )
        return [
            Review(
                (item.get("user") or {}).get("login", ""),
                item.get("state", ""),
                _time(item["submitted_at"]) if item.get("submitted_at") else None,
                _is_bot(item.get("user")),
            )
            for item in items
        ]

    async def pull_request_commits(
        self, owner: str, repo: str, number: int
    ) -> list[PullRequestCommit]:
        path = f"/repos/{_part(owner)}/{_part(repo)}/pulls/{int(number)}/commits"
        found: list[PullRequestCommit] = []
        for items in await self._pages(path, MAX_COMMITS):
            for item in items:
                commit = item.get("commit") or {}
                authored = (commit.get("author") or {}).get("date")
                committed = (commit.get("committer") or {}).get("date") or authored
                if authored and committed:
                    found.append(
                        PullRequestCommit(item.get("sha", ""), _time(authored), _time(committed))
                    )
        return found

    async def pull_request_comments(
        self, owner: str, repo: str, number: int
    ) -> list[PullRequestComment]:
        o, r, n = _part(owner), _part(repo), int(number)
        found: list[PullRequestComment] = []
        for kind, path in (
            ("review", f"/repos/{o}/{r}/pulls/{n}/comments"),
            ("conversation", f"/repos/{o}/{r}/issues/{n}/comments"),
        ):
            for items in await self._pages(path, MAX_PR_COMMENTS):
                found += [
                    PullRequestComment(
                        (c.get("user") or {}).get("login", ""),
                        _is_bot(c.get("user")),
                        _time(c["created_at"]),
                        kind,
                    )
                    for c in items
                    if isinstance(c, dict) and c.get("created_at")
                ]
        return found

    async def _pages(self, path: str, limit: int) -> list[list[Any]]:
        pages: list[list[Any]] = []
        for page in range(1, -(-limit // MAX_ITEMS) + 1):
            items = await self._get(path, params={"per_page": str(MAX_ITEMS), "page": str(page)})
            pages.append(items if isinstance(items, list) else [])
            if not isinstance(items, list) or len(items) < MAX_ITEMS:
                break
        return pages

    async def file(self, owner: str, repo: str, path: str, ref: str | None = None) -> GitHubFile:
        clean = "/".join(p for p in path.split("/") if p not in ("", ".", ".."))
        if not clean:
            raise InvalidValue("which file? the link has no path")
        params = {"ref": ref} if ref else None
        data = await self._get(f"/repos/{_part(owner)}/{_part(repo)}/contents/{clean}", params)
        if not isinstance(data, dict) or data.get("type") != "file":
            raise InvalidValue(f"{clean} is a folder, not a file: link a file")
        if int(data.get("size") or 0) > MAX_FILE_BYTES:
            raise InvalidValue(f"{clean} is larger than {MAX_FILE_BYTES // 1_000_000} MB")
        raw = base64.b64decode(data.get("content") or "")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise InvalidValue(f"{clean} isn't a text file") from None
        return GitHubFile(owner, repo, clean, ref, text, data.get("html_url") or "")

    async def issue(self, owner: str, repo: str, number: int) -> GitHubIssue:
        base = f"/repos/{_part(owner)}/{_part(repo)}/issues/{int(number)}"
        data = await self._get(base)
        comments = await self._get(f"{base}/comments", params={"per_page": str(MAX_COMMENTS)})
        state = data.get("state", "")
        pull = data.get("pull_request") or {}
        if pull.get("merged_at"):
            state = "merged"
        return GitHubIssue(
            owner=owner,
            repo=repo,
            number=int(data["number"]),
            title=data.get("title") or "",
            state=state,
            author=(data.get("user") or {}).get("login", ""),
            url=data.get("html_url") or "",
            body=(data.get("body") or "").strip(),
            is_pull_request=bool(pull),
            comments=tuple(
                f"{(c.get('user') or {}).get('login', '?')}: {(c.get('body') or '').strip()}"
                for c in comments[:MAX_COMMENTS]
                if isinstance(c, dict)
            ),
        )

    async def pull_request_files(self, owner: str, repo: str, number: int) -> list[ChangedFile]:
        path = f"/repos/{_part(owner)}/{_part(repo)}/pulls/{int(number)}/files"
        found: list[ChangedFile] = []
        for page in range(1, MAX_CHANGED_FILES // MAX_ITEMS + 1):
            items = await self._get(path, params={"per_page": str(MAX_ITEMS), "page": str(page)})
            found += [
                ChangedFile(
                    f["filename"],
                    f.get("status", ""),
                    int(f.get("additions") or 0),
                    int(f.get("deletions") or 0),
                    f.get("patch") if isinstance(f.get("patch"), str) else None,
                )
                for f in items
            ]
            if len(items) < MAX_ITEMS:
                break
        return found

    async def _get(self, path: str, params: dict[str, str] | None = None) -> Any:
        return await self._call("GET", path, params=params)

    async def _call(
        self,
        method: str,
        path: str,
        params: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
    ) -> Any:
        async with httpx2.AsyncClient(
            base_url=self._api_url,
            auth=GhTokenAuth(self._gh),
            transport=self._transport,
            timeout=httpx2.Timeout(20.0),
            headers={"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": API_VERSION},
        ) as client:
            try:
                response = await client.request(method, path, params=params, json=json)
            except httpx2.HTTPError as error:
                raise GitHubNotConnected(f"couldn't reach GitHub: {type(error).__name__}") from None
        if response.status_code == 401:
            raise GitHubNotConnected("GitHub refused gh's token: run `gh auth refresh`")
        if (
            response.status_code in (403, 429)
            and response.headers.get("x-ratelimit-remaining") == "0"
        ):
            reset = response.headers.get("x-ratelimit-reset")
            raise GitHubRateLimited(
                datetime.fromtimestamp(int(reset), UTC) if reset and reset.isdigit() else None
            )
        if response.status_code == 404:
            raise NotFound(f"GitHub has no {path} (or gh's login can't see it)")
        if response.status_code >= 400:
            message = _message(response)
            raise GitHubNotConnected(f"GitHub answered {response.status_code}: {message}")
        return response.json()


def _summary(item: dict[str, Any]) -> PullRequestSummary:
    owner, repo = item["repository_url"].rsplit("/", 2)[-2:]
    merged_at = (item.get("pull_request") or {}).get("merged_at")
    return PullRequestSummary(
        owner=owner,
        repo=repo,
        number=item["number"],
        title=item["title"],
        author=(item.get("user") or {}).get("login", ""),
        url=item["html_url"],
        draft=bool(item.get("draft")),
        updated_at=_time(item["updated_at"]),
        created_at=_time(item["created_at"]) if item.get("created_at") else None,
        merged_at=_time(merged_at) if merged_at else None,
        author_is_bot=_is_bot(item.get("user")),
        state=item.get("state") or "",
    )


def _is_bot(user: Any) -> bool:
    """GitHub marks apps as ``type: Bot``; their logins end in ``[bot]`` (M3.5-D11)."""
    if not isinstance(user, dict):
        return False
    return user.get("type") == "Bot" or str(user.get("login", "")).endswith("[bot]")


def _part(value: str) -> str:
    if not value or "/" in value or value in {".", ".."}:
        raise InvalidValue(f"{value!r} is not a GitHub owner or repository name")
    return value


def _time(raw: str) -> datetime:
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def _message(response: httpx2.Response) -> str:
    try:
        return str(response.json().get("message", ""))[:200]
    except ValueError:
        return response.text[:200]


class RestGitHubReviewWriter:
    """Implements ``GitHubReviewWriter`` with the same ``gh`` token and API as the reads
    (S5.5, SEC-NFR-16)."""

    def __init__(self, gateway: RestGitHubGateway) -> None:
        self._gateway = gateway

    async def submit_review(
        self,
        owner: str,
        repo: str,
        number: int,
        *,
        commit_id: str,
        event: str,
        body: str,
        comments: Sequence[ReviewLineComment],
    ) -> PostedReview:
        if event not in ("COMMENT", "APPROVE", "REQUEST_CHANGES"):
            raise InvalidValue(f"unknown review event {event}")
        payload: dict[str, Any] = {
            "commit_id": commit_id,
            "event": event,
            "comments": [
                {"path": c.path, "line": c.line, "side": c.side, "body": c.body} for c in comments
            ],
        }
        if body:
            payload["body"] = body
        data = await self._gateway._call(
            "POST", f"/repos/{owner}/{repo}/pulls/{int(number)}/reviews", json=payload
        )
        return PostedReview(int(data.get("id", 0)), str(data.get("html_url", "")))

    async def file_comment(
        self, owner: str, repo: str, number: int, *, commit_id: str, path: str, body: str
    ) -> None:
        await self._gateway._call(
            "POST",
            f"/repos/{owner}/{repo}/pulls/{int(number)}/comments",
            json={"commit_id": commit_id, "path": path, "body": body, "subject_type": "file"},
        )
