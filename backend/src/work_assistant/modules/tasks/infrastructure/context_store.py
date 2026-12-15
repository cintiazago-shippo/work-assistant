"""Context files and links' latest text on disk (S3.4b): ``<data>/context/<task-id>/``.
Runs get a copy of the chosen ones in ``<data>/runs/staging/<id>/``, which the agents
platform takes over."""

import asyncio
import shutil
import uuid
from collections.abc import Sequence
from pathlib import Path

from work_assistant.shared_kernel.domain.errors import InvalidValue, NotFound


class FileContextStore:
    """Implements ``ContextStore``."""

    def __init__(self, data_dir: Path) -> None:
        self._root = Path(data_dir)

    def _file(self, task_id: str, name: str) -> Path:
        if "/" in name or "\\" in name or name in ("", ".", ".."):
            raise InvalidValue(f"{name!r} is not a stored file name")
        if "/" in task_id or task_id in ("", ".", ".."):
            raise InvalidValue("bad task id")
        return self._root / "context" / task_id / name

    async def save(self, task_id: str, name: str, data: bytes) -> None:
        path = self._file(task_id, name)

        def write() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f".{path.name}.tmp")
            tmp.write_bytes(data)
            tmp.replace(path)

        await asyncio.to_thread(write)

    async def load(self, task_id: str, name: str) -> bytes:
        path = self._file(task_id, name)
        try:
            return await asyncio.to_thread(path.read_bytes)
        except FileNotFoundError:
            raise NotFound(f"{name} is missing from the task's context folder") from None

    async def delete(self, task_id: str, name: str) -> None:
        path = self._file(task_id, name)
        await asyncio.to_thread(path.unlink, missing_ok=True)

    async def stage(self, files: Sequence[tuple[str, bytes | str]]) -> str:
        """``(name in the folder, new text | stored name to copy)``. Stored names are
        ``<task-id>/<name>`` relative to the context folder."""
        folder = self._root / "runs" / "staging" / uuid.uuid4().hex

        def write() -> None:
            folder.mkdir(parents=True)
            for name, content in files:
                target = folder / Path(name).name
                if isinstance(content, bytes):
                    target.write_bytes(content)
                else:
                    task_id, stored = content.split("/", 1)
                    shutil.copyfile(self._file(task_id, stored), target)

        try:
            await asyncio.to_thread(write)
        except FileNotFoundError:
            await asyncio.to_thread(shutil.rmtree, folder, ignore_errors=True)
            raise NotFound("a context file is missing: remove it and add it again") from None
        return str(folder)
