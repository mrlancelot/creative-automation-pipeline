"""
Creative Automation Pipeline API.  Run locally:  $ fastapi dev src/api.py
Routes live at root; the Vite dev proxy (and main.py / Vercel in prod) mount them under /api.
"""

import json
import sqlite3

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles

import pipeline
from agent import Brief, ideate

DB = pipeline.BASE / "campaigns.db"

app = FastAPI(title="Creative Automation Pipeline")


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


@app.on_event("startup")
def _init() -> None:
    for d in (pipeline.OUTPUT, pipeline.ASSETS, pipeline.BRAND):
        d.mkdir(parents=True, exist_ok=True)
    with db() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS campaigns(
              id INTEGER PRIMARY KEY, name TEXT, brief_json TEXT, ideation_json TEXT,
              report_json TEXT, status TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS creatives(
              id INTEGER PRIMARY KEY, campaign_id INTEGER, product TEXT, aspect_ratio TEXT,
              locale TEXT, prompt TEXT, message TEXT, image_path TEXT,
              brand_pass INTEGER, legal_pass INTEGER, reused INTEGER,
              created_at TEXT DEFAULT CURRENT_TIMESTAMP);
            """
        )
    # Serve generated creatives. Mounted at /files -> /api/files/... via proxy/prod mount.
    app.mount("/files", StaticFiles(directory=pipeline.OUTPUT), name="files")


@app.get("/hello")
async def hello() -> dict[str, str]:
    return {"message": "Creative Automation Pipeline API"}


@app.post("/campaigns")
async def create_campaign(
    brief: UploadFile = File(...),
    assets: list[UploadFile] = File(default=[]),
    logo: UploadFile | None = File(default=None),
) -> dict:
    """Upload a JSON/YAML brief (+ optional product images & logo). Validates & stores it."""
    import yaml  # ponytail: one parser — JSON is valid YAML, so safe_load handles both

    try:
        data = yaml.safe_load(await brief.read())
        b = Brief(**data)
    except Exception as e:  # trust boundary: fail loud on a bad brief
        raise HTTPException(422, f"Invalid brief: {e}")

    # Optional product images reused by filename stem == product slug (documented convention).
    for f in assets:
        slug = pipeline.slugify(f.filename.rsplit(".", 1)[0])
        dest = pipeline.ASSETS / slug / "hero.png"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(await f.read())
    if logo and logo.filename:
        (pipeline.BRAND / "logo.png").write_bytes(await logo.read())

    with db() as c:
        cur = c.execute(
            "INSERT INTO campaigns(name, brief_json, status) VALUES(?,?,?)",
            (b.campaign_name, b.model_dump_json(), "uploaded"),
        )
    return {"id": cur.lastrowid, "brief": b.model_dump()}


def _brief(campaign_id: int) -> Brief:
    with db() as c:
        row = c.execute("SELECT brief_json FROM campaigns WHERE id=?", (campaign_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Campaign not found")
    return Brief(**json.loads(row["brief_json"]))


@app.post("/campaigns/{campaign_id}/ideate")
def run_ideation(campaign_id: int) -> dict:  # sync: ideate() calls run_sync -> needs its own loop
    """Gemini turns the brief into per-product prompts + localized copy (editable)."""
    result = ideate(_brief(campaign_id)).model_dump()
    with db() as c:
        c.execute("UPDATE campaigns SET ideation_json=?, status='ideated' WHERE id=?",
                  (json.dumps(result), campaign_id))
    return result


@app.post("/campaigns/{campaign_id}/generate")
def generate(campaign_id: int, ideation: dict) -> dict:  # sync: blocking Replicate/Pillow off the event loop
    """Confirm gate: synchronously render the full matrix and run brand/legal checks."""
    _brief(campaign_id)  # 404 if unknown
    rows = []
    hero_cache: dict = {}  # per-run: one hero per product, composed into all variants
    ref_cache: dict = {}   # per-run: one 1:1 grid wireframe per product (reference image)
    for job in pipeline.expand(ideation):
        key = job["product"]
        if key not in ref_cache:
            ref_cache[key] = pipeline.layout_wireframe(job["cells"], "1:1") if job["cells"] else None
        hero, reused = pipeline.generate_hero(job["product"], job["image_prompt"],
                                              hero_cache, ref_cache[key])
        png = pipeline.compose(hero, job["ratio"],
                               {"headline": job["headline"], "cta": job["cta"]}, job["cells"])
        brand = pipeline.brand_check(png)
        legal = pipeline.legal_check(job["headline"])
        path = pipeline.write_creative(campaign_id, job["product"], job["ratio"],
                                       job["locale"], png)
        rows.append({"product": job["product"], "aspect_ratio": job["ratio"],
                     "locale": job["locale"], "prompt": job["image_prompt"],
                     "message": job["headline"], "image_path": path,
                     "brand_pass": brand["pass"], "legal_pass": legal["pass"],
                     "reused": reused})

    report = pipeline.build_report(campaign_id, rows)
    with db() as c:
        c.execute("DELETE FROM creatives WHERE campaign_id=?", (campaign_id,))  # idempotent re-run
        c.executemany(
            """INSERT INTO creatives(campaign_id, product, aspect_ratio, locale, prompt,
               message, image_path, brand_pass, legal_pass, reused)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            [(campaign_id, r["product"], r["aspect_ratio"], r["locale"], r["prompt"],
              r["message"], r["image_path"], int(r["brand_pass"]), int(r["legal_pass"]),
              int(r["reused"])) for r in rows],
        )
        c.execute("UPDATE campaigns SET report_json=?, status='done' WHERE id=?",
                  (json.dumps(report), campaign_id))
    return {"creatives": rows, "report": report}


@app.get("/campaigns/{campaign_id}")
async def get_campaign(campaign_id: int) -> dict:
    with db() as c:
        camp = c.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,)).fetchone()
        if not camp:
            raise HTTPException(404, "Campaign not found")
        creatives = c.execute("SELECT * FROM creatives WHERE campaign_id=?",
                              (campaign_id,)).fetchall()
    return {
        "campaign": dict(camp),
        "ideation": json.loads(camp["ideation_json"]) if camp["ideation_json"] else None,
        "report": json.loads(camp["report_json"]) if camp["report_json"] else None,
        "creatives": [dict(r) for r in creatives],
    }
