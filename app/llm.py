"""Dual-backend LLM orchestrator (llama-server primary + Ollama fallback) with VLM & thinking controls."""

from __future__ import annotations

import base64
import io
import json
import time
from typing import Any, AsyncIterator

import httpx
from PIL import Image

from app.config import LLAMA_SERVER_URL, OLLAMA_DEFAULT_MODEL, OLLAMA_URL


def resize_image_to_data_uri(raw_bytes: bytes, max_edge: int = 1280) -> tuple[str, str]:
    """Resize attached chart/slide image cleanly to max_edge and return (data_uri, raw_b64)."""
    img = Image.open(io.BytesIO(raw_bytes))
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    w, h = img.size
    if max(w, h) > max_edge:
        scale = max_edge / float(max(w, h))
        img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}", b64


async def detect_llm_status() -> dict[str, Any]:
    """Probe llama-server (8081) and Ollama (11434) availability."""
    status: dict[str, Any] = {
        "active_backend": None,
        "llama_server": {"online": False, "url": LLAMA_SERVER_URL, "model": None},
        "ollama": {"online": False, "url": OLLAMA_URL, "models": []},
    }
    async with httpx.AsyncClient(timeout=1.8) as client:
        try:
            r = await client.get(f"{LLAMA_SERVER_URL}/health")
            if r.status_code == 200:
                status["llama_server"]["online"] = True
                status["active_backend"] = "llama_cpp"
                try:
                    m = await client.get(f"{LLAMA_SERVER_URL}/v1/models")
                    if m.status_code == 200:
                        items = m.json().get("data", [])
                        if items:
                            status["llama_server"]["model"] = items[0].get("id")
                except Exception:
                    pass
        except Exception:
            pass

        try:
            r = await client.get(f"{OLLAMA_URL}/api/tags")
            if r.status_code == 200:
                models = [m.get("name") for m in r.json().get("models", []) if m.get("name")]
                status["ollama"]["online"] = True
                status["ollama"]["models"] = models
                if status["active_backend"] is None and models:
                    status["active_backend"] = "ollama"
        except Exception:
            pass

    return status


class ThinkTagSplitter:
    """Incremental parser separating inline <think>...</think> blocks from clean answer tokens."""

    def __init__(self) -> None:
        self.in_think = False
        self.buf = ""

    def feed(self, delta: str) -> list[tuple[str, str]]:
        events: list[tuple[str, str]] = []
        self.buf += delta
        while self.buf:
            if not self.in_think:
                idx = self.buf.find("<think>")
                if idx == -1:
                    # Keep partial tag prefix if buffered
                    hold = 0
                    for k in range(1, min(len("<think>"), len(self.buf) + 1)):
                        if self.buf.endswith("<think>"[:k]):
                            hold = k
                    emit = self.buf[: len(self.buf) - hold]
                    if emit:
                        events.append(("content", emit))
                    self.buf = self.buf[len(self.buf) - hold :]
                    break
                if idx > 0:
                    events.append(("content", self.buf[:idx]))
                self.buf = self.buf[idx + len("<think>") :]
                self.in_think = True
            else:
                idx = self.buf.find("</think>")
                if idx == -1:
                    hold = 0
                    for k in range(1, min(len("</think>"), len(self.buf) + 1)):
                        if self.buf.endswith("</think>"[:k]):
                            hold = k
                    emit = self.buf[: len(self.buf) - hold]
                    if emit:
                        events.append(("thinking", emit))
                    self.buf = self.buf[len(self.buf) - hold :]
                    break
                if idx > 0:
                    events.append(("thinking", self.buf[:idx]))
                self.buf = self.buf[idx + len("</think>") :]
                self.in_think = False
        return events

    def flush(self) -> list[tuple[str, str]]:
        if not self.buf:
            return []
        kind = "thinking" if self.in_think else "content"
        out = [(kind, self.buf)]
        self.buf = ""
        return out


async def stream_llm_chat(
    messages: list[dict[str, Any]],
    mode: str = "sprint",
    backend_preference: str = "auto",
    image_bytes: bytes | None = None,
    max_tokens: int = 1200,
    temperature: float = 0.2,
) -> AsyncIterator[dict[str, Any]]:
    """Stream thinking + content deltas from llama-server or Ollama."""
    status = await detect_llm_status()
    backend = status["active_backend"]
    if backend_preference == "llama_cpp" and status["llama_server"]["online"]:
        backend = "llama_cpp"
    elif backend_preference == "ollama" and status["ollama"]["online"]:
        backend = "ollama"

    if not backend:
        yield {
            "type": "error",
            "message": "No local LLM runtime detected. Run scripts\\download_assets.ps1 or start Ollama, then retry.",
        }
        return

    # Deep mode allows thinking within budget; Sprint mode disables thinking cleanly
    enable_thinking = mode == "deep" and image_bytes is None
    prepared_messages = [dict(m) for m in messages]

    # Guard against oversized multi-turn history exhausting 4 GB VRAM context
    while len(prepared_messages) > 2:
        approx_tokens = sum(len(str(m.get("content", ""))) for m in prepared_messages) // 3
        if approx_tokens + max_tokens <= 6200:
            break
        prepared_messages.pop(1)

    data_uri: str | None = None
    raw_b64: str | None = None
    if image_bytes:
        data_uri, raw_b64 = resize_image_to_data_uri(image_bytes)

    t0 = time.perf_counter()
    first_token_at: float | None = None
    emitted_chars = 0
    splitter = ThinkTagSplitter()

    if backend == "llama_cpp":
        if data_uri and prepared_messages and prepared_messages[-1]["role"] == "user":
            txt = str(prepared_messages[-1]["content"])
            prepared_messages[-1]["content"] = [
                {"type": "text", "text": txt},
                {"type": "image_url", "image_url": {"url": data_uri}},
            ]

        payload: dict[str, Any] = {
            "model": "pratyasha-local",
            "messages": prepared_messages,
            "stream": True,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "repeat_penalty": 1.15,
            "presence_penalty": 0.15,
            "cache_prompt": True,
            "id_slot": 0,
            "chat_template_kwargs": {"enable_thinking": enable_thinking},
        }
        if not enable_thinking:
            payload["reasoning_budget"] = 0
        else:
            payload["reasoning_budget"] = 512

        async with httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=5.0)) as client:
            async with client.stream("POST", f"{LLAMA_SERVER_URL}/v1/chat/completions", json=payload) as resp:
                if resp.status_code != 200:
                    err_body = (await resp.aread()).decode("utf-8", errors="replace")
                    yield {"type": "error", "message": f"llama-server HTTP {resp.status_code}: {err_body[:300]}"}
                    return
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    chunk_str = line[6:].strip()
                    if chunk_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(chunk_str)
                    except Exception:
                        continue
                    choice = (chunk.get("choices") or [{}])[0]
                    delta = choice.get("delta") or {}
                    rc = delta.get("reasoning_content")
                    if rc:
                        if first_token_at is None:
                            first_token_at = time.perf_counter()
                        yield {"type": "thinking", "delta": rc}
                    c = delta.get("content")
                    if c:
                        if first_token_at is None:
                            first_token_at = time.perf_counter()
                        for kind, txt in splitter.feed(c):
                            if kind == "content":
                                emitted_chars += len(txt)
                            yield {"type": kind, "delta": txt}

                for kind, txt in splitter.flush():
                    if kind == "content":
                        emitted_chars += len(txt)
                    yield {"type": kind, "delta": txt}

    else:
        # Ollama backend with defensive #14716/#18916 thinking fallback
        if raw_b64 and prepared_messages and prepared_messages[-1]["role"] == "user":
            prepared_messages[-1]["images"] = [raw_b64]

        avail = status["ollama"]["models"]
        model_name = OLLAMA_DEFAULT_MODEL if OLLAMA_DEFAULT_MODEL in avail else avail[0]
        payload = {
            "model": model_name,
            "messages": prepared_messages,
            "stream": True,
            "think": enable_thinking,
            "options": {"temperature": temperature, "num_predict": max_tokens, "repeat_penalty": 1.15},
        }
        thinking_accum: list[str] = []
        content_len = 0

        async with httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=5.0)) as client:
            async with client.stream("POST", f"{OLLAMA_URL}/api/chat", json=payload) as resp:
                if resp.status_code != 200:
                    err_body = (await resp.aread()).decode("utf-8", errors="replace")
                    yield {"type": "error", "message": f"Ollama HTTP {resp.status_code}: {err_body[:300]}"}
                    return
                async for line in resp.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        chunk = json.loads(line)
                    except Exception:
                        continue
                    msg = chunk.get("message") or {}
                    th = msg.get("thinking")
                    if th:
                        if first_token_at is None:
                            first_token_at = time.perf_counter()
                        thinking_accum.append(th)
                        yield {"type": "thinking", "delta": th}
                    c = msg.get("content")
                    if c:
                        if first_token_at is None:
                            first_token_at = time.perf_counter()
                        for kind, txt in splitter.feed(c):
                            if kind == "content":
                                content_len += len(txt)
                                emitted_chars += len(txt)
                            yield {"type": kind, "delta": txt}

                for kind, txt in splitter.flush():
                    if kind == "content":
                        content_len += len(txt)
                        emitted_chars += len(txt)
                    yield {"type": kind, "delta": txt}

                # Fallback for Ollama #14716 / #18916: multimodal answer trapped inside message.thinking
                if content_len == 0 and thinking_accum:
                    fallback_txt = "".join(thinking_accum).strip()
                    emitted_chars += len(fallback_txt)
                    yield {"type": "content", "delta": fallback_txt}

    total_s = max(time.perf_counter() - t0, 1e-6)
    ttft_ms = round(((first_token_at or time.perf_counter()) - t0) * 1000, 1)
    est_tokens = max(emitted_chars / 4.0, 1.0)
    yield {
        "type": "metrics",
        "backend": backend,
        "ttft_ms": ttft_ms,
        "elapsed_s": round(total_s, 2),
        "approx_tok_per_sec": round(est_tokens / total_s, 1),
    }


async def complete_llm_text(
    messages: list[dict[str, Any]],
    mode: str = "sprint",
    max_tokens: int = 1600,
    temperature: float = 0.1,
) -> str:
    """Non-streaming helper collecting final assistant content."""
    parts: list[str] = []
    async for ev in stream_llm_chat(
        messages=messages,
        mode=mode,
        max_tokens=max_tokens,
        temperature=temperature,
    ):
        if ev["type"] == "content":
            parts.append(ev["delta"])
        elif ev["type"] == "error":
            raise RuntimeError(ev["message"])
    return "".join(parts).strip()
