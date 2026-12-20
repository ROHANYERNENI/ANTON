"""Build a bounded AI prompt context from scanner results."""

from pathlib import Path


MAX_CONTEXT_SIZE = 120_000
_MAX_TREE_SIZE = 20_000


def build_project_context(project_path, scan_results, max_size=MAX_CONTEXT_SIZE):
    """Return repository context text of at most ~*max_size* characters.

    The absolute project path is deliberately not included: it is not
    useful to the model and would leak local filesystem details to
    whichever provider is configured.
    """
    project_path = Path(project_path)

    header = [
        "# REPOSITORY INFORMATION",
        f"Project name: {project_path.name}",
        f"Total source files: {scan_results['total_files']}",
        f"Total source lines: {scan_results['total_lines']}",
        "",
        "# PROGRAMMING LANGUAGES",
    ]
    languages = scan_results.get("languages") or {}
    if hasattr(languages, "most_common"):
        language_items = languages.most_common()
    else:
        language_items = sorted(languages.items())
    header.extend(f"{language}: {count} files" for language, count in language_items)
    header.extend(["", "# PROJECT STRUCTURE"])

    tree_lines = []
    tree_size = 0
    tree = scan_results.get("project_tree", [])
    for file_path in tree:
        if tree_size + len(file_path) + 1 > _MAX_TREE_SIZE:
            tree_lines.append(
                f"[Project tree truncated: {len(tree) - len(tree_lines)} "
                "more files not listed.]"
            )
            break
        tree_lines.append(file_path)
        tree_size += len(file_path) + 1

    context = "\n".join(header + tree_lines + ["", "# SOURCE CODE AND CONFIGURATION"])
    remaining = max_size - len(context)

    for file in scan_results.get("context_files", []):
        section = f"\n\n## FILE: {file['path']}\n```text\n{file['content']}\n```"
        if len(section) > remaining:
            note = (
                f"\n\n## FILE: {file['path']}\n"
                "[File omitted because the context limit was reached.]"
            )
            if len(note) <= remaining:
                context += note
            break
        context += section
        remaining -= len(section)

    return context
