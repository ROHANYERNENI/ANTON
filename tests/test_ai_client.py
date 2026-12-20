"""Provider-dispatch regression tests.

Regression covered here: generate_text used to run the Apple Foundation
Models subprocess (and return) for *every* provider, making the Ollama /
OpenAI / Gemini / Anthropic paths unreachable, and the OpenAI branch
parsed its response with the Gemini extractor.
"""

import io
import json
import subprocess
import urllib.error

import pytest

import ai_client
from ai_client import AIError, generate_text


def _config(provider, **extra):
    config = {"ai_provider": provider, "ai_model": "test-model", "ai_base_url": ""}
    config.update(extra)
    return config


@pytest.fixture
def fake_send(monkeypatch):
    calls = []

    def install(response):
        def send(url, headers, payload, timeout=120):
            calls.append({"url": url, "headers": headers, "payload": payload})
            return response

        monkeypatch.setattr(ai_client, "send_request", send)
        return calls

    return install


@pytest.fixture
def no_fm(monkeypatch):
    """Fail loudly if anything tries to run a subprocess (e.g. `fm`)."""

    def boom(*args, **kwargs):
        raise AssertionError(f"subprocess must not run here: {args}")

    monkeypatch.setattr(ai_client.subprocess, "run", boom)
    monkeypatch.setattr(ai_client.shutil, "which", lambda name: None)


# -- dispatch: non-Apple providers must never touch `fm` -------------------

def test_ollama_dispatch_does_not_use_apple_fm(fake_send, no_fm):
    calls = fake_send({"message": {"content": "hello from ollama"}})
    result = generate_text(_config("ollama"), "hi")
    assert result == "hello from ollama"
    assert calls[0]["url"] == "http://localhost:11434/api/chat"
    assert calls[0]["payload"]["model"] == "test-model"
    assert calls[0]["payload"]["stream"] is False


def test_openai_dispatch_uses_openai_parser(fake_send, no_fm, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    calls = fake_send(
        {"choices": [{"message": {"content": "hello from openai"}}]}
    )
    result = generate_text(_config("openai"), "hi")
    assert result == "hello from openai"
    assert calls[0]["url"] == "https://api.openai.com/v1/chat/completions"
    assert calls[0]["headers"]["Authorization"] == "Bearer sk-test"


def test_gemini_dispatch_key_in_header_not_url(fake_send, no_fm, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "gem-test")
    calls = fake_send(
        {"candidates": [{"content": {"parts": [{"text": "hello gemini"}]}}]}
    )
    result = generate_text(_config("gemini"), "hi")
    assert result == "hello gemini"
    assert "gem-test" not in calls[0]["url"]
    assert calls[0]["headers"]["x-goog-api-key"] == "gem-test"
    assert calls[0]["url"].endswith("/models/test-model:generateContent")


def test_anthropic_dispatch(fake_send, no_fm, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ant-test")
    calls = fake_send(
        {"content": [{"type": "text", "text": "hello"}, {"type": "text", "text": "claude"}]}
    )
    result = generate_text(_config("anthropic"), "hi")
    assert result == "hello\nclaude"
    assert calls[0]["headers"]["x-api-key"] == "ant-test"


def test_custom_base_url_is_used(fake_send, no_fm):
    calls = fake_send({"message": {"content": "ok"}})
    generate_text(
        _config("ollama", ai_base_url="http://192.168.1.5:11434/"), "hi"
    )
    assert calls[0]["url"] == "http://192.168.1.5:11434/api/chat"


# -- Apple FM branch --------------------------------------------------------

def test_apple_fm_success(monkeypatch):
    monkeypatch.setattr(ai_client.shutil, "which", lambda name: "/usr/bin/fm")
    seen = {}

    def run(cmd, **kwargs):
        seen["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0, stdout="apple says hi\n", stderr="")

    monkeypatch.setattr(ai_client.subprocess, "run", run)
    # No ai_model configured: the system model needs none.
    result = generate_text({"ai_provider": "apple_fm"}, "hi")
    assert result == "apple says hi"
    assert seen["cmd"][:2] == ["fm", "respond"]


def test_apple_fm_missing_cli_is_helpful(monkeypatch):
    monkeypatch.setattr(ai_client.shutil, "which", lambda name: None)
    with pytest.raises(AIError, match="macOS"):
        generate_text({"ai_provider": "apple_fm", "ai_model": "system"}, "hi")


def test_apple_fm_failure_and_timeout(monkeypatch):
    monkeypatch.setattr(ai_client.shutil, "which", lambda name: "/usr/bin/fm")
    monkeypatch.setattr(
        ai_client.subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom"),
    )
    with pytest.raises(AIError, match="boom"):
        generate_text({"ai_provider": "apple_fm"}, "hi")

    def timeout(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, 180)

    monkeypatch.setattr(ai_client.subprocess, "run", timeout)
    with pytest.raises(AIError, match="too long"):
        generate_text({"ai_provider": "apple_fm"}, "hi")


# -- configuration / credential errors -------------------------------------

def test_no_provider_configured():
    with pytest.raises(AIError, match="No AI provider"):
        generate_text({}, "hi")


def test_unsupported_provider():
    with pytest.raises(AIError, match="Unsupported AI provider"):
        generate_text(_config("skynet"), "hi")


def test_missing_model():
    with pytest.raises(AIError, match="No AI model"):
        generate_text({"ai_provider": "ollama"}, "hi")


def test_missing_api_key_names_env_var(monkeypatch):
    for var in ("OPENAI_API_KEY", "ANTON_AI_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(ai_client.credentials, "get_ai_api_key", lambda p: None)
    with pytest.raises(AIError, match="OPENAI_API_KEY"):
        generate_text(_config("openai"), "hi")


def test_invalid_base_url():
    with pytest.raises(AIError, match="Invalid AI server address"):
        generate_text(_config("ollama", ai_base_url="localhost:11434"), "hi")


# -- response parsing --------------------------------------------------------

@pytest.mark.parametrize(
    "extractor,response",
    [
        (ai_client.extract_ollama_response, {}),
        (ai_client.extract_ollama_response, {"error": "model not found"}),
        (ai_client.extract_openai_response, {"choices": []}),
        (ai_client.extract_gemini_response, {"candidates": []}),
        (ai_client.extract_anthropic_response, {"content": []}),
        (ai_client.extract_anthropic_response, {}),
    ],
)
def test_malformed_responses_raise_ai_error(extractor, response):
    with pytest.raises(AIError):
        extractor(response)


def test_gemini_block_reason_reported():
    with pytest.raises(AIError, match="blocked"):
        ai_client.extract_gemini_response(
            {"promptFeedback": {"blockReason": "SAFETY"}}
        )


# -- send_request network behaviour -----------------------------------------

class _FakeResponse:
    def __init__(self, body):
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self._body


def test_send_request_connection_refused_is_helpful(monkeypatch):
    def urlopen(request, timeout=None):
        raise urllib.error.URLError(ConnectionRefusedError("refused"))

    monkeypatch.setattr(ai_client.urllib.request, "urlopen", urlopen)
    with pytest.raises(AIError, match="ollama serve"):
        ai_client.send_request("http://localhost:11434/api/chat", {}, {})


def test_send_request_retries_transient_http(monkeypatch):
    attempts = []

    def urlopen(request, timeout=None):
        attempts.append(1)
        if len(attempts) == 1:
            raise urllib.error.HTTPError(
                request.full_url, 503, "busy", hdrs={}, fp=io.BytesIO(b"busy")
            )
        return _FakeResponse(json.dumps({"ok": True}).encode())

    monkeypatch.setattr(ai_client.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(ai_client.time, "sleep", lambda seconds: None)
    assert ai_client.send_request("http://x.test/", {}, {}) == {"ok": True}
    assert len(attempts) == 2


def test_send_request_non_retryable_http(monkeypatch):
    def urlopen(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url, 401, "unauthorized", hdrs={},
            fp=io.BytesIO(b"bad key"),
        )

    monkeypatch.setattr(ai_client.urllib.request, "urlopen", urlopen)
    with pytest.raises(AIError, match="HTTP 401"):
        ai_client.send_request("http://x.test/", {}, {})


def test_send_request_invalid_json(monkeypatch):
    monkeypatch.setattr(
        ai_client.urllib.request,
        "urlopen",
        lambda request, timeout=None: _FakeResponse(b"not json"),
    )
    with pytest.raises(AIError, match="not valid JSON"):
        ai_client.send_request("http://x.test/", {}, {})
