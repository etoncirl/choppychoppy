#!/usr/bin/env python3
"""Embed each page of inner.pdf onto the matching page of outer.pdf.

Each inner page is shrunk to fit the middle 85% of its outer page, so a 7.5%
border of the outer page shows all round. Inner page 1 goes on outer page 1,
page 2 on page 2, and so on; outer pages with no matching inner page are kept
as they are. Each embedded page gets a thin black border. The inner pages
stay real PDF content (vectors and text), placed with show_pdf_page as in
choppychoppy.py.

Usage: python3 embed.py [inner.pdf] [outer.pdf] [merged.pdf] [--scale 0.85]
"""
from __future__ import annotations

import argparse
import sys

import pymupdf


def fitted_rect(box: pymupdf.Rect, width: float, height: float) -> pymupdf.Rect:
    """The largest width:height rect that fits in box, centred in it."""
    scale = min(box.width / width, box.height / height)
    w, h = width * scale, height * scale
    x0 = box.x0 + (box.width - w) / 2
    y0 = box.y0 + (box.height - h) / 2
    return pymupdf.Rect(x0, y0, x0 + w, y0 + h)


def embed(inner_path: str, outer_path: str, out_path: str, scale: float = 0.85) -> None:
    inner = pymupdf.open(inner_path)
    out = pymupdf.open(outer_path)
    count = min(len(inner), len(out))
    if len(inner) != len(out):
        print(f"Note: {inner_path} has {len(inner)} pages, {outer_path} has {len(out)}; "
              f"embedding the first {count}.", file=sys.stderr)

    margin = (1 - scale) / 2
    for i in range(count):
        page, src = out[i], inner[i]
        # Work in the pages as displayed (rotation applied), then convert back to
        # the outer page's unrotated coordinates, which show_pdf_page wants.
        shown = page.rect
        box = pymupdf.Rect(shown.x0 + shown.width * margin, shown.y0 + shown.height * margin,
                           shown.x1 - shown.width * margin, shown.y1 - shown.height * margin)
        placed = fitted_rect(box, src.rect.width, src.rect.height)
        target = (placed * page.derotation_matrix).normalize()
        # White backing so the outer page doesn't show through transparent areas.
        page.draw_rect(target, color=None, fill=(1, 1, 1), overlay=True)
        turn = (-(src.rotation - page.rotation)) % 360
        page.show_pdf_page(target, inner, i, rotate=turn, overlay=True)
        page.draw_rect(target, color=(0, 0, 0), fill=None, width=1, overlay=True)

    out.save(out_path, garbage=3, deflate=True)
    print(f"Wrote {out_path} ({len(out)} pages, {count} with an embedded page).")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("inner", nargs="?", default="inner.pdf")
    ap.add_argument("outer", nargs="?", default="outer.pdf")
    ap.add_argument("output", nargs="?", default="merged.pdf")
    ap.add_argument("--scale", type=float, default=0.85,
                    help="fraction of the outer page the inner page may fill (default 0.85)")
    args = ap.parse_args()
    embed(args.inner, args.outer, args.output, args.scale)


if __name__ == "__main__":
    main()
