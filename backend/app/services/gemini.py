"""Translate Task 2's Responses-shaped calls to Google's Chat Completions API.

The original agent functions still own prompts, raw-response persistence,
structured-output validation and bounded retries. No global monkeypatching.
"""
import os

from .errors import ServiceError

GOOGLE_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


def configured_model():
    # Task 2 uses this name in its provider cache key, so keep it authoritative.
    model = os.getenv("OPENAI_TEXT_MODEL", "")
    if not model.startswith("gemini-"):
        raise ServiceError(503, "For TEXT_PROVIDER=gemini, set OPENAI_TEXT_MODEL to an available Gemini text model, such as gemini-3.1-flash-lite.")
    return model


class GeminiResponse:
    def __init__(self, completion):
        self.completion = completion

    def model_dump_json(self):
        # Task 2 writes this exact raw provider response before reading output_text.
        return self.completion.model_dump_json()

    @property
    def output_text(self):
        if not self.completion.choices:
            return ""
        return self.completion.choices[0].message.content or ""


class GeminiClient:
    def __init__(self, timeout):
        from openai import AsyncOpenAI

        key = os.getenv("GEMINI_API_KEY")
        if not key:
            raise ServiceError(503, "GEMINI_API_KEY is not configured. Add it to backend/.env on the server, then restart the backend.")
        self.model = configured_model()
        self.client = AsyncOpenAI(api_key=key, base_url=GOOGLE_OPENAI_BASE_URL,
                                  timeout=timeout, max_retries=0)
        self.responses = self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        await self.client.close()

    async def create(self, *, model, instructions, input, text):
        if model != self.model:
            raise ValueError("Agent cache model and Gemini request model must agree")
        output = text["format"]
        completion = await self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": instructions}, {"role": "user", "content": input}],
            response_format={"type": "json_schema", "json_schema": {
                "name": output["name"], "schema": output["schema"], "strict": True,
            }},
            reasoning_effort="low",
        )
        return GeminiResponse(completion)


def provider_error(error):
    """Inspect only status codes, never forward provider bodies or credential-bearing URLs."""
    current = error
    for _ in range(5):
        status = getattr(current, "status_code", None)
        if status == 429:
            return ServiceError(429, "Gemini quota or rate limit reached. Check this project's Free Tier limits in Google AI Studio, then retry after the limit resets.")
        if status in {401, 403}:
            return ServiceError(503, "Gemini access was denied. Check the API key, model access, and any project verification required in Google AI Studio.")
        if status == 402:
            return ServiceError(503, "This Gemini project requires billing or prepayment. For free usage, select a project eligible for Free Tier and a model with free quota.")
        if isinstance(current, TimeoutError) or type(current).__name__ == "APITimeoutError":
            return ServiceError(504, "Gemini generation timed out. Please retry.")
        current = getattr(current, "__cause__", None)
        if current is None:
            break
    return None
