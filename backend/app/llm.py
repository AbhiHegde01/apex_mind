"""Provider-agnostic LLM router: Gemini (free tier) -> OpenAI-compatible (Groq free tier) -> none.

Every call is cached in SQLite so repeated runs/demos cost nothing and survive rate limits.
When no provider is configured `available` is False and agents use their rule-based fallbacks.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
from typing import Any

import httpx

from . import db
from .config import settings


class LLMError(Exception):
    pass


class LLMRouter:
    def __init__(self) -> None:
        self._sem = asyncio.Semaphore(2)
        self.calls = 0
        self.cache_hits = 0
        self.last_provider = ""
        self._disabled: set[str] = set()

    # ------------------------------------------------------------------ info
    def providers(self) -> list[str]:
        out = []
        for p in settings.llm_order:
            if p in self._disabled:
                continue
            if p == "gemini" and settings.gemini_key:
                out.append(p)
            elif p == "groq" and settings.groq_key:
                out.append(p)
        return out

    @property
    def available(self) -> bool:
        return bool(self.providers())

    # ------------------------------------------------------------------ core
    async def complete(
        self,
        prompt: str,
        system: str = "",
        json_mode: bool = False,
        max_tokens: int = 2048,
        temperature: float = 0.3,
        use_cache: bool = True,
    ) -> str:
        providers = self.providers()
        if not providers:
            raise LLMError("No LLM provider configured")
        key = hashlib.sha256(
            json.dumps([providers[0], system, prompt, json_mode, max_tokens], ensure_ascii=False).encode()
        ).hexdigest()
        if use_cache:
            row = await asyncio.to_thread(db.one, "SELECT response FROM llm_cache WHERE key=?", (key,))
            if row:
                self.cache_hits += 1
                return row["response"]
        last_err: Exception | None = None
        for p in providers:
            for attempt in range(3):
                try:
                    async with self._sem:
                        if p == "gemini":
                            text = await self._gemini(prompt, system, json_mode, max_tokens, temperature)
                        else:
                            text = await self._openai_compat(prompt, system, json_mode, max_tokens, temperature)
                    self.calls += 1
                    self.last_provider = p
                    if use_cache and text:
                        await asyncio.to_thread(
                            db.execute,
                            "INSERT OR REPLACE INTO llm_cache(key, created_at, response) VALUES (?,?,?)",
                            (key, db.now(), text),
                        )
                    return text
                except httpx.HTTPStatusError as e:
                    last_err = e
                    code = e.response.status_code
                    if code in (401, 403):
                        self._disabled.add(p)  # bad key: stop trying this provider
                        break
                    if code == 429 or code >= 500:
                        await asyncio.sleep(4 * (attempt + 1))
                        continue
                    break
                except Exception as e:  # network / parse
                    last_err = e
                    await asyncio.sleep(1.5 * (attempt + 1))
        raise LLMError(f"All LLM providers failed: {last_err}")

    async def _gemini(self, prompt: str, system: str, json_mode: bool, max_tokens: int, temperature: float) -> str:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent"
        body: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max(max_tokens, 1024) * 2},
        }
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"
        async with httpx.AsyncClient(timeout=90) as client:
            r = await client.post(url, json=body, headers={"x-goog-api-key": settings.gemini_key})
            r.raise_for_status()
            data = r.json()
        parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        if not text:
            raise LLMError(f"Empty Gemini response: {str(data)[:200]}")
        return text

    async def _openai_compat(self, prompt: str, system: str, json_mode: bool, max_tokens: int, temperature: float) -> str:
        msgs = []
        if system:
            msgs.append({"role": "system", "content": system})
        msgs.append({"role": "user", "content": prompt})
        body: dict[str, Any] = {
            "model": settings.groq_model,
            "messages": msgs,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        async with httpx.AsyncClient(timeout=90) as client:
            r = await client.post(
                f"{settings.groq_base}/chat/completions",
                json=body,
                headers={"Authorization": f"Bearer {settings.groq_key}"},
            )
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"]

    # ------------------------------------------------------------------ json helper
    async def json(self, prompt: str, system: str = "", max_tokens: int = 2048) -> Any:
        """Ask for JSON and parse it robustly. Returns None on failure."""
        sys = (system + "\n" if system else "") + "Respond with valid JSON only. No markdown fences, no commentary."
        try:
            text = await self.complete(prompt, sys, json_mode=True, max_tokens=max_tokens)
        except LLMError:
            return None
        return parse_json(text)


def parse_json(text: str) -> Any:
    if not text:
        return None
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S)
    try:
        return json.loads(t)
    except Exception:
        pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        s, e = t.find(open_c), t.rfind(close_c)
        if s != -1 and e > s:
            try:
                return json.loads(t[s : e + 1])
            except Exception:
                continue
    return None


llm = LLMRouter()
