"""LLM client for RAG — prefers Groq, then Gemini.

Env:
  GROQ_API_KEY   (preferred)
  GEMINI_API_KEY (fallback)
  LLM_PROVIDER   groq | gemini | auto (default auto)
  LLM_MODEL      defaults by provider
"""
from __future__ import annotations

import json
import os
import re
from typing import Any

import config


def _provider() -> str:
    forced = (os.getenv("LLM_PROVIDER") or "auto").strip().lower()
    if forced in ("groq", "gemini"):
        return forced
    if os.getenv("GROQ_API_KEY"):
        return "groq"
    if os.getenv("GEMINI_API_KEY"):
        return "gemini"
    return "none"


def active_model() -> str:
    override = os.getenv("LLM_MODEL")
    if override:
        return override
    if _provider() == "groq":
        return "qwen/qwen3.8-27b"
    if _provider() == "gemini":
        return "gemini-2.5-flash"
    return config.LLM_MODEL


def llm_status() -> dict[str, Any]:
    p = _provider()
    return {
        "provider": p,
        "model": active_model() if p != "none" else None,
        "groq": bool(os.getenv("GROQ_API_KEY")),
        "gemini": bool(os.getenv("GEMINI_API_KEY")),
    }


def generate_text(prompt: str, temperature: float = 0.3, max_output_tokens: int = 512) -> str:
    p = _provider()
    if p == "groq":
        return _groq_text(prompt, temperature=temperature, max_output_tokens=max_output_tokens)
    if p == "gemini":
        return _gemini_text(prompt, temperature=temperature, max_output_tokens=max_output_tokens)
    raise RuntimeError("No LLM configured. Set GROQ_API_KEY (preferred) or GEMINI_API_KEY.")


def generate_json(
    prompt: str,
    schema: dict | None = None,
    temperature: float = 0.7,
    max_output_tokens: int = 8192,
) -> dict | list:
    """Ask the model for JSON and parse it."""
    json_prompt = (
        prompt
        + "\n\nReturn ONLY valid JSON. No markdown fences, no commentary."
    )
    if schema is not None:
        json_prompt += f"\nJSON schema hint:\n{json.dumps(schema)}"

    p = _provider()
    if p == "groq":
        raw = _groq_text(
            json_prompt,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            json_mode=True,
        )
    elif p == "gemini":
        # Prefer structured Gemini path when available
        try:
            from . import gemini_client as gc

            return gc.generate_json_gemini(
                prompt, schema=schema, temperature=temperature, max_output_tokens=max_output_tokens
            )
        except Exception:
            raw = _gemini_text(json_prompt, temperature=temperature, max_output_tokens=max_output_tokens)
    else:
        raise RuntimeError("No LLM configured. Set GROQ_API_KEY (preferred) or GEMINI_API_KEY.")

    raw = (raw or "").strip()
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.M).strip()
    if not raw:
        raise RuntimeError("LLM returned empty response")
    return json.loads(raw)


def _groq_text(
    prompt: str,
    temperature: float = 0.3,
    max_output_tokens: int = 512,
    json_mode: bool = False,
) -> str:
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise RuntimeError("GROQ_API_KEY is not set")
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("Install openai package for Groq: pip install openai") from exc

    client = OpenAI(api_key=key, base_url="https://api.groq.com/openai/v1")
    kwargs: dict[str, Any] = {
        "model": active_model(),
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature,
        "max_tokens": max_output_tokens,
    }
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    resp = client.chat.completions.create(**kwargs)
    msg = resp.choices[0].message
    text = (msg.content or "").strip()
    # Some Groq reasoning models put tokens in `reasoning` and leave content empty
    # when max_tokens is too low — fall back so callers still get text.
    if not text:
        text = (getattr(msg, "reasoning", None) or "").strip()
    return text


def _gemini_text(prompt: str, temperature: float = 0.3, max_output_tokens: int = 512) -> str:
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=key)
    resp = client.models.generate_content(
        model=active_model(),
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            thinking_config=types.ThinkingConfig(thinking_budget=0),
        ),
    )
    return (resp.text or "").strip()
