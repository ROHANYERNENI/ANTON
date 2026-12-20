# ANTON — Local-First Code AI Assistant

ANTON is a terminal assistant for understanding code repositories. It can:

- **Analyze a project** — languages, file/line counts, structure, Git status.
- **Connect a repository** — clone a GitHub repo into ANTON's workspace, or
  point ANTON at a local Git repository (no GitHub account needed).
- **Generate documentation** — produce `docs/README.md` and
  `docs/ARCHITECTURE.md` for a repository using your configured AI provider.

ANTON is local-first: with **Ollama** or **Apple Foundation Models**, your
code never leaves your machine. Cloud providers (OpenAI, Gemini, Anthropic)
are also supported — with those, the repository context ANTON collects
**is sent to that provider**, so choose accordingly for private code.

## AI providers

| Provider | Runs | Needs |
| --- | --- | --- |
| Ollama | Locally | [Ollama](https://ollama.com) installed and running, plus a pulled model (e.g. `ollama pull deepseek-coder:6.7b`) |
| Apple Foundation Models | Locally (on-device) | macOS with Apple Intelligence / Foundation Models and the `fm` CLI |
| OpenAI | Cloud | API key |
| Google Gemini | Cloud | API key |
| Anthropic | Cloud | API key |

## Prerequisites

- Python 3.10 or newer (3.12 recommended)
- Git (for repository features)
- Optional: [GitHub CLI](https://cli.github.com/) (`gh`) to browse/clone
  GitHub repositories, Ollama and/or a supported Mac for local AI

## Install

```bash
git clone https://github.com/ROHANYERNENI/ANTON.git
cd ANTON
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Optionally install ANTON itself to get the `anton` command:

```bash
pip install .
```

Without installing, run it as `python main.py` from the clone.

## Usage

Start the interactive menu:

```bash
anton            # or: python main.py
```

On first run ANTON asks for a username, then shows a menu:
**Analyze Project**, **Configure AI**, **Connect Git Repository**,
**Documentation**, **Settings & Help**, **Exit**.

Typical first session:

1. **Configure AI** — pick a provider. For Ollama, ANTON lists your pulled
   models; for Apple Foundation Models it checks the `fm` CLI; for cloud
   providers it asks for an API key (stored in your OS keyring, see below).
2. **Connect Git Repository** — browse/clone a GitHub repository (GitHub CLI
   login or a personal access token), enter a repository URL
   (`https://github.com/owner/repo` or `git@github.com:owner/repo.git`), or
   connect a local repository by path. GitHub clones go to `~/Anton/workspace/`.
3. **Analyze Project** or **Documentation** — work on the connected repo.

Non-interactive commands:

```bash
anton --help
anton --version
anton analyze [PATH]     # default: connected repository
anton docs [PATH]        # generate docs/README.md + docs/ARCHITECTURE.md
anton docs [PATH] --overwrite
anton config             # show configuration (never shows secrets)
```

`anton --help`, `--version`, and `config` work even before dependencies are
installed; the interactive menu tells you what to install if something is
missing instead of crashing.

## Documentation engine

`anton docs <path>` (or **Documentation** in the menu) scans the project,
builds a bounded context (file tree + selected source/config contents), asks
the configured AI provider for a README and an architecture document, and
writes them to `<path>/docs/`. Existing files are skipped unless you pass
`--overwrite` (the interactive menu asks first).

Safety measures: `.env*` files, private keys, and credential files are never
collected; symlinks are not followed; common hardcoded-secret patterns are
redacted from collected content; file count/size and total context are
capped. Redaction is best-effort, not a guarantee — review generated docs,
and prefer a local provider for sensitive code.

## Configuration and secrets

- Non-secret settings live in `~/.anton/config.json`
  (override the directory with `ANTON_CONFIG_DIR`).
- API keys and GitHub tokens are **never** stored in the config file. They
  are kept in your OS keyring (macOS Keychain, Windows Credential Manager,
  Linux Secret Service) via the `keyring` package.
- Alternatively, provide secrets via environment variables, which take
  precedence over the keyring:

  | Variable | Used for |
  | --- | --- |
  | `GITHUB_TOKEN` / `GH_TOKEN` | GitHub access |
  | `OPENAI_API_KEY` | OpenAI |
  | `GEMINI_API_KEY` / `GOOGLE_API_KEY` | Gemini |
  | `ANTHROPIC_API_KEY` | Anthropic |
  | `ANTON_AI_API_KEY` | Any cloud AI provider (fallback) |
  | `ANTON_CONFIG_DIR` | Config directory override |

  ANTON does not read a `.env` file itself; export variables in your shell.
  See `.env.example` for a template. **Never commit real secrets.**

## Testing

Automated tests are offline (AI, network, and subprocess calls are mocked):

```bash
pip install -r requirements-dev.txt
pytest
```

`manual/smoke_*.py` are manual smoke scripts that talk to your real config /
live AI provider (e.g. `python manual/smoke_ai.py`,
`python manual/smoke_scanner.py <path>`). They are not run by pytest.

## Project structure

```
main.py                  CLI entry point + interactive menu + config
ui.py                    Banner, status, main menu
ai_client.py             Provider dispatch (Ollama/Apple FM/OpenAI/Gemini/Anthropic)
ai_setup.py              Configure AI menus
git_setup.py             GitHub/local repository connection
analyze.py               Project analysis
credentials.py           Env/keyring secret lookup
documentation/           Canonical documentation engine
  scanner.py               Walk + collect bounded, secret-filtered context
  context_builder.py       Build the AI prompt context
  generator.py             Generate README/ARCHITECTURE markdown
  writer.py                Safely write docs/
documentation_engine.py  Menu/CLI front-end over documentation/
settings_help.py         Profile, connection status, help
tests/                   Offline pytest suite
manual/                  Manual smoke scripts (live AI/config)
```

## Limitations

- Apple Foundation Models is macOS-only and needs the `fm` CLI; on other
  platforms ANTON reports this and suggests another provider.
- Ollama is an external app: ANTON talks to its local HTTP API but does not
  install it or download models for you.
- Cloning GitHub repositories requires the GitHub CLI (`gh`); connecting a
  local repository does not.
- Documentation context is capped (file count, per-file size, total size),
  so very large repositories are documented from a subset of their files.
- ANTON generates documentation and analysis; it does not edit your code or
  answer free-form chat questions about a codebase yet.
- No license file is included yet; all rights are reserved by the author
  unless a license is added.

## Troubleshooting

- **"needs the 'questionary' package"** — run
  `pip install -r requirements.txt` in the environment you launch ANTON from.
- **Ollama connection failed** — start Ollama (`ollama serve`), pull a model
  (`ollama pull deepseek-coder:6.7b`), and check the server address in
  Configure AI (default `http://localhost:11434`).
- **No API key found** — re-run Configure AI, or set the provider's
  environment variable (table above).
- **GitHub clone failed** — install/authenticate `gh` (`gh auth login`), or
  connect the repository as a local path after cloning it yourself.
