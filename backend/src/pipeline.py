"""
Deterministic half of the pipeline: assets, compositing, checks, reporting.
Everything here is instant, free, and offline-testable — the slow/paid GenAI work
(Gemini ideation, Replicate hero images) lives behind `generate_hero` and `agent.py`.

Each function maps to a goal/pain point from the brief (see ARCHITECTURE.md table).
"""

import io
import json
import os
import re
from functools import lru_cache
from pathlib import Path

import yaml
from PIL import Image, ImageDraw, ImageFont, ImageOps

BASE = Path(__file__).resolve().parent.parent  # backend/  (cwd-independent)
ASSETS = BASE / "assets"
BRAND = BASE / "brand"
OUTPUT = BASE.parent / "output"  # repo-root/output, outside backend/

# 1:1, 9:16, 16:9 — the three required aspect ratios, in pixels.
RATIOS = {"1:1": (1080, 1080), "9:16": (1080, 1920), "16:9": (1920, 1080)}

# Default per-image GenAI cost estimate (USD) for the ROI report. flux-schnell ballpark.
COST_PER_IMAGE = 0.003


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "product"


@lru_cache
def brandkit() -> dict:
    """Brand colors / logo / banned words — config, not code (G2 brand consistency)."""
    f = BRAND / "brandkit.yaml"
    data = yaml.safe_load(f.read_text(encoding="utf-8")) if f.exists() else {}
    data.setdefault("colors", ["#E4002B"])
    data.setdefault("banned_words", ["guaranteed", "miracle", "cure", "free money"])
    return data


def _hex(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return tuple(int(c[i : i + 2], 16) for i in (0, 2, 4))


@lru_cache
def _font(size: int) -> ImageFont.FreeTypeFont:
    # ponytail: try the brandkit font, then Pillow's bundled TrueType default.
    # Skip bundling a custom .ttf until a real brand font is required.
    path = brandkit().get("font")
    for p in [path and (BRAND / path), "arial.ttf"]:
        try:
            if p:
                return ImageFont.truetype(str(p), size)
        except OSError:
            pass
    return ImageFont.load_default(size)


# --- assets: reuse-or-generate (G4 ROI/spend · P1, P5) -----------------------

def _placeholder(text: str, size=(1024, 1024)) -> bytes:
    """Offline stand-in for a GenAI hero — a brand-colored gradient + label."""
    w, h = size
    base = _hex(brandkit()["colors"][0])
    img = Image.new("RGB", size)
    px = img.load()
    for y in range(h):  # ponytail: O(h*w) vertical gradient; fine at 1024², not a hot path
        t = y / h
        row = tuple(int(base[i] * (0.4 + 0.6 * t)) for i in range(3))
        for x in range(w):
            px[x, y] = row
    d = ImageDraw.Draw(img)
    d.text((w // 2, h // 2), text, font=_font(48), fill="white", anchor="mm")
    d.text((w // 2, h - 60), "[ placeholder hero — set REPLICATE_API_TOKEN ]",
           font=_font(24), fill="white", anchor="mm")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def generate_hero(product: str, prompt: str, cache: dict) -> tuple[bytes, bool]:
    """Reuse a provided asset if present, else generate once per run. Returns (png, reused).

    `cache` dedups within a run so a product's hero is generated once and reused across all
    its ratios/locales (the "generate once, compose many" win — G4 ROI/spend, P5).
    """
    slug = slugify(product)
    if slug in cache:
        return cache[slug]

    asset = ASSETS / slug / "hero.png"
    if asset.exists():
        result = (asset.read_bytes(), True)  # provided/seeded → reused, no GenAI cost
    elif os.getenv("REPLICATE_API_TOKEN"):
        import replicate  # lazy: only needed on the paid path

        model = os.getenv("REPLICATE_MODEL", "black-forest-labs/flux-schnell")
        out = replicate.run(model, input={"prompt": prompt, "num_outputs": 1})
        png = out[0].read() if isinstance(out, list) else out.read()
        result = (png, False)
    else:
        result = (_placeholder(product), False)  # offline stand-in

    cache[slug] = result
    return result


# --- compositing: crop + localized text + logo (G1 · P1) ---------------------

def _wrap(text: str, font, max_w: float, draw) -> str:
    words, lines, line = text.split(), [], ""
    for w in words:
        trial = f"{line} {w}".strip()
        if draw.textlength(trial, font=font) <= max_w:
            line = trial
        else:
            lines.append(line)
            line = w
    lines.append(line)
    return "\n".join(filter(None, lines))


def compose(hero_png: bytes, ratio: str, headline: str) -> bytes:
    """Cover-crop the hero to the ratio, overlay the localized headline, place the logo."""
    w, h = RATIOS[ratio]
    img = ImageOps.fit(Image.open(io.BytesIO(hero_png)).convert("RGB"), (w, h),
                       method=Image.LANCZOS)  # ImageOps.fit = centered cover-crop
    draw = ImageDraw.Draw(img, "RGBA")

    font = _font(max(28, int(h * 0.06)))
    text = _wrap(headline, font, w * 0.9, draw)
    tb = draw.multiline_textbbox((0, 0), text, font=font, spacing=8)
    th = tb[3] - tb[1]
    band = h - th - int(h * 0.10)
    draw.rectangle([0, band, w, h], fill=(0, 0, 0, 140))  # legibility scrim
    draw.multiline_text((w / 2, band + int(h * 0.04)), text, font=font, fill="white",
                        anchor="ma", align="center", spacing=8)

    logo = BRAND / "logo.png"
    if logo.exists():
        lg = Image.open(logo).convert("RGBA")
        lw = int(w * 0.18)
        lg = lg.resize((lw, int(lw * lg.height / lg.width)), Image.LANCZOS)
        img.paste(lg, (int(w * 0.04), int(h * 0.04)), lg)

    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


# --- checks (G2 brand consistency · P2 quality) ------------------------------

def brand_check(png: bytes) -> dict:
    """Logo present + a brand color appears in the creative."""
    logo_present = (BRAND / "logo.png").exists()
    img = Image.open(io.BytesIO(png)).convert("RGB").resize((48, 48))
    targets = [_hex(c) for c in brandkit()["colors"]]
    # ponytail: nearest-color within tolerance over a 48² thumbnail — cheap heuristic,
    # swap for a real histogram/Delta-E check if false positives show up.
    color_present = any(
        sum((a - b) ** 2 for a, b in zip(px, t)) < 3000
        for px in img.getdata() for t in targets
    )
    return {"logo": logo_present, "color": color_present,
            "pass": logo_present and color_present}


def legal_check(text: str) -> dict:
    banned = brandkit()["banned_words"]
    flagged = [w for w in banned if w.lower() in text.lower()]
    return {"flagged": flagged, "pass": not flagged}


# --- fan-out + output --------------------------------------------------------

def expand(ideation: dict) -> list[dict]:
    """Cartesian product: products × ratios × locales → one job per creative."""
    jobs = []
    for p in ideation["products"]:
        for ratio in RATIOS:
            for c in p["messages"]:
                jobs.append({"product": p["product"], "image_prompt": p["image_prompt"],
                             "ratio": ratio, "locale": c["locale"], "headline": c["headline"]})
    return jobs


def write_creative(campaign_id: int, product: str, ratio: str, locale: str, png: bytes) -> str:
    r = ratio.replace(":", "x")  # ':' is illegal in Windows paths
    path = OUTPUT / str(campaign_id) / slugify(product) / r / f"{locale}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)
    return f"/api/files/{campaign_id}/{slugify(product)}/{r}/{locale}.png"


def build_report(campaign_id: int, rows: list[dict]) -> dict:
    # Hero generation cost is per-product (one hero → many creatives), so count products.
    gen_products = {r["product"] for r in rows if not r["reused"]}
    reused_products = {r["product"] for r in rows if r["reused"]}
    report = {
        "creatives": len(rows),
        "products_generated": len(gen_products),
        "products_reused": len(reused_products),
        "brand_fail": sum(1 for r in rows if not r["brand_pass"]),
        "legal_fail": sum(1 for r in rows if not r["legal_pass"]),
        "est_cost_usd": round(len(gen_products) * COST_PER_IMAGE, 4),
    }
    manifest = OUTPUT / str(campaign_id) / "manifest.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps({"report": report, "creatives": rows}, indent=2))
    return report
