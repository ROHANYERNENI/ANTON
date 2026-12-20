"""Write generated documentation into ``<project>/docs/`` safely."""

from pathlib import Path


ALLOWED_DOCUMENTS = {"README.md", "ARCHITECTURE.md"}


def write_documentation(project_path, documents, overwrite=False):
    """Write *documents* (filename -> markdown) into ``docs/``.

    Only ``README.md`` and ``ARCHITECTURE.md`` are allowed. All inputs
    are validated before anything is written, existing files are
    skipped unless *overwrite* is true, and each file is written via a
    temporary file + rename. A symlinked ``docs/`` directory is refused
    so generated files cannot escape the project.
    """
    project_path = Path(project_path).expanduser().resolve()
    if not project_path.is_dir():
        raise ValueError(f"Invalid repository directory: {project_path}")
    if not documents:
        raise ValueError("No documentation was provided to write.")

    for filename, content in documents.items():
        if filename not in ALLOWED_DOCUMENTS:
            raise ValueError(f"Unsupported documentation filename: {filename}")
        if not isinstance(content, str) or not content.strip():
            raise ValueError(f"Documentation content is empty: {filename}")

    documentation_directory = project_path / "docs"
    if documentation_directory.is_symlink():
        raise ValueError(
            "Refusing to write documentation: "
            f"{documentation_directory} is a symbolic link."
        )
    documentation_directory.mkdir(parents=True, exist_ok=True)

    saved_files = []
    skipped_files = []

    for filename, content in documents.items():
        destination = documentation_directory / filename
        if destination.exists() and not overwrite:
            skipped_files.append(filename)
            continue

        if not content.endswith("\n"):
            content += "\n"

        temporary_file = destination.with_name(destination.name + ".tmp")
        try:
            temporary_file.write_text(content, encoding="utf-8")
            temporary_file.replace(destination)
            saved_files.append(str(destination))
        except OSError:
            if temporary_file.exists():
                temporary_file.unlink()
            raise

    return {
        "saved": saved_files,
        "skipped": skipped_files,
        "directory": str(documentation_directory),
    }
