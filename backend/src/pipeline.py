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

# Per-ratio design grid (rows, cols). Layouts are authored on the square 3×3 and remapped onto
# these so portrait/landscape get finer placement (more rows / more cols).
GRIDS = {"1:1": (3, 3), "9:16": (4, 3), "16:9": (3, 4)}

# Default per-image GenAI cost estimate (USD) for the ROI report. flux-schnell ballpark.
COST_PER_IMAGE = 0.003

# Replicate reference-image input key per model family (flux-schnell has none).
# ponytail: tiny substring lookup, not a provider class — add a row when a new model lands.
_REF_KEY = {"nano-banana": "image_input", "flux-2": "images"}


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


def generate_hero(product: str, prompt: str, cache: dict, ref_png: bytes | None = None
                  ) -> tuple[bytes, bool]:
    """Reuse a provided asset if present, else generate once per run. Returns (png, reused).

    `cache` dedups within a run so a product's hero is generated once and reused across all
    its ratios/locales (the "generate once, compose many" win — G4 ROI/spend, P5).
    `ref_png` (the rasterized layout wireframe) is passed to models that accept a reference
    image; on models that don't (flux-schnell), it's ignored and the prompt steers alone.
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
        inp = {"prompt": prompt}  # common to every model; drop num_outputs (flux defaults to 1)
        ref_key = next((v for k, v in _REF_KEY.items() if k in model), None)
        if ref_key and ref_png:
            inp[ref_key] = [io.BytesIO(ref_png)]  # layout wireframe as composition reference
        out = replicate.run(model, input=inp)
        png = out[0].read() if isinstance(out, list) else out.read()
        result = (png, False)
    else:
        result = (_placeholder(product), False)  # offline stand-in

    cache[slug] = result
    return result


# --- layout grid: remap, describe, rasterize (G1 · P1) -----------------------

def _remap_cell(cell: dict, rows: int, cols: int) -> tuple[float, float, float, float]:
    """Scale a 3×3-authored cell onto a (rows, cols) grid → fractional (top, left, h, w) box."""
    r0 = round(cell["row"] * rows / 3)
    c0 = round(cell["col"] * cols / 3)
    r1 = min(rows, max(r0 + 1, round((cell["row"] + cell.get("rowspan", 1)) * rows / 3)))
    c1 = min(cols, max(c0 + 1, round((cell["col"] + cell.get("colspan", 1)) * cols / 3)))
    return r0 / rows, c0 / cols, (r1 - r0) / rows, (c1 - c0) / cols


_CELL_POS = {(0, 0): "top-left", (0, 1): "top", (0, 2): "top-right",
             (1, 0): "left", (1, 1): "center", (1, 2): "right",
             (2, 0): "bottom-left", (2, 1): "bottom", (2, 2): "bottom-right"}


def describe_cells(cells: list[dict]) -> str:
    """Plain-text layout summary appended to the image prompt (steers models without a ref image)."""
    parts = [f"{c['kind']} {_CELL_POS.get((c['row'], c['col']), 'center')}" for c in cells]
    return "; ".join(parts)


_CELL_FILL = {"logo": (255, 209, 0), "headline": (228, 0, 43),
              "product": (120, 120, 120), "cta": (0, 122, 255)}


def layout_wireframe(cells: list[dict], ratio: str, size: int = 768) -> bytes:
    """Rasterize the grid layout to a labeled-box PNG — the reference image for ref-capable models."""
    rows, cols = GRIDS[ratio]
    ar = RATIOS[ratio]
    w, h = (size, round(size * ar[1] / ar[0])) if ar[0] >= ar[1] else (round(size * ar[0] / ar[1]), size)
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    for c in cells:
        top, left, ch, cw = _remap_cell(c, rows, cols)
        box = [left * w, top * h, (left + cw) * w, (top + ch) * h]
        d.rectangle(box, outline=_CELL_FILL.get(c["kind"], (0, 0, 0)), width=4)
        d.text((box[0] + 6, box[1] + 6), c["kind"].upper(), font=_font(max(14, h // 28)),
               fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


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


def _fit(text: str, max_w: float, max_h: float, draw, hi: int) -> tuple:
    """Largest font (≤hi px) at which the wrapped text fits the box. Returns (font, wrapped)."""
    for size in range(hi, 13, -2):  # ponytail: coarse 2px step search, fine for a few sizes
        font = _font(size)
        wrapped = _wrap(text, font, max_w, draw)
        tb = draw.multiline_textbbox((0, 0), wrapped, font=font, spacing=6)
        if tb[2] - tb[0] <= max_w and tb[3] - tb[1] <= max_h:
            return font, wrapped
    return _font(14), _wrap(text, _font(14), max_w, draw)


def compose(hero_png: bytes, ratio: str, texts: dict, cells: list[dict]) -> bytes:
    """Full-bleed hero + grid-placed overlays. `texts` = {"headline":..., "cta":...}; each cell
    (logo/headline/product/cta) is remapped to this ratio's grid and rendered into its box.
    Copy is rendered here by Pillow — never by the image model — so it's exact and legible."""
    w, h = RATIOS[ratio]
    rows, cols = GRIDS[ratio]
    img = ImageOps.fit(Image.open(io.BytesIO(hero_png)).convert("RGB"), (w, h),
                       method=Image.LANCZOS)  # ImageOps.fit = centered cover-crop
    draw = ImageDraw.Draw(img, "RGBA")
    logo_file = BRAND / "logo.png"

    for c in cells:
        top, left, ch, cw = _remap_cell(c, rows, cols)
        x0, y0, bw, bh = left * w, top * h, cw * w, ch * h
        pad = min(bw, bh) * 0.12

        if c["kind"] == "headline" and texts.get("headline"):
            draw.rectangle([0, y0, w, y0 + bh], fill=(0, 0, 0, 140))  # full-width legibility scrim
            font, txt = _fit(texts["headline"], w * 0.9, bh - 2 * pad, draw, int(h * 0.07))
            draw.multiline_text((w / 2, y0 + bh / 2), txt, font=font, fill="white",
                                anchor="mm", align="center", spacing=6)

        elif c["kind"] == "cta" and texts.get("cta"):
            font, txt = _fit(texts["cta"], bw - 2 * pad, bh - 2 * pad, draw, int(h * 0.045))
            tb = draw.multiline_textbbox((0, 0), txt, font=font, spacing=4)
            tw, thh = tb[2] - tb[0], tb[3] - tb[1]
            cx, cy = x0 + bw / 2, y0 + bh / 2
            pill = [cx - tw / 2 - pad, cy - thh / 2 - pad / 2,
                    cx + tw / 2 + pad, cy + thh / 2 + pad / 2]
            draw.rounded_rectangle(pill, radius=(pill[3] - pill[1]) / 2, fill=_hex(brandkit()["colors"][0]))
            draw.text((cx, cy), txt, font=font, fill="white", anchor="mm")

        elif c["kind"] == "logo" and logo_file.exists():
            lg = Image.open(logo_file).convert("RGBA")
            scale = min((bw - 2 * pad) / lg.width, (bh - 2 * pad) / lg.height)
            lg = lg.resize((max(1, int(lg.width * scale)), max(1, int(lg.height * scale))), Image.LANCZOS)
            img.paste(lg, (int(x0 + (bw - lg.width) / 2), int(y0 + (bh - lg.height) / 2)), lg)
        # "product" cells are the full-bleed hero itself — nothing to draw.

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
    """Cartesian product: products × ratios × locales → one job per creative.

    Folds in the product's selected layout: the note enriches the image prompt; headline_pos,
    logo_corner and the wireframe ascii ride along for compose()/the reference image.
    """
    jobs = []
    for p in ideation["products"]:
        layouts = p.get("layouts") or []
        lay = layouts[p.get("selected_layout", 0)] if layouts else {}
        cells = lay.get("cells", [])
        prompt = p["image_prompt"]
        if cells:
            prompt = f"{prompt} Composition: {describe_cells(cells)}."
        if lay.get("note"):
            prompt = f"{prompt} {lay['note']}."
        for ratio in RATIOS:
            for c in p["messages"]:
                jobs.append({"product": p["product"], "image_prompt": prompt,
                             "ratio": ratio, "locale": c["locale"],
                             "headline": c["headline"], "cta": c.get("cta", ""),
                             "cells": cells})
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
