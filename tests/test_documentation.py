"""Scanner, context builder, writer, and generator tests (offline)."""

import os

import pytest

from documentation.context_builder import build_project_context
from documentation.generator import clean_markdown, generate_documentation
from documentation.scanner import redact_secrets, scan_project, should_ignore_file
from documentation.writer import write_documentation


# -- scanner -----------------------------------------------------------------

def test_scan_counts_and_includes_readme(project):
    results = scan_project(project)
    assert results["languages"]["Python"] == 1
    assert results["languages"]["JavaScript"] == 1
    assert results["total_files"] == 2
    paths = {f["path"] for f in results["context_files"]}
    # Regression: README.md used to be excluded by a case mismatch.
    assert "README.md" in paths
    assert "app.py" in paths
    assert "requirements.txt" in paths


def test_scan_ignores_secrets_and_ignored_dirs(project):
    (project / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (project / ".env.example").write_text("SECRET=\n", encoding="utf-8")
    (project / "id_rsa").write_text("key\n", encoding="utf-8")
    (project / "cert.pem").write_text("cert\n", encoding="utf-8")
    nm = project / "node_modules"
    nm.mkdir()
    (nm / "dep.py").write_text("x = 1\n", encoding="utf-8")

    results = scan_project(project)
    tree = results["project_tree"]
    assert ".env" not in tree
    assert ".env.example" not in tree
    assert "id_rsa" not in tree
    assert "cert.pem" not in tree
    assert not any("node_modules" in path for path in tree)


def test_scan_redacts_hardcoded_secrets(project):
    (project / "config.py").write_text(
        'API_KEY = "super-secret-value"\n', encoding="utf-8"
    )
    results = scan_project(project)
    content = next(
        f["content"] for f in results["context_files"] if f["path"] == "config.py"
    )
    assert "super-secret-value" not in content
    assert "[REDACTED]" in content


def test_scan_does_not_follow_symlinks(project, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    (outside / "secret.py").write_text("x = 1\n", encoding="utf-8")
    try:
        os.symlink(outside / "secret.py", project / "link.py")
        os.symlink(outside, project / "linkdir")
    except OSError:
        pytest.skip("symlinks not available")
    results = scan_project(project)
    assert "link.py" not in results["project_tree"]
    assert not any("linkdir" in path for path in results["project_tree"])


def test_scan_invalid_directory(tmp_path):
    with pytest.raises(ValueError):
        scan_project(tmp_path / "does-not-exist")


def test_should_ignore_file():
    assert should_ignore_file(".env")
    assert should_ignore_file(".env.production")
    assert should_ignore_file("key.pem")
    assert not should_ignore_file("main.py")


def test_redact_secrets():
    assert "hunter2" not in redact_secrets('password = "hunter2"')


# -- context builder -----------------------------------------------------------

def test_context_has_no_absolute_path_and_is_bounded(project):
    results = scan_project(project)
    context = build_project_context(project, results)
    assert str(project) not in context
    assert "app.py" in context
    assert "def greet" in context


def test_context_respects_size_limit():
    scan = {
        "total_files": 1,
        "total_lines": 10,
        "languages": {"Python": 1},
        "project_tree": [f"file_{i}.py" for i in range(5000)],
        "context_files": [
            {"path": "big.py", "content": "x" * 50_000, "lines": 1}
        ],
    }
    context = build_project_context("/tmp/demo", scan, max_size=30_000)
    assert len(context) <= 30_000 + 200
    assert "truncated" in context or "omitted" in context


# -- writer --------------------------------------------------------------------

def test_write_and_skip_existing(project):
    result = write_documentation(project, {"README.md": "# Generated\n"})
    assert len(result["saved"]) == 1
    assert (project / "docs" / "README.md").read_text() == "# Generated\n"

    again = write_documentation(project, {"README.md": "# Other\n"})
    assert again["skipped"] == ["README.md"]
    assert (project / "docs" / "README.md").read_text() == "# Generated\n"

    overwritten = write_documentation(
        project, {"README.md": "# Other\n"}, overwrite=True
    )
    assert len(overwritten["saved"]) == 1
    assert (project / "docs" / "README.md").read_text() == "# Other\n"


def test_write_validates_everything_before_writing(project):
    with pytest.raises(ValueError):
        write_documentation(
            project,
            {"README.md": "# ok\n", "EVIL.md": "nope\n"},
        )
    # Nothing may be written when any document is invalid.
    assert not (project / "docs" / "README.md").exists()


def test_write_rejects_empty(project):
    with pytest.raises(ValueError):
        write_documentation(project, {"README.md": "   "})
    with pytest.raises(ValueError):
        write_documentation(project, {})


def test_write_refuses_symlinked_docs_dir(project, tmp_path_factory):
    outside = tmp_path_factory.mktemp("elsewhere")
    try:
        os.symlink(outside, project / "docs")
    except OSError:
        pytest.skip("symlinks not available")
    with pytest.raises(ValueError, match="symbolic link"):
        write_documentation(project, {"README.md": "# hi\n"})
    assert not (outside / "README.md").exists()


# -- generator -------------------------------------------------------------------

def test_clean_markdown():
    assert clean_markdown("# Title\n") == "# Title"
    assert clean_markdown("```markdown\n# Title\n```") == "# Title"
    assert clean_markdown("```\n# Title\n```") == "# Title"
    # A document that merely contains fences is left alone.
    assert "```python" in clean_markdown("# T\n\n```python\nx=1\n```\n")


def test_generate_documentation_with_fake_ai():
    prompts = []

    def fake_ai(config, prompt):
        prompts.append(prompt)
        return "```markdown\n# Generated doc\n```"

    documents = generate_documentation({}, "CONTEXT-MARKER", generate_fn=fake_ai)
    assert documents == {
        "README.md": "# Generated doc",
        "ARCHITECTURE.md": "# Generated doc",
    }
    assert len(prompts) == 2
    assert all("CONTEXT-MARKER" in prompt for prompt in prompts)
    assert all("untrusted" in prompt for prompt in prompts)


def test_generate_documentation_empty_response_raises():
    with pytest.raises(RuntimeError, match="empty"):
        generate_documentation({}, "ctx", generate_fn=lambda c, p: "  ")
