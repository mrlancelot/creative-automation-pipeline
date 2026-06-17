# Creative Automation Pipeline — Architecture

A full-stack PoC that turns one campaign brief into many localized social-ad creatives.
**FastAPI + React (Vite)** app, **Pydantic AI** agent for ideation (**Gemini 3.1 Pro via
OpenRouter**), **Replicate** for hero images, **Pillow** for compositing, **SQLite** for
metadata. Built on the HackAtUCI `starter-pack-full-stack-web-app`.

## The core idea
A brief fans out into a Cartesian product:

```
products (≥2) × aspect ratios (1:1, 9:16, 16:9) × locales  →  N creatives
```

One hard rule shapes everything: **split probabilistic from deterministic work.**
- **Probabilistic** (LLM/GenAI, slow, costs money): Gemini ideation + Replicate hero images.
- **Deterministic** (instant, free, testable): crop, text overlay, logo, checks, file output.

**GenAI never renders the campaign text** — image models spell copy unreliably. Gemini
writes the *image prompt* (asking for no text) and the *localized message*; Pillow renders
the message in the brand font. Exact, legible, localizable, free.

## Product flow (4 steps, single-page wizard)
1. **Landing** — what the tool does, "Start a campaign".
2. **Upload** — drop a JSON/YAML brief; optionally drop product images (reused if present)
   and a logo. → creates a campaign in SQLite.
3. **Ideation** — Gemini 3.1 Pro returns per product: a hero-image prompt + a localized
   headline/message per locale + a one-line rationale tied to audience/region. Editable cards.
4. **Results** — **Confirm** (the approval gate) runs the full matrix **synchronously**
   (spinner), then shows creatives grouped by product/ratio + a report (reused vs generated,
   brand/legal pass, est. cost).

## Flow (system)

```
brief (JSON/YAML) ─▶ POST /api/campaigns         ─▶ validate (Pydantic) → campaigns row
                  ─▶ POST /api/campaigns/{id}/ideate ─ agent(Gemini) ▶ prompts + localized copy
on Confirm:       ─▶ POST /api/campaigns/{id}/generate  (sync)
                      per product × ratio × locale:
                        reuse local asset │ else Replicate hero → Pillow compose
                        → brand + legal check → write output/.../{locale}.png → creatives row
                   ─▶ build report (manifest.json + table) ─▶ GET /api/campaigns/{id}
```

**Offline-safe:** `generate_hero()` branches on `REPLICATE_API_TOKEN` — token set → Replicate,
absent → a Pillow placeholder. So the whole app (and the demo video) runs end-to-end with zero
keys/credits, and the real backend turns on by setting the token. No interface, just the branch.

## Grid layout ideation + reference-image conditioning
Ideation is the hard, subjective step, so we make it concrete. Per product Gemini returns **3 grid
layouts**, each placing four element types (logo / headline / product / cta) as structured `cells`
(`{kind, row, col, rowspan, colspan}`) on a **3×3 design grid**, plus a negative-space `note`. The
LLM emits *structured cells* (not hand-drawn ASCII — far more reliable); we render the wireframe. The
user picks one in step 3, then the pick flows two ways:
- **Probabilistic:** the chosen grid is rasterized to a labeled wireframe (`pipeline.layout_wireframe`)
  and passed as a **reference image** to models that accept one (`flux-2-klein-4b` → `images`,
  `nano-banana-2` → `image_input`); `flux-schnell` has no such input and falls back to prompt-only
  (the layout is also summarized into the prompt via `describe_cells`). A small substring map
  (`_REF_KEY`) picks the right input key — `# ponytail` lookup, not a provider class.
- **Deterministic:** `compose()` remaps the 3×3 cells onto the ratio's grid (`GRIDS`: 1:1→3×3,
  9:16→4×3, 16:9→3×4) and renders each element into its box — headline band, CTA pill, logo. The
  3 layouts produce visibly different but exact creatives. Copy is rendered by Pillow, never the model.

`REPLICATE_MODEL` swaps the image backend with no code change (flux-schnell · flux-2-klein-4b ·
nano-banana-2); the hero is still generated once per product and composed across all ratios (ROI).
The frontend is **React + Tailwind v4** (Adobe-red app chrome; the demo brand red lives in creatives).

## Agent design — tools = the brief's goals & pain points
One Pydantic AI agent (Gemini 3.1 Pro via OpenRouter). Its toolset maps to the brief's
business goals (G) and pain points (P); the LLM uses the ideation/localize tools in step 3,
the rest run deterministically at Confirm.

| Tool | Goal / pain point |
|------|-------------------|
| `ideate_prompts` | G1 velocity, G3 relevance · P1 manual overload |
| `localize_message` | G3 personalization · P1 localization at scale |
| `generate_or_reuse_hero` (Replicate; cache hit reuses local asset) | G1, G4 ROI/spend · P1, P5 |
| `compose_creative` (Pillow: crop→ratio, overlay localized text, place logo) | G1 · P1 |
| `brand_compliance_check` (logo present + brand color histogram) | G2 consistency · P2 quality |
| `legal_check` (banned-words scan) | G2 · P2 |
| `build_report` (manifest + insights) | G5 insights · P4 analytics |
| Confirm gate (UI) | G1 approve · P3 slow approval cycles |

## Components

| Component | Responsibility |
|-----------|----------------|
| `backend/src/api.py` | FastAPI app, endpoints, SQLite helpers, sync orchestration, StaticFiles mount for `output/` |
| `backend/src/agent.py` | Pydantic AI agent + **inline Jinja2 prompt template** + the `check_banned_words` tool + Pydantic schemas (Brief/Ideation) |
| `backend/src/pipeline.py` | `generate_hero` (Replicate or placeholder), matrix expand, Pillow compose, brand/legal checks, report |
| `frontend/src/App.jsx` | Single-page step wizard (no router); editable ideation cards; results gallery |
| `frontend/src/api.js` | Three fetch calls (upload, ideate, generate) |
| `brand/brandkit.yaml` | Colors, font, logo — brand consistency lives in config, not code |

**Prompts:** the Gemini system/ideation prompt and the image-prompt are **Jinja2
`Template(...)` strings inlined in `agent.py`** (no separate `.j2` files), rendered from
brief/ideation fields.

## Design principles (evaluation points)
- **Probabilistic/deterministic split** → offline-runnable, testable, vendor-swappable.
- **One `if token` branch** for the image backend → Replicate ⇄ placeholder, no interface.
- **Idempotent / cached** → reuse beats regenerate (the "reduce spend" goal in code).
- **Config-driven brand kit** → brand check is authoritative.
- **Agent tools ≡ goals/pain points** → the design maps 1:1 to the business brief.

## Layout

```
README.md  .env.example  campaign_brief.example.yaml  Dockerfile  vercel.json
backend/  src/{api.py, agent.py, pipeline.py}  tests/test_pipeline.py  requirements.txt
          brand/{brandkit.yaml, logo.png}
          assets/{product-slug}/hero.png      # pre-seeded to demo reuse
          output/{campaign}/{product}/{ratio}/{locale}.png  manifest.json   # gitignored
          campaigns.db                                                       # gitignored (SQLite)
frontend/ src/App.jsx  src/api.js   (React 19 + Vite 7)
```

Ratios: 1:1 → 1080×1080 · 9:16 → 1080×1920 · 16:9 → 1920×1080

SQLite: `campaigns(id, name, brief_json, ideation_json, report_json, status, created_at)` ·
`creatives(id, campaign_id, product, aspect_ratio, locale, prompt, message, image_path,
brand_pass, legal_pass, reused, created_at)`.

## Stack & packages
- **Backend:** fastapi[standard], python-multipart, pydantic-ai-slim[openai], replicate,
  pillow, pyyaml, jinja2, python-dotenv. SQLite = stdlib.
- **Frontend:** React 19, Vite 7 (from starter; `npm update`), native fetch, no router.
- **Config (.env):** `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` (e.g. google/gemini-3.1-pro),
  `REPLICATE_API_TOKEN`, `REPLICATE_MODEL` — model slugs swappable without code change.

## Verify

```
cd backend && python -m venv .venv && .venv/Scripts/activate && pip install -r requirements.txt
pytest && fastapi dev src/api.py               # :8000
cd frontend && npm install && npm run dev      # Vite :5173, proxies /api → :8000
```

- **Offline (no keys):** upload `campaign_brief.example.yaml` → ideation → Confirm → Mock
  provider fills `output/{campaign}/{product}/{ratio}/{locale}.png`, rows land in
  `campaigns.db`, report shows pass/fail + reused vs generated.
- **Real:** set `OPENROUTER_API_KEY` (Gemini ideation) + `REPLICATE_API_TOKEN` (real heroes);
  swap `REPLICATE_MODEL` to prove the vendor swap.

## Out of scope (PoC)
Cloud storage (local only), async/parallel generation (synchronous by choice), auth,
multi-user, analytics dashboard, real approval routing — listed as next steps in README.
