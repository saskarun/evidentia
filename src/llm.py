"""LLM factory: ChatAnthropic through OpenRouter's Anthropic-compatible endpoint.

Structured output must use method="json_schema" (forced tool_choice is rejected by this model).
"""
from __future__ import annotations

from langchain_anthropic import ChatAnthropic

from src.config import get_settings


def get_llm(temperature: float, max_tokens: int = 2048, model: str | None = None, effort: str | None = None) -> ChatAnthropic:
    s = get_settings()
    return ChatAnthropic(
        model=model or s.llm_model,
        base_url=s.anthropic_base_url,
        api_key=s.openrouter_api_key,
        temperature=temperature,
        max_tokens=max_tokens,
        max_retries=2,
        effort=effort or s.llm_effort,  # Sonnet 5.5 reasoning is mandatory (adaptive); effort bounds its token/latency cost
        timeout=120,
    )


def structured(llm: ChatAnthropic, schema):
    return llm.with_structured_output(schema, method="json_schema")
