"""Context documents: link kinds, files, limits, what a run gets (TSK-FR-15, M3-D20..D23)."""

from collections.abc import Sequence
from datetime import UTC, datetime

import pytest

from tests.unit.modules.tasks.test_use_cases import FakeUow
from work_assistant.modules.tasks.application.context import (
    AddContextFileHandler,
    AddContextLinkHandler,
    PreviewContextHandler,
    RemoveContextHandler,
    RunContextBuilder,
    UnreadableContext,
    UploadedFile,
    link_markdown,
)
from work_assistant.modules.tasks.application.ports import ReadLink
from work_assistant.modules.tasks.domain.context import (
    MAX_LINK_CHARS,
    ContextDoc,
    ContextKind,
    FileType,
    GitHubRef,
    clean_file_name,
    file_type,
    github_ref,
    jira_key,
    link_kind,
)
from work_assistant.modules.tasks.domain.task import ContextAdded, JiraSnapshot, Task
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation, NotFound
from work_assistant.shared_kernel.testing import FixedClock

NOW = datetime(2026, 12, 15, 14, 0, tzinfo=UTC)
CONF = "https://shippo.atlassian.net/wiki/spaces/ENG/pages/2190/Manifests"
PR = "https://github.com/goshippo/manifestService/pull/412"


@pytest.mark.parametrize(
    ("url", "kind"),
    [
        (CONF, ContextKind.CONFLUENCE),
        ("https://shippo.atlassian.net/browse/CET-71", ContextKind.JIRA),
        (PR, ContextKind.GITHUB),
        ("https://github.com/goshippo/api/issues/7", ContextKind.GITHUB),
        ("https://github.com/goshippo/api/blob/main/docs/a.md", ContextKind.GITHUB),
        ("https://github.com/goshippo/api", ContextKind.WEB),  # a repo page: just a page
        ("https://docs.python.org/3/library/asyncio.html", ContextKind.WEB),
    ],
)
def test_m3_d21_the_link_says_what_it_is(url: str, kind: ContextKind) -> None:
    assert link_kind(url) is kind


def test_links_must_be_http() -> None:
    with pytest.raises(InvalidValue, match="http"):
        link_kind("file:///etc/passwd")


def test_github_and_jira_parts() -> None:
    assert github_ref("https://github.com/o/r/blob/feat%2Fx/src/a%20b.py") == GitHubRef(
        "o", "r", "blob", ref="feat/x", path="src/a b.py"
    )
    assert github_ref(PR) == GitHubRef("goshippo", "manifestService", "pull", number=412)
    assert jira_key("https://shippo.atlassian.net/browse/CET-71") == "CET-71"
    assert jira_key("https://shippo.atlassian.net/jira/software/board") is None


@pytest.mark.parametrize(
    ("name", "kind"),
    [("notes.md", FileType.TEXT), ("api.py", FileType.TEXT), ("Spec v3.PDF", FileType.PDF),
     ("mock.png", FileType.IMAGE), ("shot.JPEG", FileType.IMAGE)],
)  # fmt: skip
def test_m3_d23_text_pdf_and_images(name: str, kind: FileType) -> None:
    assert file_type(name) is kind


def test_other_files_are_refused_and_names_cleaned() -> None:
    with pytest.raises(InvalidValue, match="only text"):
        file_type("setup.exe")
    assert clean_file_name("../../etc/pass wd?.md") == "pass wd_.md"
    assert clean_file_name("C:\\Users\\me\\spec.pdf") == "spec.pdf"


def test_a_link_is_cut_for_the_agent() -> None:
    doc = ContextDoc("d1", ContextKind.WEB, "Guide", NOW, url="https://x.dev/guide")
    text = link_markdown(doc, "a" * (MAX_LINK_CHARS + 10), NOW)
    assert text.startswith("# Guide\n\nSource: https://x.dev/guide (web page)")
    assert text.rstrip().endswith("(cut: the source is longer)")


# ----------------------------------------------------------------------------- use cases


class FakeReader:
    def __init__(self) -> None:
        self.pages: dict[str, ReadLink] = {
            CONF: ReadLink("Manifests API — design", "# Goals\n\nPaging."),
            PR: ReadLink("goshippo/manifestService #412 — Paginate", "Adds paging."),
        }
        self.reads: list[str] = []

    async def read(self, url: str, kind: ContextKind) -> ReadLink:
        self.reads.append(url)
        if url not in self.pages:
            raise InvalidValue("web: the page answered 404")
        return self.pages[url]


class MemoryStore:
    def __init__(self) -> None:
        self.files: dict[tuple[str, str], bytes] = {}
        self.staged: list[list[tuple[str, bytes]]] = []

    async def save(self, task_id: str, name: str, data: bytes) -> None:
        self.files[(task_id, name)] = data

    async def load(self, task_id: str, name: str) -> bytes:
        try:
            return self.files[(task_id, name)]
        except KeyError:
            raise NotFound(name) from None

    async def delete(self, task_id: str, name: str) -> None:
        self.files.pop((task_id, name), None)

    async def stage(self, files: Sequence[tuple[str, bytes | str]]) -> str:
        out = []
        for name, content in files:
            if isinstance(content, str):
                task_id, stored = content.split("/", 1)
                out.append((name, self.files[(task_id, stored)]))
            else:
                out.append((name, content))
        self.staged.append(out)
        return f"/data/runs/staging/{len(self.staged)}"


class World:
    def __init__(self) -> None:
        self.uow = FakeUow()
        self.reader = FakeReader()
        self.store = MemoryStore()
        deps = (lambda: self.uow, FixedClock(NOW), self.reader, self.store)
        self.add_link = AddContextLinkHandler(*deps)
        self.add_file = AddContextFileHandler(*deps)
        self.remove = RemoveContextHandler(*deps)
        self.preview = PreviewContextHandler(*deps)
        self.for_run = RunContextBuilder(*deps)
        self.task = Task.create(
            title="Manifests", at=NOW, jira=JiraSnapshot("CET-88", "https://x/CET-88")
        )
        self.task.pull_events()
        self.uow.store[self.task.id] = self.task

    def current(self) -> Task:
        return self.uow.store[self.task.id]


@pytest.fixture
def world() -> World:
    return World()


async def test_tsk_fr_15_a_link_is_read_when_added(world: World) -> None:
    doc = await world.add_link(str(world.task.id), CONF)

    assert (doc.kind, doc.title) == (ContextKind.CONFLUENCE, "Manifests API — design")
    assert doc.last_read is not None
    assert doc.last_read.chars == len("# Goals\n\nPaging.")
    preview = await world.preview(str(world.task.id), doc.id)
    assert preview.text is not None
    assert "Source: " + CONF in preview.text
    assert "# Goals" in preview.text
    assert any(isinstance(e, ContextAdded) for e in world.uow.committed_events)

    with pytest.raises(InvariantViolation, match="already in this task's context"):
        await world.add_link(str(world.task.id), CONF)


async def test_m3_d22_an_unreadable_link_is_refused_with_why(world: World) -> None:
    with pytest.raises(InvalidValue, match="answered 404"):
        await world.add_link(str(world.task.id), "https://x.dev/gone")
    assert world.current().context == ()


async def test_m3_d23_files_text_pdf_image_and_limits(world: World) -> None:
    task_id = str(world.task.id)
    md = await world.add_file(task_id, UploadedFile("notes.md", "text/markdown", b"# Notes"))
    assert md.last_read is not None
    assert md.last_read.chars == 7
    pdf_bytes = b"%PDF-1.4 /Type /Pages /Type /Page x /Type /Page y"
    pdf = await world.add_file(task_id, UploadedFile("spec.pdf", "application/pdf", pdf_bytes))
    preview = await world.preview(task_id, pdf.id)
    assert (preview.text, preview.pages) == (None, 2)

    with pytest.raises(InvalidValue, match="larger than 20 MB"):
        await world.add_file(task_id, UploadedFile("big.png", "image/png", b"x" * 20_000_001))
    with pytest.raises(InvalidValue, match="only text"):
        await world.add_file(task_id, UploadedFile("run.exe", "", b"MZ"))
    with pytest.raises(InvalidValue, match="UTF-8"):
        await world.add_file(task_id, UploadedFile("bad.txt", "text/plain", b"\xff\xfe\x00"))

    await world.remove(task_id, pdf.id)
    assert [d.title for d in world.current().context] == ["notes.md"]
    assert (task_id, f"{pdf.id}-spec.pdf") not in world.store.files


async def test_twenty_documents_at_most(world: World) -> None:
    for n in range(20):
        await world.add_file(str(world.task.id), UploadedFile(f"n{n}.md", "", b"x"))
    with pytest.raises(InvariantViolation, match="at most 20") as full:
        await world.add_file(str(world.task.id), UploadedFile("one-more.md", "", b"x"))
    assert full.value.code == "CONTEXT_FULL"
    assert len(world.store.files) == 20  # the refused file wasn't written


async def test_m3_d20_a_run_gets_the_chosen_documents_read_again(world: World) -> None:
    task_id = str(world.task.id)
    conf = await world.add_link(task_id, CONF)
    await world.add_link(task_id, PR)
    pdf = await world.add_file(task_id, UploadedFile("spec.pdf", "application/pdf", b"%PDF"))
    world.reader.reads.clear()

    context = await world.for_run(world.current(), (conf.id, pdf.id))

    assert context is not None
    assert world.reader.reads == [CONF]  # read again; the unticked PR is left out
    assert [(d.file_name, d.kind, d.unit) for d in context.documents] == [
        ("01-manifests-api-design.md", "confluence", "characters"),
        ("02-spec.pdf", "pdf", "bytes"),
    ]
    [staged] = world.store.staged
    assert staged[1] == ("02-spec.pdf", b"%PDF")
    assert staged[0][1].decode().startswith("# Manifests API — design")
    assert await world.for_run(world.current(), ()) is None


async def test_m3_d22_a_link_that_cant_be_read_stops_the_run_naming_it(world: World) -> None:
    task_id = str(world.task.id)
    await world.add_link(task_id, CONF)
    await world.add_link(task_id, PR)
    del world.reader.pages[PR]

    with pytest.raises(UnreadableContext, match="goshippo/manifestService #412") as error:
        await world.for_run(world.current(), None)
    assert error.value.code == "CONTEXT_UNREADABLE"
    assert world.store.staged == []
