"""ANTON documentation engine (canonical implementation).

Pipeline: :func:`scan_project` -> :func:`build_project_context` ->
:func:`generate_documentation` -> :func:`write_documentation`.
"""

from documentation.context_builder import build_project_context
from documentation.generator import generate_document, generate_documentation
from documentation.scanner import scan_project
from documentation.writer import write_documentation

__all__ = [
    "build_project_context",
    "generate_document",
    "generate_documentation",
    "scan_project",
    "write_documentation",
]
