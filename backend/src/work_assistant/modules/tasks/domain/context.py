"""Context documents (F3 TSK-FR-15, M3-D20..D23): links and files kept on a task that its
agent runs can read. Pure Python: which kind a link is, what a file may be, the limits."""

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

from work_assistant.shared_kernel.domain.errors import InvalidValue

MAX_CONTEXT_DOCS = 20
MAX_FILE_BYTES = 20_000_000
MAX_URL = 2_000
MAX_DOC_TITLE = 200
#: A link's text is cut here for the agent (M3-D22).
MAX_LINK_CHARS = 100_000
#: Less than this means a page needing a login or JavaScript (refused).
MIN_WEB_CHARS = 200


class ContextKind(StrEnum):
    CONFLUENCE = "confluence"
    GITHUB = "github"
    JIRA = "jira"
    WEB = "web"
    FILE = "file"


#: Files an agent can read (M3-D23): text and code, PDF, images.
TEXT_EXTENSIONS = frozenset(
    {
        ".md", ".markdown", ".txt", ".json", ".yaml", ".yml", ".csv", ".tsv", ".xml",
        ".html", ".log", ".sql", ".py", ".go", ".js", ".jsx", ".ts", ".tsx", ".java",
        ".kt", ".rb", ".rs", ".php", ".sh", ".toml", ".ini", ".cfg", ".proto", ".graphql",
        ".css", ".scss", ".swift", ".c", ".h", ".cpp", ".cs",
    }
)  # fmt: skip
PDF_EXTENSIONS = frozenset({".pdf"})
IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp"})


class FileType(StrEnum):
    TEXT = "text"
    PDF = "pdf"
    IMAGE = "image"


def file_type(name: str) -> FileType:
    ext = PurePosixPath(name.lower()).suffix
    if ext in TEXT_EXTENSIONS:
        return FileType.TEXT
    if ext in PDF_EXTENSIONS:
        return FileType.PDF
    if ext in IMAGE_EXTENSIONS:
        return FileType.IMAGE
    raise InvalidValue(
        f"{name}: only text, markdown, code, PDF and image files (png, jpg, gif, webp)"
    )


def clean_file_name(name: str) -> str:
    """The file's own name, without folders or characters a file system dislikes."""
    base = PurePosixPath(name.replace("\\", "/")).name.strip()
    base = re.sub(r"[^\w.\- ()]+", "_", base)[:120].strip(" .")
    if not base:
        raise InvalidValue("the file has no name")
    return base


@dataclass(frozen=True, slots=True)
class GitHubRef:
    """What a github.com link points at."""

    owner: str
    repo: str
    #: blob | pull | issues
    what: str
    number: int | None = None
    ref: str | None = None
    path: str | None = None


_JIRA_KEY = re.compile(r"^[A-Z][A-Z0-9]+-\d+$")


def link_kind(url: str) -> ContextKind:
    """Confluence, Jira, GitHub or any web page (M3-D21), from the link alone."""
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise InvalidValue("a link must be an http(s) URL")
    host = parts.netloc.lower()
    if host.endswith(".atlassian.net") and parts.path.startswith("/wiki/"):
        return ContextKind.CONFLUENCE
    if host.endswith(".atlassian.net") and jira_key(url) is not None:
        return ContextKind.JIRA
    if host in ("github.com", "www.github.com") and github_ref(url) is not None:
        return ContextKind.GITHUB
    return ContextKind.WEB


def jira_key(url: str) -> str | None:
    parts = urlsplit(url)
    segments = [s for s in parts.path.split("/") if s]
    if len(segments) >= 2 and segments[-2] == "browse" and _JIRA_KEY.match(segments[-1]):
        return segments[-1]
    return None


def github_ref(url: str) -> GitHubRef | None:
    """``/<o>/<r>/blob/<ref>/<path>``, ``/<o>/<r>/pull/<n>``, ``/<o>/<r>/issues/<n>``."""
    segments = [unquote(s) for s in urlsplit(url).path.split("/") if s]
    if len(segments) < 4:
        return None
    owner, repo, what = segments[0], segments[1], segments[2]
    if what in ("pull", "issues") and segments[3].isdigit():
        return GitHubRef(owner, repo, what, number=int(segments[3]))
    if what == "blob" and len(segments) >= 5:
        return GitHubRef(owner, repo, what, ref=segments[3], path="/".join(segments[4:]))
    return None


# ----------------------------------------------------------------------------- the document


@dataclass(frozen=True, slots=True)
class ContextFile:
    name: str
    size: int
    media_type: str
    type: FileType


@dataclass(frozen=True, slots=True)
class LastRead:
    at: datetime
    #: Characters of text (links, text files); bytes are in ``ContextFile.size``.
    chars: int


@dataclass(frozen=True, slots=True)
class ContextDoc:
    id: str
    kind: ContextKind
    title: str
    added_at: datetime
    url: str | None = None
    file: ContextFile | None = None
    last_read: LastRead | None = None

    def __post_init__(self) -> None:
        if (self.kind is ContextKind.FILE) != (self.file is not None):
            raise InvalidValue("a file document has a file, a link has a URL")
        if self.kind is not ContextKind.FILE and not self.url:
            raise InvalidValue("a link document needs its URL")


def clean_title(title: str, fallback: str) -> str:
    cleaned = " ".join(title.split()) or " ".join(fallback.split())
    return cleaned[:MAX_DOC_TITLE] or "Untitled"


def check_url(url: str) -> str:
    url = url.strip()
    if len(url) > MAX_URL:
        raise InvalidValue(f"a link must be at most {MAX_URL} characters")
    link_kind(url)  # an http(s) URL
    return url
