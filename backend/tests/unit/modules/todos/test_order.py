"""Order keys (fractional indexing) used for drag & drop reorder (TOD-FR-03)."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from work_assistant.modules.todos.domain.order import key_between
from work_assistant.shared_kernel.domain.errors import InvalidValue


def test_known_keys() -> None:
    assert key_between(None, None) == "a0"
    assert key_between("a0", None) == "a1"
    assert key_between(None, "a0") == "Zz"
    assert key_between("a0", "a1") == "a0V"
    assert key_between("a0V", "a1") == "a0l"
    assert key_between("az", None) == "b00"


def test_appending_keeps_keys_short() -> None:
    key = None
    for _ in range(10_000):
        key = key_between(key, None)
    assert key is not None
    assert len(key) <= 4


@given(st.lists(st.tuples(st.integers(min_value=0), st.booleans()), min_size=1, max_size=200))
def test_inserting_anywhere_keeps_the_order(moves: list[tuple[int, bool]]) -> None:
    keys: list[str] = []
    for position, at_edge in moves:
        index = (
            0 if at_edge and position % 2 else len(keys) if at_edge else position % (len(keys) + 1)
        )
        before = keys[index - 1] if index > 0 else None
        after = keys[index] if index < len(keys) else None
        new = key_between(before, after)
        assert before is None or before < new
        assert after is None or new < after
        keys.insert(index, new)
    assert keys == sorted(keys)
    assert len(set(keys)) == len(keys)


@pytest.mark.parametrize(
    ("a", "b"),
    [("a1", "a0"), ("a0", "a0"), ("a00", None), ("", None), ("a0!", None), ("b1", None)],
)
def test_invalid_input_is_rejected(a: str, b: str | None) -> None:
    with pytest.raises(InvalidValue):
        key_between(a, b)
