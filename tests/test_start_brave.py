from antik_remote.voice import start


def test_brave_already_listening_is_reused(monkeypatch):
    monkeypatch.setattr(start, "brave_port_open", lambda port=0: True)
    calls = []
    monkeypatch.setattr(start.subprocess, "run", lambda *a, **k: calls.append(a))
    assert start.ensure_brave(port=9222) is True
    assert calls == []


def test_running_brave_without_port_is_restarted_with_port(monkeypatch):
    state = {"open": False, "running": True}
    monkeypatch.setattr(start, "brave_port_open", lambda port=0: state["open"])
    monkeypatch.setattr(start, "brave_running", lambda: state["running"])
    commands = []

    def fake_run(args, **kwargs):
        commands.append(args)
        if args[0] == "osascript":
            state["running"] = False
        if args[0] == "open":
            state["open"] = True

        class Done:
            returncode = 0
        return Done()

    monkeypatch.setattr(start.subprocess, "run", fake_run)
    monkeypatch.setattr(start.time, "sleep", lambda s: None)
    assert start.ensure_brave(port=9222, timeout=5) is True
    assert commands[0][0] == "osascript"
    assert commands[1] == ["open", "-a", start.BRAVE_APP, "--args", "--remote-debugging-port=9222"]
