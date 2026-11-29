"""Start everything voice control needs with one command: the ANTIK API, the Gemma command service, and the voice service.

Run it from the project folder:

    uv run --locked python -m antik_voice.start

The API starts first, and the voice service waits until it answers. If an API is already running on the port, it is
reused and left running. Children started here stop when you press Ctrl+C. Any other option is passed on to the voice
service, for example `--no-mute` or `--device NAME`. `--no-llm` skips the Gemma service.
"""

import argparse
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from antik_remote.config import API_PORT, LLM_PORT, llm_python, url_for
from antik_remote.paths import PROJECT_ROOT
from antik_remote.voice.models import MODELS_DIR
from antik_remote.voice.service import api_reachable
from antik_remote.voice.service import main as voice_main

PROJECT = PROJECT_ROOT
DEFAULT_LLM_PYTHON = llm_python()
GEMMA_MODEL = MODELS_DIR / "gemma-4-E4B-it-UD-Q2_K_XL.gguf"  # optional command model, downloaded by name
START_TIMEOUT = 30.0
BRAVE_APP = "Brave Browser"
BRAVE_PORT = int(os.environ.get("ANTIK_BRAVE_PORT", "9222"))


def brave_port_open(port: int = BRAVE_PORT) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=2):
            return True
    except OSError:
        return False


def brave_running() -> bool:
    return subprocess.run(["pgrep", "-x", BRAVE_APP], capture_output=True).returncode == 0


def ensure_brave(port: int = BRAVE_PORT, timeout: float = 60.0) -> bool:
    """Make sure Brave is listening on the debugging port. Brave ignores the port when it was already running,
    so a running Brave without the port is quit (cleanly, so it saves its state) and started again with it."""
    if brave_port_open(port):
        print(f"[start] Brave already listening on port {port}", flush=True)
        return True
    if brave_running():
        print(f"[start] Brave is running without the debugging port; quitting it and starting it again with port {port}."
              " Brave windows will be restored by Brave when it reopens.", flush=True)
        subprocess.run(["osascript", "-e", f'quit app "{BRAVE_APP}"'], capture_output=True)
        deadline = time.monotonic() + 30
        while brave_running() and time.monotonic() < deadline:
            time.sleep(0.5)
        if brave_running():
            print("[start] Brave did not quit; quit it yourself (Cmd+Q) and run this again", file=sys.stderr, flush=True)
            return False
    print(f"[start] starting Brave with remote debugging on port {port}", flush=True)
    subprocess.run(["open", "-a", BRAVE_APP, "--args", f"--remote-debugging-port={port}"], check=False)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if brave_port_open(port):
            print(f"[start] Brave is listening on port {port}", flush=True)
            return True
        time.sleep(1)
    print(f"[start] Brave did not open port {port}; see the message above", file=sys.stderr, flush=True)
    return False


def split_args(argv):
    """Return (launcher options, options for the voice service)."""
    parser = argparse.ArgumentParser(prog="antik_voice.start", add_help=False)
    parser.add_argument("--no-llm", action="store_true", help="do not start the Gemma command service")
    parser.add_argument("--no-brave", action="store_true", help="do not start or check Brave")
    parser.add_argument("--browser", default=None, help="browser the API should use (see antik_api.py)")
    parser.add_argument("--api-port", type=int, default=API_PORT)
    parser.add_argument("--llm-python", type=Path, default=DEFAULT_LLM_PYTHON)
    return parser.parse_known_args(argv)


def wait_for_api(api, timeout=START_TIMEOUT, process=None):
    """Poll the API until it answers. Return True when it does, False on timeout or if its process exited."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if api_reachable(api):
            return True
        if process is not None and process.poll() is not None:
            return False
        time.sleep(0.5)
    return False


def start_children(launcher):
    """Start the API and the Gemma service. Return the processes this launcher owns."""
    children = []
    api = url_for(launcher.api_port)
    if api_reachable(api):
        print(f"[start] API already running at {api}; reusing it", flush=True)
    else:
        print(f"[start] starting API at {api}", flush=True)
        api_args = [sys.executable, str(PROJECT / "antik_api.py"), "--port", str(launcher.api_port)]
        if launcher.browser:
            api_args += ["--browser", launcher.browser]
        api_process = subprocess.Popen(api_args, cwd=PROJECT)
        children.append(api_process)
        if not wait_for_api(api, process=api_process):
            raise RuntimeError(f"the API did not start at {api}; see the output above")

    if not launcher.no_llm:
        if not launcher.llm_python.exists():
            print(f"[start] {launcher.llm_python} not found; starting without the Gemma service "
                  "(run scripts/setup_voice.sh to add it)", flush=True)
        elif not GEMMA_MODEL.exists():
            print(f"[start] Gemma model not installed ({GEMMA_MODEL.name}); voice control works without it. "
                  "Add it with: uv run --locked python -m antik_voice.models gemma-4-E4B-it-UD-Q2_K_XL.gguf",
                  flush=True)
        else:
            print(f"[start] starting Gemma command service on port {LLM_PORT}", flush=True)
            children.append(subprocess.Popen(
                [str(launcher.llm_python), "-m", "antik_voice.llm_server", "--port", str(LLM_PORT)], cwd=PROJECT))
    return children


def stop_children(children):
    for child in reversed(children):
        if child.poll() is None:
            child.terminate()
    for child in children:
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    launcher, voice_args = split_args(argv)
    os.chdir(PROJECT)  # the voice service keeps its files under .antik-remote in the project folder
    if "--api" not in voice_args:
        voice_args = ["--api", url_for(launcher.api_port)] + voice_args

    children = []
    try:
        if not launcher.no_brave and not ensure_brave():
            return 1
        children = start_children(launcher)
        return voice_main(voice_args)
    except RuntimeError as error:
        print(f"[start] {error}", file=sys.stderr, flush=True)
        return 1
    finally:
        stop_children(children)


if __name__ == "__main__":
    sys.exit(main())
