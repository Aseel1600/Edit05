"""The shot pack must quote the pipeline, not a stale copy of it.

`docs/shots/locked-product-reveal.md` is the thing a human pastes into a video
model, so if the preset moves and the doc does not, the doc becomes a lie. This
test re-renders the prompt blocks from ``flow.shot_presets`` and fails if the file
on disk differs — run ``scripts/render_shot_doc.py`` to fix it.
"""

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _renderer():
    path = REPO / "scripts" / "render_shot_doc.py"
    spec = importlib.util.spec_from_file_location("render_shot_doc", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_shot_pack_prompt_blocks_match_the_preset():
    r = _renderer()
    current = r.DOC.read_text()
    assert r.fill(current) == current, (
        "docs/shots/locked-product-reveal.md prompt blocks are out of sync with "
        "flow.shot_presets — run: python scripts/render_shot_doc.py"
    )


def test_shot_pack_keeps_both_prompt_sections():
    text = (REPO / "docs" / "shots" / "locked-product-reveal.md").read_text()
    for marker in ("<!-- BEGIN:positive -->", "<!-- END:positive -->",
                   "<!-- BEGIN:negatives -->", "<!-- END:negatives -->"):
        assert marker in text, f"shot pack lost {marker}"


def test_shot_pack_states_the_frozen_product_rule_up_front():
    """The whole point of the shot, spelled out before anyone reaches for the prompt."""
    text = (REPO / "docs" / "shots" / "locked-product-reveal.md").read_text()
    head = text[: text.index("## 1.")]
    assert "static object" in head
    for word in ("moves", "rotates", "deforms", "camera"):
        assert word in head
