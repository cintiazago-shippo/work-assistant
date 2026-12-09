# PyInstaller spec: freezes the backend into dist/work-assistant-server/ (one folder),
# which electron-builder copies into the app as resources/backend/.
#   cd backend && uv run --group build pyinstaller --noconfirm packaging/work-assistant-server.spec
# ruff: noqa
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

# Modules are discovered at runtime (pkgutil), so PyInstaller can't see them: include all.
hiddenimports = (
    collect_submodules("work_assistant")
    + collect_submodules("uvicorn")
    + collect_submodules("procrastinate")
    # Compiled extensions and dynamically loaded dialects import modules PyInstaller can't see.
    + collect_submodules("dependency_injector")
    + collect_submodules("sqlalchemy.dialects.postgresql")
    # Agents (S2.2): the SDK's Python code — its bundled 430 MB CLI is *not* shipped; agents
    # use the Claude Code installed on the Mac. keyring finds its macOS backend by entry point.
    + collect_submodules("claude_agent_sdk")
    + collect_submodules("keyring")
    # Integrations (S2.4): the MCP client (health checks) and its HTTP library.
    + collect_submodules("mcp", filter=lambda name: not name.startswith("mcp.cli"))
    + collect_submodules("httpx2")
    + ["psycopg_binary", "psycopg_pool"]
)

datas = (
    # Alembic reads env.py, script.py.mako and versions/* (incl. vendored SQL) from disk.
    collect_data_files(
        "work_assistant",
        include_py_files=True,
        includes=["**/migrations/**", "**/agents/profiles/*.yaml"],
    )
    + collect_data_files("procrastinate")  # its SQL files
    # importlib.metadata.version("work-assistant") is used by /health.
    + copy_metadata("work-assistant")
    + copy_metadata("procrastinate")
    + copy_metadata("fastapi")
    + copy_metadata("pydantic")
    + copy_metadata("keyring")
    + copy_metadata("claude-agent-sdk")
    + copy_metadata("mcp")
)

a = Analysis(
    ["server_entry.py"],
    pathex=["../src"],
    hiddenimports=hiddenimports,
    datas=datas,
    excludes=["tkinter", "pytest", "hypothesis", "mypy", "ruff"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="work-assistant-server",
    console=True,
    # macOS: ad-hoc signature (no Apple Developer account); required to run on Apple Silicon.
    codesign_identity=None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="work-assistant-server")
