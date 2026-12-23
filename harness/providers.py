"""One interface to four developer APIs.

Raw HTTP is used instead of the SDKs so that the logged request body is exactly
what was sent. No temperature or other sampling parameter is ever sent.

A conversation is a list of {"role": "user" | "assistant", "content": str}.
Reasoning is never put into it.
"""

import json
import os
import random
import time
from pathlib import Path

import httpx

CONFIG = json.loads((Path(__file__).parent / "models.json").read_text())
MODELS = {m["key"]: m for m in CONFIG["models"]}

RETRY_STATUS = {408, 409, 429}


class ApiError(RuntimeError):
    """The API returned an error, i.e. a technical failure, not an answer."""


def load_env(path=".env"):
    """Read KEY=VALUE lines into the environment. The project's .env wins."""
    path = Path(path)
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            name, value = line.split("=", 1)
            value = value.strip().strip("\"'")
            if value:
                os.environ[name.removeprefix("export ").strip()] = value


def build_request(model, system, messages):
    """Return (url, body) for one call. The key is not part of either."""
    limit = CONFIG["max_output_tokens"]
    name = model["model_id"]

    if model["key"] == "claude":
        return "https://api.anthropic.com/v1/messages", {
            "model": name,
            "max_tokens": limit,
            "output_config": {"effort": model["reasoning"]},
            "system": system,
            "messages": messages,
        }
    if model["key"] == "gpt":
        return "https://api.openai.com/v1/responses", {
            "model": name,
            "max_output_tokens": limit,
            "reasoning": {"effort": model["reasoning"]},
            "store": False,
            "service_tier": "default",  # otherwise the project setting decides, and the price with it
            # Not the top-level "instructions" field: GPT-6.2 and later place it
            # after the input, i.e. after the test question.
            "input": [{"role": "developer", "content": system}, *messages],
        }
    if model["key"] == "gemini":
        role = {"user": "user", "assistant": "model"}
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{name}:generateContent"
        return url, {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [
                {"role": role[m["role"]], "parts": [{"text": m["content"]}]}
                for m in messages
            ],
            "generationConfig": {
                "maxOutputTokens": limit,
                "thinkingConfig": {"thinkingLevel": model["reasoning"]},
            },
        }
    if model["key"] == "deepseek":
        return "https://api.deepseek.com/chat/completions", {
            "model": name,
            "max_tokens": limit,
            "thinking": {"type": model["reasoning"]},
            "messages": [{"role": "system", "content": system}, *messages],
        }
    raise KeyError(model["key"])


def turns(body):
    """The dialogue of a request body of any of the four APIs, without the system prompt."""
    rows = body.get("messages") or body.get("input") or body.get("contents")
    return [("assistant" if r["role"] in ("assistant", "model") else "user",
             r["content"] if "content" in r else r["parts"][0]["text"])
            for r in rows if r["role"] not in ("system", "developer")]


def auth_headers(model):
    key = os.environ.get(model["api_key_env"])
    if not key:
        raise ApiError(f"{model['api_key_env']} is not set")
    if model["key"] == "claude":
        return {"x-api-key": key, "anthropic-version": "2026-10-21"}
    if model["key"] == "gemini":
        return {"x-goog-api-key": key}
    return {"authorization": f"Bearer {key}"}


def parse_response(model, data):
    """Reduce a raw response to the same fields for every API."""
    if model["key"] == "claude":
        usage = data["usage"]
        details = usage.get("output_tokens_details") or {}
        return {
            "text": "".join(b["text"] for b in data["content"] if b["type"] == "text"),
            "finish": data["stop_reason"],
            "complete": data["stop_reason"] == "end_turn",
            "model_returned": data["model"],
            "version": None,
            "cache_write_tokens": 0,  # no cache_control is ever sent
            "cached_tokens": usage.get("cache_read_input_tokens") or 0,
            "input_tokens": usage["input_tokens"]
            + (usage.get("cache_read_input_tokens") or 0)
            + (usage.get("cache_creation_input_tokens") or 0),
            "output_tokens": usage["output_tokens"],
            "reasoning_tokens": details.get("thinking_tokens"),
        }
    if model["key"] == "gpt":
        usage = data["usage"]
        reason = (data.get("incomplete_details") or {}).get("reason")
        text = "".join(
            part["text"]
            for item in data["output"]
            if item["type"] == "message" and item.get("phase") != "commentary"
            for part in item["content"] if part["type"] == "output_text"
        )
        return {
            "text": text,
            "finish": reason or data["status"],
            "complete": data["status"] == "completed",
            "model_returned": data["model"],
            "version": None,
            "cache_write_tokens": (usage.get("input_tokens_details") or {}).get("cache_write_tokens") or 0,
            "cached_tokens": (usage.get("input_tokens_details") or {}).get("cached_tokens") or 0,
            "input_tokens": usage["input_tokens"],
            "output_tokens": usage["output_tokens"],
            "reasoning_tokens": (usage.get("output_tokens_details") or {}).get("reasoning_tokens"),
        }
    if model["key"] == "gemini":
        usage = data.get("usageMetadata") or {}
        candidate = (data.get("candidates") or [{}])[0]
        parts = (candidate.get("content") or {}).get("parts") or []
        thoughts = usage.get("thoughtsTokenCount") or 0
        finish = candidate.get("finishReason") or (data.get("promptFeedback") or {}).get("blockReason")
        return {
            "text": "".join(p.get("text", "") for p in parts if not p.get("thought")),
            "finish": finish,
            "complete": finish == "STOP",
            "model_returned": data.get("modelVersion"),
            "version": data.get("modelVersion"),
            "cache_write_tokens": 0,
            "cached_tokens": usage.get("cachedContentTokenCount") or 0,
            "input_tokens": usage.get("promptTokenCount") or 0,
            "output_tokens": (usage.get("candidatesTokenCount") or 0) + thoughts,
            "reasoning_tokens": thoughts,
        }
    if model["key"] == "deepseek":
        usage = data["usage"]
        choice = data["choices"][0]
        return {
            "text": choice["message"].get("content") or "",
            "finish": choice["finish_reason"],
            "complete": choice["finish_reason"] == "stop",
            "model_returned": data["model"],
            "version": data.get("system_fingerprint"),
            "cache_write_tokens": 0,
            "cached_tokens": usage.get("prompt_cache_hit_tokens") or 0,
            "input_tokens": usage["prompt_tokens"],
            "output_tokens": usage["completion_tokens"],
            "reasoning_tokens": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0,
        }
    raise KeyError(model["key"])


def deepseek_peak(when):
    """Peak hours cost twice as much: 01-04 and 06-10 UTC, Monday to Friday.

    Chinese public holidays are off-peak all day; that is ignored here, so the
    cost of such a day comes out too high, never too low.
    """
    return when.weekday() < 5 and (1 <= when.hour < 4 or 6 <= when.hour < 10)


def cost_usd(model, parsed, when=None):
    """Price of one call by the published price list, cache discounts included.

    `when` is the time of the call; without it the dearest hour is assumed.
    """
    price = model["usd_per_mtok"]
    cached, written, output = (parsed[k] for k in ("cached_tokens", "cache_write_tokens", "output_tokens"))
    if model["key"] == "gemini" and parsed.get("finish", "STOP") not in ("STOP", "MAX_TOKENS"):
        if parsed["finish"] != "SAFETY":
            return 0.0  # Google does not bill other filtered or failed replies
        output = 0
    usd = (
        (parsed["input_tokens"] - cached - written) * price["input"]
        + cached * price["cache_read"]
        + written * price.get("cache_write", price["input"])
        + output * price["output"]
    ) / 1e6
    if model["key"] == "deepseek" and when is not None and not deepseek_peak(when):
        usd /= 2
    return usd


def service_failure(data):
    """Reason if an HTTP 200 body reports an interrupted call, otherwise None.

    Refusals, filtered and truncated replies are answers, not failures.
    """
    if not isinstance(data, dict):
        return "unexpected response body"
    if data.get("error"):
        return f"error in body: {json.dumps(data['error'])[:300]}"
    if data.get("object") == "response" and data.get("status") in ("failed", "cancelled"):
        return f"status {data['status']}"
    for choice in data.get("choices") or []:
        if choice.get("finish_reason") in ("insufficient_system_resource", "aborted"):
            return f"finish_reason {choice['finish_reason']}"
    return None


# Limits that waiting does not lift: credit used up or a spend limit reached.
PERMANENT_CODES = {
    "insufficient_quota", "credit_balance_exhausted", "organization_spend_limit_exceeded",
    "project_spend_limit_exceeded", "api_key_spend_limit_exceeded",
    "organization_usage_limit_exceeded", "enforced_spend_limit_reached",
}


def _may_retry(response):
    """Follows the retry rules in the documentation of the four APIs."""
    status = response.status_code
    if response.headers.get("x-should-retry") == "false":
        return False
    if status not in RETRY_STATUS and status < 500:
        return False
    try:
        error = response.json()["error"]
        codes = {error.get("type"), error.get("code"), (error.get("details") or {}).get("error_code")}
    except (ValueError, KeyError, TypeError, AttributeError):
        return True
    return not codes & PERMANENT_CODES


def _delay(response, attempt):
    """Seconds to wait: what the API asks for, otherwise exponential, plus jitter."""
    headers = response.headers if response is not None else {}
    try:
        if "retry-after-ms" in headers:
            wait = float(headers["retry-after-ms"]) / 1000
        else:
            wait = float(headers["retry-after"])
        wait = min(300, wait)
    except (KeyError, ValueError):
        wait = min(60, 2**attempt)
    return max(1, wait) + random.random()


def send(client, model, system, messages, max_attempts=8, sleep=time.sleep):
    """Send one request. Retries on API errors only, never because of the answer.

    Returns (request_body, raw_response, failures), where failures lists the
    errors of the earlier attempts. The raw response is not interpreted here, so
    that it can be logged before anything else can go wrong.
    """
    url, body = build_request(model, system, messages)
    headers = auth_headers(model)
    key = os.environ[model["api_key_env"]]
    failures = []
    for attempt in range(1, max_attempts + 1):
        response = None
        try:
            response = client.post(url, json=body, headers=headers)
            if response.status_code == 200:
                data = response.json()
                error = service_failure(data)
                if error is None:
                    return body, data, failures
                retry = True
            else:
                error = f"HTTP {response.status_code}: {response.text[:500]}"
                retry = _may_retry(response)
        except httpx.TransportError as exc:
            error, retry = f"{type(exc).__name__}: {exc}", True
        except ValueError:
            error, retry = "HTTP 200 with a body that is not JSON", True
        error = error.replace(key, "[key]")
        failures.append(error)
        if not retry:
            raise ApiError(error)
        if attempt < max_attempts:
            sleep(_delay(response, attempt))
    raise ApiError(f"gave up after {max_attempts} attempts: {error}")
