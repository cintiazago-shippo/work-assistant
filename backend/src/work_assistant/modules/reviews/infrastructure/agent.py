"""``ReviewAgent``: the ``pr-reviewer`` profile through the agents platform's facades (S5.3)."""

import asyncio
import shutil
import uuid
from pathlib import Path

from work_assistant.modules.reviews.application.ports import Checkout, ContextFile, RunResult
from work_assistant.platform.agents.api import (
    AGENT_CANCEL,
    AGENT_RUN,
    AGENT_RUNS,
    RunDocument,
    StartRun,
)
from work_assistant.shared_kernel.application.facades import FacadeNotAvailable, FacadeRegistry
from work_assistant.shared_kernel.domain.errors import InvariantViolation
from work_assistant.shared_kernel.domain.values import WorkItemRef

PROFILE = "pr-reviewer"


class PlatformReviewAgent:
    """Implements ``ReviewAgent``. The PR and its diff are written to
    ``<data>/runs/staging/<id>/``, which the run takes over and deletes when it ends."""

    def __init__(self, facades: FacadeRegistry, data_dir: Path, profile: str = PROFILE) -> None:
        self._facades = facades
        self._staging = data_dir / "runs" / "staging"
        self._profile = profile

    async def start(
        self,
        *,
        request_id: str,
        title: str,
        instructions: str,
        checkout: Checkout,
        files: list[ContextFile],
    ) -> str:
        try:
            start = self._facades.get(AGENT_RUNS)
        except FacadeNotAvailable:
            raise InvariantViolation("agents are off, so the AI review can't run") from None
        folder = self._staging / uuid.uuid4().hex

        def write() -> None:
            folder.mkdir(parents=True)
            for f in files:
                (folder / Path(f.name).name).write_text(f.text, encoding="utf-8")

        await asyncio.to_thread(write)
        try:
            run = await start(
                StartRun(
                    profile=self._profile,
                    title=title,
                    instructions=instructions,
                    repo_path=checkout.repo_path,
                    start_point=checkout.commit,
                    owner=WorkItemRef("reviews", "review_request", request_id),
                    context_folder=str(folder),
                    context_docs=tuple(
                        RunDocument(f.name, f.title, "text", None, len(f.text), "characters")
                        for f in files
                    ),
                )
            )
        except BaseException:
            await asyncio.to_thread(shutil.rmtree, folder, ignore_errors=True)
            raise
        return run.id

    async def result(self, run_id: str) -> RunResult:
        run = await self._facades.get(AGENT_RUN)(run_id)
        return RunResult(
            status=str(run.status),
            reason=run.status_reason,
            output=run.output,
            cost_usd=run.cost_usd,
        )

    async def cancel(self, run_id: str) -> None:
        await self._facades.get(AGENT_CANCEL)(run_id)
