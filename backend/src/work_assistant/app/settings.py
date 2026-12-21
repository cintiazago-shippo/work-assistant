"""Application settings, loaded from environment variables prefixed with ``WA_``.

The session token is passed by the Electron main process through the environment
(``WA_SESSION_TOKEN``), not the command line, so it does not show up in process lists.
"""

import shutil
import sys
from functools import cached_property
from pathlib import Path
from typing import Literal

import tzlocal
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


def _own_executable() -> str:
    """The frozen binary when packaged, else the installed entry script."""
    if getattr(sys, "frozen", False):
        return sys.executable
    script = Path(sys.argv[0]) if sys.argv and sys.argv[0] else None
    if script is not None and script.name == "work-assistant-server" and script.exists():
        return str(script.resolve())
    return shutil.which("work-assistant-server") or "work-assistant-server"


LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="WA_", env_file=".env", extra="ignore")

    host: Literal["127.0.0.1"] = "127.0.0.1"  # never bind to other interfaces (SEC-NFR-01)
    port: int = Field(default=58765, ge=1, le=65535)
    session_token: SecretStr = Field(min_length=16)
    log_level: LogLevel = "INFO"
    log_json: bool = True
    data_dir: Path = Path.home() / ".work-assistant"
    database_url: str | None = None
    #: IANA timezone for day boundaries; the desktop app passes the OS timezone.
    timezone: str = Field(default_factory=tzlocal.get_localzone_name)
    #: None = every installed module. A list enables only those (others stay migrated).
    enabled_modules: list[str] | None = None
    #: Background jobs run at the same time by the in-process worker.
    jobs_concurrency: int = Field(default=2, ge=1, le=16)
    #: Jira site: issue keys in todos link to ``<jira_base_url>/browse/<KEY>`` (M1-D1).
    jira_base_url: str | None = "https://shippo.atlassian.net"
    #: GitHub REST API (S2.6); tests point it at a fake.
    github_api_url: str = "https://api.github.com"
    #: Atlassian's remote MCP server (S2.7); read-only for runs (M2-D17).
    atlassian_mcp_url: str = "https://mcp.atlassian.com/v2/mcp"
    #: The incident sources' MCP servers (S6.2): change one for another region, a proxy or a
    #: test server. Settings → Integrations → Incident sources connects to these.
    newrelic_mcp_url: str = "https://mcp.newrelic.com/mcp/"
    incidentio_mcp_url: str = "https://mcp.incident.io/mcp"
    slack_mcp_url: str = "https://mcp.slack.com/mcp"
    #: GitHub's hosted MCP server, read-only for runs (M2-D16).
    github_mcp_url: str = "https://api.githubcopilot.com/mcp/readonly"
    #: Agent runs at the same time; more wait in the queue (specs/04 §4).
    agents_max_parallel: int = Field(default=3, ge=1, le=10)
    #: Estimated USD per day for all agent runs; reaching it pauses them (M2-D4).
    agents_daily_budget_usd: float = Field(default=80.0, gt=0, le=1000)
    #: Default per-run budget for profiles that don't set one.
    agents_run_budget_usd: float = Field(default=5.0, gt=0, le=100)
    #: ``test`` only in automated tests: enables ``test_now_offset``.
    env: str = Field(default="prod", pattern=r"^(prod|dev|test)$")
    #: Hours added to the clock, end-to-end tests only (needs ``WA_ENV=test``): e.g. 24 lives
    #: "tomorrow" to test the start of a day (S4.4).
    test_now_offset: float = Field(default=0.0, ge=-48, le=48)
    #: When a work day starts, ``HH:MM`` in ``timezone`` (M4-D6): work before it counts for
    #: the day before.
    day_starts_at: str = Field(default="04:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    #: GitHub organizations the daily review (and Impact) read, comma-separated (M4-D4).
    github_orgs: str = "goshippo"
    #: How many months back Impact's first GitHub import reads (M3.5-D9).
    impact_backfill_months: int = Field(default=6, ge=1, le=24)
    #: What Impact's automatic complexity ratings may spend a day, in USD (M3.5-D17); *Rate*
    #: and *Re-rate* aren't counted. The daily agent budget applies to both.
    impact_rating_daily_usd: float = Field(default=5.0, ge=0, le=100)
    #: Where Tasks looks for git repositories (decision D3, TSK-FR-02).
    repos_root: Path = Path("~/dev/projects")
    #: The backend executable; ``<it> mcp`` runs the app MCP server's stdio bridge (M2-D18).
    executable: str = Field(default_factory=_own_executable)
    allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:51730", "app://work-assistant"]
    )

    @cached_property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"
