"""Interactive/CLI front-end for ANTON's documentation engine.

The canonical implementation lives in the :mod:`documentation` package
(scanner -> context builder -> generator -> writer). This module keeps
the original ``generate_documentation(config)`` entry point used by the
interactive menu, adds a non-interactive path for the CLI, and re-exports
the old helper names for backwards compatibility.
"""

import re
from pathlib import Path

from documentation.context_builder import build_project_context
from documentation.generator import clean_markdown, generate_document
from documentation.scanner import redact_secrets, scan_project, should_ignore_file
from documentation.writer import write_documentation

try:
    from rich.console import Console
    from rich.markup import escape as _escape
    from rich.panel import Panel
except ImportError:  # rich is a declared dependency, but degrade gracefully
    Console = None
    Panel = None

    def _escape(text):
        return str(text)


class _PlainConsole:
    """Minimal stand-in that strips Rich markup tags."""

    def print(self, *args, **kwargs):
        text = " ".join(str(arg) for arg in args)
        print(re.sub(r"\[/?[a-zA-Z0-9_ #]+\]", "", text))


console = Console() if Console is not None else _PlainConsole()

__all__ = [
    "clean_markdown_response",
    "collect_project_context",
    "generate_document",
    "generate_documentation",
    "redact_secrets",
    "should_ignore_file",
]


def clean_markdown_response(response):
    """Backwards-compatible alias for documentation.generator.clean_markdown."""
    return clean_markdown(response)


def collect_project_context(project_path):
    """Backwards-compatible context collection.

    Returns ``(context_text, {"total_files": ..., "included_files": ...})``
    using the canonical scanner/context builder.
    """
    scan_results = scan_project(project_path)
    context = build_project_context(project_path, scan_results)
    statistics = {
        "total_files": len(scan_results["project_tree"]),
        "included_files": len(scan_results["context_files"]),
    }
    return context, statistics


def generate_documentation(
    config,
    project_path=None,
    overwrite=False,
    generate_fn=None,
    interactive=False,
):
    """Generate docs/README.md and docs/ARCHITECTURE.md for a project.

    With no *project_path*, uses the repository connected in *config*
    (the original interactive-menu behaviour). Existing documents are
    skipped unless *overwrite* is true; in interactive mode the user is
    asked first. Returns the writer result dict, or None if there was
    nothing to do / generation failed (the reason is printed).
    """
    from documentation.generator import generate_documentation as _generate

    console.print("\n[bold cyan]ANTON DOCUMENTATION ENGINE[/bold cyan]\n")

    repository_path = project_path or (config or {}).get("git_local_path")
    if not repository_path:
        console.print(
            "[red]No repository is connected. "
            "Connect a Git repository first, or pass a path: "
            "`anton docs <path>`.[/red]"
        )
        return None

    project_path = Path(repository_path).expanduser()
    if not project_path.is_dir():
        console.print(
            f"[red]Project directory does not exist: "
            f"{_escape(str(project_path))}[/red]"
        )
        return None
    project_path = project_path.resolve()

    console.print(f"[dim]Repository: {_escape(str(project_path))}[/dim]")
    console.print("[dim]Collecting project structure and source code...[/dim]\n")

    try:
        scan_results = scan_project(project_path)
    except (OSError, ValueError) as error:
        console.print(f"[red]Could not scan project: {_escape(str(error))}[/red]")
        return None

    console.print(f"Source files: {scan_results['total_files']}")
    console.print(
        f"Files included in AI context: {len(scan_results['context_files'])}"
    )

    if not scan_results["context_files"]:
        console.print("[red]No supported source files were found.[/red]")
        return None

    docs_directory = project_path / "docs"
    existing = [
        name
        for name in ("README.md", "ARCHITECTURE.md")
        if (docs_directory / name).exists()
    ]
    if existing and not overwrite and interactive:
        answer = input(
            f"\n{', '.join(existing)} already exist(s) in docs/. "
            "Overwrite? [y/N] "
        ).strip().lower()
        overwrite = answer in ("y", "yes")

    try:
        context = build_project_context(project_path, scan_results)
        documents = _generate(config, context, generate_fn=generate_fn)
        result = write_documentation(
            project_path, documents, overwrite=overwrite
        )
    except Exception as error:
        console.print("\n[bold red]Documentation generation failed[/bold red]")
        console.print(_escape(str(error)))
        return None

    for saved in result["saved"]:
        console.print(f"[green]Saved:[/green] {_escape(saved)}")
    for skipped in result["skipped"]:
        console.print(
            f"[yellow]Skipped (already exists, use --overwrite to "
            f"replace):[/yellow] docs/{skipped}"
        )
    if result["saved"]:
        console.print("\n[bold green]Documentation generated successfully.[/bold green]")
    return result
