"""Async OpenAI-compatible LLM client (llama-server) + deterministic offline policy mode.

Calls /v1/chat/completions via httpx with a bounded concurrency semaphore (to
match llama.cpp `--parallel 8` slots). Every call is stateless (messages list is
constructed fresh per call, never accumulating unbounded ChatAgent history).
All usage/latency/error telemetry is recorded to `llm_metrics.jsonl`.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any


class LLMResponseError(Exception):
    pass


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract first balanced JSON object from an LLM text response."""
    if not text:
        raise LLMResponseError("空响应")
    s = text.strip()
    # Strip markdown code fences if present
    if s.startswith("```"):
        s = s.strip("`")
        if s.lower().startswith("json"):
            s = s[4:].strip()
    start = s.find("{")
    if start < 0:
        raise LLMResponseError(f"未找到JSON对象: {s[:120]}")
    depth = 0
    in_str = False
    escape = False
    for i in range(start, len(s)):
        ch = s[i]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                chunk = s[start:i + 1]
                return json.loads(chunk)
    raise LLMResponseError(f"JSON花括号不闭合: {s[:160]}")


class AsyncLLMClient:
    def __init__(
        self,
        mode: str = "local",
        local_url: str = "http://127.0.0.1:8083/v1",
        model_name: str = "gemma4-e2b-16k",
        api_key: str = "not-required",
        max_concurrency: int = 8,
        max_tokens: int = 320,
        temperature: float = 0.7,
        timeout: float = 120.0,
        metrics_path: str | Path | None = None,
        max_retries: int = 2,
        max_prompt_chars: int = 26000,
    ):
        self.mode = mode  # 'local' or 'rule'
        self.local_url = local_url.rstrip("/")
        self.model_name = model_name
        self.api_key = api_key
        self.semaphore = asyncio.Semaphore(max(1, int(max_concurrency)))
        self.max_tokens = int(max_tokens)
        self.temperature = float(temperature)
        self.timeout = float(timeout)
        self.max_retries = int(max_retries)
        self.max_prompt_chars = int(max_prompt_chars)
        self.metrics_path = Path(metrics_path) if metrics_path else None
        if self.metrics_path:
            self.metrics_path.parent.mkdir(parents=True, exist_ok=True)
        self._client = None
        self.call_count = 0
        self.error_count = 0
        self.total_prompt_tokens = 0
        self.total_completion_tokens = 0
        self.total_duration = 0.0
        self.inference_seconds = 0.0

    async def _get_client(self):
        import httpx
        if self._client is None:
            headers = {"Authorization": f"Bearer {self.api_key}"}
            self._client = httpx.AsyncClient(
                base_url=self.local_url,
                headers=headers,
                timeout=httpx.Timeout(self.timeout, connect=15.0),
                limits=httpx.Limits(
                    max_connections=max(8, self.semaphore._value * 2),
                    max_keepalive_connections=max(8, self.semaphore._value),
                ),
            )
        return self._client

    async def close(self):
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _log_metric(self, entry: dict):
        if self.metrics_path:
            with open(self.metrics_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    async def chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        role: str,
        round_idx: int,
        seed: int,
        max_tokens: int | None = None,
        validate_fn=None,
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        """Return (parsed_json_or_None, call_meta). Never raises on LLM failure.

        `validate_fn(parsed_dict) -> bool` optionally rejects structurally
        invalid JSON and triggers a retry.
        """
        total_chars = len(system_prompt) + len(user_prompt)
        if total_chars > self.max_prompt_chars:
            raise ValueError(
                f"Prompt过长({total_chars}字符 > {self.max_prompt_chars})，拒绝越界调用: role={role}"
            )
        self.call_count += 1
        last_err = ""
        for attempt in range(self.max_retries + 1):
            started = time.perf_counter()
            payload = {
                "model": self.model_name,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": self.temperature if attempt == 0 else max(0.2, self.temperature - 0.3),
                "max_tokens": int(max_tokens or self.max_tokens),
                "seed": int(seed) + attempt * 7919,
                "response_format": {"type": "json_object"},
                "chat_template_kwargs": {"enable_thinking": False},
            }
            err_str = ""
            data = None
            usage = None
            text = ""
            try:
                async with self.semaphore:
                    client = await self._get_client()
                    t0 = time.perf_counter()
                    resp = await client.post("/chat/completions", json=payload)
                    if resp.status_code == 400 and "response_format" in payload:
                        # Backend without grammar support: retry with thinking disabled only
                        payload.pop("response_format", None)
                        resp = await client.post("/chat/completions", json=payload)
                    infer_dt = time.perf_counter() - t0
                    self.inference_seconds += infer_dt
                    resp.raise_for_status()
                    data = resp.json()
                choice = (data.get("choices") or [{}])[0]
                msg = choice.get("message") or {}
                text = msg.get("content") or ""
                if not text and msg.get("reasoning_content"):
                    text = msg["reasoning_content"]
                usage = data.get("usage") or {}
                dt = time.perf_counter() - started
                parsed = extract_json_object(text)
                if validate_fn is not None and not validate_fn(parsed):
                    raise LLMResponseError(f"JSON未通过字段校验: {str(parsed)[:140]}")
                ptok = int(usage.get("prompt_tokens") or 0)
                ctok = int(usage.get("completion_tokens") or 0)
                self.total_prompt_tokens += ptok
                self.total_completion_tokens += ctok
                self.total_duration += dt
                meta = {
                    "ok": True,
                    "duration": round(dt, 4),
                    "prompt_tokens": ptok,
                    "completion_tokens": ctok,
                    "attempts": attempt + 1,
                    "parse_error": "",
                }
                self._log_metric({
                    "timestamp": time.time(), "role": role, "round": round_idx,
                    "duration_seconds": round(dt, 4), "prompt_tokens": ptok,
                    "completion_tokens": ctok, "error": None,
                    "prompt_chars": total_chars, "attempt": attempt + 1,
                })
                return parsed, meta
            except Exception as e:  # noqa: BLE001
                err_str = f"{type(e).__name__}: {str(e)[:180]}"
                last_err = err_str
                dt = time.perf_counter() - started
                self._log_metric({
                    "timestamp": time.time(), "role": role, "round": round_idx,
                    "duration_seconds": round(dt, 4), "prompt_tokens": 0,
                    "completion_tokens": 0, "error": err_str,
                    "prompt_chars": total_chars, "attempt": attempt + 1,
                })
                if attempt < self.max_retries:
                    await asyncio.sleep(0.5 * (attempt + 1))
                    continue
        self.error_count += 1
        return None, {
            "ok": False, "duration": 0.0, "prompt_tokens": 0,
            "completion_tokens": 0, "attempts": self.max_retries + 1,
            "parse_error": last_err,
        }
