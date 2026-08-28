#!/usr/bin/env python3
"""Regenerate the paste-ready prompt blocks inside the locked-shot shot pack.

The shot pack in ``docs/shots/locked-product-reveal.md`` has to say exactly what
the pipeline sends, or it becomes a lie people copy-paste. The positive and
negative prompts are therefore *generated* from
``flow.shot_presets.TSHIRT_BACK_REVEAL`` and written between the markers::

    <!-- BEGIN:positive --> … <!-- END:positive -->
    <!-- BEGIN:negatives --> … <!-- END:negatives -->

Usage::

    python scripts/render_shot_doc.py            # rewrite in place
    python scripts/render_shot_doc.py --check    # exit 1 if the doc drifted

``tests/test_docs_sync.py`` runs the check, so a preset edit that leaves the doc
stale fails CI instead of shipping a wrong prompt.
"""

from __future__ import annotations

import argparse
import re
import sys
import textwrap
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from flow.shot_presets import TSHIRT_BACK_REVEAL  # noqa: E402

DOC = REPO / "docs" / "shots" / "locked-product-reveal.md"

BLOCKS = {
    "positive": TSHIRT_BACK_REVEAL.positive_prompt(),
    "negatives": TSHIRT_BACK_REVEAL.negative_prompt(),
}


def render_block(name: str, text: str) -> str:
    """Format one prompt block as markdown (blockquote for prose, fence for list)."""
    if name == "positive":
        return "\n".join(
            f"> {line}" for line in textwrap.wrap(text, width=88, break_long_words=False)
        )
    body = "\n".join(
        line.strip() + " \\"
        for line in textwrap.wrap(text, width=94, break_long_words=False)
    )
    return "```\n" + body.rstrip(" \\") + "\n```"


def fill(markdown: str) -> str:
    for name, text in BLOCKS.items():
        pattern = re.compile(
            rf"(<!-- BEGIN:{name} -->)\n(?:.*?\n)?(<!-- END:{name} -->)",
            re.DOTALL,
        )
        replacement = rf"\g<1>\n{render_block(name, text)}\n\g<2>"
        if not pattern.search(markdown):
            raise SystemExit(f"doc is missing the {name!r} markers")
        markdown = pattern.sub(replacement, markdown)
    return markdown


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="fail if the doc is stale")
    args = ap.parse_args()

    current = DOC.read_text()
    rendered = fill(current)

    if args.check:
        if current != rendered:
            print(f"{DOC.relative_to(REPO)} is stale — run scripts/render_shot_doc.py")
            return 1
        print("shot pack is in sync with flow.shot_presets")
        return 0

    DOC.write_text(rendered)
    changed = "updated" if rendered != current else "already in sync"
    print(f"{DOC.relative_to(REPO)}: {changed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
