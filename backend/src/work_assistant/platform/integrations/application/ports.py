"""Ports of the integrations platform (specs/04 §6)."""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from work_assistant.platform.integrations.domain.claude_code import ImportCandidate
from work_assistant.platform.integrations.domain.connection import (
    ConnectionId,
    Endpoint,
    HealthStatus,
    McpConnection,
    McpTool,
    Source,
    TokenSource,
)
from work_assistant.shared_kernel.application.ports import UnitOfWork
from work_assistant.shared_kernel.domain.errors import InvariantViolation


class ConnectionRepository(Protocol):
    async def add(self, connection: McpConnection) -> None:
        """Raises ``InvariantViolation`` when the name is taken."""
        ...

    async def get(self, connection_id: ConnectionId) -> McpConnection:
        """Raises ``NotFound``."""
        ...

    async def by_name(self, name: str) -> McpConnection | None: ...

    async def by_source(self, source: Source) -> McpConnection | None:
        """The connection imported from this file entry, if any."""
        ...

    async def all(self) -> list[McpConnection]:
        """By name."""
        ...

    async def save(self, connection: McpConnection, *, expected_version: int | None = None) -> None:
        """Raises ``ConcurrencyConflict``, or ``InvariantViolation`` when the name is taken."""
        ...

    async def remove(self, connection: McpConnection) -> None: ...


class IntegrationsUnitOfWork(UnitOfWork, Protocol):
    @property
    def connections(self) -> ConnectionRepository: ...


@dataclass(frozen=True, slots=True)
class Secrets:
    """A connection's secret values: env vars (stdio) and headers (remote)."""

    env: Mapping[str, str] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)

    @property
    def empty(self) -> bool:
        return not self.env and not self.headers


class SecretStore(Protocol):
    """The macOS Keychain (SEC-NFR-02). Values never reach Postgres, logs or responses."""

    async def get(self, connection_id: ConnectionId) -> Secrets: ...

    async def put(self, connection_id: ConnectionId, secrets: Secrets) -> None:
        """Replace the connection's secrets; empty ones remove the Keychain item."""
        ...

    async def delete(self, connection_id: ConnectionId) -> None: ...


@dataclass(frozen=True, slots=True)
class OAuthTarget:
    """A server that signs in with OAuth (M2-D11): its tokens are in the Keychain."""

    connection_id: ConnectionId
    url: str
    #: A pre-registered client id; otherwise the app registers itself.
    client_id: str | None = None


@dataclass(frozen=True, slots=True)
class ProbeTarget:
    endpoint: Endpoint
    env: Mapping[str, str] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)
    #: Use the stored OAuth tokens (refreshing them); never opens a browser.
    oauth: OAuthTarget | None = None
    #: Add a bearer token from this source (``gh``) and its fixed headers.
    token_source: TokenSource | None = None


@dataclass(frozen=True, slots=True)
class ProbeOutcome:
    status: HealthStatus
    tools: Sequence[McpTool] = ()
    error: str | None = None


class McpProbe(Protocol):
    async def check(self, target: ProbeTarget) -> ProbeOutcome:
        """Connect, list the tools, disconnect. Never raises: failures are outcomes."""
        ...


class ClaudeCodeConfig(Protocol):
    async def candidates(self, repo: str | None = None) -> list[ImportCandidate]:
        """Servers in ``~/.claude.json``, plus ``<repo>/.mcp.json`` when a repo is given.
        Raises ``InvalidValue`` when a file can't be read or isn't JSON."""
        ...


class CheckQueue(Protocol):
    async def check_later(self, connection_id: ConnectionId) -> None:
        """Check the connection in the background (job ``integrations.check_connection``)."""
        ...


class OAuthSignIn(Protocol):
    """Browser sign-in (M2-D11): discovery, client registration, PKCE, loopback redirect."""

    async def start(
        self,
        target: OAuthTarget,
        *,
        on_success: Callable[[str | None], Awaitable[None]],
        on_failure: Callable[[str], Awaitable[None]],
    ) -> str | None:
        """Start signing in and return the URL to open in the browser — or ``None`` when the
        server needs no sign-in. The flow goes on in the background; ``on_success(scopes)`` or
        ``on_failure(reason)`` is called when it ends (callback, cancel, 5-minute timeout).
        Raises ``InvalidValue`` when it can't even start (server unreachable…)."""
        ...

    async def cancel(self, connection_id: ConnectionId) -> bool:
        """Stop a sign-in in progress; ``False`` when there was none."""
        ...


class OAuthTokens(Protocol):
    async def forget(self, connection_id: ConnectionId) -> None:
        """Sign out: delete the tokens, keep the client registration."""
        ...

    async def delete(self, connection_id: ConnectionId) -> None:
        """Delete everything stored for the connection's sign-in."""
        ...

    async def set_client_secret(self, connection_id: ConnectionId, secret: str) -> None:
        """A pre-registered client's secret, for servers without dynamic registration (S6.2:
        Slack). Kept in the Keychain with the sign-in; used for the token exchange."""
        ...

    async def redirect_uri(self, connection_id: ConnectionId) -> str:
        """The loopback redirect URI sign-in will use (chosen now and kept), to register in a
        server's own app settings (Slack)."""
        ...


@dataclass(frozen=True, slots=True)
class ProxyUpstream:
    connection_id: ConnectionId
    url: str
    #: The connection signs in with OAuth (its stored tokens are used).
    oauth: bool = False
    client_id: str | None = None
    #: Or its bearer token comes from here (``gh``).
    token_source: TokenSource | None = None
    #: Stored header values, added by the proxy (they never reach the run).
    headers: Mapping[str, str] = field(default_factory=dict)
    #: Refuse ``tools/call`` of tools that don't read (M2-D17).
    read_only: bool = False
    #: Tools the server marked ``readOnlyHint`` at the last check (also allowed).
    read_tools: frozenset[str] = frozenset()


class McpProxyGrants(Protocol):
    """Runs reach OAuth servers through the backend (M2-D15)."""

    def open(self, run_id: str, upstreams: Mapping[str, ProxyUpstream]) -> Mapping[str, str]:
        """Let ``run_id`` use these servers; returns the proxy URL for each server name."""
        ...

    async def close(self, run_id: str) -> None:
        """The run ended: its URLs stop working."""
        ...


# ----------------------------------------------------------------------------- GitHub (S2.6)


class GitHubNotConnected(InvariantViolation):
    """``gh`` is missing, not logged in, or GitHub refused its token."""


class GitHubCli(Protocol):
    """The ``gh`` CLI's login (M2-D2). The token is never stored by the app."""

    def locate(self) -> str | None:
        """Path of ``gh``, if installed."""
        ...

    async def token(self, *, fresh: bool = False) -> str:
        """``gh auth token`` for github.com (cached a few minutes unless ``fresh``).
        Raises ``GitHubNotConnected`` with what to run."""
        ...


@dataclass(frozen=True, slots=True)
class GitHubUser:
    login: str
    name: str | None = None


@dataclass(frozen=True, slots=True)
class PullRequest:
    owner: str
    repo: str
    number: int
    title: str
    state: str  # open | closed | merged
    draft: bool
    author: str
    url: str
    base: str
    head: str
    head_sha: str
    mergeable_state: str | None
    requested_reviewers: tuple[str, ...]
    additions: int
    deletions: int
    updated_at: datetime
    #: For Impact (S3.5.1).
    created_at: datetime | None = None
    merged_at: datetime | None = None
    changed_files: int = 0
    #: The repository's default branch (a PR on another base is stacked).
    default_branch: str = ""
    #: Label names (S5.1: ``urgent`` raises a review's priority).
    labels: tuple[str, ...] = ()
    author_is_bot: bool = False
    #: The description, cut to 20,000 characters (Impact finds Jira keys in it, S3.5.2).
    body: str = ""


@dataclass(frozen=True, slots=True)
class PullRequestCommit:
    sha: str
    #: When it was written (the earliest is where a PR's cycle time starts, M3.5-D10).
    authored_at: datetime
    #: When it was (re)committed: pushes after a review count as review rounds.
    committed_at: datetime


@dataclass(frozen=True, slots=True)
class PullRequestComment:
    author: str
    author_is_bot: bool
    created_at: datetime
    #: ``review`` (on a line of the diff) or ``conversation``.
    kind: str


@dataclass(frozen=True, slots=True)
class PullRequestSummary:
    owner: str
    repo: str
    number: int
    title: str
    author: str
    url: str
    draft: bool
    updated_at: datetime
    #: From the search API (S4.1); None where a caller didn't ask for them.
    created_at: datetime | None = None
    merged_at: datetime | None = None
    author_is_bot: bool = False
    #: open | closed (the search API's state; merged ones have ``merged_at``).
    state: str = ""


@dataclass(frozen=True, slots=True)
class Review:
    author: str
    #: APPROVED | CHANGES_REQUESTED | COMMENTED | DISMISSED | PENDING
    state: str
    submitted_at: datetime | None
    author_is_bot: bool = False


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    #: queued | in_progress | completed (check runs); pending | completed (statuses)
    status: str
    #: success | failure | neutral | cancelled | skipped | timed_out | action_required |
    #: error | None while running
    conclusion: str | None
    url: str | None


@dataclass(frozen=True, slots=True)
class GitHubFile:
    owner: str
    repo: str
    path: str
    ref: str | None
    text: str
    url: str


@dataclass(frozen=True, slots=True)
class GitHubIssue:
    """An issue or a pull request's conversation (title, body, first comments)."""

    owner: str
    repo: str
    number: int
    title: str
    state: str
    author: str
    url: str
    body: str
    is_pull_request: bool
    #: ``"login: text"``, oldest first, at most 30.
    comments: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ChangedFile:
    path: str
    status: str
    additions: int
    deletions: int
    #: The file's unified diff; GitHub leaves it out for binary or very large files (S3.5.3).
    patch: str | None = None


class GitHubGateway(Protocol):
    """GitHub's REST API with the ``gh`` token (for M3 reviews and M5)."""

    async def file(self, owner: str, repo: str, path: str, ref: str | None = None) -> GitHubFile:
        """A text file's content (at most 1 MB). Raises ``NotFound``, ``InvalidValue``
        (binary or too large) (S3.4b)."""
        ...

    async def issue(self, owner: str, repo: str, number: int) -> GitHubIssue:
        """An issue or PR: title, body and the first 30 comments (S3.4b)."""
        ...

    async def pull_request_files(self, owner: str, repo: str, number: int) -> list[ChangedFile]:
        """The PR's changed files, at most 300 (S3.4b)."""
        ...

    async def whoami(self) -> GitHubUser: ...

    async def pull_request(self, owner: str, repo: str, number: int) -> PullRequest:
        """Raises ``NotFound``, ``GitHubNotConnected`` or ``GitHubRateLimited``."""
        ...

    async def review_requests(self) -> list[PullRequestSummary]:
        """Open PRs waiting for my review, newest update first."""
        ...

    async def my_teams(self) -> list[str]:
        """The teams I'm on, as ``org/slug`` (S5.1). Raises ``GitHubNotConnected`` when the
        token can't read them (no ``read:org``)."""
        ...

    async def review_requested_at(
        self, owner: str, repo: str, number: int, *, users: Sequence[str], teams: Sequence[str]
    ) -> datetime | None:
        """When a review was last requested from one of these users or team slugs, from the
        PR's timeline (at most 300 events read, newest kept); None if not found (S5.1)."""
        ...

    async def open_pulls_on_base(self, owner: str, repo: str, base: str) -> int:
        """How many open PRs target ``base`` (PRs stacked on a branch), at most 100 (S5.1)."""
        ...

    async def search_pull_requests(self, query: str, limit: int = 100) -> list[PullRequestSummary]:
        """PRs matching a GitHub search query (``is:pr`` is added), newest update first, at
        most ``limit`` (paged by 100) (S4.1, reused by M3.5)."""
        ...

    async def checks(self, owner: str, repo: str, number: int) -> list[Check]:
        """Check runs and commit statuses of the PR's head commit."""
        ...

    async def reviews(self, owner: str, repo: str, number: int) -> list[Review]:
        """The PR's reviews, oldest first (S3.7)."""
        ...

    async def pull_request_commits(
        self, owner: str, repo: str, number: int
    ) -> list[PullRequestCommit]:
        """The PR's commits, oldest first, at most 250 (GitHub's limit) (S3.5.1)."""
        ...

    async def pull_request_comments(
        self, owner: str, repo: str, number: int
    ) -> list[PullRequestComment]:
        """Review comments and conversation comments, at most 300 of each (S3.5.1)."""
        ...


@dataclass(frozen=True, slots=True)
class ReviewLineComment:
    path: str
    line: int
    #: ``RIGHT`` (added or unchanged lines) or ``LEFT`` (removed lines).
    side: str
    body: str


@dataclass(frozen=True, slots=True)
class PostedReview:
    id: int
    url: str


class GitHubReviewWriter(Protocol):
    """The only GitHub writes (S5.5, SEC-NFR-16): a review on a PR, after I clicked *Post
    review* in the preview. Never given to agents or the MCP server."""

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
        """One review (``COMMENT`` / ``APPROVE`` / ``REQUEST_CHANGES``) with its line
        comments. Raises ``GitHubNotConnected`` (with GitHub's reason), ``NotFound``."""
        ...

    async def file_comment(
        self, owner: str, repo: str, number: int, *, commit_id: str, path: str, body: str
    ) -> None:
        """A comment on a whole file (``subject_type: file``)."""
        ...


class GitHubRateLimited(InvariantViolation):
    def __init__(self, reset_at: datetime | None) -> None:
        when = f" until {reset_at:%H:%M} UTC" if reset_at else ""
        super().__init__(f"GitHub's rate limit is used up{when}")
        self.reset_at = reset_at


# ----------------------------------------------------------------------------- Atlassian (S2.7)


class JiraNotConnected(InvariantViolation):
    """Atlassian isn't connected or needs sign-in."""

    code = "JIRA_NOT_CONNECTED"


class McpToolError(Exception):
    """A tool answered with an error (``isError``)."""


class McpToolCaller(Protocol):
    async def call(
        self,
        target: OAuthTarget,
        tool: str,
        arguments: Mapping[str, object],
        *,
        service: str = "Atlassian",
        aliases: Mapping[str, Sequence[str]] | None = None,
        text_ok: bool = False,
        headers: Mapping[str, str] | None = None,
    ) -> object:
        """Call a tool with the stored sign-in and return its JSON result (or, with
        ``text_ok``, ``{"text": …}`` when it answers plain text). ``aliases`` renames an
        argument to the first of its other names that the tool's input schema has (S6.2).
        With ``headers`` (an API key from the Keychain, S6.2b) no OAuth sign-in is used.
        Raises ``McpToolError`` (tool error or no such tool), ``JiraNotConnected`` (needs
        sign-in / unreachable; the message names ``service``)."""
        ...


# ----------------------------------------------------------------------------- MCP reader (S6.2)


class McpSourceUnavailable(InvariantViolation):
    """The source's server isn't connected, needs sign-in, or can't be reached."""

    code = "SOURCE_UNAVAILABLE"

    def __init__(self, message: str, *, not_connected: bool = False) -> None:
        super().__init__(message)
        self.not_connected = not_connected


class McpToolRefused(InvariantViolation):
    """The tool isn't one that reads (INC-NFR-02), or the server doesn't have it."""

    code = "TOOL_REFUSED"


class McpReader(Protocol):
    """Read-only calls to an incident source's MCP server (S6.2, INC-NFR-02): New Relic,
    incident.io, Slack. Only tools that read (``readOnlyHint`` or the app's list) are called."""

    async def read(
        self,
        system: str,
        tool: str,
        arguments: Mapping[str, object],
        *,
        aliases: Mapping[str, Sequence[str]] | None = None,
    ) -> object:
        """The tool's JSON answer (or ``{"text": …}``). Raises ``McpSourceUnavailable``,
        ``McpToolRefused``, ``McpToolError``."""
        ...

    async def connected(self, system: str) -> bool:
        """A server for the system is connected, enabled and signed in."""
        ...


@dataclass(frozen=True, slots=True)
class JiraIssue:
    key: str
    summary: str
    status: str
    #: To Do | In Progress | Done
    status_category: str
    issue_type: str | None
    priority: str | None
    assignee: str | None
    project: str | None
    labels: tuple[str, ...]
    url: str
    updated_at: datetime | None
    #: Markdown, as Atlassian's MCP returns it (S3.1); None in search results.
    description_md: str | None = None
    components: tuple[str, ...] = ()
    parent_key: str | None = None
    #: For Impact (S3.5.2), from the ``evidence`` view.
    resolved_at: datetime | None = None
    points: float | None = None
    #: The older ``Epic Link`` field, when the site has it.
    epic_link: str | None = None
    #: Display names in the ``Copilot`` people field, when the site has it.
    copilots: tuple[str, ...] = ()
    parent_summary: str | None = None


@dataclass(frozen=True, slots=True)
class JiraFields:
    """Site-specific custom fields, found by name (S3.5.2, M3.5-D12/D13)."""

    copilot: str | None = None  # e.g. customfield_11380
    points: str | None = None


@dataclass(frozen=True, slots=True)
class ConfluencePage:
    title: str
    url: str
    markdown: str


class ConfluenceGateway(Protocol):
    """Confluence through Atlassian's MCP server and the app's sign-in, read-only (S3.4b)."""

    async def page(self, url: str) -> ConfluencePage:
        """Raises ``NotFound``, ``InvalidValue`` (not a Confluence URL) or
        ``JiraNotConnected``."""
        ...


@dataclass(frozen=True, slots=True)
class WebPage:
    url: str
    title: str | None
    #: Plain text (headings and lists kept as markdown).
    text: str
    content_type: str


class WebPages(Protocol):
    """Public web pages, fetched without signing in (S3.4b)."""

    async def fetch(self, url: str) -> WebPage:
        """Raises ``InvalidValue`` with the reason (not http(s), not text, too big, an HTTP
        error, unreachable)."""
        ...


@dataclass(frozen=True, slots=True)
class JiraComment:
    author: str
    body_md: str
    created_at: datetime | None


class JiraGateway(Protocol):
    """Jira through Atlassian's MCP server and the app's sign-in (S2.7)."""

    async def comments(self, key: str, *, limit: int = 20) -> list[JiraComment]:
        """The latest comments, newest first (``listJiraIssueComments``, read-only; S6.2).
        Raises ``NotFound`` or ``JiraNotConnected``."""
        ...

    async def issue(self, key: str) -> JiraIssue:
        """Raises ``NotFound`` or ``JiraNotConnected``."""
        ...

    async def my_open_issues(self) -> list[JiraIssue]:
        """Assigned to me, not done, most recently updated first (up to 50)."""
        ...

    async def me(self) -> str | None:
        """My display name in Atlassian (read-only), or None. Raises ``JiraNotConnected``."""
        ...

    async def fields(self) -> JiraFields:
        """The ``Copilot`` and story-points fields' ids, found by name (S3.5.2)."""
        ...

    async def search(self, jql: str, *, limit: int = 1000) -> list[JiraIssue]:
        """Issues matching ``jql`` with the ``evidence`` fields, paged (S3.5.2). Read-only.
        Raises ``JiraNotConnected`` or ``InvariantViolation`` (the search failed)."""
        ...
