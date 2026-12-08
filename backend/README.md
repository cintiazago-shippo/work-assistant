# Work Assistant — backend

Python 3.13 FastAPI sidecar started by the desktop app. Architecture: `specs/01-architecture.md`.

```bash
uv sync                      # install
make dev-backend             # from repo root: run with reload on 127.0.0.1:58765 (WA_BACKEND_DEV_PORT), token "dev-token"
make check                   # lint, types, architecture rules, tests
```

The Electron main process starts it with `WA_SESSION_TOKEN` and `WA_PORT` in the
environment. Every request needs `Authorization: Bearer <token>`.
