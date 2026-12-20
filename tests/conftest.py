import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture
def project(tmp_path):
    """A small fixture repository."""
    (tmp_path / "app.py").write_text(
        '"""Demo app."""\n\n\ndef greet(name):\n    return f"Hello, {name}"\n',
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("# Demo\n\nA demo project.\n", encoding="utf-8")
    (tmp_path / "requirements.txt").write_text("rich>=13\n", encoding="utf-8")
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "util.js").write_text("export const x = 1;\n", encoding="utf-8")
    return tmp_path
