"""HTTP adapter of the integrations platform (``/api/v1/integrations``).

Secret values are write-only: requests may carry them, responses only carry their names.
"""

from dataclasses import asdict
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Query, Response, status
from pydantic import BaseModel, Field

from work_assistant.platform.integrations.application.atlassian import (
    AtlassianStatusHandler,
    AtlassianStatusView,
    ConnectAtlassianHandler,
)
from work_assistant.platform.integrations.application.github import (
    ConnectGitHubHandler,
    GitHubStatusHandler,
    GitHubStatusView,
)
from work_assistant.platform.integrations.application.incident_sources import (
    IncidentSourcesHandler,
    IncidentSourceView,
)
from work_assistant.platform.integrations.application.use_cases import (
    AddServer,
    AddServerHandler,
    CancelSignInHandler,
    CheckServerHandler,
    ImportCandidateView,
    ImportItem,
    ImportServers,
    ImportServersHandler,
    ListServersHandler,
    McpServerView,
    PreviewImportHandler,
    RemoveServerHandler,
    SecretInput,
    SignInHandler,
    SignOutHandler,
    UpdateServer,
    UpdateServerHandler,
)
from work_assistant.platform.integrations.domain.connection import (
    MAX_ARG,
    MAX_ARGS,
    HealthStatus,
    SourceKind,
    Transport,
)

IfMatch = Annotated[int | None, Header(description="Version the change is based on (412 if stale)")]


class ToolResponse(BaseModel):
    name: str
    description: str
    read_only: bool


class McpServerResponse(BaseModel):
    id: str
    name: str
    transport: Transport
    command: str | None
    args: list[str]
    cwd: str | None
    url: str | None
    env_names: list[str] = Field(description="Values are in the Keychain and never returned")
    header_names: list[str] = Field(description="Values are in the Keychain and never returned")
    oauth: bool
    oauth_client_id: str | None
    oauth_scopes: str | None = Field(description="Granted at the last sign-in")
    token_source: str | None = Field(description="gh: the token comes from the gh CLI")
    read_only: bool = Field(description="Runs may use only tools that read (M2-D17)")
    source: SourceKind
    source_path: str | None
    source_name: str | None
    enabled: bool
    status: HealthStatus
    checked_at: datetime | None
    error: str | None
    tools: list[ToolResponse]
    version: int
    created_at: datetime
    updated_at: datetime

    @staticmethod
    def of(view: McpServerView) -> "McpServerResponse":
        return McpServerResponse.model_validate(asdict(view))


class SecretField(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    value: str | None = Field(
        default=None,
        max_length=10_000,
        description="Omit (or null) to keep the stored value when editing",
    )


class AddServerRequest(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    transport: Transport
    command: str | None = Field(default=None, max_length=MAX_ARG)
    args: list[str] = Field(default_factory=list, max_length=MAX_ARGS)
    cwd: str | None = Field(default=None, max_length=MAX_ARG)
    url: str | None = Field(default=None, max_length=2000)
    env: list[SecretField] = Field(default_factory=list, max_length=50)
    headers: list[SecretField] = Field(default_factory=list, max_length=50)
    oauth: bool = False
    oauth_client_id: str | None = Field(default=None, max_length=200)
    read_only: bool = Field(default=False, description="Runs may use only tools that read")


class UpdateServerRequest(BaseModel):
    """Fields left out keep their value. ``env``/``headers`` replace the whole list."""

    name: str | None = Field(default=None, min_length=1, max_length=40)
    transport: Transport | None = None
    command: str | None = Field(default=None, max_length=MAX_ARG)
    args: list[str] | None = Field(default=None, max_length=MAX_ARGS)
    cwd: str | None = Field(default=None, max_length=MAX_ARG)
    url: str | None = Field(default=None, max_length=2000)
    env: list[SecretField] | None = Field(default=None, max_length=50)
    headers: list[SecretField] | None = Field(default=None, max_length=50)
    oauth: bool | None = None
    oauth_client_id: str | None = Field(default=None, max_length=200)
    read_only: bool | None = None
    enabled: bool | None = None


class ImportCandidateResponse(BaseModel):
    key: str
    name: str
    scope: str = Field(description="user | local | project")
    path: str | None
    original_name: str
    transport: Transport | None
    command: str | None
    args: list[str]
    url: str | None
    env_names: list[str]
    header_names: list[str]
    oauth: bool
    problems: list[str]
    existing_id: str | None
    name_taken: bool

    @staticmethod
    def of(view: ImportCandidateView) -> "ImportCandidateResponse":
        return ImportCandidateResponse.model_validate(asdict(view))


class ImportItemRequest(BaseModel):
    key: str = Field(min_length=1, max_length=4000)
    name: str | None = Field(default=None, min_length=1, max_length=40)


class ImportServersRequest(BaseModel):
    items: list[ImportItemRequest] = Field(min_length=1, max_length=100)
    repo: str | None = Field(default=None, max_length=4000)


class GitHubStatusResponse(BaseModel):
    cli_path: str | None = Field(description="Where gh is; null when it isn't installed")
    login: str | None = Field(description="Who gh is logged in as")
    name: str | None
    error: str | None = Field(description="Why it isn't connected, with what to run")
    server: McpServerResponse | None = Field(description="The github MCP server, once added")

    @staticmethod
    def of(view: GitHubStatusView) -> "GitHubStatusResponse":
        return GitHubStatusResponse(
            cli_path=view.cli_path,
            login=view.login,
            name=view.name,
            error=view.error,
            server=McpServerResponse.of(view.server) if view.server else None,
        )


class AtlassianStatusResponse(BaseModel):
    site_url: str | None = Field(description="The Jira site (setting jira_base_url)")
    server: McpServerResponse | None = Field(description="The atlassian MCP server, once added")

    @staticmethod
    def of(view: AtlassianStatusView) -> "AtlassianStatusResponse":
        return AtlassianStatusResponse(
            site_url=view.site_url,
            server=McpServerResponse.of(view.server) if view.server else None,
        )


class IncidentToolResponse(BaseModel):
    name: str
    available: bool = Field(description="The server lists it")


class IncidentSourceResponse(BaseModel):
    system: Literal["newrelic", "incidentio", "slack"]
    label: str
    url: str
    note: str
    needs_client: bool = Field(description="Slack: your app's client ID and secret are needed")
    auth: Literal["oauth", "api_key"] = Field(description="Signs in, or uses an API key")
    tools: list[IncidentToolResponse] = Field(description="The tools Incidents calls")
    server: McpServerResponse | None
    redirect_uri: str | None = Field(description="Slack: the redirect URL to add to the app")

    @staticmethod
    def of(view: IncidentSourceView) -> "IncidentSourceResponse":
        return IncidentSourceResponse(
            system=view.system,
            label=view.label,
            url=view.url,
            note=view.note,
            needs_client=view.needs_client,
            auth="api_key" if view.auth == "api_key" else "oauth",
            tools=[IncidentToolResponse(name=n, available=a) for n, a in view.tools],
            server=McpServerResponse.of(view.server) if view.server else None,
            redirect_uri=view.redirect_uri,
        )


class ConnectIncidentSourceRequest(BaseModel):
    client_id: str | None = Field(default=None, max_length=200)
    client_secret: str | None = Field(default=None, max_length=500)
    api_key: str | None = Field(
        default=None, max_length=500, description="incident.io: kept in the Keychain (S6.2b)"
    )


class SignInResponse(BaseModel):
    authorization_url: str | None = Field(
        description="Open in the default browser; null when the server needs no sign-in"
    )


def _secrets(fields: list[SecretField] | None) -> list[SecretInput] | None:
    return None if fields is None else [SecretInput(f.name, f.value) for f in fields]


def build_router(
    *,
    list_servers: ListServersHandler,
    add: AddServerHandler,
    update: UpdateServerHandler,
    remove: RemoveServerHandler,
    check: CheckServerHandler,
    preview: PreviewImportHandler,
    import_servers: ImportServersHandler,
    sign_in: SignInHandler,
    cancel_sign_in: CancelSignInHandler,
    sign_out: SignOutHandler,
    github_status: GitHubStatusHandler,
    connect_github: ConnectGitHubHandler,
    atlassian_status: AtlassianStatusHandler,
    connect_atlassian: ConnectAtlassianHandler,
    incident_sources: IncidentSourcesHandler,
) -> APIRouter:
    router = APIRouter()

    @router.get(
        "/mcp-servers", response_model=list[McpServerResponse], operation_id="listMcpServers"
    )
    async def list_items() -> list[McpServerResponse]:
        return [McpServerResponse.of(v) for v in await list_servers()]

    @router.post(
        "/mcp-servers",
        status_code=status.HTTP_201_CREATED,
        response_model=McpServerResponse,
        operation_id="addMcpServer",
    )
    async def add_item(body: AddServerRequest) -> McpServerResponse:
        """Add a server by hand; it is checked in the background."""
        view = await add(
            AddServer(
                name=body.name,
                transport=body.transport.value,
                command=body.command,
                args=body.args,
                cwd=body.cwd,
                url=body.url,
                env=_secrets(body.env) or [],
                headers=_secrets(body.headers) or [],
                oauth=body.oauth,
                oauth_client_id=body.oauth_client_id,
                read_only=body.read_only,
            )
        )
        return McpServerResponse.of(view)

    @router.get(
        "/mcp-servers/import-preview",
        response_model=list[ImportCandidateResponse],
        operation_id="previewMcpImport",
    )
    async def preview_items(
        repo: Annotated[
            str | None, Query(max_length=4000, description="Also read <repo>/.mcp.json")
        ] = None,
    ) -> list[ImportCandidateResponse]:
        """Servers in Claude Code's config (~/.claude.json, and a repo's .mcp.json)."""
        return [ImportCandidateResponse.of(v) for v in await preview(repo)]

    @router.post(
        "/mcp-servers:import",
        response_model=list[McpServerResponse],
        operation_id="importMcpServers",
    )
    async def import_items(body: ImportServersRequest) -> list[McpServerResponse]:
        """Copy the chosen servers into the app (secrets to the Keychain) and check them."""
        views = await import_servers(
            ImportServers([ImportItem(i.key, i.name) for i in body.items], repo=body.repo)
        )
        return [McpServerResponse.of(v) for v in views]

    @router.patch(
        "/mcp-servers/{server_id}",
        response_model=McpServerResponse,
        operation_id="updateMcpServer",
    )
    async def update_item(
        server_id: str, body: UpdateServerRequest, if_match: IfMatch = None
    ) -> McpServerResponse:
        view = await update(
            UpdateServer(
                server_id,
                expected_version=if_match,
                name=body.name,
                transport=body.transport.value if body.transport else None,
                command=body.command,
                args=body.args,
                cwd=body.cwd,
                url=body.url,
                env=_secrets(body.env),
                headers=_secrets(body.headers),
                oauth=body.oauth,
                oauth_client_id=body.oauth_client_id,
                read_only=body.read_only,
                enabled=body.enabled,
            )
        )
        return McpServerResponse.of(view)

    @router.delete(
        "/mcp-servers/{server_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        operation_id="removeMcpServer",
    )
    async def remove_item(server_id: str) -> Response:
        """Remove the server and its Keychain item."""
        await remove(server_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.post(
        "/mcp-servers/{server_id}:check",
        response_model=McpServerResponse,
        operation_id="checkMcpServer",
    )
    async def check_item(server_id: str) -> McpServerResponse:
        """Connect now and list the tools (takes up to 20 s)."""
        return McpServerResponse.of(await check(server_id))

    @router.post(
        "/mcp-servers/{server_id}:sign-in",
        response_model=SignInResponse,
        operation_id="signInMcpServer",
    )
    async def sign_in_item(server_id: str) -> SignInResponse:
        """Start signing in (OAuth). When the browser comes back the server is checked;
        ``Integrations.SignedIn`` / ``ConnectionChecked`` follow on the live stream."""
        return SignInResponse(authorization_url=await sign_in(server_id))

    @router.post(
        "/mcp-servers/{server_id}:cancel-sign-in",
        status_code=status.HTTP_204_NO_CONTENT,
        operation_id="cancelMcpSignIn",
    )
    async def cancel_sign_in_item(server_id: str) -> Response:
        await cancel_sign_in(server_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.post(
        "/mcp-servers/{server_id}:sign-out",
        response_model=McpServerResponse,
        operation_id="signOutMcpServer",
    )
    async def sign_out_item(server_id: str) -> McpServerResponse:
        """Delete the server's tokens from the Keychain."""
        return McpServerResponse.of(await sign_out(server_id))

    @router.get("/github", response_model=GitHubStatusResponse, operation_id="getGitHubStatus")
    async def get_github() -> GitHubStatusResponse:
        """The gh CLI's login and the github MCP server (S2.6)."""
        return GitHubStatusResponse.of(await github_status())

    @router.post(
        "/github:connect", response_model=GitHubStatusResponse, operation_id="connectGitHub"
    )
    async def post_connect_github() -> GitHubStatusResponse:
        """Add GitHub's read-only MCP server, authenticated with gh's token (M2-D16)."""
        return GitHubStatusResponse.of(await connect_github())

    @router.get(
        "/atlassian", response_model=AtlassianStatusResponse, operation_id="getAtlassianStatus"
    )
    async def get_atlassian() -> AtlassianStatusResponse:
        """The Jira site and the atlassian MCP server (S2.7)."""
        return AtlassianStatusResponse.of(await atlassian_status())

    @router.post(
        "/atlassian:connect",
        response_model=AtlassianStatusResponse,
        operation_id="connectAtlassian",
    )
    async def post_connect_atlassian() -> AtlassianStatusResponse:
        """Add (or adopt) Atlassian's MCP server, read-only for runs (M2-D17); sign in next."""
        return AtlassianStatusResponse.of(await connect_atlassian())

    @router.get(
        "/incident-sources",
        response_model=list[IncidentSourceResponse],
        operation_id="listIncidentSources",
    )
    async def list_incident_sources() -> list[IncidentSourceResponse]:
        """New Relic, incident.io and Slack: their read-only connections (S6.2)."""
        return [IncidentSourceResponse.of(v) for v in await incident_sources.list()]

    @router.post(
        "/incident-sources/{system}:connect",
        response_model=IncidentSourceResponse,
        operation_id="connectIncidentSource",
    )
    async def post_connect_incident_source(
        system: Literal["newrelic", "incidentio", "slack"], body: ConnectIncidentSourceRequest
    ) -> IncidentSourceResponse:
        """Add (or adopt) the source's MCP server, read-only (INC-NFR-02); sign in next.
        Slack takes your app's client ID and secret, incident.io an API key; secrets go to
        the Keychain."""
        return IncidentSourceResponse.of(
            await incident_sources.connect(
                system,
                client_id=body.client_id,
                client_secret=body.client_secret,
                api_key=body.api_key,
            )
        )

    return router
