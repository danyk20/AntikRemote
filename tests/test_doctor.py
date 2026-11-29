from antik_remote import doctor


def test_doctor_reports_key_labels_and_exits_zero(capsys):
    assert doctor.main() == 0
    out = capsys.readouterr().out
    for label in ("app version", "macOS version", "architecture", "python", "DATA_DIR", "TOOLS_DIR",
                  "transcribe-cli", "llm python", "browser", "API", "LLM", "BRAVE"):
        assert label in out, label
    for model in doctor.MANIFEST:
        assert model.name in out
    assert "present=" in out and "exists=" in out


def test_port_check_never_raises(monkeypatch, capsys):
    def refuse(*args, **kwargs):
        raise OSError("refused")

    monkeypatch.setattr(doctor.socket, "create_connection", refuse)
    assert doctor.main() == 0
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("  ") and " " in line.strip()]
    port_lines = [line for line in lines if line.strip().split()[0] in ("API", "LLM", "BRAVE")]
    assert len(port_lines) == 3
    assert all(line.endswith("no") for line in port_lines)
