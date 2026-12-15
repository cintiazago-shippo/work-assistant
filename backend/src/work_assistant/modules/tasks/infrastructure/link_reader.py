"""Context links read through the integrations platform's facades, read-only (M3-D21)."""

from work_assistant.modules.tasks.application.ports import ReadLink
from work_assistant.modules.tasks.domain.context import (
    MIN_WEB_CHARS,
    ContextKind,
    github_ref,
    jira_key,
)
from work_assistant.platform.integrations.api import (
    CONFLUENCE,
    GITHUB,
    JIRA,
    WEB,
    GitHubNotConnected,
    JiraNotConnected,
)
from work_assistant.shared_kernel.application.facades import FacadeNotAvailable, FacadeRegistry
from work_assistant.shared_kernel.domain.errors import (
    DomainError,
    InvalidValue,
    NotFound,
)

_WHERE = {
    ContextKind.CONFLUENCE: "Confluence",
    ContextKind.JIRA: "Jira",
    ContextKind.GITHUB: "GitHub",
    ContextKind.WEB: "web",
}


class IntegrationsLinkReader:
    """Implements ``LinkReader``. Every failure becomes ``InvalidValue`` with the reason."""

    def __init__(self, facades: FacadeRegistry) -> None:
        self._facades = facades

    async def read(self, url: str, kind: ContextKind) -> ReadLink:
        where = _WHERE.get(kind, "link")
        try:
            return await self._read(url, kind)
        except FacadeNotAvailable:
            raise InvalidValue(f"{where}: integrations are off") from None
        except NotFound:
            raise InvalidValue(f"{where}: not found (or you can't see it)") from None
        except (JiraNotConnected, GitHubNotConnected) as error:
            raise InvalidValue(f"{where}: {error}") from None
        except InvalidValue as error:
            raise InvalidValue(f"{where}: {error}") from None
        except DomainError as error:
            raise InvalidValue(f"{where}: {error}") from None

    async def _read(self, url: str, kind: ContextKind) -> ReadLink:
        if kind is ContextKind.CONFLUENCE:
            page = await self._facades.get(CONFLUENCE).page(url)
            if not page.markdown.strip():
                raise InvalidValue("the page has no text")
            return ReadLink(page.title, page.markdown)
        if kind is ContextKind.JIRA:
            key = jira_key(url)
            if key is None:
                raise InvalidValue("no ticket key in the link")
            issue = await self._facades.get(JIRA).issue(key)
            facts = [f"Status: {issue.status}"]
            facts += [f"Type: {issue.issue_type}"] if issue.issue_type else []
            facts += [f"Priority: {issue.priority}"] if issue.priority else []
            facts += [f"Parent: {issue.parent_key}"] if issue.parent_key else []
            body = issue.description_md or "(no description)"
            return ReadLink(f"{issue.key} — {issue.summary}", "\n".join(facts) + "\n\n" + body)
        if kind is ContextKind.GITHUB:
            return await self._github(url)
        web = await self._facades.get(WEB).fetch(url)
        if len(web.text.strip()) < MIN_WEB_CHARS:
            raise InvalidValue(
                f"the page has almost no text ({len(web.text.strip())} characters);"
                " it may need a login or JavaScript"
            )
        return ReadLink(web.title or url, web.text)

    async def _github(self, url: str) -> ReadLink:
        ref = github_ref(url)
        if ref is None:
            raise InvalidValue("link a file, a pull request or an issue")
        github = self._facades.get(GITHUB)
        if ref.what == "blob" and ref.path:
            file = await github.file(ref.owner, ref.repo, ref.path, ref.ref)
            name = f"{ref.owner}/{ref.repo}/{file.path}"
            return ReadLink(f"{name} @ {ref.ref}" if ref.ref else name, file.text)
        number = ref.number or 0
        issue = await github.issue(ref.owner, ref.repo, number)
        label = "Pull request" if issue.is_pull_request else "Issue"
        lines = [
            f"{label} {ref.owner}/{ref.repo}#{number} · {issue.state} · by {issue.author}",
            "",
            issue.body or "(no description)",
        ]
        if issue.is_pull_request:
            files = await github.pull_request_files(ref.owner, ref.repo, number)
            lines += ["", "## Changed files", ""]
            lines += [f"- {f.path} ({f.status}, +{f.additions} -{f.deletions})" for f in files]
        if issue.comments:
            lines += ["", "## Comments", ""] + [f"- {c}" for c in issue.comments]
        return ReadLink(f"{ref.owner}/{ref.repo} #{number} — {issue.title}", "\n".join(lines))
