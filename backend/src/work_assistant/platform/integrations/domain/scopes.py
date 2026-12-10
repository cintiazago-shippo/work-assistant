"""Which OAuth scopes the app asks for (M2-D14): only the ones that read, plus offline
access for refresh tokens and the OpenID identity scopes. Agents may query a service, not
change it."""

import re

_READ = re.compile(r"(?:^|[:._/-])(?:read|readonly|read_only|ro)(?:$|[:._/-])", re.IGNORECASE)
_ALWAYS = frozenset({"offline_access", "offline", "openid", "profile", "email"})


def read_only_scopes(scope: str | None) -> str | None:
    """``"observability:read alerts:modify offline_access"`` → ``"observability:read
    offline_access"``. ``None`` (or nothing left) means: send no scope, the server's default."""
    if not scope:
        return None
    kept = [s for s in dict.fromkeys(scope.split()) if s.lower() in _ALWAYS or _READ.search(s)]
    if not any(s.lower() not in _ALWAYS for s in kept):
        # Only offline/identity scopes left: nothing that grants access to the service.
        return None
    return " ".join(kept)
