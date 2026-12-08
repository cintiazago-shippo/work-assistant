"""In-process "something was committed" signal, fired by units of work after commit.

Listeners (the outbox dispatcher, open event streams) wake up immediately instead of
waiting for their next poll. Listeners must be cheap and non-blocking.
"""

from collections.abc import Callable

import structlog

log = structlog.get_logger()


class CommitSignal:
    def __init__(self) -> None:
        self._listeners: list[Callable[[], None]] = []

    def subscribe(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Returns a function that unsubscribes."""
        self._listeners.append(listener)

        def unsubscribe() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return unsubscribe

    def fire(self) -> None:
        for listener in list(self._listeners):
            try:
                listener()
            except Exception as exc:  # one listener must not break the commit
                log.warning("commit_signal.listener_failed", error=repr(exc))
