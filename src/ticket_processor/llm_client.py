from __future__ import annotations

import json
import time

from google import genai
from google.genai import types
from pydantic import ValidationError

from ticket_processor.config import Settings
from ticket_processor.prompts import SYSTEM_PROMPT, build_user_prompt
from ticket_processor.schemas import LLMTicketAnalysis, TicketInput


class LLMParseError(Exception):
    def __init__(self, message: str, raw_response: str, attempt: int) -> None:
        super().__init__(message)
        self.raw_response = raw_response
        self.attempt = attempt


class LLMClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = genai.Client(api_key=settings.google_api_key)
        self._generate_config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=settings.google_temperature,
            max_output_tokens=settings.google_max_tokens,
        )

    def analyze_ticket(self, ticket: TicketInput) -> LLMTicketAnalysis:
        user_prompt = build_user_prompt(ticket)
        last_error: str = ""
        raw: str = ""

        for attempt in range(1, self._settings.llm_max_retries + 1):
            if attempt > 1:
                time.sleep(self._settings.llm_retry_delay_seconds)
                user_prompt = self._build_retry_prompt(user_prompt, last_error, attempt)

            try:
                raw = self._call_api(user_prompt)
                parsed = self._extract_json(raw)
                return LLMTicketAnalysis.model_validate(parsed)
            except (json.JSONDecodeError, ValidationError) as exc:
                last_error = str(exc)

        raise LLMParseError(
            f"Failed to parse LLM response after {self._settings.llm_max_retries} attempts. "
            f"Last error: {last_error}",
            raw_response=raw,
            attempt=self._settings.llm_max_retries,
        )

    def _call_api(self, user: str) -> str:
        response = self._client.models.generate_content(
            model=self._settings.google_model,
            contents=user,
            config=self._generate_config,
        )
        return response.text

    def _extract_json(self, raw: str) -> dict:
        text = raw.strip()
        # Fast path: well-formed JSON
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
        # Strip markdown fences if present (```json ... ``` or ``` ... ```)
        if "```" in text:
            start = text.find("{")
            end = text.rfind("}")
            if start != -1 and end != -1:
                text = text[start : end + 1]
                return json.loads(text)
        # Last resort: extract between first { and last }
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1:
            return json.loads(text[start : end + 1])
        raise json.JSONDecodeError("No JSON object found in response", text, 0)

    def _build_retry_prompt(self, original: str, error: str, attempt: int) -> str:
        return (
            f"{original}\n\n"
            f"[RETRY ATTEMPT {attempt}]\n"
            f"Your previous response caused this validation error:\n{error}\n\n"
            "Please return corrected JSON only, with no extra text."
        )
