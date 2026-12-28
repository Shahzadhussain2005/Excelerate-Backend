"""Thin Gemini wrapper (google-genai SDK). Prefer rag.llm_client for new code."""
from __future__ import annotations

import json
import os
import re

import config


def _client():
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    from google import genai

    return genai.Client(api_key=key)


def generate_json_gemini(
    prompt: str,
    schema: dict | None = None,
    temperature: float = 0.7,
    max_output_tokens: int = 8192,
) -> dict | list:
    """Call Gemini and parse a JSON object/array. thinking_budget=0 avoids truncated JSON."""
    from google.genai import types

    client = _client()
    cfg_kw: dict = dict(
        temperature=temperature,
        max_output_tokens=max_output_tokens,
        response_mime_type="application/json",
        thinking_config=types.ThinkingConfig(thinking_budget=0),
    )
    if schema is not None:
        cfg_kw["response_schema"] = schema
    resp = client.models.generate_content(
        model=os.getenv("LLM_MODEL") or config.LLM_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(**cfg_kw),
    )
    raw = (resp.text or "").strip()
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.M).strip()
    if not raw:
        raise RuntimeError("Gemini returned empty response")
    return json.loads(raw)


def generate_json(prompt: str, schema: dict | None = None, temperature: float = 0.7,
                  max_output_tokens: int = 8192) -> dict | list:
    """Back-compat entry: routes through llm_client (Groq preferred)."""
    from .llm_client import generate_json as _gj

    return _gj(prompt, schema=schema, temperature=temperature, max_output_tokens=max_output_tokens)
