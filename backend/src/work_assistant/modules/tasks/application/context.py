"""Context documents (TSK-FR-15, M3-D20..D23): add links and files to a task, preview what
the agent gets, and prepare the chosen ones for a run."""

import re
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from work_assistant.modules.tasks.application.ports import (
    ContextStore,
    LinkReader,
    RunContext,
    RunDocument,
    TasksUnitOfWork,
)
from work_assistant.modules.tasks.domain.context import (
    MAX_FILE_BYTES,
    MAX_LINK_CHARS,
    ContextDoc,
    ContextFile,
    ContextKind,
    FileType,
    LastRead,
    check_url,
    clean_file_name,
    clean_title,
    file_type,
    link_kind,
)
from work_assistant.modules.tasks.domain.task import Task, TaskId
from work_assistant.shared_kernel.application.ports import Clock
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation

type UowFactory = Callable[[], TasksUnitOfWork]

KIND_LABEL = {
    ContextKind.CONFLUENCE: "Confluence",
    ContextKind.GITHUB: "GitHub",
    ContextKind.JIRA: "Jira",
    ContextKind.WEB: "web page",
    ContextKind.FILE: "file",
}
#: What a preview shows of a text (the agent gets up to ``MAX_LINK_CHARS``).
PREVIEW_CHARS = 20_000


def link_file(doc: ContextDoc) -> str:
    """Stored name of a link's latest text."""
    return f"{doc.id}.md"


def stored_file(doc: ContextDoc) -> str:
    """Stored name of a file document."""
    if doc.file is None:
        raise InvalidValue("not a file document")
    return f"{doc.id}-{doc.file.name}"


def link_markdown(doc: ContextDoc, text: str, at: datetime) -> str:
    """What the agent gets for a link: a short header, then the source's text (cut)."""
    cut = len(text) > MAX_LINK_CHARS
    body = text[:MAX_LINK_CHARS] + ("\n\n(cut: the source is longer)" if cut else "")
    return (
        f"# {doc.title}\n\n"
        f"Source: {doc.url} ({KIND_LABEL[doc.kind]})\n"
        f"Read: {at:%Y-%m-%d %H:%M} UTC\n\n---\n\n{body.strip()}\n"
    )


@dataclass(frozen=True)
class ContextView:
    id: str
    kind: ContextKind
    title: str
    url: str | None
    file: ContextFile | None
    added_at: datetime
    last_read: LastRead | None

    @staticmethod
    def of(doc: ContextDoc) -> "ContextView":
        return ContextView(
            doc.id, doc.kind, doc.title, doc.url, doc.file, doc.added_at, doc.last_read
        )


@dataclass(frozen=True)
class PreviewView:
    doc: ContextView
    #: The text the agent gets (first 20 000 characters); None for PDFs and images.
    text: str | None
    truncated: bool
    #: PDFs: pages counted in the file, when it can tell.
    pages: int | None = None


class _Handler:
    def __init__(
        self, uow: UowFactory, clock: Clock, reader: LinkReader, store: ContextStore
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._reader = reader
        self._store = store

    async def _task(self, task_id: str) -> Task:
        async with self._uow() as uow:
            return await uow.tasks.get(TaskId.parse(task_id))

    async def _read(self, task_id: str, doc: ContextDoc) -> tuple[str, LastRead]:
        """Reads a link now; stores and returns its text for the agent."""
        if doc.url is None:
            raise InvalidValue("not a link")
        read = await self._reader.read(doc.url, doc.kind)
        at = self._clock.now()
        markdown = link_markdown(doc, read.text, at)
        await self._store.save(task_id, link_file(doc), markdown.encode())
        return markdown, LastRead(at, len(read.text))


class AddContextLinkHandler(_Handler):
    """Reads the link first; one that can't be read is refused with why (M3-D22)."""

    async def __call__(self, task_id: str, url: str, title: str | None = None) -> ContextView:
        url = check_url(url)
        kind = link_kind(url)
        task = await self._task(task_id)
        if any(d.url == url for d in task.context):
            raise InvariantViolation(
                f"{url} is already in this task's context", code="CONTEXT_EXISTS"
            )
        task.check_context_room()
        read = await self._reader.read(url, kind)
        at = self._clock.now()
        doc = ContextDoc(
            id=uuid.uuid4().hex,
            kind=kind,
            title=clean_title(title or read.title, url),
            added_at=at,
            url=url,
            last_read=LastRead(at, len(read.text)),
        )
        await self._store.save(
            str(task.id), link_file(doc), link_markdown(doc, read.text, at).encode()
        )
        async with self._uow() as uow:
            task = await uow.tasks.get(task.id)
            task.add_context(doc, at)
            await uow.tasks.save(task)
            await uow.commit()
        return ContextView.of(doc)


@dataclass(frozen=True)
class UploadedFile:
    name: str
    media_type: str
    data: bytes


class AddContextFileHandler(_Handler):
    """Text, markdown, code, PDFs and images up to 20 MB (M3-D23)."""

    async def __call__(self, task_id: str, upload: UploadedFile) -> ContextView:
        name = clean_file_name(upload.name)
        kind = file_type(name)
        if len(upload.data) > MAX_FILE_BYTES:
            raise InvalidValue(f"{name} is larger than {MAX_FILE_BYTES // 1_000_000} MB")
        if not upload.data:
            raise InvalidValue(f"{name} is empty")
        chars = 0
        if kind is FileType.TEXT:
            try:
                chars = len(upload.data.decode("utf-8"))
            except UnicodeDecodeError:
                raise InvalidValue(f"{name} isn't UTF-8 text") from None
        at = self._clock.now()
        doc = ContextDoc(
            id=uuid.uuid4().hex,
            kind=ContextKind.FILE,
            title=clean_title(name, name),
            added_at=at,
            file=ContextFile(name, len(upload.data), upload.media_type or "", kind),
            last_read=LastRead(at, chars) if kind is FileType.TEXT else None,
        )
        task = await self._task(task_id)
        task.check_context_room()  # before writing the file; checked again when adding
        await self._store.save(str(task.id), stored_file(doc), upload.data)
        try:
            async with self._uow() as uow:
                task = await uow.tasks.get(task.id)
                task.add_context(doc, at)
                await uow.tasks.save(task)
                await uow.commit()
        except Exception:
            await self._store.delete(str(task.id), stored_file(doc))
            raise
        return ContextView.of(doc)


class RemoveContextHandler(_Handler):
    async def __call__(self, task_id: str, doc_id: str) -> None:
        async with self._uow() as uow:
            task = await uow.tasks.get(TaskId.parse(task_id))
            doc = task.remove_context(doc_id, self._clock.now())
            await uow.tasks.save(task)
            await uow.commit()
        name = stored_file(doc) if doc.file else link_file(doc)
        await self._store.delete(str(task.id), name)


class ReadContextAgainHandler(_Handler):
    """*Read again*: a link's text now (the preview shows it)."""

    async def __call__(self, task_id: str, doc_id: str) -> ContextView:
        task = await self._task(task_id)
        doc = task.context_doc(doc_id)
        if doc.url is None:
            return ContextView.of(doc)
        _, read = await self._read(str(task.id), doc)
        async with self._uow() as uow:
            task = await uow.tasks.get(task.id)
            task.context_read(doc_id, read)
            await uow.tasks.save(task)
            await uow.commit()
        return ContextView.of(task.context_doc(doc_id))


class PreviewContextHandler(_Handler):
    async def __call__(self, task_id: str, doc_id: str) -> PreviewView:
        task = await self._task(task_id)
        doc = task.context_doc(doc_id)
        view = ContextView.of(doc)
        if doc.file is not None and doc.file.type is not FileType.TEXT:
            pages = None
            if doc.file.type is FileType.PDF:
                pages = _pdf_pages(await self._store.load(str(task.id), stored_file(doc)))
            return PreviewView(view, None, False, pages)
        name = stored_file(doc) if doc.file else link_file(doc)
        text = (await self._store.load(str(task.id), name)).decode("utf-8", errors="replace")
        return PreviewView(view, text[:PREVIEW_CHARS], len(text) > PREVIEW_CHARS)


def _pdf_pages(data: bytes) -> int | None:
    """Best effort: page objects in the file (no PDF library)."""
    count = len(re.findall(rb"/Type\s*/Page(?![s\w])", data))
    return count or None


# ----------------------------------------------------------------------------- for a run


class UnreadableContext(InvariantViolation):
    code = "CONTEXT_UNREADABLE"


class RunContextBuilder(_Handler):
    """The chosen documents of a task, read again and copied into a folder for one run
    (M3-D20, M3-D22). A link that can't be read now stops the run, naming it."""

    async def __call__(self, task: Task, chosen: Sequence[str] | None) -> RunContext | None:
        wanted = [d for d in task.context if chosen is None or d.id in chosen]
        unknown = set(chosen or ()) - {d.id for d in task.context}
        if unknown:
            raise InvalidValue("some chosen context documents aren't on this task any more")
        if not wanted:
            return None
        files: list[tuple[str, bytes | str]] = []
        documents: list[RunDocument] = []
        failed: list[str] = []
        reads: dict[str, LastRead] = {}
        for n, doc in enumerate(wanted, start=1):
            slug = re.sub(r"[^a-z0-9]+", "-", doc.title.lower()).strip("-")[:50] or "document"
            if doc.file is not None:
                name = f"{n:02d}-{doc.file.name}"
                files.append((name, f"{task.id}/{stored_file(doc)}"))
                is_text = doc.file.type is FileType.TEXT
                size = doc.last_read.chars if is_text and doc.last_read else doc.file.size
                unit = "characters" if is_text else "bytes"
                documents.append(
                    RunDocument(name, doc.title, doc.file.type.value, None, size, unit)
                )
                continue
            try:
                markdown, read = await self._read(str(task.id), doc)
            except InvalidValue as error:
                failed.append(f"{doc.title}: {error}")
                continue
            reads[doc.id] = read
            name = f"{n:02d}-{slug}.md"
            files.append((name, markdown.encode()))
            documents.append(
                RunDocument(name, doc.title, doc.kind.value, doc.url, read.chars, "characters")
            )
        if failed:
            raise UnreadableContext(
                "these context documents can't be read now — untick them or try again: "
                + "; ".join(failed)
            )
        folder = await self._store.stage(files)
        async with self._uow() as uow:
            current = await uow.tasks.get(task.id)
            for doc_id, read in reads.items():
                current.context_read(doc_id, read)
            await uow.tasks.save(current)
            await uow.commit()
        return RunContext(folder=folder, documents=tuple(documents))
