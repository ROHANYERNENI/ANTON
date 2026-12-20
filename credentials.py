"""Credential lookup for ANTON.

Secrets are never stored in ANTON's JSON config. They come from, in order:

1. Environment variables (handy for CI / headless use), or
2. The operating-system keyring (macOS Keychain, Windows Credential
   Manager, Secret Service on Linux) via the optional ``keyring`` package.

If ``keyring`` is not installed or no keyring backend is available, lookups
fall back to the environment instead of crashing, and attempts to *store* a
secret raise :class:`CredentialError` with guidance.
"""

import os


class CredentialError(RuntimeError):
    """Raised when a secret cannot be stored or deleted."""


# Environment variables checked for each AI provider, in order.
AI_ENV_VARS = {
    "openai": ("OPENAI_API_KEY", "ANTON_AI_API_KEY"),
    "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTON_AI_API_KEY"),
    "anthropic": ("ANTHROPIC_API_KEY", "ANTON_AI_API_KEY"),
}

GITHUB_ENV_VARS = ("GITHUB_TOKEN", "GH_TOKEN")

AI_KEYRING_SERVICE = "anton"
GITHUB_KEYRING_SERVICE = "anton-git"
GITHUB_KEYRING_USERNAME = "github.com"


def _keyring():
    """Return the keyring module, or None if it is unavailable."""
    try:
        import keyring
    except ImportError:
        return None
    return keyring


def env_ai_api_key(provider):
    """Return an API key for *provider* from the environment, or None."""
    for name in AI_ENV_VARS.get(provider, ("ANTON_AI_API_KEY",)):
        value = os.environ.get(name)
        if value:
            return value
    return None


def get_ai_api_key(provider):
    """Return the API key for *provider* from env or keyring, or None."""
    value = env_ai_api_key(provider)
    if value:
        return value

    keyring = _keyring()
    if keyring is None:
        return None
    try:
        return keyring.get_password(AI_KEYRING_SERVICE, provider)
    except Exception:
        # No usable keyring backend (common on headless Linux).
        return None


def set_ai_api_key(provider, api_key):
    """Store an AI API key in the OS keyring."""
    _set_password(AI_KEYRING_SERVICE, provider, api_key)


def delete_ai_api_key(provider):
    """Remove an AI API key from the OS keyring (missing is fine)."""
    _delete_password(AI_KEYRING_SERVICE, provider)


def get_github_token():
    """Return a GitHub token from env or keyring, or None."""
    for name in GITHUB_ENV_VARS:
        value = os.environ.get(name)
        if value:
            return value

    keyring = _keyring()
    if keyring is None:
        return None
    try:
        return keyring.get_password(
            GITHUB_KEYRING_SERVICE, GITHUB_KEYRING_USERNAME
        )
    except Exception:
        return None


def set_github_token(token):
    """Store a GitHub token in the OS keyring."""
    _set_password(GITHUB_KEYRING_SERVICE, GITHUB_KEYRING_USERNAME, token)


def delete_github_token():
    """Remove the stored GitHub token (missing is fine)."""
    _delete_password(GITHUB_KEYRING_SERVICE, GITHUB_KEYRING_USERNAME)


def _set_password(service, username, secret):
    keyring = _keyring()
    if keyring is None:
        raise CredentialError(
            "The 'keyring' package is not installed, so ANTON cannot store "
            "secrets securely. Install dependencies with "
            "'pip install -r requirements.txt', or provide the secret via "
            "an environment variable instead (see README)."
        )
    try:
        keyring.set_password(service, username, secret)
    except Exception as error:
        raise CredentialError(
            f"Could not store the secret in your OS keyring: {error}. "
            "Provide it via an environment variable instead (see README)."
        ) from error


def _delete_password(service, username):
    keyring = _keyring()
    if keyring is None:
        return
    try:
        keyring.delete_password(service, username)
    except Exception:
        # PasswordDeleteError (nothing stored) and backend errors both mean
        # there is nothing more ANTON can remove; deleting is best-effort.
        pass
