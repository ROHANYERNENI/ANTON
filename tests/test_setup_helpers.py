"""AI/Git setup helper tests (offline, mocked network/subprocess)."""

import pytest

import ai_setup
import credentials
import git_setup


# -- ai_setup -------------------------------------------------------------------

def test_apple_fm_is_in_provider_menu():
    ids = {info["id"] for info in ai_setup.PROVIDERS.values()}
    assert "apple_fm" in ids
    assert {"ollama", "openai", "gemini", "anthropic"} <= ids


def test_test_connection_apple_fm(monkeypatch):
    monkeypatch.setattr(ai_setup.shutil, "which", lambda name: None)
    connected, message = ai_setup.test_connection("apple_fm", "", None)
    assert not connected
    assert "macOS" in message

    monkeypatch.setattr(ai_setup.shutil, "which", lambda name: "/usr/bin/fm")
    connected, models = ai_setup.test_connection("apple_fm", "", None)
    assert connected and models == []


def test_test_connection_ollama_uses_base_url(monkeypatch):
    seen = {}

    def make_request(url, headers=None):
        seen["url"] = url
        return {"models": [{"name": "deepseek-coder:6.7b"}]}

    monkeypatch.setattr(ai_setup, "make_request", make_request)
    connected, models = ai_setup.test_connection(
        "ollama", "http://localhost:9999/", None
    )
    assert connected
    assert seen["url"] == "http://localhost:9999/api/tags"
    assert models[0]["name"] == "deepseek-coder:6.7b"


def test_test_connection_gemini_key_not_in_url(monkeypatch):
    seen = {}

    def make_request(url, headers=None):
        seen["url"] = url
        seen["headers"] = headers
        return {"models": []}

    monkeypatch.setattr(ai_setup, "make_request", make_request)
    connected, _ = ai_setup.test_connection(
        "gemini", "https://generativelanguage.googleapis.com", "secret-key"
    )
    assert connected
    assert "secret-key" not in seen["url"]
    assert seen["headers"]["x-goog-api-key"] == "secret-key"


def test_select_model_apple_and_malformed_ollama(monkeypatch):
    assert ai_setup.select_model("apple_fm", []) == "system"
    # Malformed model entries must not crash selection.
    assert ai_setup.select_model("ollama", [{"nope": 1}, "junk"]) is None
    assert ai_setup.select_model("ollama", []) is None


# -- credentials ------------------------------------------------------------------

def test_env_credentials_take_precedence(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-env")
    assert credentials.get_ai_api_key("openai") == "sk-env"
    monkeypatch.setenv("GITHUB_TOKEN", "gh-env")
    assert credentials.get_github_token() == "gh-env"
    assert git_setup.get_github_token() == "gh-env"


def test_credentials_without_keyring(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTON_AI_API_KEY", raising=False)
    monkeypatch.setattr(credentials, "_keyring", lambda: None)
    assert credentials.get_ai_api_key("openai") is None
    with pytest.raises(credentials.CredentialError, match="keyring"):
        credentials.set_ai_api_key("openai", "sk-x")
    credentials.delete_ai_api_key("openai")  # must not raise


# -- git_setup ----------------------------------------------------------------------

@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://github.com/owner/repo", "owner/repo"),
        ("https://github.com/owner/repo.git", "owner/repo"),
        ("https://github.com/owner/repo/", "owner/repo"),
        ("git@github.com:owner/repo.git", "owner/repo"),
        ("git@github.com:owner/repo", "owner/repo"),
        ("https://example.com/owner/repo", None),
        ("https://github.com/owner", None),
        ("https://github.com/owner/repo/issues", None),
        ("not a url", None),
        ("", None),
    ],
)
def test_parse_github_repository_url(url, expected):
    assert git_setup.parse_github_repository_url(url) == expected


def test_get_repositories_paginates(monkeypatch):
    pages = {
        1: [{"full_name": f"o/r{i}"} for i in range(100)],
        2: [{"full_name": "o/last"}],
    }

    def github_request(endpoint, token):
        page = int(endpoint.rsplit("page=", 1)[1])
        return pages[page]

    monkeypatch.setattr(git_setup, "github_request", github_request)
    repositories = git_setup.get_repositories("token")
    assert len(repositories) == 101


def test_clone_repository_reuses_matching_clone(tmp_path, monkeypatch):
    monkeypatch.setattr(git_setup, "WORKSPACE_DIR", tmp_path)
    destination = tmp_path / "repo"
    destination.mkdir()
    monkeypatch.setattr(git_setup, "_is_clone_of", lambda d, r: True)
    assert git_setup.clone_repository("owner/repo", "token") == str(destination)

    monkeypatch.setattr(git_setup, "_is_clone_of", lambda d, r: False)
    assert git_setup.clone_repository("owner/repo", "token") is None


def test_clone_repository_rejects_bad_name(tmp_path, monkeypatch):
    monkeypatch.setattr(git_setup, "WORKSPACE_DIR", tmp_path)
    assert git_setup.clone_repository("owner/..", "token") is None
