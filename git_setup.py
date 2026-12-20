
import json
import os
import re
import subprocess
import urllib.request
import urllib.error
from pathlib import Path
from urllib.parse import urlparse

import questionary

import credentials
from rich.console import Console
from rich.markup import escape


console = Console()

# -----------------------------------------
# ANTON CONFIGURATION
# -----------------------------------------

WORKSPACE_DIR = Path.home() / "Anton" / "workspace"

KEYRING_SERVICE = "anton-git"
KEYRING_USERNAME = "github.com"


# -----------------------------------------
# COMMAND HELPERS
# -----------------------------------------

def run_command(command, env=None, timeout=None):

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            env=env,
            check=False,
            timeout=timeout
        )

        return result.returncode == 0, result.stdout.strip(), result.stderr.strip()

    except FileNotFoundError:
        return False, "", f"Command not found: {command[0]}"

    except subprocess.TimeoutExpired:
        return False, "", f"Command timed out: {command[0]}"

    except Exception as error:
        return False, "", str(error)


def gh_available():

    success, _, _ = run_command(["gh", "--version"], timeout=15)

    return success


# -----------------------------------------
# GITHUB API
# -----------------------------------------

def github_request(endpoint, token):

    url = f"https://api.github.com/{endpoint.lstrip('/')}"

    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"
        }
    )

    with urllib.request.urlopen(request, timeout=15) as response:
        return json.loads(response.read().decode("utf-8"))


# -----------------------------------------
# AUTHENTICATION
# -----------------------------------------

def authenticate_github():

    console.print("\n[bold]GITHUB AUTHENTICATION[/bold]")

    method = questionary.select(
        "How would you like to authenticate?",
        choices=[
            "GitHub CLI (Recommended)",
            "Personal Access Token",
            "Back"
        ],
        qmark=""
    ).ask()

    if method is None or method == "Back":
        return None

    token = None

    # GitHub CLI authentication

    if method == "GitHub CLI (Recommended)":

        if not gh_available():

            console.print(
                "\n[red]GitHub CLI is not installed.[/red]"
            )

            console.print("Install it from https://cli.github.com/ "
                              "(macOS: brew install gh)")

            return None

        console.print(
            "\n[dim]Starting GitHub authentication...[/dim]"
        )

        result = subprocess.run(
            [
                "gh",
                "auth",
                "login",
                "--hostname",
                "github.com",
                "--web"
            ],
            check=False
        )

        if result.returncode != 0:
            console.print("\n[red]GitHub authentication failed.[/red]")
            return None

        success, token, error = run_command(
            ["gh", "auth", "token", "--hostname", "github.com"]
        )

        if not success:
            console.print(f"\n[red]{escape(str(error))}[/red]")
            return None

    # Personal Access Token authentication

    elif method == "Personal Access Token":

        token = questionary.password(
            "Enter your GitHub Personal Access Token:",
            qmark=""
        ).ask()

        if not token:
            return None

    # Verify account

    try:

        account = github_request("user", token)

        username = account["login"]

        try:
            credentials.set_github_token(token)
        except credentials.CredentialError as error:
            console.print(
                f"\n[yellow]{escape(str(error))} The token will be used "
                "for this session only; set GITHUB_TOKEN to reuse it.[/yellow]"
            )

        console.print(
            f"\n[bold green]Authenticated as {escape(str(username))}.[/bold green]"
        )

        return {
            "token": token,
            "username": username
        }

    except urllib.error.HTTPError as error:

        console.print(
            f"\n[red]GitHub rejected authentication: HTTP {error.code}[/red]"
        )

    except Exception as error:

        console.print(
            f"\n[red]Authentication error: {escape(str(error))}[/red]"
        )

    return None


# -----------------------------------------
# GET SAVED CREDENTIALS
# -----------------------------------------

def get_github_token():
    """GitHub token from GITHUB_TOKEN/GH_TOKEN env, else OS keyring."""
    return credentials.get_github_token()


# -----------------------------------------
# REPOSITORY DISCOVERY
# -----------------------------------------

def get_repositories(token, max_pages=10):

    repositories = []

    try:

        for page in range(1, max_pages + 1):

            batch = github_request(
                "user/repos?sort=updated&per_page=100"
                "&affiliation=owner,collaborator,organization_member"
                f"&page={page}",
                token
            )

            if not isinstance(batch, list):
                break

            repositories.extend(batch)

            if len(batch) < 100:
                break

        return repositories

    except Exception as error:

        console.print(
            f"\n[red]Could not retrieve repositories: "
            f"{escape(str(error))}[/red]"
        )

        return repositories


# -----------------------------------------
# REPOSITORY DETAILS
# -----------------------------------------

def get_repository_details(repository, token):

    try:

        return github_request(
            f"repos/{repository}",
            token
        )

    except Exception as error:

        console.print(
            f"\n[red]Repository not found or inaccessible: {escape(str(error))}[/red]"
        )

        return None


# -----------------------------------------
# BRANCH SELECTION
# -----------------------------------------

def select_branch(repository, token, default_branch):

    try:

        branches = github_request(
            f"repos/{repository}/branches?per_page=100",
            token
        )

        branch_names = [
            branch["name"] for branch in branches
            if isinstance(branch, dict) and branch.get("name")
        ]

        if not branch_names:
            return default_branch

        choices = list(branch_names)

        if default_branch not in choices:
            choices.insert(0, default_branch)

        return questionary.select(
            "Select the branch ANTON should use:",
            choices=choices,
            default=default_branch,
            qmark=""
        ).ask()

    except Exception as error:

        console.print(
            f"\n[yellow]Could not retrieve branches: {escape(str(error))}[/yellow]"
        )

        return default_branch


def _is_clone_of(destination, repository):
    """True if *destination* is a Git clone whose origin is *repository*."""
    success, origin, _ = run_command(
        ["git", "-C", str(destination), "remote", "get-url", "origin"],
        timeout=15,
    )
    if not success:
        return False
    normalized = origin.strip().removesuffix(".git").rstrip("/")
    return normalized.endswith("/" + repository) or \
        normalized.endswith(":" + repository)


def parse_github_repository_url(url):
    """Parse owner/repo from an https or ssh GitHub URL, else None."""
    if not url:
        return None
    url = url.strip()
    ssh_match = re.fullmatch(
        r"git@github\.com:([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?",
        url,
    )
    if ssh_match:
        return f"{ssh_match.group(1)}/{ssh_match.group(2)}"
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "github.com":
        return None
    parts = [part for part in parsed.path.strip("/").split("/") if part]
    if len(parts) != 2:
        return None
    return f"{parts[0]}/{parts[1].removesuffix('.git')}"


# -----------------------------------------
# CLONE REPOSITORY
# -----------------------------------------

def clone_repository(repository, token):

    WORKSPACE_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    repository_name = repository.split("/")[-1]

    if not re.fullmatch(r"[A-Za-z0-9_.-]+", repository_name) or \
            repository_name in (".", ".."):
        console.print("\n[red]Invalid repository name.[/red]")
        return None

    destination = WORKSPACE_DIR / repository_name

    if destination.exists():

        if _is_clone_of(destination, repository):
            console.print(
                "\n[green]Repository already cloned; reusing "
                f"{escape(str(destination))}.[/green]"
            )
            return str(destination)

        console.print(
            "\n[yellow]A folder with this repository name already "
            f"exists at {escape(str(destination))} and is not a clone "
            "of this repository. Rename it, or connect it as a local "
            "repository instead.[/yellow]"
        )

        return None

    console.print(
        "\n[dim]Cloning repository into ANTON workspace...[/dim]"
    )

    environment = os.environ.copy()
    environment["GH_TOKEN"] = token

    success, output, error = run_command(
        [
            "gh",
            "repo",
            "clone",
            repository,
            str(destination)
        ],
        env=environment
    )

    if not success:

        console.print(
            f"\n[red]Clone failed: {escape(str(error))}[/red]"
        )

        return None

    console.print(
        "\n[bold green]Repository cloned successfully.[/bold green]"
    )

    return str(destination)


# -----------------------------------------
# LOCAL REPOSITORY
# -----------------------------------------

def connect_local_repository():

    path = questionary.text(
        "Enter the path to your local Git repository:",
        qmark=""
    ).ask()

    if not path:
        return None

    # Terminals often wrap drag-and-dropped paths in quotes.
    path = path.strip().strip("'\"")
    repository_path = Path(path).expanduser().resolve()

    success, output, error = run_command(
        [
            "git",
            "-C",
            str(repository_path),
            "rev-parse",
            "--show-toplevel"
        ]
    )

    if not success:

        console.print(
            "\n[red]This directory is not a valid Git repository.[/red]"
        )

        return None

    root_path = Path(output).resolve()

    console.print(
        f"\n[green]Local repository verified: {escape(str(root_path))}[/green]"
    )

    return {
        "repository": root_path.name,
        "branch": get_local_branch(root_path),
        "path": str(root_path)
    }


def get_local_branch(repository_path):

    success, branch, _ = run_command(
        [
            "git",
            "-C",
            str(repository_path),
            "branch",
            "--show-current"
        ]
    )

    return branch if success else "Unknown"


# -----------------------------------------
# REPOSITORY CONNECTION
# -----------------------------------------

def connect_repository(config, token, username):

    console.print("\n[bold]CONNECT A PROJECT[/bold]")

    method = questionary.select(
        "How would you like to connect your project?",
        choices=[
            "Browse GitHub Repositories",
            "Enter Repository URL",
            "Select Local Repository",
            "Back"
        ],
        qmark=""
    ).ask()

    if method is None or method == "Back":
        return False

    # Browse repositories

    if method == "Browse GitHub Repositories":

        repositories = get_repositories(token)

        if not repositories:
            console.print("\n[yellow]No repositories found.[/yellow]")
            return False

        repository_names = [
            repo["full_name"] for repo in repositories
            if isinstance(repo, dict) and repo.get("full_name")
        ]

        selected = questionary.select(
            "Select a GitHub repository:",
            choices=repository_names + ["Back"],
            qmark=""
        ).ask()

        if not selected or selected == "Back":
            return False

        repository = selected

    # Enter repository URL

    elif method == "Enter Repository URL":

        url = questionary.text(
            "Enter your GitHub repository URL:",
            qmark=""
        ).ask()

        if not url:
            return False

        repository = parse_github_repository_url(url)

        if not repository:
            console.print(
                "\n[red]Invalid GitHub repository URL. Expected "
                "https://github.com/owner/repo or "
                "git@github.com:owner/repo.git[/red]"
            )
            return False

    # Local repository

    elif method == "Select Local Repository":

        local = connect_local_repository()

        if not local:
            return False

        config["git_provider"] = "local"
        config["git_repository"] = local["repository"]
        config["git_branch"] = local["branch"]
        config["git_local_path"] = local["path"]
        config["git_connected"] = True

        return True

    # Verify remote repository

    details = get_repository_details(repository, token)

    if not details:
        return False

    default_branch = details.get("default_branch", "main")

    console.print(
        f"\n[green]Repository verified: {escape(str(repository))}[/green]"
    )

    branch = select_branch(
        repository,
        token,
        default_branch
    )

    if not branch:
        return False

    # Clone repository

    if not gh_available():

        console.print(
            "\n[red]GitHub CLI is required to clone repositories.[/red]"
        )

        return False

    local_path = clone_repository(repository, token)

    if not local_path:
        return False

    # Checkout selected branch

    success, _, error = run_command(
        [
            "git",
            "-C",
            local_path,
            "checkout",
            branch
        ]
    )

    if not success:
        console.print(
            "\n[yellow]Cloned, but could not switch to branch "
            f"{escape(str(branch))}: {escape(str(error))}. Fix the "
            "branch in the clone, then connect again -- ANTON will "
            "reuse the existing clone.[/yellow]"
        )
        return False

    # Save connection

    config["git_provider"] = "github"
    config["git_account"] = username
    config["git_repository"] = repository
    config["git_branch"] = branch
    config["git_local_path"] = local_path
    config["git_connected"] = True

    return True


# -----------------------------------------
# CONNECT GIT ACCOUNT
# -----------------------------------------

def connect_git_account(config):

    account = authenticate_github()

    if not account:
        return False

    return connect_repository(
        config,
        account["token"],
        account["username"]
    )


# -----------------------------------------
# TEST CURRENT CONNECTION
# -----------------------------------------

def test_git_connection(config):

    provider = config.get("git_provider")
    local_path = config.get("git_local_path")

    if provider == "local":

        if not local_path:
            console.print("\n[red]No local repository path is configured.[/red]")
            return False

        success, output, error = run_command(
            ["git", "-C", local_path, "status", "--short", "--branch"],
            timeout=15,
        )

    else:

        token = get_github_token()

        if not token:
            console.print(
                "\n[red]GitHub credentials not found. Set GITHUB_TOKEN "
                "or reconnect your GitHub account.[/red]"
            )
            return False

        if not config.get("git_repository"):
            console.print("\n[red]No GitHub repository is configured.[/red]")
            return False

        try:

            details = github_request(
                f"repos/{config['git_repository']}",
                token
            )

            success = bool(details)

            error = "Repository inaccessible."

        except Exception as exception:

            success = False
            error = str(exception)

    if success:

        console.print(
            "\n[bold green]Git connection verified.[/bold green]"
        )

    else:

        console.print(
            f"\n[bold red]Connection failed: {escape(str(error))}[/bold red]"
        )

    return success


# -----------------------------------------
# MANAGE CURRENT CONNECTION
# -----------------------------------------

def manage_current_git(config):

    while True:

        console.print("\n[bold]CURRENT GIT CONNECTION[/bold]")

        console.print(
            f"Provider: {escape(str(config.get('git_provider', 'Unknown')))}"
        )

        console.print(
            f"Account: {escape(str(config.get('git_account', 'Local repository')))}"
        )

        console.print(
            f"Repository: {escape(str(config.get('git_repository', 'Unknown')))}"
        )

        console.print(
            f"Branch: {escape(str(config.get('git_branch', 'Unknown')))}"
        )

        console.print(
            f"Location: {escape(str(config.get('git_local_path', 'Unknown')))}"
        )

        choice = questionary.select(
            "Manage your Git connection:",
            choices=[
                "Test Connection",
                "Change Repository",
                "Disconnect Repository",
                "Disconnect Git Account",
                "Back"
            ],
            qmark=""
        ).ask()

        if choice is None or choice == "Back":
            return False

        elif choice == "Test Connection":

            test_git_connection(config)

        elif choice == "Change Repository":

            token = get_github_token()

            if config.get("git_provider") == "local":
                console.print(
                    "\n[yellow]Reconnect a local repository from the main Git menu.[/yellow]"
                )
                continue

            if not token:
                console.print("\n[red]GitHub credentials missing.[/red]")
                continue

            changed = connect_repository(
                config,
                token,
                config.get("git_account", "")
            )

            if changed:
                return True

        elif choice == "Disconnect Repository":

            confirmed = questionary.confirm(
                "Disconnect this repository? Local files will be preserved.",
                default=False,
                qmark=""
            ).ask()

            if confirmed:

                for key in [
                    "git_provider",
                    "git_repository",
                    "git_branch",
                    "git_local_path",
                    "git_connected"
                ]:
                    config.pop(key, None)

                return True

        elif choice == "Disconnect Git Account":

            confirmed = questionary.confirm(
                "Disconnect your GitHub account from ANTON?",
                default=False,
                qmark=""
            ).ask()

            if confirmed:

                credentials.delete_github_token()

                if os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"):
                    console.print(
                        "\n[yellow]Note: GITHUB_TOKEN/GH_TOKEN is still "
                        "set in your environment, so ANTON can still use "
                        "it. Unset it to fully disconnect.[/yellow]"
                    )

                for key in [
                    "git_provider",
                    "git_account",
                    "git_repository",
                    "git_branch",
                    "git_local_path",
                    "git_connected"
                ]:
                    config.pop(key, None)

                return True


# -----------------------------------------
# MAIN GIT CONFIGURATION MENU
# -----------------------------------------

def git_configuration_menu(config):

    while True:

        console.print("\n[bold white]ANTON GIT MANAGEMENT[/bold white]")

        choice = questionary.select(
            "What would you like to do?",
            choices=[
                "Manage Current Connection",
                "Connect Git Account",
                "Connect Local Repository",
                "Back"
            ],
            qmark=""
        ).ask()

        if choice is None or choice == "Back":
            return False

        elif choice == "Manage Current Connection":

            if not config.get("git_connected"):
                console.print(
                    "\n[yellow]No Git connection is configured.[/yellow]"
                )
                continue

            changed = manage_current_git(config)

            if changed:
                return True

        elif choice == "Connect Git Account":

            success = connect_git_account(config)

            if success:
                return True

        elif choice == "Connect Local Repository":

            local = connect_local_repository()

            if local:
                config["git_provider"] = "local"
                config["git_repository"] = local["repository"]
                config["git_branch"] = local["branch"]
                config["git_local_path"] = local["path"]
                config["git_connected"] = True
                return True
