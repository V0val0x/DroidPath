"""Claude wrapper for AndroidWorld's reference M3A agent (the screenshot + accessibility baseline arm)."""
from __future__ import annotations

import base64
import os
import sys
import time
from typing import Any, Optional

import numpy as np
from android_world.agents import infer

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
from tool_loop import MAX_TOKENS, cost_usd  # noqa: E402


class ClaudeWrapper(infer.LlmWrapper, infer.MultimodalLlmWrapper):
    """Same model as the DroidPath arm; AndroidWorld's own prompts and observation format."""

    RETRY_WAIT_SECONDS = 20

    def __init__(self, model: str, max_retry: int = 3, temperature: float = 0.0, client: Any = None) -> None:
        if client is None:
            import anthropic  # imported lazily so unit tests do not need the SDK

            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise RuntimeError("ANTHROPIC_API_KEY is not set")
            client = anthropic.Anthropic()
        self._client = client
        self._model = model
        self._max_retry = max(1, min(max_retry, 5))
        self._temperature = temperature
        self.spent_usd = 0.0

    def predict(self, text_prompt: str) -> tuple[str, Optional[bool], Any]:
        return self.predict_mm(text_prompt, [])

    def predict_mm(self, text_prompt: str, images: list[np.ndarray]) -> tuple[str, Optional[bool], Any]:
        content: list[dict[str, Any]] = []
        for image in images:
            jpeg = infer.array_to_jpeg_bytes(image)
            content.append({
                "type": "image",
                "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(jpeg).decode("utf-8")},
            })
        content.append({"type": "text", "text": text_prompt})
        last_error: Exception | None = None
        for _ in range(self._max_retry):
            try:
                response = self._client.messages.create(
                    model=self._model,
                    max_tokens=MAX_TOKENS,  # thinking counts against this, so a small cap cuts the answer off
                    messages=[{"role": "user", "content": content}],
                )
                self.spent_usd += cost_usd(self._model, {
                    "input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens,
                    "cache_read_tokens": 0, "cache_write_tokens": 0}) or 0.0
                text = "".join(getattr(b, "text", "") for b in response.content if getattr(b, "type", "") == "text")
                return text, None, response
            except Exception as exc:  # rate limits and transient API errors
                last_error = exc
                time.sleep(self.RETRY_WAIT_SECONDS)
        raise RuntimeError(f"Anthropic API failed after {self._max_retry} attempts: {last_error}")
