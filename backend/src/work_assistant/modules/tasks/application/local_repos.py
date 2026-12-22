"""``LOCAL_REPOS``: the clones under the repos root that Tasks scans (M3-D3), for other
modules (Incidents' *Investigate with*, S6.3). Read-only."""

from dataclasses import dataclass

from work_assistant.modules.tasks.application.ports import RepoScanner


@dataclass(frozen=True)
class LocalClone:
    path: str
    name: str
    base_branch: str
    #: ``owner/name`` of ``origin``, when it has one.
    remote: str | None


class LocalReposQuery:
    def __init__(self, scanner: RepoScanner) -> None:
        self._scanner = scanner

    async def __call__(self, *, refresh: bool = False) -> list[LocalClone]:
        scan = await self._scanner.scan(refresh=refresh)
        return [LocalClone(r.path, r.name, r.base_branch, r.remote) for r in scan.repos]
