"""One place for ports, local URLs and external tool locations. Standard library only.

Every value can be overridden with an environment variable:

  ANTIK_API_PORT     API port (default 8787)
  ANTIK_LLM_PORT     Gemma command service port (default 8790)
  ANTIK_BRAVE_PORT   Brave remote-debugging port (default 9222)
  ANTIK_TV_TAP_PORT  UDP port where the TV audio tap sends the TV sound on this Mac (default 8791)
  ANTIK_TOOLS_DIR    folder for the voice tools (default .antik-remote/tools in the project)
  ANTIK_TRANSCRIBE_CLI  path to transcribe-cli (overrides the lookup in transcribe_cli())
  ANTIK_LLM_PYTHON   Python of the Gemma service environment (overrides the lookup in llm_python())
  ANTIK_BRAVE_WAIT   seconds to wait for Brave's remote-debugging port before failing (default 15, 0 disables)
"""

import os
from pathlib import Path

from antik_remote.paths import DATA_DIR


def _port(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


def brave_wait_seconds() -> float:
    """How long a Brave tune waits for remote debugging to come up (read on each call). 0 disables the wait."""
    raw = os.environ.get("ANTIK_BRAVE_WAIT", "").strip()
    return max(0.0, float(raw)) if raw else 15.0


def url_for(port: int) -> str:
    """Local URL of a service on this Mac."""
    return f"http://127.0.0.1:{port}"


API_PORT = _port("ANTIK_API_PORT", 8787)
LLM_PORT = _port("ANTIK_LLM_PORT", 8790)
BRAVE_PORT = _port("ANTIK_BRAVE_PORT", 9222)
TAP_PORT = _port("ANTIK_TV_TAP_PORT", 8791)
API_URL = url_for(API_PORT)
LLM_URL = url_for(LLM_PORT)

_TOOLS_OVERRIDE = os.environ.get("ANTIK_TOOLS_DIR")
TOOLS_DIR = Path(_TOOLS_OVERRIDE).expanduser() if _TOOLS_OVERRIDE else DATA_DIR / "tools"

# Locations used by earlier versions of the project, kept as a fallback so an existing install keeps working.
_LEGACY_TRANSCRIBE_CLI = Path.home() / "Documents/Projects/transcribe.cpp/build/bin/transcribe-cli"
_LEGACY_LLM_PYTHON = Path.home() / "llm-venv/bin/python"


def transcribe_server() -> Path:
    """transcribe-server (the speech model kept loaded): ANTIK_TRANSCRIBE_SERVER, else the tools folder."""
    override = os.environ.get("ANTIK_TRANSCRIBE_SERVER", "").strip()
    if override:
        return Path(override).expanduser()
    return TOOLS_DIR / "transcribe-server"


def transcribe_cli() -> Path:
    """transcribe-cli: ANTIK_TRANSCRIBE_CLI, else the tools folder, else the legacy build, else the tools path."""
    override = os.environ.get("ANTIK_TRANSCRIBE_CLI", "").strip()
    if override:
        return Path(override).expanduser()
    current = TOOLS_DIR / "transcribe.cpp/build/bin/transcribe-cli"
    if current.exists():
        return current
    if _LEGACY_TRANSCRIBE_CLI.exists():
        return _LEGACY_TRANSCRIBE_CLI
    return current


def llm_python() -> Path:
    """Python of the Gemma service: ANTIK_LLM_PYTHON, else the tools venv, else the legacy venv, else the tools path."""
    override = os.environ.get("ANTIK_LLM_PYTHON", "").strip()
    if override:
        return Path(override).expanduser()
    current = TOOLS_DIR / "llm-venv/bin/python"
    if current.exists():
        return current
    if _LEGACY_LLM_PYTHON.exists():
        return _LEGACY_LLM_PYTHON
    return current
