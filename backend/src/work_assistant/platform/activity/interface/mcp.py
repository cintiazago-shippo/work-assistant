"""The activity log over the app's MCP server (M2-D18): ``activity_log``."""

from collections.abc import Sequence
from datetime import datetime

from pydantic import AwareDatetime, BaseModel, Field

from work_assistant.platform.activity.application.use_cases import LogActivity, LogActivityHandler
from work_assistant.platform.activity.domain.entry import MAX_LINK, MAX_SUMMARY
from work_assistant.shared_kernel.application.mcp_tools import McpTool

SOURCE = "mcp"


class LogInput(BaseModel):
    summary: str = Field(
        min_length=1,
        max_length=MAX_SUMMARY,
        description="What the user did, e.g. 'Reviewed CET-88' or 'Pair session with Ana'.",
    )
    link: str | None = Field(
        default=None, max_length=MAX_LINK, description="An http(s) link to it (PR, ticket, doc)."
    )
    happened_at: AwareDatetime | None = Field(
        default=None, description="When it happened, ISO 8601 with offset (default now)."
    )


class LoggedOut(BaseModel):
    id: str
    kind: str
    summary: str
    happened_at: datetime


def activity_tools(*, log: LogActivityHandler) -> Sequence[McpTool]:
    async def log_activity(params: LogInput) -> LoggedOut:
        entry = await log(
            LogActivity(
                summary=params.summary,
                link=params.link,
                happened_at=params.happened_at,
                source=SOURCE,
            )
        )
        return LoggedOut(
            id=entry.id, kind=entry.kind, summary=entry.summary, happened_at=entry.occurred_at
        )

    return [
        McpTool(
            name="activity_log",
            title="Log an activity",
            description=(
                "Record something the user did in their work log (shows in the daily review)."
            ),
            input_model=LogInput,
            handler=log_activity,
        )
    ]
