"""
Probabilistic half: the Pydantic AI ideation agent (Gemini 3.1 Pro via OpenRouter).

The agent only *ideates* — it turns a brief into per-product image prompts + localized
copy (structured output). The deterministic fan-out (generate/compose/check/report) runs
as a plain loop in api.py, not through the LLM. One genuine tool, `check_banned_words`,
lets the model self-censor copy during drafting (G2 brand · P2 quality).
"""

import os
from typing import Literal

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
    cta: str = ""               # localized call-to-action, e.g. "Shop now" / "Compra ya"


class Cell(BaseModel):
    """One element placed on a 3×3 design grid (remapped per ratio at compose time)."""
    kind: Literal["logo", "headline", "product", "cta"]
    row: int                    # 0..2 (top→bottom)
    col: int                    # 0..2 (left→right)
    rowspan: int = 1
    colspan: int = 1

    @field_validator("row", "col")
    @classmethod
    def _in_grid(cls, v: int) -> int:
        return max(0, min(2, v))

    @field_validator("rowspan", "colspan")
    @classmethod
    def _span(cls, v: int) -> int:
        return max(1, min(3, v))


class Layout(BaseModel):
    """One candidate composition: elements placed on a 3×3 grid + a negative-space note.
    The grid is rendered to a wireframe (reference image) and drives Pillow placement."""
    label: str                  # short human name, e.g. "Bottom band · logo top-left"
    cells: list[Cell]
    note: str                   # where the image should leave clean negative space


class ProductIdeation(BaseModel):
    product: str
    image_prompt: str
    messages: list[LocaleCopy]  # one localized headline (+ cta) per locale
    layouts: list[Layout]       # exactly 3 candidate layouts; user picks one
    selected_layout: int = 0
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
- messages: per target locale, one short punchy ad headline (≤8 words) AND a short cta
  (≤3 words, e.g. "Shop now"), both written natively and culturally adapted for {{ b.region }}
  — not literal translations.
- layouts: exactly 3 DISTINCT options. Each places elements on a 3×3 grid (row 0..2 top→bottom,
  col 0..2 left→right) as `cells`: a list of {kind, row, col, rowspan, colspan} where kind is
  logo | headline | product | cta. Rules: include exactly one logo (1×1), one headline (usually
  a full-width band, colspan 3), one product (the focal area, spanning ≥4 cells), one cta (1×1 or
  1×2). Vary the arrangement meaningfully across the 3 layouts (e.g. bottom band, top band,
  centered). Also give each layout a `label` (short human name) and a `note` (one phrase telling
  the image model where to leave clean negative space for the overlaid text, e.g. "keep the lower
  third uncluttered").
- selected_layout: 0 (the user re-picks later).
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


_STUB_LAYOUTS = [
    Layout(label="Bottom band · logo top-left",
           note="keep the lower third uncluttered for a text band",
           cells=[Cell(kind="logo", row=0, col=0),
                  Cell(kind="product", row=0, col=0, rowspan=2, colspan=3),
                  Cell(kind="headline", row=2, col=0, colspan=3),
                  Cell(kind="cta", row=2, col=2)]),
    Layout(label="Top band · logo top-right",
           note="keep the top third uncluttered for a text band",
           cells=[Cell(kind="headline", row=0, col=0, colspan=2),
                  Cell(kind="logo", row=0, col=2),
                  Cell(kind="product", row=1, col=0, rowspan=2, colspan=3),
                  Cell(kind="cta", row=2, col=1)]),
    Layout(label="Centered · logo bottom-right",
           note="leave the middle horizontal band clean for centered text",
           cells=[Cell(kind="product", row=0, col=0, rowspan=3, colspan=3),
                  Cell(kind="headline", row=1, col=0, colspan=3),
                  Cell(kind="logo", row=0, col=1),
                  Cell(kind="cta", row=2, col=2)]),
]


def _stub(brief: Brief) -> Ideation:
    """Offline ideation when no OPENROUTER_API_KEY — keeps the full flow runnable."""
    return Ideation(products=[
        ProductIdeation(
            product=p,
            image_prompt=f"A premium studio hero shot of {p} for {brief.audience} "
                         f"in {brief.region}, soft lighting, vibrant, no text.",
            messages=[LocaleCopy(locale=loc, headline=brief.message, cta="Shop now")
                      for loc in brief.locales],
            layouts=_STUB_LAYOUTS,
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
