"""``NameSuggestions`` over the integrations facades: my Atlassian display name, else my
GitHub name or login (both read-only, SEC-NFR-14; S3.5.5)."""

import logging

from work_assistant.platform.integrations.api import GITHUB, JIRA
from work_assistant.shared_kernel.application.facades import FacadeNotAvailable, FacadeRegistry

log = logging.getLogger(__name__)


class FacadeNameSuggestions:
    def __init__(self, facades: FacadeRegistry) -> None:
        self._facades = facades

    async def suggest(self) -> str | None:
        try:
            name = await self._facades.get(JIRA).me()
            if name:
                return name
        except FacadeNotAvailable:
            pass
        except Exception:  # not connected, signed out…: try GitHub
            log.debug("impact.jira_name_unavailable", exc_info=True)
        try:
            me = await self._facades.get(GITHUB).whoami()
        except FacadeNotAvailable:
            return None
        except Exception:
            log.debug("impact.github_name_unavailable", exc_info=True)
            return None
        return me.name or me.login
