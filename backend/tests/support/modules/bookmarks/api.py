"""Public facade: the only file other modules may import from this module.

Expose read-only DTOs and query functions here; never domain objects or repositories.
(The bookmarks example has no consumers yet.)
"""

from tests.support.modules.bookmarks.application.use_cases import BookmarkView

__all__ = ["BookmarkView"]
