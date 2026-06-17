# Creative Automation Pipeline

Turn one campaign brief into many localized social-ad creatives
(`products × {1:1, 9:16, 16:9} × locales`). A FastAPI + React app: **Gemini 3.1 Pro**
(via OpenRouter, using a **Pydantic AI** agent) ideates per-product image prompts and
localized copy; you review/edit and approve; the pipeline then generates hero images
(**Replicate**), composites the localized message + logo (**Pillow**), runs brand/legal
checks, and saves everything to disk with paths tracked in **SQLite**.

See [`docs/ARCHITECTURE.md`](./docs/ARCHITECTURE.md) for the design rationale.

## Runs with zero API keys

By default (no `.env`) the app is fully offline: a deterministic **stub ideation** stands in
for Gemini, and **Pillow placeholders** stand in for Replicate heroes. The whole 4-step flow
works end-to-end — ideal for the demo. Add keys to switch on the real models (see below).

## How to run

**Backend** (Python 3.10+):
```bash
cd backend
python -m venv .venv && source .venv/Scripts/activate   # Windows; use bin/activate on macOS/Linux
pip install -r requirements.txt
pytest                       # optional: deterministic self-checks
fastapi dev src/api.py       # serves on http://127.0.0.1:8000
```
> Windows + legacy console: if `fastapi dev` errors printing its startup banner
> (`UnicodeEncodeError`), run with UTF-8: `set PYTHONUTF8=1` first, or use uvicorn directly:
> `set PYTHONPATH=src && uvicorn api:app --reload`.

**Frontend** (Node 18+):
```bash
cd frontend
npm install
npm run dev                  # http://localhost:5173  (proxies /api → :8000)
```

Open http://localhost:5173 → **Start a campaign** → upload
[`campaign_brief.example.yaml`](./campaign_brief.example.yaml) → review the ideation cards →
**Confirm & generate**.

**Real models** — copy `.env.example` to `.env` and set keys:
- `OPENROUTER_API_KEY` → live Gemini ideation (`OPENROUTER_MODEL`, default `google/gemini-3.1-pro-preview`).
- `REPLICATE_API_TOKEN` → real hero images (`REPLICATE_MODEL`, default `black-forest-labs/flux-schnell`; swap it to prove a vendor change needs no code edit).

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
