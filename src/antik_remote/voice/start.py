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


def split_args(argv):
    """Return (launcher options, options for the voice service)."""
    parser = argparse.ArgumentParser(prog="antik_voice.start", add_help=False)
    parser.add_argument("--no-llm", action="store_true", help="do not start the Gemma command service")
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
        children = start_children(launcher)
        return voice_main(voice_args)
    except RuntimeError as error:
        print(f"[start] {error}", file=sys.stderr, flush=True)
        return 1
    finally:
        stop_children(children)


if __name__ == "__main__":
    sys.exit(main())
