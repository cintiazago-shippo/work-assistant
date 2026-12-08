"""Order keys (fractional indexing): strings that sort in list order, so moving a todo
changes only that todo. A key between any two keys always exists.

Port of the ``fractional-indexing`` algorithm (David Greenspan, CC0): an integer part
whose first character encodes its length (``a0``, ``a1`` ... ``b10`` ...), followed by an
optional fraction that never ends in ``0``. Appending increments the integer part, so keys
stay short when items are added at the end. Keys compare by plain character order (ASCII),
so the database column must use the ``C`` collation.
"""

from work_assistant.shared_kernel.domain.errors import InvalidValue

DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
_ZERO = DIGITS[0]
_SMALLEST_INTEGER = "A" + _ZERO * 26


def key_between(a: str | None, b: str | None) -> str:
    """A key that sorts after ``a`` and before ``b`` (``None`` = list start / end)."""
    if a is not None:
        _validate(a)
    if b is not None:
        _validate(b)
    if a is not None and b is not None and a >= b:
        raise InvalidValue(f"order key {a!r} must sort before {b!r}")
    if a is None:
        return "a" + _ZERO if b is None else _key_before(b)
    if b is None:
        return _key_after(a)
    return _key_strictly_between(a, b)


def _key_before(b: str) -> str:
    ib = _integer_part(b)
    fb = b[len(ib) :]
    if ib == _SMALLEST_INTEGER:
        return ib + _midpoint("", fb)
    if ib < b:
        return ib
    decremented = _decrement(ib)
    if decremented is None:
        raise InvalidValue("cannot create an order key before this one")
    return decremented


def _key_after(a: str) -> str:
    ia = _integer_part(a)
    incremented = _increment(ia)
    return ia + _midpoint(a[len(ia) :], None) if incremented is None else incremented


def _key_strictly_between(a: str, b: str) -> str:
    ia = _integer_part(a)
    fa = a[len(ia) :]
    ib = _integer_part(b)
    fb = b[len(ib) :]
    if ia == ib:
        return ia + _midpoint(fa, fb)
    incremented = _increment(ia)
    if incremented is None:
        raise InvalidValue("cannot create an order key after this one")
    if incremented < b:
        return incremented
    return ia + _midpoint(fa, None)


def _midpoint(a: str, b: str | None) -> str:
    """A fraction between ``a`` and ``b`` (``None`` = 1). Neither ends with ``0``."""
    if b is not None:
        n = 0
        while (a[n] if n < len(a) else _ZERO) == b[n]:
            n += 1
        if n > 0:
            return b[:n] + _midpoint(a[n:], b[n:])
    digit_a = DIGITS.index(a[0]) if a else 0
    digit_b = DIGITS.index(b[0]) if b is not None else len(DIGITS)
    if digit_b - digit_a > 1:
        return DIGITS[(digit_a + digit_b + 1) // 2]  # rounds half up, like the original
    if b is not None and len(b) > 1:
        return b[:1]
    return DIGITS[digit_a] + _midpoint(a[1:], None)


def _integer_length(head: str) -> int:
    if "a" <= head <= "z":
        return ord(head) - ord("a") + 2
    if "A" <= head <= "Z":
        return ord("Z") - ord(head) + 2
    raise InvalidValue(f"invalid order key head {head!r}")


def _integer_part(key: str) -> str:
    length = _integer_length(key[0])
    if length > len(key):
        raise InvalidValue(f"invalid order key {key!r}")
    return key[:length]


def _validate(key: str) -> None:
    if not key or key == _SMALLEST_INTEGER or any(c not in DIGITS for c in key):
        raise InvalidValue(f"invalid order key {key!r}")
    integer = _integer_part(key)
    if key[len(integer) :].endswith(_ZERO):
        raise InvalidValue(f"invalid order key {key!r}")


def _increment(integer: str) -> str | None:
    head, digits = integer[0], list(integer[1:])
    carry = True
    for i in range(len(digits) - 1, -1, -1):
        d = DIGITS.index(digits[i]) + 1
        if d == len(DIGITS):
            digits[i] = _ZERO
        else:
            digits[i] = DIGITS[d]
            carry = False
            break
    if not carry:
        return head + "".join(digits)
    if head == "Z":
        return "a" + _ZERO
    if head == "z":
        return None
    new_head = chr(ord(head) + 1)
    if new_head > "a":
        digits.append(_ZERO)
    else:
        digits.pop()
    return new_head + "".join(digits)


def _decrement(integer: str) -> str | None:
    head, digits = integer[0], list(integer[1:])
    borrow = True
    for i in range(len(digits) - 1, -1, -1):
        d = DIGITS.index(digits[i]) - 1
        if d == -1:
            digits[i] = DIGITS[-1]
        else:
            digits[i] = DIGITS[d]
            borrow = False
            break
    if not borrow:
        return head + "".join(digits)
    if head == "a":
        return "Z" + DIGITS[-1]
    if head == "A":
        return None
    new_head = chr(ord(head) - 1)
    if new_head < "Z":
        digits.append(DIGITS[-1])
    else:
        digits.pop()
    return new_head + "".join(digits)
