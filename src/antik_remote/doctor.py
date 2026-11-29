"""antik-doctor: print a read-only report of the install. Run it from the project folder:

    uv run antik-doctor

It never changes anything and always exits with 0, even when parts of the report fail.
"""

import platform
import socket
import sys
from importlib import metadata

from antik_remote import browser_choice
from antik_remote.config import API_PORT, BRAVE_PORT, LLM_PORT, TOOLS_DIR, llm_python, transcribe_cli
from antik_remote.paths import DATA_DIR
from antik_remote.voice.models import MANIFEST, MODELS_DIR

PORT_TIMEOUT = 0.5


def _line(label: str, value) -> None:
    print(f"{label:<22} {value}")


def _yes_no(flag: bool) -> str:
    return "yes" if flag else "no"


def _try(func, fallback):
    """Run func; on any error return fallback so the report keeps going."""
    try:
        return func()
    except Exception:
        return fallback


def _app_version() -> str:
    return metadata.version("antik-remote")


def _browser() -> str:
    state = DATA_DIR / "state.sqlite3"
    saved = browser_choice.load_selection(state) if state.exists() else None
    return f"saved={saved or 'none'}, ANTIK_BROWSER={browser_choice.configured_choice()}"


def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=PORT_TIMEOUT):
            return True
    except OSError:
        return False


def _model_present(name: str) -> bool:
    return _try(lambda: (MODELS_DIR / name).exists(), False)


def main() -> int:
    print("ANTIK Remote doctor")
    _line("app version", _try(_app_version, "unknown"))
    _line("macOS version", _try(lambda: platform.mac_ver()[0] or "not macOS", "unknown"))
    _line("architecture", _try(platform.machine, "unknown"))
    _line("python", f"{sys.version.split()[0]} at {sys.executable}")
    _line("DATA_DIR", _try(lambda: DATA_DIR, "unknown"))
    _line("TOOLS_DIR", _try(lambda: TOOLS_DIR, "unknown"))

    cli = _try(transcribe_cli, None)
    _line("transcribe-cli", f"{cli} exists={_yes_no(_try(lambda: cli.exists(), False))}")
    llm = _try(llm_python, None)
    _line("llm python", f"{llm} exists={_yes_no(_try(lambda: llm.exists(), False))}")

    print(f"models in {MODELS_DIR}")
    for model in MANIFEST:
        _line(f"  {model.name}", f"present={_yes_no(_model_present(model.name))}")

    _line("browser", _try(_browser, "unknown"))

    print("ports on 127.0.0.1 (accepts a TCP connection)")
    for name, port in (("API", API_PORT), ("LLM", LLM_PORT), ("BRAVE", BRAVE_PORT)):
        _line(f"  {name} {port}", _yes_no(_port_open(port)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
