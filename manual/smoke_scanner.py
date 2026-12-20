"""Manual smoke script -- NOT an automated test.

Run explicitly, e.g. `python manual/smoke_scanner.py`. It may call a live AI
provider / read your real ANTON config. Automated tests live in tests/
and run offline with `pytest`.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


import argparse

from documentation.scanner import scan_project


def main():
    parser = argparse.ArgumentParser(description="Scan a repository with ANTON's scanner")
    parser.add_argument("path", nargs="?", default=".", help="Repository to scan (default: .)")
    args = parser.parse_args()

    results = scan_project(Path(args.path))
    print("\nANTON REPOSITORY SCAN")
    print("Source files:", results["total_files"])
    print("Total lines:", results["total_lines"])
    print("\nLANGUAGES")
    for language, count in results["languages"].most_common():
        print(language, count)
    print("\nPROJECT STRUCTURE")
    for item in results["project_tree"]:
        print(item)
    print("\nCONTEXT FILES:", len(results["context_files"]))


if __name__ == "__main__":
    main()
