"""Background checks through the job queue."""

from work_assistant.platform.integrations.domain.connection import ConnectionId
from work_assistant.shared_kernel.application.ports import JobQueue

CHECK_JOB = "integrations.check_connection"


class JobCheckQueue:
    """Implements ``CheckQueue``."""

    def __init__(self, jobs: JobQueue) -> None:
        self._jobs = jobs

    async def check_later(self, connection_id: ConnectionId) -> None:
        await self._jobs.enqueue(CHECK_JOB, connection_id=str(connection_id))
