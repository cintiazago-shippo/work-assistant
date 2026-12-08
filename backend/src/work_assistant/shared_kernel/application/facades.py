"""Facade registry: how a module reaches another module's public queries at runtime.

A module declares a typed key next to the facade protocol in its ``api.py``, e.g.
``ACTIVITY_QUERIES = FacadeKey[ActivityQueries]("activity.queries")``, and offers an
implementation through ``Module.facades()``; ``app/bootstrap.py`` registers it here.
Consumers resolve it with ``registry.get(ACTIVITY_QUERIES)`` when they run, so the order
modules are loaded in does not matter.
"""

from dataclasses import dataclass
from typing import Any, cast


@dataclass(frozen=True, slots=True)
class FacadeKey[T]:
    """Names a facade and carries its type, so ``get`` returns the right type."""

    name: str


class FacadeNotAvailable(LookupError):
    pass


class FacadeRegistry:
    def __init__(self) -> None:
        self._facades: dict[str, object] = {}

    def register(self, key: FacadeKey[Any], implementation: object) -> None:
        if key.name in self._facades:
            raise ValueError(f"facade {key.name!r} is already registered")
        self._facades[key.name] = implementation

    def get[T](self, key: FacadeKey[T]) -> T:
        try:
            return cast(T, self._facades[key.name])
        except KeyError:
            raise FacadeNotAvailable(
                f"facade {key.name!r} is not available (is its module enabled?)"
            ) from None
