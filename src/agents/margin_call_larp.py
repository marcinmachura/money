import json
import os
import re
from collections.abc import Iterator
from typing import cast

import requests
import yaml
from pathlib import Path

# ---------------------------------------------------------------------------
# Config loading — reads config/llm_endpoint.yml and config/model_mapping.yml
# relative to the project root (two levels up from this file)
# ---------------------------------------------------------------------------
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_ENDPOINT_CFG_PATH = _PROJECT_ROOT / "config" / "llm_endpoint.yml"
_GOOGLE_API_URL = "https://generativelanguage.googleapis.com/v1beta"
_SECRET_PATTERNS = [
    re.compile(r"([?&]key=)[^&\s]+", re.IGNORECASE),
    re.compile(r"(Bearer\s+)[^\s]+", re.IGNORECASE),
    re.compile(r"(X-Goog-Api-Key['\"]?\s*[:=]\s*['\"]?)[^'\"\s,}]+", re.IGNORECASE),
]


def _redact_sensitive_text(text: str) -> str:
    redacted = text
    for pattern in _SECRET_PATTERNS:
        redacted = pattern.sub(r"\1[REDACTED]", redacted)
    return redacted


def _format_llm_error(exc: Exception) -> str:
    message = str(exc) or exc.__class__.__name__
    return _redact_sensitive_text(message)


def _build_google_headers() -> dict[str, str]:
    headers: dict[str, str] = {}
    if _API_KEY:
        headers["X-Goog-Api-Key"] = _API_KEY
    return headers


def _build_google_tools(tools: list[dict], grounding_enabled: bool) -> list[dict]:
    google_tools: list[dict] = []
    if grounding_enabled:
        google_tools.append({"googleSearch": {}})

    function_tools = _normalize_tools_for_google(tools)
    if function_tools:
        google_tools.extend(function_tools)
    return google_tools


def _normalize_tools_for_google(tools: list[dict]) -> list[dict]:
    function_declarations: list[dict] = []
    for tool in tools:
        function = tool.get("function")
        if not isinstance(function, dict):
            continue
        function_declarations.append(
            {
                "name": function["name"],
                "description": function.get("description", ""),
                "parameters": function.get("parameters", {"type": "object", "properties": {}}),
            }
        )
    return [{"functionDeclarations": function_declarations}] if function_declarations else []


def _execute_tool_call(fn_name: str, args: dict[str, object], tool_context: dict | None) -> dict[str, object]:
    import src.tools.portfolio_queries as pq

    ticker = args.get("ticker", "")
    if not isinstance(ticker, str):
        ticker = ""

    if fn_name == "check_holding":
        return cast(dict[str, object], pq.check_holding(ticker, tool_context or {}))
    if fn_name == "check_bb_status":
        return cast(dict[str, object], pq.check_bb_status(ticker, tool_context or {}))
    return {"error": f"Unknown tool: {fn_name}"}


def _google_stream_text(response: requests.Response) -> Iterator[str]:
    for raw_line in response.iter_lines(decode_unicode=True):
        if not raw_line:
            continue
        line = raw_line.strip()
        if not line.startswith("data: "):
            continue
        payload = line[6:]
        if payload == "[DONE]":
            break
        data = json.loads(payload)
        candidates = data.get("candidates", [])
        if not candidates:
            continue
        parts = candidates[0].get("content", {}).get("parts", [])
        for part in parts:
            text = part.get("text")
            if isinstance(text, str) and text:
                yield text


def _extract_google_text(data: dict) -> str:
    candidates = data.get("candidates", [])
    if not candidates:
        return ""
    parts = candidates[0].get("content", {}).get("parts", [])
    text_parts: list[str] = []
    for part in parts:
        text = part.get("text")
        if isinstance(text, str) and text:
            text_parts.append(text)
    return "".join(text_parts)


def _extract_google_tool_calls(data: dict) -> list[dict[str, object]]:
    candidates = data.get("candidates", [])
    if not candidates:
        return []
    parts = candidates[0].get("content", {}).get("parts", [])
    tool_calls: list[dict[str, object]] = []
    for part in parts:
        function_call = part.get("functionCall")
        if isinstance(function_call, dict):
            tool_calls.append(function_call)
    return tool_calls


def _extract_google_candidate_content(data: dict) -> dict[str, object] | None:
    candidates = data.get("candidates", [])
    if not candidates:
        return None
    content = candidates[0].get("content")
    if isinstance(content, dict):
        return cast(dict[str, object], content)
    return None


def _load_config() -> tuple[str, str, str | None, dict[str, str], str, bool]:
    """Returns (provider, url, api_key, persona_model_map, default_model, google_grounding)."""
    with open(_ENDPOINT_CFG_PATH, "r", encoding="utf-8") as f:
        endpoint = yaml.safe_load(f)

    provider_raw = endpoint.get("provider", "ollama")
    if not isinstance(provider_raw, str):
        raise ValueError("config/llm_endpoint.yml: provider must be a string")
    provider = provider_raw.strip().lower()
    if provider not in {"ollama", "google"}:
        raise ValueError("config/llm_endpoint.yml: provider must be 'ollama' or 'google'")

    api_key_env = endpoint.get("api_key_env")
    if api_key_env is not None and not isinstance(api_key_env, str):
        raise ValueError("config/llm_endpoint.yml: api_key_env must be a string when set")
    api_key = os.getenv(api_key_env) if api_key_env else None

    if provider == "google" and not api_key:
        env_name = api_key_env or "GOOGLE_API_KEY"
        raise ValueError(
            f"Google provider requires API key in environment variable {env_name}"
        )

    if provider == "google":
        global_model = endpoint.get("global_model")
        if not isinstance(global_model, str) or not global_model.strip():
            raise ValueError("config/llm_endpoint.yml: google provider requires global_model")
        google_grounding = endpoint.get("google_grounding", False)
        if not isinstance(google_grounding, bool):
            raise ValueError("config/llm_endpoint.yml: google_grounding must be a boolean")
        return provider, _GOOGLE_API_URL, api_key, {}, global_model.strip(), google_grounding

    url = endpoint.get("url")
    if not isinstance(url, str) or not url.strip():
        raise ValueError("config/llm_endpoint.yml: ollama provider requires url")

    mapping_path = _PROJECT_ROOT / endpoint.get("model_mapping_file", "config/model_mapping.yml")
    with open(mapping_path, "r", encoding="utf-8") as f:
        mapping = yaml.safe_load(f)

    default_model_raw = mapping.get("default", "llama3.1:8b")
    if not isinstance(default_model_raw, str):
        raise ValueError("config/model_mapping.yml: default must be a string")

    persona_map_raw = mapping.get("personas", {})
    if not isinstance(persona_map_raw, dict):
        raise ValueError("config/model_mapping.yml: personas must be a mapping")

    persona_map: dict[str, str] = {}
    for key, value in persona_map_raw.items():
        if isinstance(key, str) and isinstance(value, str):
            persona_map[key] = value

    return provider, url.strip(), api_key, persona_map, default_model_raw, False


_PROVIDER, _LLM_URL, _API_KEY, _PERSONA_MAP, _DEFAULT_MODEL, _GOOGLE_GROUNDING = _load_config()


def _resolve_model(persona: str | None) -> str:
    if _PROVIDER == "google":
        return _DEFAULT_MODEL
    if persona:
        return _PERSONA_MAP.get(persona, _DEFAULT_MODEL)
    return _DEFAULT_MODEL


def _query_ollama(
    model: str,
    system_prompt: str,
    user_content: str,
    history: list,
    tools: list | None,
    tool_context: dict | None,
) -> tuple[str, list]:
    messages = [{"role": "system", "content": system_prompt}]
    messages.append({"role": "user", "content": user_content})

    headers: dict[str, str] = {}
    if _API_KEY:
        headers["Authorization"] = f"Bearer {_API_KEY}"

    while True:
        payload = {
            "model": model,
            "messages": messages,
            "stream": not bool(tools),
        }
        if tools:
            payload["tools"] = tools

        if not tools:
            response = requests.post(
                _LLM_URL, json=payload, headers=headers, stream=True, timeout=(10, None)
            )
            response.raise_for_status()
            bot_content = ""
            print("\n", end="", flush=True)
            for line in response.iter_lines():
                if not line:
                    continue
                chunk = json.loads(line.decode("utf-8"))
                content = chunk.get("message", {}).get("content", "")
                if not isinstance(content, str):
                    continue
                bot_content += content
                print(content, end="", flush=True)

            history.append({"role": "user", "content": user_content})
            history.append({"role": "assistant", "content": bot_content})
            return bot_content, history

        response = requests.post(
            _LLM_URL, json=payload, headers=headers, stream=False, timeout=(10, 120)
        )
        response.raise_for_status()
        data = response.json()
        message = data.get("message", {})
        messages.append(message)
        tool_calls = message.get("tool_calls", [])

        if not tool_calls:
            bot_content = message.get("content", "")
            if not isinstance(bot_content, str):
                bot_content = ""
            print(f"\n{bot_content}", flush=True)
            history.append({"role": "user", "content": user_content})
            history.append({"role": "assistant", "content": bot_content})
            return bot_content, history

        for tc in tool_calls:
            function = tc.get("function", {})
            fn_name = function.get("name")
            args = function.get("arguments", {})
            if not isinstance(fn_name, str):
                continue
            if not isinstance(args, dict):
                args = {}
            print(f"\n  [TOOL CALL] {fn_name}({args}) ...", flush=True)
            result = _execute_tool_call(fn_name, cast(dict[str, object], args), tool_context)
            messages.append({"role": "tool", "content": json.dumps(result)})


def _query_google(
    model: str,
    system_prompt: str,
    user_content: str,
    history: list,
    tools: list | None,
    tool_context: dict | None,
) -> tuple[str, list]:
    if not _API_KEY:
        raise ValueError("Google provider selected but API key is missing")

    headers = _build_google_headers()
    contents: list[dict[str, object]] = [
        {
            "role": "user",
            "parts": [{"text": user_content}],
        }
    ]
    system_instruction = {"parts": [{"text": system_prompt}]}
    google_tools = _build_google_tools(tools or [], _GOOGLE_GROUNDING)

    while True:
        payload: dict[str, object] = {
            "systemInstruction": system_instruction,
            "contents": contents,
        }
        if google_tools:
            payload["tools"] = google_tools
        if _GOOGLE_GROUNDING and tools:
            payload["toolConfig"] = {"includeServerSideToolInvocations": True}

        if not tools:
            response = requests.post(
                f"{_LLM_URL}/models/{model}:streamGenerateContent",
                params={"alt": "sse"},
                headers=headers,
                json=payload,
                stream=True,
                timeout=(10, None),
            )
            response.raise_for_status()
            bot_content = ""
            print("\n", end="", flush=True)
            for chunk in _google_stream_text(response):
                bot_content += chunk
                print(chunk, end="", flush=True)

            history.append({"role": "user", "content": user_content})
            history.append({"role": "assistant", "content": bot_content})
            return bot_content, history

        response = requests.post(
            f"{_LLM_URL}/models/{model}:generateContent",
            headers=headers,
            json=payload,
            stream=False,
            timeout=(10, 120),
        )
        response.raise_for_status()
        data = response.json()
        model_content = _extract_google_candidate_content(data)
        tool_calls = _extract_google_tool_calls(data)

        if not tool_calls:
            bot_content = _extract_google_text(data)
            print(f"\n{bot_content}", flush=True)
            history.append({"role": "user", "content": user_content})
            history.append({"role": "assistant", "content": bot_content})
            return bot_content, history

        function_response_parts: list[dict[str, object]] = []
        for tool_call in tool_calls:
            fn_name = tool_call.get("name")
            args = tool_call.get("args", {})
            fn_id = tool_call.get("id")
            if not isinstance(fn_name, str):
                continue
            if not isinstance(args, dict):
                args = {}
            print(f"\n  [TOOL CALL] {fn_name}({args}) ...", flush=True)
            result = _execute_tool_call(fn_name, cast(dict[str, object], args), tool_context)
            function_response: dict[str, object] = {
                "name": fn_name,
                "response": result,
            }
            if isinstance(fn_id, str) and fn_id:
                function_response["id"] = fn_id
            function_response_parts.append({"functionResponse": function_response})

        if not function_response_parts:
            return "", history

        if model_content is not None:
            contents.append(model_content)

        contents.append(
            {
                "role": "user",
                "parts": function_response_parts,
            }
        )


def query_ollama(
    system_prompt: str,
    user_content: str,
    history: list = None,
    persona: str | None = None,
    tools: list = None,
    tool_context: dict = None,
) -> tuple[str, list]:
    """
    Sends a message to the configured LLM endpoint.
    If tools are provided, handles tool execution automatically (Semantic Kernel style).
    """
    if history is None:
        history = []

    model = _resolve_model(persona)
    print(
        f"\n[LLM] provider={_PROVIDER} {persona or 'agent'} → model={model} ({len(user_content)} chars)...",
        flush=True,
    )

    try:
        if _PROVIDER == "google":
            return _query_google(model, system_prompt, user_content, history, tools, tool_context)
        return _query_ollama(model, system_prompt, user_content, history, tools, tool_context)
    except Exception as e:
        print(f"\n[LLM ERROR] {_format_llm_error(e)}", flush=True)
        return "", history


