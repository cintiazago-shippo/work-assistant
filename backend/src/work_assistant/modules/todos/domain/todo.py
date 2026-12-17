"""Todo aggregate (F7, specs/03-domain-model.md §3). Pure Python: no frameworks, no I/O."""

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import ClassVar

from work_assistant.modules.todos.domain.quick_add import QuickAdd, extract_links
from work_assistant.shared_kernel.domain.activity import ActivityEvent, ActivityRecord
from work_assistant.shared_kernel.domain.entity import AggregateRoot
from work_assistant.shared_kernel.domain.errors import InvalidValue, InvariantViolation
from work_assistant.shared_kernel.domain.events import DomainEvent
from work_assistant.shared_kernel.domain.ids import EntityId
from work_assistant.shared_kernel.domain.values import ExternalRef, Priority, Tag, WorkItemRef

MAX_TITLE = 500
MAX_NOTES = 10_000
MAX_TAGS = 10


class TodoId(EntityId):
    prefix = "todo"


class TodoSource(StrEnum):
    """Where a todo came from when it wasn't typed in the app (M2-D18)."""

    #: The app's MCP server, e.g. Claude Code.
    MCP = "mcp"


class TodoStatus(StrEnum):
    OPEN = "open"
    DONE = "done"
    #: "Drop" (TOD-FR-06): decided not to do it.
    DROPPED = "dropped"


# ----------------------------------------------------------------------------- events
# Every change emits an event, so other windows (quick add, dashboard) refresh live.
# The ones the user would list in a day summary are also ActivityEvents.


@dataclass(frozen=True, kw_only=True)
class _TodoActivity(ActivityEvent):
    title: str

    _kind: ClassVar[str]
    _verb: ClassVar[str]

    def activity(self) -> ActivityRecord:
        return ActivityRecord(
            kind=self._kind,
            item=WorkItemRef("todos", "todo", self.aggregate_id),
            summary=f"{self._verb} {self.title}",
        )


@dataclass(frozen=True, kw_only=True)
class TodoAdded(_TodoActivity):
    event_type: ClassVar[str] = "Todos.TodoAdded"
    _kind: ClassVar[str] = "todos.todo_added"
    _verb: ClassVar[str] = "Added"
    due_date: date
    priority: Priority
    #: None: typed in the app. Defaulted so events stored before S2.8 still load.
    source: TodoSource | None = None

    def activity(self) -> ActivityRecord:
        record = super().activity()
        if self.source is None:
            return record
        return ActivityRecord(
            record.kind, record.item, record.summary, {"source": self.source.value}
        )


@dataclass(frozen=True, kw_only=True)
class TodoCompleted(_TodoActivity):
    event_type: ClassVar[str] = "Todos.TodoCompleted"
    _kind: ClassVar[str] = "todos.todo_completed"
    _verb: ClassVar[str] = "Completed"
    due_date: date
    priority: Priority

    def activity(self) -> ActivityRecord:
        record = super().activity()
        metadata = {"priority": self.priority.value, "due_date": self.due_date.isoformat()}
        return ActivityRecord(record.kind, record.item, record.summary, metadata)


@dataclass(frozen=True, kw_only=True)
class TodoReopened(_TodoActivity):
    event_type: ClassVar[str] = "Todos.TodoReopened"
    _kind: ClassVar[str] = "todos.todo_reopened"
    _verb: ClassVar[str] = "Reopened"


@dataclass(frozen=True, kw_only=True)
class TodoDropped(_TodoActivity):
    event_type: ClassVar[str] = "Todos.TodoDropped"
    _kind: ClassVar[str] = "todos.todo_dropped"
    _verb: ClassVar[str] = "Dropped"


@dataclass(frozen=True, kw_only=True)
class TodoRescheduled(_TodoActivity):
    event_type: ClassVar[str] = "Todos.TodoRescheduled"
    _kind: ClassVar[str] = "todos.todo_rescheduled"
    _verb: ClassVar[str] = "Rescheduled"
    from_date: date
    to_date: date

    def activity(self) -> ActivityRecord:
        record = super().activity()
        metadata = {"from": self.from_date.isoformat(), "to": self.to_date.isoformat()}
        return ActivityRecord(record.kind, record.item, record.summary, metadata)


@dataclass(frozen=True, kw_only=True)
class TodoEdited(DomainEvent):
    event_type: ClassVar[str] = "Todos.TodoEdited"


@dataclass(frozen=True, kw_only=True)
class TodoMoved(DomainEvent):
    event_type: ClassVar[str] = "Todos.TodoMoved"


@dataclass(frozen=True, kw_only=True)
class TodoDeleted(DomainEvent):
    event_type: ClassVar[str] = "Todos.TodoDeleted"


@dataclass(frozen=True, kw_only=True)
class TodoRestored(DomainEvent):
    event_type: ClassVar[str] = "Todos.TodoRestored"


@dataclass(frozen=True, kw_only=True)
class TodoPinned(DomainEvent):
    """Pinned (or unpinned, ``day`` None) as one of a day's top 3 (S4.4, M4-D12)."""

    event_type: ClassVar[str] = "Todos.TodoPinned"
    day: date | None


EVENT_TYPES: tuple[type[DomainEvent], ...] = (
    TodoAdded,
    TodoCompleted,
    TodoReopened,
    TodoDropped,
    TodoRescheduled,
    TodoEdited,
    TodoMoved,
    TodoDeleted,
    TodoRestored,
    TodoPinned,
)


# ----------------------------------------------------------------------------- rules


def _clean_title(title: str) -> str:
    cleaned = " ".join(title.split())
    if not cleaned:
        raise InvalidValue("title must not be empty")
    if len(cleaned) > MAX_TITLE:
        raise InvalidValue(f"title must be at most {MAX_TITLE} characters")
    return cleaned


def _clean_notes(notes: str | None) -> str | None:
    if notes is None or not notes.strip():
        return None
    if len(notes) > MAX_NOTES:
        raise InvalidValue(f"notes must be at most {MAX_NOTES} characters")
    return notes.strip()


def _clean_tags(tags: tuple[Tag, ...]) -> tuple[Tag, ...]:
    unique = tuple(dict.fromkeys(tags))
    if len(unique) > MAX_TAGS:
        raise InvalidValue(f"at most {MAX_TAGS} tags")
    return unique


class Todo(AggregateRoot[TodoId]):
    """Invariants: ``completed_at`` is set iff ``status`` is done; a deleted todo can only be
    restored. Overdue todos (open, due before today) are never moved silently."""

    def __init__(
        self,
        id: TodoId,  # noqa: A002
        *,
        title: str,
        notes: str | None,
        status: TodoStatus,
        priority: Priority,
        due_date: date,
        order_key: str,
        tags: tuple[Tag, ...],
        links: tuple[ExternalRef, ...],
        created_at: datetime,
        completed_at: datetime | None = None,
        deleted_at: datetime | None = None,
        source: TodoSource | None = None,
        pinned_on: date | None = None,
        pin_rank: int | None = None,
        version: int = 0,
    ) -> None:
        super().__init__(id, version=version)
        if (status is TodoStatus.DONE) != (completed_at is not None):
            raise InvariantViolation("completed_at must be set exactly when the todo is done")
        self.title = title
        self.notes = notes
        self.status = status
        self.priority = priority
        self.due_date = due_date
        self.order_key = order_key
        self.tags = tags
        self.links = links
        self.created_at = created_at
        self.completed_at = completed_at
        self.deleted_at = deleted_at
        self.source = source
        #: One of that day's top 3 (rank 1-3), from the daily review (S4.4, M4-D12).
        self.pinned_on = pinned_on
        self.pin_rank = pin_rank

    # ------------------------------------------------------------------ creation

    @classmethod
    def add(
        cls,
        quick_add: QuickAdd,
        *,
        order_key: str,
        at: datetime,
        source: TodoSource | None = None,
    ) -> "Todo":
        todo = cls(
            TodoId.new(),
            title=_clean_title(quick_add.title),
            notes=None,
            status=TodoStatus.OPEN,
            priority=quick_add.priority,
            due_date=quick_add.due_date,
            order_key=order_key,
            tags=_clean_tags(quick_add.tags),
            links=quick_add.links,
            created_at=at,
            source=source,
        )
        todo._record(
            TodoAdded(
                aggregate_id=str(todo.id),
                occurred_at=at,
                title=todo.title,
                due_date=todo.due_date,
                priority=todo.priority,
                source=source,
            )
        )
        return todo

    # ------------------------------------------------------------------ queries

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    def is_overdue(self, today: date) -> bool:
        return self.status is TodoStatus.OPEN and self.due_date < today

    # ------------------------------------------------------------------ changes

    def edit(
        self,
        *,
        at: datetime,
        title: str | None = None,
        notes: str | None = None,
        clear_notes: bool = False,
        priority: Priority | None = None,
        tags: tuple[Tag, ...] | None = None,
        jira_base_url: str | None = None,
    ) -> None:
        """Change the given fields. A new title is re-scanned for links (TOD-FR-01)."""
        self._ensure_not_deleted()
        changed = False
        if title is not None:
            new_title, links = extract_links(_clean_title(title), jira_base_url=jira_base_url)
            if (new_title, links) != (self.title, self.links):
                self.title, self.links, changed = new_title, links, True
        if notes is not None or clear_notes:
            new_notes = None if clear_notes else _clean_notes(notes)
            if new_notes != self.notes:
                self.notes, changed = new_notes, True
        if priority is not None and priority is not self.priority:
            self.priority, changed = priority, True
        if tags is not None and (new_tags := _clean_tags(tags)) != self.tags:
            self.tags, changed = new_tags, True
        if changed:
            self._record(TodoEdited(aggregate_id=str(self.id), occurred_at=at))

    def complete(self, at: datetime) -> None:
        self._ensure_not_deleted()
        if self.status is TodoStatus.DONE:
            return
        self.status, self.completed_at = TodoStatus.DONE, at
        self.pinned_on = self.pin_rank = None
        self._record(
            TodoCompleted(
                aggregate_id=str(self.id),
                occurred_at=at,
                title=self.title,
                due_date=self.due_date,
                priority=self.priority,
            )
        )

    def reopen(self, at: datetime) -> None:
        self._ensure_not_deleted()
        if self.status is TodoStatus.OPEN:
            return
        self.status, self.completed_at = TodoStatus.OPEN, None
        self._record(TodoReopened(aggregate_id=str(self.id), occurred_at=at, title=self.title))

    def drop(self, at: datetime) -> None:
        self._ensure_not_deleted()
        if self.status is TodoStatus.DROPPED:
            return
        if self.status is TodoStatus.DONE:
            raise InvariantViolation("a done todo cannot be dropped: reopen it first")
        self.status = TodoStatus.DROPPED
        self.pinned_on = self.pin_rank = None
        self._record(TodoDropped(aggregate_id=str(self.id), occurred_at=at, title=self.title))

    def reschedule(self, due_date: date, *, today: date, at: datetime) -> None:
        self._ensure_not_deleted()
        if due_date == self.due_date:
            return
        if due_date < today:
            raise InvalidValue("a todo cannot be scheduled in the past")
        previous, self.due_date = self.due_date, due_date
        self.pinned_on = self.pin_rank = None
        self._record(
            TodoRescheduled(
                aggregate_id=str(self.id),
                occurred_at=at,
                title=self.title,
                from_date=previous,
                to_date=due_date,
            )
        )

    def pin(self, day: date | None, rank: int | None, at: datetime) -> None:
        """Pin as ``day``'s top-3 item ``rank`` (1-3), or unpin with ``day`` None (M4-D12).
        Cleared by completing, dropping or rescheduling."""
        if day is not None and (rank is None or not 1 <= rank <= 3):
            raise InvalidValue("a pinned todo needs a rank from 1 to 3")
        if day is None:
            rank = None
        if (day, rank) == (self.pinned_on, self.pin_rank):
            return
        self.pinned_on, self.pin_rank = day, rank
        self._record(TodoPinned(aggregate_id=str(self.id), occurred_at=at, day=day))

    def move(self, order_key: str, at: datetime) -> None:
        self._ensure_not_deleted()
        if order_key == self.order_key:
            return
        self.order_key = order_key
        self._record(TodoMoved(aggregate_id=str(self.id), occurred_at=at))

    def delete(self, at: datetime) -> None:
        """Soft delete: ``restore`` undoes it (TOD-FR-03); purged after a week (M1-D10)."""
        if self.is_deleted:
            return
        self.deleted_at = at
        self._record(TodoDeleted(aggregate_id=str(self.id), occurred_at=at))

    def restore(self, at: datetime) -> None:
        if not self.is_deleted:
            return
        self.deleted_at = None
        self._record(TodoRestored(aggregate_id=str(self.id), occurred_at=at))

    def _ensure_not_deleted(self) -> None:
        if self.is_deleted:
            raise InvariantViolation("this todo was deleted: restore it first")
