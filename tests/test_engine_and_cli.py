"""Documentation-engine end-to-end (fake AI) plus config/CLI tests."""

import json
import stat

import pytest

import documentation_engine
import main


def fake_ai(config, prompt):
    if "ARCHITECTURE.md" in prompt:
        return "# Architecture\n\nGenerated architecture.\n"
    return "# README\n\nGenerated readme.\n"


def test_engine_end_to_end_with_fake_ai(project):
    result = documentation_engine.generate_documentation(
        {}, project_path=project, generate_fn=fake_ai
    )
    assert result is not None
    assert len(result["saved"]) == 2
    assert "Generated readme" in (project / "docs" / "README.md").read_text()
    assert "Generated architecture" in (
        project / "docs" / "ARCHITECTURE.md"
    ).read_text()

    # Second run skips existing files instead of clobbering them.
    again = documentation_engine.generate_documentation(
        {}, project_path=project, generate_fn=fake_ai
    )
    assert sorted(again["skipped"]) == ["ARCHITECTURE.md", "README.md"]


def test_engine_no_repository_connected(capsys):
    assert documentation_engine.generate_documentation({}) is None
    assert "No repository is connected" in capsys.readouterr().out


def test_engine_ai_failure_is_reported_not_raised(project, capsys):
    def failing_ai(config, prompt):
        raise RuntimeError("Ollama is not running")

    result = documentation_engine.generate_documentation(
        {}, project_path=project, generate_fn=failing_ai
    )
    assert result is None
    assert "Ollama is not running" in capsys.readouterr().out
    assert not (project / "docs" / "README.md").exists()


def test_collect_project_context_compat(project):
    context, stats = documentation_engine.collect_project_context(project)
    assert "app.py" in context
    assert stats["included_files"] >= 3
    assert stats["total_files"] >= stats["included_files"]


# -- config handling -----------------------------------------------------------

def test_config_round_trip(tmp_path):
    config_file = tmp_path / "config.json"
    main.save_config({"username": "Rohan", "setup_complete": True}, config_file)
    assert main.load_config(config_file) == {
        "username": "Rohan",
        "setup_complete": True,
    }
    # Owner-only permissions where the platform supports them.
    mode = stat.S_IMODE(config_file.stat().st_mode)
    assert mode & 0o077 == 0


def test_config_missing_and_corrupt(tmp_path):
    assert main.load_config(tmp_path / "missing.json") == {}

    corrupt = tmp_path / "config.json"
    corrupt.write_text("{not json", encoding="utf-8")
    assert main.load_config(corrupt) == {}

    not_object = tmp_path / "list.json"
    not_object.write_text(json.dumps([1, 2]), encoding="utf-8")
    assert main.load_config(not_object) == {}


def test_config_dir_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTON_CONFIG_DIR", str(tmp_path))
    main.save_config({"username": "Test"})
    assert (tmp_path / "config.json").exists()
    assert main.load_config()["username"] == "Test"


# -- CLI ------------------------------------------------------------------------

def test_cli_help(capsys):
    with pytest.raises(SystemExit) as excinfo:
        main.main(["--help"])
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    assert "analyze" in out and "docs" in out and "config" in out


def test_cli_version(capsys):
    with pytest.raises(SystemExit) as excinfo:
        main.main(["--version"])
    assert excinfo.value.code == 0
    assert main.__version__ in capsys.readouterr().out


def test_cli_config_shows_no_secrets(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ANTON_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-should-not-appear")
    main.save_config(
        {
            "username": "Rohan",
            "ai_provider": "ollama",
            "ai_model": "deepseek-coder:6.7b",
            "git_repository": "owner/repo",
        }
    )
    assert main.main(["config"]) == 0
    out = capsys.readouterr().out
    assert "ollama" in out
    assert "sk-should-not-appear" not in out


def test_cli_analyze_path(project, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ANTON_CONFIG_DIR", str(tmp_path))
    assert main.main(["analyze", str(project)]) == 0
    out = capsys.readouterr().out
    assert "Python" in out


def test_cli_analyze_missing_path(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTON_CONFIG_DIR", str(tmp_path))
    assert main.main(["analyze", str(tmp_path / "nope")]) == 1


def test_cli_docs_uses_engine(project, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTON_CONFIG_DIR", str(tmp_path))
    seen = {}

    def fake_generate(config, project_path=None, overwrite=False):
        seen["path"] = project_path
        seen["overwrite"] = overwrite
        return {"saved": [], "skipped": [], "directory": "docs"}

    monkeypatch.setattr(
        documentation_engine, "generate_documentation", fake_generate
    )
    assert main.main(["docs", str(project), "--overwrite"]) == 0
    assert seen == {"path": str(project), "overwrite": True}
