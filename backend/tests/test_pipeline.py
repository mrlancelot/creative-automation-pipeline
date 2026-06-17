"""One runnable self-check for the deterministic logic. Run: pytest (from backend/)."""
import io
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import pipeline  # noqa: E402


_CELLS = [
    {"kind": "logo", "row": 0, "col": 0, "rowspan": 1, "colspan": 1},
    {"kind": "product", "row": 0, "col": 0, "rowspan": 2, "colspan": 3},
    {"kind": "headline", "row": 2, "col": 0, "rowspan": 1, "colspan": 3},
    {"kind": "cta", "row": 2, "col": 2, "rowspan": 1, "colspan": 1},
]


def test_compose_matches_ratio_dimensions():
    hero = pipeline._placeholder("x", size=(512, 512))
    texts = {"headline": "A headline long enough to wrap onto lines", "cta": "Shop now"}
    for ratio, dims in pipeline.RATIOS.items():
        out = pipeline.compose(hero, ratio, texts, _CELLS)
        assert Image.open(io.BytesIO(out)).size == dims


def test_remap_cell_stays_in_bounds_per_ratio():
    for ratio, (rows, cols) in pipeline.GRIDS.items():
        for c in _CELLS:
            top, left, h, w = pipeline._remap_cell(c, rows, cols)
            assert 0 <= top and 0 <= left and h > 0 and w > 0
            assert top + h <= 1.0001 and left + w <= 1.0001


def test_layout_wireframe_is_a_valid_image():
    png = pipeline.layout_wireframe(_CELLS, "9:16")
    assert Image.open(io.BytesIO(png)).size[1] > Image.open(io.BytesIO(png)).size[0]  # portrait


def test_legal_check_flags_banned_word():
    assert pipeline.legal_check("buy now, guaranteed cure")["flagged"]
    assert pipeline.legal_check("fresh taste every morning")["pass"]


def test_expand_is_full_cartesian_product_and_folds_layout():
    ideation = {"products": [
        {"product": "Cola", "image_prompt": "p", "selected_layout": 0,
         "layouts": [{"label": "L", "cells": _CELLS, "note": "clean top"}],
         "messages": [{"locale": "en", "headline": "h", "cta": "Buy"},
                      {"locale": "es", "headline": "h", "cta": "Compra"}]},
        {"product": "Soda", "image_prompt": "p", "messages": [
            {"locale": "en", "headline": "h"}, {"locale": "es", "headline": "h"}]},
    ]}
    jobs = pipeline.expand(ideation)
    assert len(jobs) == 2 * len(pipeline.RATIOS) * 2  # 2 products × 3 ratios × 2 locales
    cola = next(j for j in jobs if j["product"] == "Cola")
    assert cola["cells"] == _CELLS and cola["cta"] == "Buy"
    assert "clean top" in cola["image_prompt"]              # note folded into prompt
    assert "headline" in cola["image_prompt"]               # describe_cells folded in
    soda = next(j for j in jobs if j["product"] == "Soda")
    assert soda["cells"] == [] and soda["cta"] == ""        # defaults when no layouts
