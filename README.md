# Creative Automation Pipeline

Turn one campaign brief into many localized social-ad creatives
(`products × {1:1, 9:16, 16:9} × locales`). A FastAPI + React app: **Gemini 3.1 Pro**
(via OpenRouter, using a **Pydantic AI** agent) ideates per-product image prompts and
localized copy; you review/edit and approve; the pipeline then generates hero images
(**Replicate**), composites the localized message + logo (**Pillow**), runs brand/legal
checks, and saves everything to disk with paths tracked in **SQLite**.

See [`docs/ARCHITECTURE.md`](./docs/ARCHITECTURE.md) for the design rationale.

## Demo

▶ **[Watch the 2-minute demo](./demovideo/demo.mp4)** (`demovideo/demo.mp4`) — brief upload →
grid-layout ideation → generate → results.

## Runs with zero API keys

By default (no `.env`) the app is fully offline: a deterministic **stub ideation** stands in
for Gemini, and **Pillow placeholders** stand in for Replicate heroes. The whole flow works
end-to-end with **no keys, no accounts, no network** — ideal for a quick review. Add keys later
to switch on the real models (see [Enabling the real models](#enabling-the-real-models)).

## Prerequisites

- **Python 3.10+** and **Node 20+** (Vite 7 / Tailwind v4 need Node ≥ 20.19).
- That's it — no API keys required to run and review.

## Quick start (one command)

From the repo root, this creates the Python venv, installs backend + frontend deps, and starts
**both** servers (backend on `:8000`, frontend on `:5173`):

```bash
# macOS / Linux
./run.sh

# Windows (PowerShell)
.\run.ps1
```

Then open **http://localhost:5173**, click **Start a campaign**, and upload a sample brief from
[`tests/`](./tests) (`brief.json` or `brief.yaml`) — review the 3 grid layouts per product, tweak
the copy, then **Confirm & generate**. Stop both servers with `Ctrl-C`.

## Manual start (two terminals)

If you'd rather run them separately:

**Terminal 1 — backend** (Python 3.10+):
```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pytest                             # optional: 5 deterministic self-checks, no keys needed
PYTHONPATH=src uvicorn api:app --reload --port 8000
```
> **Use the venv** (don't `pip install` into a global Python) — it pins compatible FastAPI/Starlette
> versions. On Windows, `set PYTHONUTF8=1` first if the console errors on a Unicode banner.

**Terminal 2 — frontend** (Node 20+):
```bash
cd frontend
npm install
npm run dev                        # http://localhost:5173  (proxies /api → :8000)
```

## Enabling the real models

Copy `.env.example` to `.env` (at the repo root) and set either or both keys — no code change needed:
- `OPENROUTER_API_KEY` → live Gemini ideation (`OPENROUTER_MODEL`, default `google/gemini-3.1-pro-preview`).
- `REPLICATE_API_TOKEN` → real hero images (`REPLICATE_MODEL`, default `black-forest-labs/flux-schnell`;
  see the [model-swap table](#model-swap-no-code-change-via-replicate_model) — swap it to prove a vendor
  change needs no edit).

## Example input → output

**Input:** `campaign_brief.example.yaml` (2 products × 3 ratios × 2 locales = **12 creatives**).
Provide product images named like the product (`crisp-cola.png`) to reuse them; otherwise
heroes are generated. The repo pre-seeds `backend/assets/crisp-cola/hero.png` to demo reuse.

**Output:** `output/{campaign}/{product}/{ratio}/{locale}.png` (repo root) + a `manifest.json`
report (counts, reused vs generated, brand/legal pass, estimated cost). Rows are mirrored in
`backend/campaigns.db`:
```bash
sqlite3 backend/campaigns.db \
  "select product, aspect_ratio, locale, reused, brand_pass, legal_pass from creatives;"
```

## Grid layout ideation (making "ideation is hard" concrete)

Instead of a single opaque image prompt, Gemini drafts **3 grid layouts per product**. Each layout
places four element types — **logo / headline / product / CTA** — onto a **3×3 design grid**
(`{kind, row, col, rowspan, colspan}`). You **see and pick** one per product in the UI (rendered as
a live mini grid). The chosen layout then drives two things:

1. It's **rasterized to a labeled wireframe PNG and passed as a reference image** to the image model,
   so the hero leaves negative space where the overlays go.
2. It sets the deterministic **Pillow** placement — each element is rendered into its cell (headline
   band, CTA pill, logo) — so the 3 layouts yield *visibly different, exact* creatives. Copy and CTA
   are rendered by Pillow, never the image model.

The 3×3 layout **auto-remaps** to each ratio's grid — `1:1`→3×3, `9:16`→4×3, `16:9`→3×4 — so
portrait/landscape get finer placement from one authored design. Text-to-image models don't take a
wireframe as precise structural conditioning, but `flux-2-klein-4b`/`nano-banana-2` accept reference
images so it genuinely guides them; `flux-schnell` has no reference input and falls back to
prompt-only steering (the layout is also summarized into the text prompt).

### Model swap (no code change), via `REPLICATE_MODEL`

| Model | Speed/cost | Reference-image input |
|-------|-----------|-----------------------|
| `black-forest-labs/flux-schnell` (default) | fast/cheap | — (prompt only) |
| `black-forest-labs/flux-2-klein-4b` | ~0.5s, cheap | ✅ `images` |
| `google/nano-banana-2` | higher quality | ✅ `image_input` |

## Key design decisions

- **Split probabilistic from deterministic.** GenAI (Gemini, Replicate) is slow/paid/networked
  and lives behind `generate_hero` + the agent; cropping, text, checks, and file output are
  instant, free, and unit-tested. This is why the app runs offline and the tests need no keys.
- **GenAI never renders the campaign text.** Image models misspell copy; Gemini writes the copy
  as data and Pillow renders it in the brand font — exact, legible, localizable.
- **Agent ideates; Confirm runs a direct loop.** Driving a 12-image fan-out through an LLM
  would be slow and flaky, so the deterministic functions run in a plain Python loop. The agent
  has one genuine tool, `check_banned_words`, used while drafting copy.
- **Tools/functions map 1:1 to the brief's goals & pain points** — see the table in `ARCHITECTURE.md`.
- **Config over code** for the brand kit (`backend/brand/brandkit.yaml`) and model slugs (`.env`).
- **Idempotent & cached.** Heroes are cached per product; re-running a campaign reuses them
  (free) and overwrites its own creatives.

## Assumptions & limitations (PoC)

- Generation is **synchronous** — fine for a handful of products; a job queue would be next for
  hundreds.
- Storage is **local disk** (the brief allows mock storage); an S3/Azure/Dropbox backend is a
  drop-in next step.
- Product image reuse is matched by **filename stem == product slug**.
- Brand color check is a cheap nearest-color thumbnail heuristic; the legal check is a
  banned-word substring scan. Both are intentionally simple and configurable.
- Single-user, no auth; the offline stub ideation reuses the brief message verbatim per locale
  (real localization needs `OPENROUTER_API_KEY`).
