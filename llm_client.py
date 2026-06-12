"""
llm_client.py
Thin wrapper around the Ollama HTTP API.
Handles retries, timeouts, and JSON parsing.
"""

from __future__ import annotations

import json
import time
import urllib.request
import urllib.error
from typing import Any, Optional


class OllamaClient:
    """
    Calls a local Ollama instance at `base_url`.

    Parameters
    ----------
    model : Ollama model tag, e.g. "mistral", "llama3", "phi3"
    base_url : Ollama server URL (default: localhost:11434)
    timeout : HTTP timeout in seconds
    max_retries : number of retries on network errors
    """

    def __init__(
        self,
        model: str = "mistral",
        base_url: str = "http://localhost:11434",
        timeout: int = 120,
        max_retries: int = 3,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries

    # ------------------------------------------------------------------
    def _call(self, payload: dict) -> dict:
        url = f"{self.base_url}/api/chat"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            raw = resp.read().decode("utf-8")

        # Ollama returns newline-delimited JSON; collect all chunks
        text_parts = []
        for line in raw.strip().splitlines():
            if not line.strip():
                continue
            chunk = json.loads(line)
            content = chunk.get("message", {}).get("content", "")
            text_parts.append(content)
            if chunk.get("done"):
                break

        return {"content": "".join(text_parts)}

    def complete(
        self,
        system: str,
        user: str,
        temperature: float = 0.3,
    ) -> str:
        """
        Send a system+user message pair. Returns the assistant's reply as a string.
        Retries on connection errors with exponential backoff.
        """
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": True,
            "options": {"temperature": temperature},
        }
        last_error: Optional[Exception] = None
        for attempt in range(self.max_retries):
            try:
                result = self._call(payload)
                return result["content"].strip()
            except urllib.error.URLError as e:
                last_error = e
                wait = 2 ** attempt
                print(f"[OllamaClient] Connection error (attempt {attempt+1}): {e}. Retrying in {wait}s…")
                time.sleep(wait)
            except Exception as e:
                raise RuntimeError(f"Ollama call failed: {e}") from e

        raise RuntimeError(f"Ollama unreachable after {self.max_retries} attempts: {last_error}")

    def complete_json(
        self,
        system: str,
        user: str,
        temperature: float = 0.1,
    ) -> Any:
        """
        Like complete(), but parses the response as JSON.
        Strips markdown fences if the model wraps the output.
        """
        raw = self.complete(system, user, temperature=temperature)
        # Strip ```json ... ``` fences
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            cleaned = "\n".join(
                l for l in lines if not l.strip().startswith("```")
            ).strip()
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as e:
            raise ValueError(f"LLM returned invalid JSON: {e}\nRaw output:\n{raw}") from e