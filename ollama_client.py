"""Shared Ollama LLM client with model caching, JSON extraction, and latency metrics."""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple


class OllamaClient:
    """Thread-safe HTTP client for local Ollama inference."""

    def __init__(self, base_url: Optional[str] = None, default_model: str = "llama3.2:latest"):
        self.base_url = (base_url or os.environ.get("OLLAMA_HOST") or "http://127.0.0.1:11434").rstrip("/")
        self.default_model = default_model
        self._cached_model: Optional[str] = None
        self._last_check_ts: float = 0.0
        self._online: bool = False

    def resolve_model(self, force_refresh: bool = False) -> Tuple[bool, str]:
        now = time.time()
        if not force_refresh and self._cached_model and (now - self._last_check_ts) < 30.0:
            return self._online, self._cached_model
        try:
            req = urllib.request.Request(f"{self.base_url}/api/tags", method="GET")
            with urllib.request.urlopen(req, timeout=2.5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
            picked = (
                next((m for m in models if m.startswith("llama3.2")), None)
                or next((m for m in models if "llama3" in m), None)
                or (models[0] if models else self.default_model)
            )
            self._cached_model = picked
            self._online = bool(models)
            self._last_check_ts = now
            return self._online, picked
        except Exception:
            self._online = False
            self._last_check_ts = now
            return False, self._cached_model or self.default_model

    def generate(
        self,
        prompt: str,
        *,
        system: Optional[str] = None,
        json_mode: bool = False,
        temperature: float = 0.25,
        timeout: float = 28.0,
        max_tokens: int = 700,
    ) -> Tuple[Optional[str], int]:
        """Run /api/generate and return (response_text_or_None, latency_ms)."""
        t0 = time.perf_counter()
        online, model = self.resolve_model()
        if not online:
            return None, int((time.perf_counter() - t0) * 1000)

        payload: Dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        if system:
            payload["system"] = system
        if json_mode:
            payload["format"] = "json"

        try:
            req = urllib.request.Request(
                f"{self.base_url}/api/generate",
                data=json.dumps(payload).encode("utf-8"),
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self._online = True
            text = (data.get("response") or "").strip()
            return (text or None), int((time.perf_counter() - t0) * 1000)
        except Exception:
            return None, int((time.perf_counter() - t0) * 1000)

    def generate_json(
        self,
        prompt: str,
        *,
        system: Optional[str] = None,
        temperature: float = 0.2,
        timeout: float = 28.0,
        max_tokens: int = 850,
    ) -> Tuple[Optional[Dict[str, Any]], int]:
        text, ms = self.generate(
            prompt,
            system=system,
            json_mode=True,
            temperature=temperature,
            timeout=timeout,
            max_tokens=max_tokens,
        )
        if not text:
            return None, ms
        parsed = _extract_json_object(text)
        return parsed, ms

    def warm_up(self) -> bool:
        """Send a tiny 1-token prompt so llama3.2 stays resident in memory."""
        online, _ = self.resolve_model(force_refresh=True)
        if not online:
            return False
        txt, _ = self.generate("hi", temperature=0.0, timeout=12.0, max_tokens=1)
        return txt is not None


def _extract_json_object(text: str) -> Optional[Dict[str, Any]]:
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    match = re.search(r"\{[\s\S]*\}", text)
    if match:
        try:
            obj = json.loads(match.group(0))
            if isinstance(obj, dict):
                return obj
        except Exception:
            return None
    return None


ollama_client = OllamaClient()
