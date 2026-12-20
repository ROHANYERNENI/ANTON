"""AI provider client for ANTON.

Supports these providers, selected by ``config["ai_provider"]``:

- ``ollama``    -- local Ollama server (default http://localhost:11434)
- ``apple_fm``  -- Apple Foundation Models via the macOS ``fm`` CLI
- ``openai``    -- OpenAI chat completions API
- ``gemini``    -- Google Gemini generateContent API
- ``anthropic`` -- Anthropic messages API

Cloud-provider API keys come from the environment or the OS keyring
(see :mod:`credentials`); they are never read from the JSON config.
All failures raise :class:`AIError` (a ``RuntimeError``) with a message
that is safe to show to the user -- no tracebacks for expected problems
such as Ollama not running or a missing API key.
"""

import json
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

import credentials


class AIError(RuntimeError):
    """An expected, user-facing AI provider failure."""


SUPPORTED_PROVIDERS = ("ollama", "apple_fm", "openai", "gemini", "anthropic")

# Providers that need no API key.
LOCAL_PROVIDERS = ("ollama", "apple_fm")

DEFAULT_BASE_URLS = {
    "ollama": "http://localhost:11434",
    "openai": "https://api.openai.com",
    "gemini": "https://generativelanguage.googleapis.com",
    "anthropic": "https://api.anthropic.com",
}

_RETRYABLE_HTTP = {429, 500, 502, 503, 504}


def send_request(url, headers, payload, timeout=120):
    """POST *payload* as JSON to *url* and return the decoded JSON body.

    Retries transient HTTP errors (429/5xx) up to three attempts.
    Raises :class:`AIError` for network, HTTP, and decoding failures.
    """
    body = json.dumps(payload).encode("utf-8")
    max_attempts = 3

    for attempt in range(max_attempts):
        request = urllib.request.Request(
            url, data=body, headers=dict(headers), method="POST"
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            details = error.read().decode("utf-8", errors="replace")[:500]
            if error.code not in _RETRYABLE_HTTP:
                raise AIError(
                    f"AI provider returned HTTP {error.code}: {details}"
                ) from error
            if attempt == max_attempts - 1:
                raise AIError(
                    f"AI provider unavailable after {max_attempts} attempts. "
                    f"HTTP {error.code}: {details}"
                ) from error

            retry_after = error.headers.get("Retry-After") if error.headers else None
            try:
                wait_time = min(float(retry_after), 30)
            except (TypeError, ValueError):
                wait_time = 2 ** (attempt + 1)

            print(
                f"\nAI provider temporarily unavailable. "
                f"Retrying in {wait_time:g} seconds... "
                f"({attempt + 1}/{max_attempts - 1})"
            )
            time.sleep(wait_time)
            continue
        except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as error:
            reason = getattr(error, "reason", error)
            raise AIError(
                f"Could not reach the AI provider at {url}: {reason}. "
                "If you are using Ollama, make sure it is installed and "
                "running (try `ollama serve`), and that the configured "
                "server address is correct."
            ) from error

        try:
            return json.loads(raw)
        except json.JSONDecodeError as error:
            raise AIError(
                "AI provider returned a response that was not valid JSON."
            ) from error

    raise AIError("AI provider request failed.")  # pragma: no cover


def _require_api_key(provider):
    api_key = credentials.get_ai_api_key(provider)
    if not api_key:
        env_names = " or ".join(credentials.AI_ENV_VARS.get(provider, ()))
        raise AIError(
            f"No API key found for provider '{provider}'. Configure it via "
            f"ANTON's Configure AI menu (stored in your OS keyring), or set "
            f"the {env_names} environment variable."
        )
    return api_key


def _base_url(config, provider):
    base_url = (config.get("ai_base_url") or "").strip().rstrip("/")
    if not base_url:
        base_url = DEFAULT_BASE_URLS.get(provider, "")
    parsed = urllib.parse.urlparse(base_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise AIError(
            f"Invalid AI server address: {base_url!r}. "
            "Expected something like http://localhost:11434."
        )
    return base_url


def _generate_apple_fm(prompt):
    if not shutil.which("fm"):
        raise AIError(
            "Apple Foundation Models is not available: the `fm` command "
            "was not found. It requires macOS with Apple Intelligence / "
            "Foundation Models support. Choose a different provider (for "
            "example Ollama) via Configure AI if you are not on a "
            "supported Mac."
        )
    try:
        result = subprocess.run(
            ["fm", "respond", "--model", "system", "--no-stream", prompt],
            capture_output=True,
            text=True,
            timeout=180,
        )
    except subprocess.TimeoutExpired as error:
        raise AIError(
            "Apple Foundation Models took too long to respond."
        ) from error
    except OSError as error:
        raise AIError(
            f"Could not run the Apple Foundation Models CLI (`fm`): {error}"
        ) from error

    if result.returncode != 0:
        raise AIError(
            result.stderr.strip()
            or result.stdout.strip()
            or "Apple Foundation Models request failed."
        )

    text = result.stdout.strip()
    if not text:
        raise AIError("Apple Foundation Models returned an empty response.")
    return text


def extract_ollama_response(response):
    try:
        if isinstance(response, dict) and response.get("error"):
            raise AIError(f"Ollama returned an error: {response['error']}")
        return response["message"]["content"]
    except AIError:
        raise
    except (KeyError, TypeError, AttributeError) as error:
        raise AIError(
            "Ollama returned an unexpected response format. "
            "Check that the configured model is installed (`ollama list`)."
        ) from error


def extract_openai_response(response):
    try:
        content = response["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as error:
        raise AIError(
            "OpenAI returned an unexpected response format."
        ) from error
    if isinstance(content, list):
        # Some OpenAI-compatible APIs return content as a list of parts.
        content = "".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict)
        )
    if not isinstance(content, str):
        raise AIError("OpenAI returned an unexpected response format.")
    return content


def extract_gemini_response(response):
    try:
        return response["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError) as error:
        block_reason = None
        if isinstance(response, dict):
            block_reason = (
                response.get("promptFeedback", {}) or {}
            ).get("blockReason")
        if block_reason:
            raise AIError(
                f"Gemini blocked the request (reason: {block_reason})."
            ) from error
        raise AIError(
            "Gemini returned an unexpected response format."
        ) from error


def extract_anthropic_response(response):
    try:
        blocks = response["content"]
        text = "\n".join(
            block["text"] for block in blocks if block.get("type") == "text"
        )
    except (KeyError, TypeError, AttributeError) as error:
        raise AIError(
            "Anthropic returned an unexpected response format."
        ) from error
    if not text:
        raise AIError("Anthropic returned no text content.")
    return text


def generate_text(config, prompt):
    """Generate text with the configured provider. Returns a string."""
    config = config or {}
    provider = config.get("ai_provider")
    model = config.get("ai_model")

    if not provider:
        raise AIError(
            "No AI provider is configured. Use ANTON's Configure AI menu "
            "to choose Ollama, Apple Foundation Models, OpenAI, Gemini, "
            "or Anthropic."
        )
    if provider not in SUPPORTED_PROVIDERS:
        raise AIError(
            f"Unsupported AI provider: {provider!r}. Supported providers: "
            + ", ".join(SUPPORTED_PROVIDERS)
            + "."
        )
    if provider == "apple_fm":
        # The on-device system model needs no configured model name, and
        # this branch must stay confined to apple_fm: every other
        # provider goes through the HTTP paths below.
        return _generate_apple_fm(prompt)
    if not model:
        raise AIError(
            f"No AI model is configured for provider '{provider}'. "
            "Use ANTON's Configure AI menu to select one."
        )

    base_url = _base_url(config, provider)
    messages = [{"role": "user", "content": prompt}]

    if provider == "ollama":
        response = send_request(
            f"{base_url}/api/chat",
            {"Content-Type": "application/json"},
            {"model": model, "messages": messages, "stream": False},
        )
        return extract_ollama_response(response)

    api_key = _require_api_key(provider)

    if provider == "openai":
        response = send_request(
            f"{base_url}/v1/chat/completions",
            {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            {"model": model, "messages": messages},
        )
        return extract_openai_response(response)

    if provider == "gemini":
        # Send the key as a header, not in the URL, so it cannot leak
        # into logs or error messages that include the request URL.
        response = send_request(
            f"{base_url}/v1beta/models/"
            f"{urllib.parse.quote(model, safe='')}:generateContent",
            {
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
            {"contents": [{"parts": [{"text": prompt}]}]},
        )
        return extract_gemini_response(response)

    # provider == "anthropic"
    response = send_request(
        f"{base_url}/v1/messages",
        {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
        {"model": model, "max_tokens": 4096, "messages": messages},
    )
    return extract_anthropic_response(response)
