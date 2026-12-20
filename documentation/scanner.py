"""Repository scanner for ANTON's documentation engine.

This package (``documentation/``) is the canonical documentation
implementation. ``documentation_engine.py`` at the project root is a thin
compatibility wrapper around it for the interactive menu / CLI.

The scanner walks a project, counts source files by language, and
collects a bounded set of file contents to use as AI context. Secret
files (``.env*``, private keys, credential files) are never collected,
symlinks are not followed, and common hardcoded-secret patterns are
redacted from collected content. Redaction is best-effort, not a
guarantee -- review what you send to a cloud provider.
"""

import os
import re
from collections import Counter
from pathlib import Path


IGNORED_DIRECTORIES = {
    ".git",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "__pycache__",
    ".idea",
    ".vscode",
    "dist",
    "build",
    ".next",
    "coverage",
    "vendor",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}

LANGUAGES = {
    ".py": "Python",
    ".java": "Java",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".html": "HTML",
    ".css": "CSS",
    ".c": "C",
    ".h": "C/C++ Header",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".swift": "Swift",
    ".kt": "Kotlin",
    ".go": "Go",
    ".rs": "Rust",
    ".php": "PHP",
    ".rb": "Ruby",
    ".sql": "SQL",
    ".sh": "Shell",
}

# Non-source files whose contents are still useful documentation context.
CONTEXT_EXTENSIONS = {
    ".md", ".txt", ".toml", ".yaml", ".yml", ".json", ".xml",
    ".cfg", ".ini", ".gradle", ".properties",
}

# Compared against the lower-cased filename, so entries must be lowercase.
IMPORTANT_FILES = {
    "readme.md",
    "requirements.txt",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "package.json",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "cargo.toml",
    "go.mod",
    "makefile",
    "dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    ".gitignore",
}

# Files that must never be sent to an AI provider.
IGNORED_FILES = {
    ".env",
    "credentials.json",
    "secrets.json",
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    "id_dsa",
}

IGNORED_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".jks", ".keystore")

MAX_FILE_SIZE = 100_000
MAX_TOTAL_CONTENT = 300_000
MAX_FILES = 250

_SECRET_PATTERNS = [
    r'(?i)(api[_-]?key\s*[:=]\s*)["\'][^"\']+["\']',
    r'(?i)(secret\s*[:=]\s*)["\'][^"\']+["\']',
    r'(?i)(password\s*[:=]\s*)["\'][^"\']+["\']',
    r'(?i)(access[_-]?token\s*[:=]\s*)["\'][^"\']+["\']',
    r'(?i)(authorization\s*[:=]\s*)["\'](?:bearer\s+)?[^"\']+["\']',
]


def redact_secrets(content):
    """Redact common hardcoded-secret patterns (best effort)."""
    for pattern in _SECRET_PATTERNS:
        content = re.sub(pattern, r'\1"[REDACTED]"', content)
    return content


def should_ignore_file(filename):
    """True if *filename* (name or path) must never be collected."""
    name = Path(filename).name.lower()
    if name in IGNORED_FILES:
        return True
    if name.startswith(".env"):
        # Includes .env.example: ANTON cannot tell a template from a
        # real secret file, so it errs on the side of not sending it.
        return True
    if name.endswith(IGNORED_SUFFIXES):
        return True
    return False


def scan_project(project_path):
    """Scan *project_path* and return counts plus bounded file contents.

    Returns a dict with ``languages`` (Counter), ``total_files`` /
    ``total_lines`` (source files included in the context),
    ``top_level_items``, ``project_tree`` (relative paths),
    ``source_files`` and ``context_files`` (dicts with path/content/lines).
    """
    project_path = Path(project_path).expanduser().resolve()
    if not project_path.is_dir():
        raise ValueError(f"Invalid repository directory: {project_path}")

    language_counts = Counter()
    total_files = 0
    total_lines = 0
    total_content = 0
    top_level_items = sorted(item.name for item in project_path.iterdir())
    project_tree = []
    source_files = []
    context_files = []

    for root, directories, filenames in os.walk(project_path):
        directories[:] = sorted(
            directory
            for directory in directories
            if directory not in IGNORED_DIRECTORIES
            and not (Path(root) / directory).is_symlink()
        )

        for filename in sorted(filenames):
            if should_ignore_file(filename):
                continue

            file_path = Path(root) / filename
            if file_path.is_symlink():
                continue

            relative_path = file_path.relative_to(project_path)
            project_tree.append(str(relative_path))

            extension = file_path.suffix.lower()
            is_source = extension in LANGUAGES
            is_context = (
                is_source
                or extension in CONTEXT_EXTENSIONS
                or filename.lower() in IMPORTANT_FILES
            )
            if not is_context or len(context_files) >= MAX_FILES:
                continue

            try:
                if file_path.stat().st_size > MAX_FILE_SIZE:
                    continue
                content = file_path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue

            if "\x00" in content:
                continue

            content = redact_secrets(content)
            if total_content + len(content) > MAX_TOTAL_CONTENT:
                continue

            lines = content.count("\n")
            if content and not content.endswith("\n"):
                lines += 1

            file_information = {
                "path": str(relative_path),
                "content": content,
                "lines": lines,
            }
            context_files.append(file_information)
            total_content += len(content)

            if is_source:
                language = LANGUAGES[extension]
                language_counts[language] += 1
                total_files += 1
                total_lines += lines
                source_files.append({**file_information, "language": language})

        if len(context_files) >= MAX_FILES:
            break

    return {
        "languages": language_counts,
        "total_files": total_files,
        "total_lines": total_lines,
        "top_level_items": top_level_items,
        "project_tree": sorted(project_tree),
        "source_files": source_files,
        "context_files": context_files,
    }
