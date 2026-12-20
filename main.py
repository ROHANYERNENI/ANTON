"""ANTON entry point.

Usage:
    anton                  Start the interactive menu
    anton analyze [PATH]   Analyze a project (default: connected repo)
    anton docs [PATH]      Generate docs/README.md + docs/ARCHITECTURE.md
    anton config           Show configuration (never shows secrets)
    anton --help           Show help
    anton --version        Show version

``python main.py ...`` works the same way. The interactive menu needs
the dependencies in requirements.txt; --help/--version/config work
without them.
"""

import argparse
import json
import os
import sys
from pathlib import Path

__version__ = "1.0.0"

# Default configuration location. Override the directory with the
# ANTON_CONFIG_DIR environment variable (used by tests and handy for
# keeping separate profiles).
CONFIG_DIR = Path.home() / ".anton"
CONFIG_FILE = CONFIG_DIR / "config.json"


def get_config_dir():
    override = os.environ.get("ANTON_CONFIG_DIR")
    return Path(override).expanduser() if override else CONFIG_DIR


def get_config_file():
    return get_config_dir() / "config.json"


def load_config(config_file=None):
    """Load ANTON config as a dict; {} if missing or unreadable."""
    config_file = Path(config_file) if config_file else get_config_file()
    if not config_file.exists():
        return {}
    try:
        with config_file.open("r", encoding="utf-8") as file:
            config = json.load(file)
    except (json.JSONDecodeError, OSError) as error:
        print(
            f"Warning: Could not read ANTON configuration "
            f"({config_file}): {error}"
        )
        return {}
    if not isinstance(config, dict):
        print(f"Warning: ANTON configuration ({config_file}) is not an object.")
        return {}
    return config


def save_config(config, config_file=None):
    """Save config atomically, with owner-only permissions where possible."""
    config_file = Path(config_file) if config_file else get_config_file()
    config_dir = config_file.parent
    config_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(config_dir, 0o700)
    except OSError:
        pass

    temporary = config_file.with_name(config_file.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as file:
        json.dump(config, file, indent=4)
        file.write("\n")
    try:
        os.chmod(temporary, 0o600)
    except OSError:
        pass
    temporary.replace(config_file)


def first_time_setup(config):
    print("\nWelcome to ANTON.")
    print("Let's set up your workspace.\n")

    try:
        username = input("Enter your username: ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\nSetup cancelled.")
        return False

    if not username:
        print("Username cannot be empty.")
        return False

    config["username"] = username
    config["setup_complete"] = True
    save_config(config)
    return True


def _missing_dependency_error(error):
    module = getattr(error, "name", None) or str(error)
    print(
        f"\nANTON's interactive menu needs the '{module}' package, "
        "which is not installed.\n"
        "Install ANTON's dependencies and try again:\n\n"
        "    python -m pip install -r requirements.txt\n\n"
        "(`anton --help`, `anton --version`, and `anton config` work "
        "without them.)"
    )
    return 1


def run_interactive(config):
    """Run the interactive menu. Returns a process exit code."""
    try:
        import ui
        from ai_setup import ai_configuration_menu
        from analyze import analyze_project
        from documentation_engine import generate_documentation
        from git_setup import git_configuration_menu
        from settings_help import settings_help_menu
    except ImportError as error:
        return _missing_dependency_error(error)

    ui.display_banner()

    if not config.get("setup_complete"):
        if not first_time_setup(config):
            return 0

    ui.display_welcome(config.get("username", "User"))

    while True:
        ui.display_status(
            ai_connected=bool(config.get("ai_provider")),
            git_connected=bool(config.get("git_repository")),
        )
        try:
            choice = ui.display_menu()
        except (EOFError, KeyboardInterrupt):
            ui.display_shutdown()
            return 0

        if choice is None or choice == "Exit":
            ui.display_shutdown()
            return 0

        try:
            if choice == "Analyze Project":
                analyze_project(config)
            elif choice == "Configure AI":
                if ai_configuration_menu(config):
                    save_config(config)
                    ui.display_success("AI settings updated.")
            elif choice == "Connect Git Repository":
                if git_configuration_menu(config):
                    save_config(config)
                    ui.display_success("Git configuration updated.")
            elif choice == "Documentation":
                generate_documentation(config, interactive=True)
            elif choice == "Settings & Help":
                settings_help_menu(config, save_config)
        except (EOFError, KeyboardInterrupt):
            ui.display_shutdown()
            return 0
        except Exception as error:  # keep the menu alive on submenu errors
            ui.display_error(str(error))


def _cmd_analyze(args, config):
    try:
        from analyze import analyze_project
    except ImportError as error:
        return _missing_dependency_error(error)
    result = analyze_project(config, project_path=args.path)
    return 0 if result is not None else 1


def _cmd_docs(args, config):
    from documentation_engine import generate_documentation

    result = generate_documentation(
        config, project_path=args.path, overwrite=args.overwrite
    )
    return 0 if result is not None else 1


def _cmd_config(args, config):
    print(f"Config file: {get_config_file()}")
    print(f"Username: {config.get('username', 'Not set')}")
    provider = config.get("ai_provider")
    if provider:
        print(f"AI provider: {provider}")
        print(f"AI model: {config.get('ai_model', 'Not specified')}")
        if config.get("ai_base_url"):
            print(f"AI server: {config['ai_base_url']}")
    else:
        print("AI provider: Not configured")
    if config.get("git_repository"):
        print(f"Git repository: {config['git_repository']}")
        print(f"Git branch: {config.get('git_branch', 'Unknown')}")
        print(f"Local path: {config.get('git_local_path', 'Unknown')}")
    else:
        print("Git repository: Not connected")
    print("API keys/tokens are stored in your OS keyring or environment,")
    print("never in the config file, and are not shown here.")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        prog="anton",
        description=(
            "ANTON: a local-first AI assistant for understanding code "
            "repositories and generating documentation. Run with no "
            "arguments for the interactive menu."
        ),
    )
    parser.add_argument(
        "--version", action="version", version=f"ANTON {__version__}"
    )
    subparsers = parser.add_subparsers(dest="command")

    analyze = subparsers.add_parser(
        "analyze", help="Analyze a project's languages, structure, and Git status"
    )
    analyze.add_argument(
        "path",
        nargs="?",
        help="Project directory (default: the connected repository)",
    )

    docs = subparsers.add_parser(
        "docs",
        help="Generate docs/README.md and docs/ARCHITECTURE.md with your AI provider",
    )
    docs.add_argument(
        "path",
        nargs="?",
        help="Project directory (default: the connected repository)",
    )
    docs.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace existing files in docs/ instead of skipping them",
    )

    subparsers.add_parser(
        "config", help="Show ANTON configuration (never shows secrets)"
    )
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_config()

    if args.command == "analyze":
        return _cmd_analyze(args, config)
    if args.command == "docs":
        return _cmd_docs(args, config)
    if args.command == "config":
        return _cmd_config(args, config)
    return run_interactive(config)


if __name__ == "__main__":
    sys.exit(main())
