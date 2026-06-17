"""One runnable self-check for the deterministic logic. Run: pytest (from backend/)."""
import io
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import pipeline  # noqa: E402


def test_compose_matches_ratio_dimensions():
    hero = pipeline._placeholder("x", size=(512, 512))
    for ratio, dims in pipeline.RATIOS.items():
        out = pipeline.compose(hero, ratio, "A headline long enough to wrap onto lines")
        assert Image.open(io.BytesIO(out)).size == dims


def test_legal_check_flags_banned_word():
    assert pipeline.legal_check("buy now, guaranteed cure")["flagged"]
    assert pipeline.legal_check("fresh taste every morning")["pass"]


def test_expand_is_full_cartesian_product():
    ideation = {"products": [
        {"product": "Cola", "image_prompt": "p", "messages": [
            {"locale": "en", "headline": "h"}, {"locale": "es", "headline": "h"}]},
        {"product": "Soda", "image_prompt": "p", "messages": [
            {"locale": "en", "headline": "h"}, {"locale": "es", "headline": "h"}]},
    ]}
    # 2 products × 3 ratios × 2 locales
    assert len(pipeline.expand(ideation)) == 2 * len(pipeline.RATIOS) * 2
