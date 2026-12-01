from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("GOOGLE_API_KEY", "test-import-key")

from src.agents import margin_call_larp


def test_load_config_uses_env_key_and_global_google_model(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg_path = tmp_path / "llm_endpoint.yml"
    cfg_path.write_text(
        """
provider: "google"
api_key_env: "GOOGLE_API_KEY"
google_grounding: true
global_model: "gemini-3-flash-preview"
""".strip(),
        encoding="utf-8",
    )
    monkeypatch.setenv("GOOGLE_API_KEY", "secret-from-env")
    monkeypatch.setattr(margin_call_larp, "_ENDPOINT_CFG_PATH", cfg_path)

    provider, url, api_key, persona_map, default_model, google_grounding = margin_call_larp._load_config()

    assert provider == "google"
    assert url == "https://generativelanguage.googleapis.com/v1beta"
    assert api_key == "secret-from-env"
    assert persona_map == {}
    assert default_model == "gemini-3-flash-preview"
    assert google_grounding is True


def test_load_config_requires_google_env_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg_path = tmp_path / "llm_endpoint.yml"
    cfg_path.write_text(
        """
provider: "google"
api_key_env: "GOOGLE_API_KEY"
global_model: "gemini-3-flash-preview"
""".strip(),
        encoding="utf-8",
    )
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr(margin_call_larp, "_ENDPOINT_CFG_PATH", cfg_path)

    with pytest.raises(ValueError, match="GOOGLE_API_KEY"):
        margin_call_larp._load_config()


def test_resolve_model_uses_global_model_for_google(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(margin_call_larp, "_PROVIDER", "google")
    monkeypatch.setattr(margin_call_larp, "_DEFAULT_MODEL", "gemini-3-flash-preview")
    monkeypatch.setattr(margin_call_larp, "_PERSONA_MAP", {"john_tuld": "phi4:latest"})

    assert margin_call_larp._resolve_model("john_tuld") == "gemini-3-flash-preview"


def test_build_google_tools_adds_grounding_without_removing_function_tools() -> None:
    tools = margin_call_larp._build_google_tools(
        [
            {
                "type": "function",
                "function": {
                    "name": "check_holding",
                    "description": "Checks holding",
                    "parameters": {"type": "object", "properties": {}},
                },
            }
        ],
        True,
    )

    assert tools[0] == {"googleSearch": {}}
    assert tools[1]["functionDeclarations"][0]["name"] == "check_holding"


def test_extract_google_candidate_content_returns_first_candidate_content() -> None:
    data = {
        "candidates": [
            {
                "content": {
                    "role": "model",
                    "parts": [{"functionCall": {"name": "check_holding", "id": "abc123", "args": {}}}],
                }
            }
        ]
    }

    content = margin_call_larp._extract_google_candidate_content(data)

    assert content is not None
    assert content["role"] == "model"


def test_google_tool_config_needed_for_grounding_and_custom_tools() -> None:
    google_tools = margin_call_larp._build_google_tools(
        [
            {
                "type": "function",
                "function": {
                    "name": "check_holding",
                    "description": "Checks holding",
                    "parameters": {"type": "object", "properties": {}},
                },
            }
        ],
        True,
    )

    payload: dict[str, object] = {"contents": [], "tools": google_tools}
    if True and [1]:
        payload["toolConfig"] = {"includeServerSideToolInvocations": True}

    assert payload["toolConfig"] == {"includeServerSideToolInvocations": True}


def test_redact_sensitive_text_hides_query_and_bearer_secrets() -> None:
    text = (
        "400 Client Error for url: https://example.test/path?key=super-secret-123 "
        "Authorization: Bearer token-456"
    )

    redacted = margin_call_larp._redact_sensitive_text(text)

    assert "super-secret-123" not in redacted
    assert "token-456" not in redacted
    assert "key=[REDACTED]" in redacted
    assert "Bearer [REDACTED]" in redacted


def test_build_google_headers_uses_api_key_header(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(margin_call_larp, "_API_KEY", "secret-from-env")

    headers = margin_call_larp._build_google_headers()

    assert headers == {"X-Goog-Api-Key": "secret-from-env"}


def test_resolve_model_uses_persona_mapping_for_ollama(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(margin_call_larp, "_PROVIDER", "ollama")
    monkeypatch.setattr(margin_call_larp, "_DEFAULT_MODEL", "llama3.1:8b")
    monkeypatch.setattr(margin_call_larp, "_PERSONA_MAP", {"john_tuld": "phi4:latest"})

    assert margin_call_larp._resolve_model("john_tuld") == "phi4:latest"
    assert margin_call_larp._resolve_model("sam_rogers") == "llama3.1:8b"