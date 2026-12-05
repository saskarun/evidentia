"""Step 0 smoke test: ChatAnthropic via OpenRouter (plain call, structured output, prompt caching)."""
import os
import sys

from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()
key = os.getenv("OPENROUTER_API_KEY")
if not key:
    sys.exit("OPENROUTER_API_KEY missing in .env")

from langchain_anthropic import ChatAnthropic

llm = ChatAnthropic(
    model=os.getenv("LLM_MODEL", "anthropic/claude-sonnet-5.5"),
    base_url=os.getenv("ANTHROPIC_BASE_URL", "https://openrouter.ai/api"),
    api_key=key,
    temperature=0.0,
    max_tokens=200,
)

print("1. plain call:", llm.invoke("Reply with the single word: pong").content)


class Triple(BaseModel):
    head: str
    relation: str
    tail: str


t = llm.with_structured_output(Triple, method="json_schema").invoke("Extract: Tirzepatide requires prior authorization.")
print("2. structured output:", t)

system = [{"type": "text", "text": "You are a test assistant. " * 400, "cache_control": {"type": "ephemeral"}}]
for i in (1, 2):
    r = llm.invoke([{"role": "system", "content": system}, {"role": "user", "content": "Say ok"}])
    print(f"3.{i} cache usage:", r.usage_metadata.get("input_token_details"))
