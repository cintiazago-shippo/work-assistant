import uuid

import pytest

from work_assistant.shared_kernel.domain.errors import NotFound
from work_assistant.shared_kernel.domain.ids import EntityId, uuid7


class TodoId(EntityId):
    prefix = "todo"


class TaskId(EntityId):
    prefix = "task"


def test_uuid7_has_version_7_and_rfc_variant() -> None:
    value = uuid7()

    assert value.version == 7
    assert value.variant == uuid.RFC_4122


def test_uuid7_is_monotonic_within_the_process() -> None:
    values = [uuid7() for _ in range(10_000)]

    assert values == sorted(values)
    assert len(set(values)) == len(values)


def test_typed_ids_of_different_types_are_never_equal() -> None:
    raw = uuid7()

    assert TodoId(raw) != TaskId(raw)
    assert TodoId(raw) == TodoId(raw)
    assert hash(TodoId(raw)) == hash(TodoId(raw))


def test_entity_id_rejects_non_v7_uuids() -> None:
    with pytest.raises(ValueError, match="UUIDv7"):
        TodoId(uuid.uuid4())


def test_entity_id_round_trips_through_string() -> None:
    todo_id = TodoId.new()

    assert TodoId.parse(str(todo_id)) == todo_id


@pytest.mark.parametrize("raw", ["nope", "", "550e8400-e29b-41d4-a716-446655440000"])
def test_ids_that_cannot_exist_are_not_found(raw: str) -> None:
    with pytest.raises(NotFound, match="no todo with id"):
        TodoId.parse(raw)
