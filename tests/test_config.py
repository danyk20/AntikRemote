import importlib
import os
from pathlib import Path

import pytest

import antik_remote.config as config
from antik_remote.api import api_token

ENV_NAMES = ("ANTIK_API_PORT", "ANTIK_LLM_PORT", "ANTIK_BRAVE_PORT", "ANTIK_TV_TAP_PORT", "ANTIK_TOOLS_DIR",
             "ANTIK_TRANSCRIBE_CLI", "ANTIK_LLM_PYTHON")


@pytest.fixture
def fresh_config(monkeypatch):
    """Reload antik_remote.config with a clean environment; reload it again after the test."""
    def load(**env):
        for name in ENV_NAMES:
            monkeypatch.delenv(name, raising=False)
        for name, value in env.items():
            monkeypatch.setenv(name, str(value))
        return importlib.reload(config)
    yield load
    monkeypatch.undo()
    importlib.reload(config)


def test_tv_tap_port_defaults_and_overrides(fresh_config):
    assert fresh_config().TAP_PORT == 8791
    assert fresh_config(ANTIK_TV_TAP_PORT=9100).TAP_PORT == 9100


def test_defaults_and_port_overrides(fresh_config):
    loaded = fresh_config()
    assert (loaded.API_PORT, loaded.LLM_PORT, loaded.BRAVE_PORT) == (8787, 8790, 9222)
    assert loaded.API_URL == "http://127.0.0.1:8787"
    assert loaded.LLM_URL == "http://127.0.0.1:8790"

    loaded = fresh_config(ANTIK_API_PORT=9001, ANTIK_LLM_PORT=9002, ANTIK_BRAVE_PORT=9003)
    assert (loaded.API_PORT, loaded.LLM_PORT, loaded.BRAVE_PORT) == (9001, 9002, 9003)
    assert loaded.API_URL == "http://127.0.0.1:9001"
    assert loaded.LLM_URL == "http://127.0.0.1:9002"


def test_tools_dir_override(fresh_config, tmp_path):
    tools = tmp_path / "my-tools"
    loaded = fresh_config(ANTIK_TOOLS_DIR=tools)
    assert loaded.TOOLS_DIR == tools
    assert loaded.transcribe_cli() == tools / "transcribe.cpp/build/bin/transcribe-cli"
    assert loaded.llm_python() == tools / "llm-venv/bin/python"


def test_transcribe_cli_lookup_order(fresh_config, tmp_path, monkeypatch):
    home = tmp_path / "home"
    tools = tmp_path / "tools"
    monkeypatch.setenv("HOME", str(home))
    loaded = fresh_config(ANTIK_TOOLS_DIR=tools)
    new_cli = tools / "transcribe.cpp/build/bin/transcribe-cli"
    legacy_cli = home / "Documents/Projects/transcribe.cpp/build/bin/transcribe-cli"

    # Nothing installed: the tools path is returned.
    assert loaded.transcribe_cli() == new_cli

    # Legacy install only: the legacy build is used.
    legacy_cli.parent.mkdir(parents=True)
    legacy_cli.write_text("")
    assert loaded.transcribe_cli() == legacy_cli

    # New install wins over legacy.
    new_cli.parent.mkdir(parents=True)
    new_cli.write_text("")
    assert loaded.transcribe_cli() == new_cli

    # The explicit override wins over everything.
    override = tmp_path / "elsewhere" / "transcribe-cli"
    monkeypatch.setenv("ANTIK_TRANSCRIBE_CLI", str(override))
    assert loaded.transcribe_cli() == override


def test_llm_python_legacy_fallback(fresh_config, tmp_path, monkeypatch):
    home = tmp_path / "home"
    tools = tmp_path / "tools"
    monkeypatch.setenv("HOME", str(home))
    loaded = fresh_config(ANTIK_TOOLS_DIR=tools)
    legacy = home / "llm-venv/bin/python"
    assert loaded.llm_python() == tools / "llm-venv/bin/python"

    legacy.parent.mkdir(parents=True)
    legacy.write_text("")
    assert loaded.llm_python() == legacy

    monkeypatch.setenv("ANTIK_LLM_PYTHON", "/opt/python")
    assert loaded.llm_python() == Path("/opt/python")


def test_token_file_is_owner_only(tmp_path):
    token = api_token(tmp_path)
    assert len(token) >= 32
    assert (tmp_path / "token").stat().st_mode & 0o777 == 0o600


def test_loose_token_file_is_restricted(tmp_path):
    path = tmp_path / "token"
    path.write_text("x" * 40 + "\n")
    os.chmod(path, 0o644)
    api_token(tmp_path)
    assert path.stat().st_mode & 0o777 == 0o600
