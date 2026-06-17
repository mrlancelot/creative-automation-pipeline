"""
Probabilistic half: the Pydantic AI ideation agent (Gemini 3.1 Pro via OpenRouter).

The agent only *ideates* — it turns a brief into per-product image prompts + localized
copy (structured output). The deterministic fan-out (generate/compose/check/report) runs
as a plain loop in api.py, not through the LLM. One genuine tool, `check_banned_words`,
lets the model self-censor copy during drafting (G2 brand · P2 quality).
"""

import os

from dotenv import load_dotenv
from jinja2 import Template
from pydantic import BaseModel, Field, field_validator

import pipeline

load_dotenv(pipeline.BASE.parent / ".env")

MODEL_SLUG = os.getenv("OPENROUTER_MODEL", "google/gemini-3.1-pro-preview")


# --- schemas -----------------------------------------------------------------

class Brief(BaseModel):
    campaign_name: str = "Campaign"
    products: list[str] = Field(min_length=2)  # brief requires ≥2 products
    region: str
    audience: str
    message: str
    locales: list[str] = ["en"]

    @field_validator("locales")
    @classmethod
    def _nonempty(cls, v: list[str]) -> list[str]:
        return v or ["en"]


class LocaleCopy(BaseModel):
    locale: str
    headline: str


class ProductIdeation(BaseModel):
    product: str
    image_prompt: str
    messages: list[LocaleCopy]  # one localized headline per locale
    rationale: str


class Ideation(BaseModel):
    products: list[ProductIdeation]


# --- prompt (inline Jinja2) --------------------------------------------------

PROMPT = Template(
    """You are a senior creative director for a global consumer-goods brand.
Campaign: {{ b.campaign_name }}
Region/market: {{ b.region }}
Audience: {{ b.audience }}
Core message: "{{ b.message }}"
Target locales: {{ b.locales | join(", ") }}

For EACH of these products: {{ b.products | join("; ") }}
produce:
- image_prompt: a vivid photographic hero-shot prompt for an image model. Describe ONLY
  the scene/product/lighting/mood. It MUST contain NO text, words, letters, logos or
  typography (we render copy separately).
- messages: one short punchy ad headline (≤8 words) per target locale, written natively and
  culturally adapted for {{ b.region }} — not a literal translation.
- rationale: one sentence on why this resonates with {{ b.audience }} in {{ b.region }}.

Call check_banned_words on every headline; if it returns any words, rewrite that headline.
"""
)


def _build_agent():
    from pydantic_ai import Agent, PromptedOutput
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider

    model = OpenAIChatModel(
        MODEL_SLUG,
        provider=OpenAIProvider(
            base_url="https://openrouter.ai/api/v1",
            api_key=os.environ["OPENROUTER_API_KEY"],
        ),
    )
    # PromptedOutput (JSON-in-text), not tool-output: Gemini-via-OpenRouter emits [null] for
    # nested output tools but is reliable at prompted JSON. retries cover the odd prose reply.
    agent = Agent(model, output_type=PromptedOutput(Ideation), retries=3)

    @agent.tool_plain
    def check_banned_words(text: str) -> list[str]:
        """Return brand/legal banned words found in the text (empty list = clean)."""
        return pipeline.legal_check(text)["flagged"]

    return agent


def _stub(brief: Brief) -> Ideation:
    """Offline ideation when no OPENROUTER_API_KEY — keeps the full flow runnable."""
    return Ideation(products=[
        ProductIdeation(
            product=p,
            image_prompt=f"A premium studio hero shot of {p} for {brief.audience} "
                         f"in {brief.region}, soft lighting, vibrant, no text.",
            messages=[LocaleCopy(locale=loc, headline=brief.message) for loc in brief.locales],
            rationale=f"Speaks directly to {brief.audience} in {brief.region}.",
        )
        for p in brief.products
    ])


def ideate(brief: Brief) -> Ideation:
    # ponytail: structured output replaces a hand-rolled tool-orchestration loop;
    # offline stub keeps the demo keyless.
    if not os.getenv("OPENROUTER_API_KEY"):
        return _stub(brief)
    return _build_agent().run_sync(PROMPT.render(b=brief)).output
