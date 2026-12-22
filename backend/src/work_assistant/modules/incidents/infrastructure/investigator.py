"""The investigator's outside world (S6.3): the ``incident-investigator`` profile through the
agents platform's facades, and the clones Tasks scans (``LOCAL_REPOS``) with the commit to
read. Read-only for the clone: ``git fetch`` adds objects, nothing else changes."""

import asyncio
import os
import shutil
import uuid
from pathlib import Path

import structlog

from work_assistant.modules.incidents.application.ports import AgentResult, Clone, ContextFile
from work_assistant.modules.tasks.api import LOCAL_REPOS
from work_assistant.platform.agents.api import AGENT_RUN, AGENT_RUNS, RunDocument, StartRun
from work_assistant.shared_kernel.application.facades import FacadeNotAvailable, FacadeRegistry
from work_assistant.shared_kernel.domain.errors import InvariantViolation
from work_assistant.shared_kernel.domain.values import WorkItemRef

log = structlog.get_logger(__name__)

PROFILE = "incident-investigator"
FETCH_TIMEOUT_S = 120.0
#: The run's instructions (the profile's prompt carries the rest).
INSTRUCTIONS = (
    "Investigate this incident from the files above and return the structured result: "
    "the summary, ranked hypotheses with evidence and a next check, timeline entries and "
    "new signals."
)


class PlatformInvestigatorAgent:
    """Implements ``InvestigatorAgent``. The files are written to
    ``<data>/runs/staging/<id>/``, which the run takes over and deletes when it ends."""

    def __init__(self, facades: FacadeRegistry, data_dir: Path, profile: str = PROFILE) -> None:
        self._facades = facades
        self._staging = data_dir / "runs" / "staging"
        self._profile = profile

    async def start(
        self,
        *,
        investigation_id: str,
        title: str,
        repo_path: str | None,
        commit: str | None,
        files: list[ContextFile],
    ) -> str:
        try:
            start = self._facades.get(AGENT_RUNS)
        except FacadeNotAvailable:
            raise InvariantViolation("agents are off, so the investigator can't run") from None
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
                    instructions=INSTRUCTIONS,
                    repo_path=repo_path,
                    start_point=commit,
                    owner=WorkItemRef("incidents", "investigation", investigation_id),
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

    async def result(self, agent_run_id: str) -> AgentResult:
        run = await self._facades.get(AGENT_RUN)(agent_run_id)
        return AgentResult(
            status=str(run.status),
            reason=run.status_reason,
            output=run.output,
            cost_usd=run.cost_usd,
        )


async def _git(*args: str, cwd: str, limit_s: float = 30) -> tuple[int, str]:
    process = await asyncio.create_subprocess_exec(
        "git",
        *args,
        cwd=cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )
    try:
        out, _ = await asyncio.wait_for(process.communicate(), limit_s)
    except TimeoutError:
        process.kill()
        await process.wait()
        return 124, "timed out"
    return process.returncode or 0, out.decode(errors="replace").strip()


class TasksLocalRepos:
    """Implements ``LocalRepos``: Tasks' clones, and the commit to read."""

    def __init__(self, facades: FacadeRegistry) -> None:
        self._facades = facades

    async def list(self) -> list[Clone]:
        try:
            found = await self._facades.get(LOCAL_REPOS)()
        except FacadeNotAvailable:
            return []
        return [Clone(c.path, c.name, c.base_branch, c.remote) for c in found]

    async def commit(self, path: str, sha: str | None) -> tuple[str | None, str | None]:
        if sha:
            code, out = await _git("cat-file", "-e", f"{sha}^{{commit}}", cwd=path)
            if code != 0:
                code, out = await _git(
                    "fetch", "--no-tags", "origin", cwd=path, limit_s=FETCH_TIMEOUT_S
                )
                if code != 0:
                    log.info("incidents.fetch_failed", repo=path, output=out[-500:])
            code, full = await _git("rev-parse", "--verify", f"{sha}^{{commit}}", cwd=path)
            if code == 0:
                return full, None
            note = f"the deployed commit {sha[:7]} isn't in the clone; read the default branch"
        else:
            note = None
        code, head = await _git("rev-parse", "--verify", "HEAD^{commit}", cwd=path)
        if code != 0:
            return None, "couldn't read the clone's commit"
        return head, note
