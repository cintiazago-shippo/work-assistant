"""Draft PRs with local git and the ``gh`` CLI (S3.6, M3-D28). Only the app pushes, and only
a step's ``wa/…`` branch, after I approved that one PR: never forced, never a base branch,
always a draft. My ``gh`` login does the GitHub side; nothing touches Jira."""

import asyncio
import os
import re
import shutil
import tempfile
from collections.abc import Mapping
from pathlib import Path

from work_assistant.modules.tasks.application.ports import BranchChanges, OpenedPullRequest
from work_assistant.modules.tasks.domain.steps import MAX_COMMITS, MAX_DIFF_STAT, Commit
from work_assistant.shared_kernel.domain.errors import InvalidValue

#: Where ``gh`` usually is; apps started from the Dock get a short PATH.
COMMON_DIRS = ("/opt/homebrew/bin", "/usr/local/bin", "~/.local/bin", "/usr/bin")
GIT_TIMEOUT_S = 30.0
PUSH_TIMEOUT_S = 120.0
GH_TIMEOUT_S = 60.0
PR_URL = re.compile(r"https://\S+/pull/(\d+)")


class GitPullRequests:
    """Implements ``PullRequests``."""

    def __init__(self, environ: Mapping[str, str] | None = None) -> None:
        self._environ = dict(os.environ if environ is None else environ)

    async def default_branch(self, repo_path: str) -> str:
        code, out = await self._git(
            repo_path, "symbolic-ref", "--short", "refs/remotes/origin/HEAD"
        )
        if code == 0 and out.strip().startswith("origin/"):
            return out.strip().removeprefix("origin/")
        code, out = await self._git(repo_path, "branch", "--show-current")
        return out.strip() if code == 0 and out.strip() else "main"

    async def changes(self, repo_path: str, head: str, base: str) -> BranchChanges:
        start = await self._base_ref(repo_path, base)
        code, log = await self._git(
            repo_path, "log", f"--max-count={MAX_COMMITS}", "--format=%H%x09%s", f"{start}..{head}"
        )
        if code != 0:
            raise InvalidValue(f"couldn't compare {head} with {base}: {log.strip()[:300]}")
        commits = tuple(
            Commit(sha, subject)
            for sha, _, subject in (line.partition("\t") for line in log.splitlines() if line)
        )
        _, stat = await self._git(repo_path, "diff", "--stat", f"{start}...{head}")
        return BranchChanges(stat.strip()[:MAX_DIFF_STAT], commits)

    async def open(
        self,
        repo_path: str,
        *,
        head: str,
        base: str,
        title: str,
        body: str,
        force_with_lease: bool = False,
    ) -> OpenedPullRequest:
        if not head.startswith("wa/") or head == base:
            raise InvalidValue(f"only a step's wa/… branch is pushed, not {head}")
        remote = await self._remote_sha(repo_path, head)
        refspec = f"refs/heads/{head}:refs/heads/{head}"
        args = ["push", "--set-upstream", "origin", refspec]
        if remote and not await self._contains(repo_path, head, remote):
            if not force_with_lease:
                raise InvalidValue(
                    f"{head} was rewritten (rebased): approve the force-push card to push it"
                )
            # Only what was there when I approved (M3-D33); never a plain --force.
            args.insert(1, f"--force-with-lease=refs/heads/{head}:{remote}")
        code, out = await self._git(repo_path, *args, limit_s=PUSH_TIMEOUT_S)
        if code != 0:
            raise InvalidValue(f"git push failed: {_last(out)}")
        gh = self._gh()
        code, out = await self._run(
            [gh, "pr", "list", "--head", head, "--state", "open",
             "--json", "url", "--jq", ".[0].url"],
            repo_path,
            GH_TIMEOUT_S,
        )  # fmt: skip
        existing = PR_URL.search(out) if code == 0 else None
        if existing:
            return OpenedPullRequest(int(existing.group(1)), existing.group(0))
        with tempfile.TemporaryDirectory(prefix="wa-pr-") as folder:
            body_file = Path(folder) / "body.md"
            await asyncio.to_thread(body_file.write_text, body or " ", encoding="utf-8")
            code, out = await self._run(
                [gh, "pr", "create", "--draft", "--base", base, "--head", head,
                 "--title", title, "--body-file", str(body_file)],
                repo_path,
                GH_TIMEOUT_S,
            )  # fmt: skip
        found = PR_URL.search(out)
        if code != 0 or not found:
            raise InvalidValue(f"gh pr create failed: {_last(out)}")
        return OpenedPullRequest(int(found.group(1)), found.group(0))

    async def rewritten(self, repo_path: str, head: str) -> bool:
        remote = await self._remote_sha(repo_path, head)
        return remote is not None and not await self._contains(repo_path, head, remote)

    async def retarget(self, repo_path: str, number: int, base: str) -> None:
        code, out = await self._run(
            [self._gh(), "pr", "edit", str(int(number)), "--base", base], repo_path, GH_TIMEOUT_S
        )
        if code != 0:
            raise InvalidValue(f"gh pr edit failed: {_last(out)}")

    async def delete_branch(self, repo_path: str, branch: str) -> bool:
        if not branch.startswith("wa/"):
            return False
        # -d, never -D: git refuses a branch that isn't merged.
        code, _ = await self._git(repo_path, "branch", "-d", branch)
        return code == 0

    # ------------------------------------------------------------------ helpers

    async def _remote_sha(self, repo_path: str, head: str) -> str | None:
        """The branch's SHA on origin now (``git ls-remote``), or ``None`` if not pushed."""
        code, out = await self._git(
            repo_path, "ls-remote", "origin", f"refs/heads/{head}", limit_s=PUSH_TIMEOUT_S
        )
        sha = out.split()[0] if code == 0 and out.strip() else ""
        return sha or None

    async def _contains(self, repo_path: str, head: str, sha: str) -> bool:
        code, _ = await self._git(repo_path, "merge-base", "--is-ancestor", sha, head)
        if code == 0:
            return True
        # Not in the local history (or unknown here): fetch it, then ask again.
        await self._git(repo_path, "fetch", "--quiet", "origin", head, limit_s=PUSH_TIMEOUT_S)
        code, _ = await self._git(repo_path, "merge-base", "--is-ancestor", sha, head)
        return code == 0

    async def _base_ref(self, repo_path: str, base: str) -> str:
        if base.startswith("wa/"):
            return base  # the previous step's local branch (M3-D2)
        await self._git(repo_path, "fetch", "--quiet", "origin", base, limit_s=PUSH_TIMEOUT_S)
        code, _ = await self._git(repo_path, "rev-parse", "--verify", "--quiet", f"origin/{base}")
        return f"origin/{base}" if code == 0 else base

    def _gh(self) -> str:
        explicit = self._environ.get("WA_GH_CLI")
        if explicit and os.path.isfile(explicit):
            return explicit
        dirs = [
            *self._environ.get("PATH", "").split(os.pathsep),
            *(os.path.expanduser(d) for d in COMMON_DIRS),
        ]
        found = shutil.which("gh", path=os.pathsep.join(d for d in dirs if d))
        if found is None:
            raise InvalidValue(
                "the GitHub CLI (gh) isn't installed: run `brew install gh`, then `gh auth login`"
            )
        return found

    async def _git(
        self, repo_path: str, *args: str, limit_s: float = GIT_TIMEOUT_S
    ) -> tuple[int, str]:
        return await self._run(["git", *args], repo_path, limit_s)

    async def _run(self, argv: list[str], cwd: str, limit_s: float) -> tuple[int, str]:
        env = {**self._environ, "GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1"}
        try:
            process = await asyncio.create_subprocess_exec(
                *argv,
                cwd=cwd,
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            out, _ = await asyncio.wait_for(process.communicate(), limit_s)
        except (OSError, TimeoutError) as error:
            return 1, f"{argv[0]}: {error}"
        return process.returncode or 0, out.decode(errors="replace")


def _last(output: str) -> str:
    lines = [line for line in output.strip().splitlines() if line.strip()]
    return " / ".join(lines[-3:])[:500] or "no output"
