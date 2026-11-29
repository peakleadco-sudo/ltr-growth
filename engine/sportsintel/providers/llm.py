"""Optional LLM narrative layer (Anthropic Claude).

The LLM only rewrites already-computed results into plain language. It is
given the forecast JSON and instructed not to introduce numbers. A guard
rejects any output containing a number that does not appear in the input;
in that case (or when no key is configured) the deterministic template
explanation is used instead.
"""

from __future__ import annotations

import json
import logging
import re

from ..config import get_settings
from .base import Provider, TestResult

log = logging.getLogger(__name__)

SYSTEM = (
    "You are a quantitative sports research writer. Rewrite the supplied forecast JSON as a concise, "
    "neutral explanation (max 120 words) for a non-technical reader. Use ONLY numbers that appear "
    "verbatim in the JSON; never invent, round differently, or estimate numbers. Never guarantee outcomes, "
    "never recommend wagers, and state the main uncertainty. Plain text, no markdown."
)

_NUM = re.compile(r"-?\d+(?:\.\d+)?")


def numbers_grounded(text: str, source: str) -> bool:
    allowed = set(_NUM.findall(source))
    allowed_f = {float(x) for x in allowed}
    for n in _NUM.findall(text):
        if n in allowed:
            continue
        try:
            if float(n) in allowed_f or float(n) == int(float(n)) and int(float(n)) < 10:
                continue  # small ordinals ("2 factors") are tolerated
        except ValueError:
            pass
        return False
    return True


class AnthropicProvider(Provider):
    id = "anthropic"
    name = "Anthropic Claude (narrative synthesis)"
    purpose = "Plain-language explanation of computed forecasts (never produces numbers)"
    base_url = "https://api.anthropic.com"
    requires_key = True

    def configured(self) -> bool:
        return bool(get_settings().anthropic_api_key)

    def _client(self):
        import anthropic

        return anthropic.Anthropic(api_key=get_settings().anthropic_api_key, max_retries=2, timeout=60)

    def explain(self, facts: dict) -> str | None:
        if not self.configured():
            return None
        import anthropic

        src = json.dumps(facts, sort_keys=True, default=str)
        try:
            resp = self._client().beta.messages.create(
                model=get_settings().anthropic_model,
                max_tokens=2000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config={"effort": "low"},
                system=SYSTEM,
                messages=[{"role": "user", "content": src}],
            )
        except anthropic.APIStatusError as e:
            log.warning("LLM API error %s", e.status_code)
            return None
        except anthropic.APIConnectionError as e:
            log.warning("LLM connection error: %s", e)
            return None
        if resp.stop_reason == "refusal":
            return None
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
        if not text or not numbers_grounded(text, src):
            log.warning("LLM output rejected by numeric grounding guard")
            return None
        return text

    def test_connection(self) -> TestResult:
        if not self.configured():
            return TestResult(self.id, False, "not_configured", "ANTHROPIC_API_KEY not set (optional)")
        try:
            m = self._client().models.retrieve(get_settings().anthropic_model)
            return TestResult(self.id, True, "operational", f"model available: {m.id}")
        except Exception as e:
            return TestResult(self.id, False, "failing", f"{type(e).__name__}: {e}"[:500])
