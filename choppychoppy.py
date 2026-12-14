#!/usr/bin/env python3
"""
ChoppyChoppy, by SFB - chop pieces out of a PDF's pages and paste them onto others.

Shows one PDF in two independently scrollable views, side by side, in a
freely resizable window. Pages are rendered lazily in background processes,
so scrolling stays smooth even with large scanned documents.

Usage:
    python choppychoppy.py [exam.pdf]

With no file the four columns start empty; use Open on the toolbar.

Requirements (Python 3.9+):
    pip install PySide6 pymupdf

The right pane has two draggable rulers (red lines) that select a horizontal
slice of the document; everything outside the slice is dimmed. The rulers
stay put in the pane while the document scrolls beneath them, so scrolling
changes which part of the document is selected. Dragging inside the slice
moves both rulers together.

The left pane has a matching slice of the same height, shown the other way
round: the slice is dimmed, the rest is left bright, and dragging anywhere in
the pane moves it. Only its top is positioned directly; the bottom follows at the distance set by the right pane's rulers.

A narrow thumbnail column sits on the far left and far right (7 pages tall).
Each follows the main pane beside it and shows that pane's slice the same way.
They can't be scrolled directly; the wheel scrolls the main pane instead.
Left-clicking a thumbnail (either column) scrolls its main pane to that page.
Backspace (or the Discard source page button) discards the page the source slice is on:
it is tinted red in the right pane and thumbnails, and hidden from the left column.
On a page that is already discarded the button reads Restore source page and
bringing it back is the same key; on a chopped (green/red) page it is greyed out.

Whitespace compression (the slider near the end of the toolbar, 0-100%, default
0) squeezes the blank stripes out of a chop, e.g. the double spacing of a typed
essay. When Enter is pressed every horizontal row of pixels in the source
slice is checked: a row with no pixel darker than the Whitespace tolerance
(0-50%, default 10%: how dark a pixel may be and still count as white) is
empty, and each run of empty rows is shortened by the compression amount
(taken out of its middle; 100% removes it completely). Rows with any dark
pixel are never touched. Whitespace edge (0-10%, default 0) leaves that much
of the page's width out of the check at both the left and the right, so a
dark border or scanner shadow down the sides doesn't stop a row counting as empty. The squeezed piece is shorter, so it may now fit
where the whole slice would have been cut off at the bottom of the page.

Rotate source page turns the source pane's page upside down (and back), for a
scan that came out flipped: chops from it are then taken (and pasted) as
they look on screen, so they land upright. Only the source side shows the
flip, and it can't be changed once something has been chopped from the page.

Add annotation asks for a caption and puts it, in 18pt text in a grey box, just
under the selected region of the destination page (and under anything pasted
there). Clear page annotations removes the destination page's captions (so do
Undo, Reset destination page and Reset all pages).

Shift+Enter (or the Australian Chop button) chops the same way but pastes the piece turned round 180 degrees
(if it doesn't all fit, it is still the bottom of the pasted piece that is cut off).

Enter (or the Chop button) "chops" the source slice: a picture of it flies
across to its landing place (a quarter of a second, during which input is
frozen), and it is copied
onto the left pane, starting at the left slice's top edge, and the page it
came from is excluded automatically (and hidden from the left column too). On
such a page the chopped-out part is tinted green and the rest, which will be
discarded unless more is chopped, red. A chopped page can't be discarded as
a whole (red). If the top of the destination slice is in the bottom quarter of something
already pasted (or captioned) there, the chop goes just underneath it instead,
and the destination slice moves down to match, as long as there is room.
Chopping is refused, with a forbidden cursor, when both panes
are on the same page.

The state (discarded pages and chops) is saved after every change to a JSON
file next to the PDF (exam.pdf -> exam [CHOPPING IN PROGRESS].json) and reloaded when the PDF is next
opened, along with where each pane was scrolled to when the window closed
and the script length.
No shading or other preview markings are part of it.

Export writes a new PDF (default name "exam [CHOPPED].pdf"): every page that
wasn't discarded or chopped from, in order, with the chops pasted in. Pages
that were pasted onto are flattened to a single image with the scan's own
resolution, colour setting, density and (estimated) JPEG quality, so nothing
hidden remains underneath and the file doesn't balloon.

Undo and Redo step back and forward through chops and discards. Reset
destination page removes everything pasted onto the destination slice's page;
Reset source page undoes the chops taken from, and the discard of, the source
slice's page; Reset all pages (after asking) clears everything. Each can be undone.
Only Chop and Discard source page have keyboard shortcuts. A page with no chops left
is no longer excluded.

A page can't be both chopped from and pasted onto: pages pasted
onto are removed from the right column (thumbnails and main pane; discarded
and chopped pages are likewise removed from the left one), and chops that would break
this are refused. Chops never overlap: neither their source areas on the right nor
their pasted areas on the left, and the forbidden cursor shows over the source
slice when a chop would overlap one.

A slice never spans pages: below the bottom of the page its top ruler is on,
the slice is shaded darker and ignored. A pasted piece is likewise cut off at
the bottom of its destination page.

Pages always fit the width of each pane, including after resizing. The
destination and source panes are always the same width: there is no divider.

Controls:
    Wheel / trackpad                                    scroll the pane under the mouse
    Up / Down                                           scroll both panes together
    PageUp / PageDown                                   scroll the pane under the mouse a page at a time
    Shift + PageUp / PageDown                           the same, a whole script (script length pages) at a time
    Home                                                scroll the destination to the source's page
    End                                                 scroll the source to the destination's page
    Previous / Next script (toolbar)                    scroll both panes a whole script
    Right-button drag                                   scroll the pane
    Drag a ruler (right) / anywhere (left)               move the slice's edge(s)
"""

from __future__ import annotations

import argparse
import bisect
import json
import os
import math
import multiprocessing
import sys
from typing import NamedTuple
from concurrent.futures import Future, ProcessPoolExecutor
from pathlib import Path

import pymupdf
from PySide6.QtCore import (QEasingCurve, QEvent, QObject, QPoint, QPointF, QPropertyAnimation, QRect,
                            QRectF, QSize, Qt, QTimer, Signal)
from PySide6.QtGui import (QAction, QColor, QCursor, QFont, QFontMetricsF, QIcon, QImage,
                           QKeySequence, QPainter, QPen, QPixmap, QPolygonF, QShortcut, QTransform)
from PySide6.QtWidgets import (
    QApplication,
    QLayoutItem,
    QSlider,
    QFileDialog,
    QFrame,
    QGraphicsItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QProgressDialog,
    QMainWindow,
    QSizePolicy,
    QSpinBox,
    QLayout,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

RED_TINT = QColor(220, 30, 30, 110)     # whole page discarded
GREEN_TINT = QColor(0, 110, 40, 190)      # the parts of a page that were chopped out
PASTE_TINT = QColor(90, 170, 255, 80)     # pasted pieces (preview only, never exported)
CHOP_FLIGHT_MS = 250              # how long the chopped piece takes to fly across
APP_NAME = "ChoppyChoppy, by SFB"
PAGE_GAP = 12                    # vertical gap between pages (screen px)
MARGIN = 16                      # space around the page column (screen px)
MAX_RENDER_PIXELS = 24_000_000   # cap per rendered page (~72 MB as RGB)
SCAN_MIN_COVERAGE = 0.8          # share of the page an image must cover to count as its scan
RULER_GRAB_PX = 6                # how close (screen px) the mouse must be to grab a ruler
THUMBS_VISIBLE = 7               # pages that fit vertically in a thumbnail column
THUMB_COLUMN_WIDTH = 100         # initial width of a thumbnail column (screen px)
THUMB_MARGIN = 3                 # space around each thumbnail (screen px)
RENDER_WORKERS = 2               # background render processes (shared)
MAX_IN_FLIGHT_PER_VIEW = 2       # concurrent render jobs per pane
PREFETCH_SCREENS = 1.0           # render this many screens above/below
KEEP_SCREENS = 3.0               # evict rendered pages further away than this


# ---------------------------------------------------------------------------
# Rendering in worker processes
#
# PyMuPDF doesn't support use from multiple threads, so rendering runs in
# separate processes instead. Each worker opens the PDF once, keeps it open,
# and sends back raw RGB pixels.
# ---------------------------------------------------------------------------

_worker_doc = None


def _init_worker(path: str) -> None:
    global _worker_doc
    _worker_doc = pymupdf.open(path)


def _render_page(page_no: int, scale: float):
    page = _worker_doc[page_no]
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    return scale, pix.width, pix.height, pix.stride, pix.samples


class ScanInfo(NamedTuple):
    """How a page's scan is stored, so a flattened page can match it."""
    scale: float                          # pixels per point
    components: int                       # 1 = grey, 3 = colour
    colourspace: tuple[str, str] | None   # the image's /ColorSpace, as PyMuPDF reports it
    density: tuple[int, int, int] | None  # JFIF (units, x, y), e.g. (1, 200, 200) = 200 dpi
    size: tuple[int, int] | None          # the scan's width and height in pixels
    quality: int                          # JPEG quality to re-encode at (matches the scan's)
    bbox: "pymupdf.Rect | None"           # where the scan sits on the (unrotated) page


def _jfif_density(jpeg: bytes) -> tuple[int, int, int] | None:
    """The density recorded in a JPEG's JFIF header, if it has one."""
    if jpeg[:2] == b"\xff\xd8" and jpeg[2:4] == b"\xff\xe0" and jpeg[6:11] == b"JFIF\x00":
        return jpeg[13], int.from_bytes(jpeg[14:16], "big"), int.from_bytes(jpeg[16:18], "big")
    return None


# The standard JPEG luminance quantisation table (at quality 50), in natural order.
_JPEG_STD_LUMA = (16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55,
                  14, 13, 16, 24, 40, 57, 69, 56, 14, 17, 22, 29, 51, 87, 80, 62,
                  18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
                  49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99)
_ZIGZAG = (0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26, 33, 40, 48, 41, 34,
           27, 20, 13, 6, 7, 14, 21, 28, 35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44,
           51, 58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63)


def _jpeg_quality(jpeg: bytes, default: int = 80) -> int:
    """Estimate the quality setting (1-100) a JPEG was saved at, from its first
    quantisation table. Re-encoding at about this level keeps the file size
    close to the original instead of ballooning it."""
    i = 2
    while i + 4 <= len(jpeg) and jpeg[i] == 0xFF and jpeg[i + 1] != 0xDA:
        marker, length = jpeg[i + 1], int.from_bytes(jpeg[i + 2:i + 4], "big")
        if marker == 0xDB and jpeg[i + 4] >> 4 == 0 and length >= 67:   # 8-bit table 0
            table = jpeg[i + 5:i + 69]
            natural = [0] * 64
            for k, pos in enumerate(_ZIGZAG):
                natural[pos] = table[k]
            scale = 100 * sum(n / std for n, std in zip(natural, _JPEG_STD_LUMA)) / 64
            quality = (200 - scale) / 2 if scale <= 100 else 5000 / scale
            return min(max(round(quality), 20), 95)
        i += 2 + length
    return default


def _tidy_jpeg(jpeg: bytes, density: tuple[int, int, int] | None) -> bytes:
    """Drop any embedded ICC profile (the PDF's own colour setting applies) and
    give the JPEG the density of the scan it replaces."""
    out = bytearray(jpeg[:2])
    i = 2
    while i + 4 <= len(jpeg) and jpeg[i] == 0xFF and jpeg[i + 1] != 0xDA:   # up to the image data
        marker, length = jpeg[i + 1], int.from_bytes(jpeg[i + 2:i + 4], "big")
        segment = jpeg[i:i + 2 + length]
        i += 2 + length
        if marker == 0xE2 and segment[4:16] == b"ICC_PROFILE\x00":
            continue
        if marker == 0xE0 and density and segment[4:9] == b"JFIF\x00":
            segment = bytearray(segment)
            segment[11] = density[0]
            segment[12:14] = density[1].to_bytes(2, "big")
            segment[14:16] = density[2].to_bytes(2, "big")
            segment = bytes(segment)
        out += segment
    return bytes(out) + jpeg[i:]


def _scan_info(doc, page) -> ScanInfo:
    """Resolution, colour setting and density of the scan filling a page.

    Only an image covering most of the page counts as its scan. A page without
    one (e.g. a born-digital page with just a logo or two) gets the defaults:
    rendered whole at 300 dpi in colour."""
    box = page.mediabox
    scan = None
    for image in page.get_images(full=True):
        try:
            bbox = page.get_image_bbox(image)
        except Exception:
            continue
        if (bbox.is_valid and not bbox.is_empty and not bbox.is_infinite
                and bbox.width * bbox.height >= SCAN_MIN_COVERAGE * box.width * box.height):
            scan = image
            break
    if scan is None:
        return ScanInfo(300 / 72, 3, None, None, None, 80, None)
    xref, _, w, h, *_ = scan
    scale = max(w, h) / max(box.width, box.height)
    scale = min(scale, math.sqrt(MAX_RENDER_PIXELS * 2 / (box.width * box.height)))
    info = doc.extract_image(xref)
    key = doc.xref_get_key(xref, "ColorSpace")
    colourspace = key if key[0] != "null" else None
    return ScanInfo(scale, 1 if info["colorspace"] == 1 else 3,
                    colourspace if info["colorspace"] in (1, 3) else None,
                    _jfif_density(info["image"]) if info["ext"] in ("jpeg", "jpg") else None,
                    (w, h),
                    _jpeg_quality(info["image"]) if info["ext"] in ("jpeg", "jpg") else 80,
                    bbox)


def export_pdf(src_path: str, out_path: str, kept: list[int],
               chops: list[tuple[int, tuple, int, tuple, bool]],
               annotations: list[tuple[int, tuple, str]] = ()) -> int:
    """Write the result: the kept pages, in order, with each chop's source area
    pasted onto its destination page. Runs in a separate process.

    Pasted pieces are placed on a white box and then each pasted-onto page is
    flattened into a single picture, so the covered original is removed from the
    file. None of the viewer's shading is added."""
    src = pymupdf.open(src_path)
    out = pymupdf.open()
    try:
        # Copy runs of consecutive kept pages in one go.
        start = 0
        while start < len(kept):
            end = start
            while end + 1 < len(kept) and kept[end + 1] == kept[end] + 1:
                end += 1
            out.insert_pdf(src, from_page=kept[start], to_page=kept[end])
            start = end + 1
        position = {page_no: i for i, page_no in enumerate(kept)}
        # Flatten each pasted-onto page at the resolution, colour setting and
        # density of its own scan (read before anything is pasted).
        scans: dict[int, ScanInfo] = {}
        for _, _, dst_page, *_ in chops:
            if dst_page in position and dst_page not in scans:
                scans[dst_page] = _scan_info(out, out[position[dst_page]])
        for page_no, _, _ in annotations:   # captioned pages are flattened too
            if page_no in position and page_no not in scans:
                scans[page_no] = _scan_info(out, out[position[page_no]])
        for src_page, src_rect, dst_page, dst_rect, src_flip in chops:
            if dst_page not in position:
                continue   # pasted onto a page that isn't being kept
            page = out[position[dst_page]]
            src_pg = src[src_page]
            # The rects are as displayed (rotation applied); PyMuPDF wants them
            # in each page's unrotated coordinates.
            rect = (pymupdf.Rect(*dst_rect) * page.derotation_matrix).normalize()
            clip = (pymupdf.Rect(*src_rect) * src_pg.derotation_matrix).normalize()
            page.draw_rect(rect, color=None, fill=(1, 1, 1), overlay=True)
            if src_pg.rotation in (0, 180):
                # Keep it as real page content, turned to match how it's displayed.
                turn = (-(src_pg.rotation - page.rotation) + (180 if src_flip else 0)) % 360
                page.show_pdf_page(rect, src, src_page, clip=clip, rotate=turn, overlay=True)
            else:
                # Sideways source pages: use a high-resolution picture of the area.
                pix = src_pg.get_pixmap(matrix=pymupdf.Matrix(3, 3), clip=pymupdf.Rect(*src_rect), alpha=False)
                page.insert_image(rect, pixmap=pix, rotate=(page.rotation + (180 if src_flip else 0)) % 360,
                                  keep_proportion=False, overlay=True)
        for page_no, rect, text in annotations:
            if page_no in position:
                _draw_caption(out[position[page_no]], rect, text)
        # Flatten the pasted-onto pages into one picture each, so the covered
        # original and the pasted pieces become a single image.
        for dst_page, scan in scans.items():
            idx = position[dst_page]
            old = out[idx]
            colourspace = pymupdf.csGRAY if scan.components == 1 else pymupdf.csRGB
            place = None
            if scan.size and scan.bbox is not None and old.rotation == 0 and scan.bbox.width > 0:
                # Render exactly the area the scan covers, lined up on the scan's own
                # pixel grid: unpasted areas come out pixel-for-pixel as they were,
                # which also keeps the re-compressed file small.
                w, h = scan.size
                sx, sy = w / scan.bbox.width, h / scan.bbox.height
                pix = old.get_pixmap(matrix=pymupdf.Matrix(sx, 0, 0, sy, -scan.bbox.x0 * sx, -scan.bbox.y0 * sy),
                                     clip=scan.bbox, alpha=False, colorspace=colourspace)
                if (pix.width, pix.height) == (w, h):
                    place = scan.bbox
            if place is None:   # rotated page (or odd layout): render the whole page
                if scan.size:   # same pixel size as the original scan
                    w, h = scan.size if old.rotation in (0, 180) else scan.size[::-1]
                    # (a hair under, so the size rounds to exactly w x h)
                    matrix = pymupdf.Matrix((w - 0.5) / old.rect.width, (h - 0.5) / old.rect.height)
                else:
                    matrix = pymupdf.Matrix(scan.scale, scan.scale)
                pix = old.get_pixmap(matrix=matrix, alpha=False, colorspace=colourspace)
            new = out.new_page(pno=idx, width=old.rect.width, height=old.rect.height)
            new.insert_image(place if place is not None else new.rect, stream=_tidy_jpeg(pix.tobytes("jpeg", jpg_quality=scan.quality), scan.density))
            if scan.colourspace:   # the original's colour setting (e.g. its ICC profile), not a new one
                out.xref_set_key(new.get_images(full=True)[0][0], "ColorSpace", scan.colourspace[1])
            out.delete_page(idx + 1)   # the old page, now just after the new one
        tmp = out_path + ".tmp"
        # garbage=3 also drops the images that are no longer used by any page.
        out.save(tmp, garbage=3, deflate=True)
        os.replace(tmp, out_path)
        return len(kept)
    finally:
        out.close()
        src.close()


def _render_clip(oid: int, page_no: int, rect: tuple[float, float, float, float], scale: float,
                 rows: tuple[tuple[float, float], ...] | None = None):
    """Render just `rect` (PDF points) of a page.

    With `rows` (y ranges in points, top to bottom, all inside `rect`) only those
    bands are kept, stacked one under the other: a chop with its whitespace squeezed out."""
    page = _worker_doc[page_no]
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=pymupdf.Rect(*rect), alpha=False)
    if not rows:
        return oid, scale, pix.width, pix.height, pix.stride, pix.samples
    samples, stride = pix.samples, pix.stride
    parts = []
    for y0, y1 in rows:   # row r of the pixmap is at y = (pix.y + r) / scale
        r0 = min(max(round(y0 * scale) - pix.y, 0), pix.height)
        r1 = min(max(round(y1 * scale) - pix.y, r0), pix.height)
        parts.append(samples[r0 * stride:r1 * stride])
    data = b"".join(parts)
    if not data:
        return oid, scale, pix.width, pix.height, stride, samples
    return oid, scale, pix.width, len(data) // stride, stride, data


def find_blank_rows(page, rect: tuple[float, float, float, float], tolerance: float,
                    edge: float = 0.0, scale: float = 2.0) -> list[tuple[float, float]]:
    """The y ranges (PDF points, within `rect`) of the runs of empty rows of pixels.

    A row is empty when no pixel in it is darker than `tolerance` (0 = only pure
    white counts, 0.5 = anything at least half white does). The fraction `edge`
    of the width at each side is ignored (e.g. a black border on a scan)."""
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=pymupdf.Rect(*rect),
                          colorspace=pymupdf.csGRAY, alpha=False)
    samples, stride, width = pix.samples, pix.stride, pix.width
    margin = min(round(width * edge), (width - 1) // 2)   # always leave at least one column
    threshold = 255 * (1 - tolerance)
    runs: list[tuple[float, float]] = []
    start = None
    for r in range(pix.height + 1):
        blank = r < pix.height and min(samples[r * stride + margin:r * stride + width - margin]) >= threshold
        if blank and start is None:
            start = r
        elif not blank and start is not None:
            y0 = max((pix.y + start) / scale, rect[1])
            y1 = min((pix.y + r) / scale, rect[3])
            if y1 > y0:
                runs.append((y0, y1))
            start = None
    return runs


# ---------------------------------------------------------------------------
# Chopping: copying a slice of one page onto another
# ---------------------------------------------------------------------------

class Placement(NamedTuple):
    """Content of `src_rect` on `src_page` pasted into `dst_rect` on `dst_page`.

    Rects are (x0, y0, x1, y1) in PDF points. The source is scaled to the
    destination page's width, keeping its aspect ratio."""
    src_page: int
    src_rect: tuple[float, float, float, float]   # in the page's own (unflipped) orientation
    dst_page: int
    dst_rect: tuple[float, float, float, float]
    src_flip: bool = False   # the source page was flipped 180 degrees: paste the piece turned over
    rotated: bool = False    # chopped with Shift+Enter: paste it turned 180 degrees (on top of any src_flip)

    @property
    def turned(self) -> bool:
        """Whether the piece is pasted upside down relative to the source page's own orientation."""
        return self.src_flip != self.rotated


def plan_chop(sizes: list[tuple[float, float]],
              src_start: tuple[int, float], src_end: tuple[int, float],
              dst_start: tuple[int, float], flip: bool = False,
              blank: list[tuple[float, float]] = (), squeeze: float = 0.0,
              rotate: bool = False) -> tuple[Placement, tuple[Placement, ...]] | None:
    """Work out how a source slice lands on the destination page.

    A slice always lies within one page: from `src_start` to `src_end` (page,
    fraction of its height). It is pasted full-width at `dst_start`, and
    anything that would run past the bottom of the destination page is cut off.

    With `flip` the source page is being shown (and chopped) upside down: the
    fractions are measured on that flipped view, the rect recorded is in the
    page's own orientation, and the piece is pasted turned over to be upright.

    `blank` lists runs of empty rows in the slice (points, as displayed); each is
    shortened by the fraction `squeeze` (taken out of its middle), so the piece
    is pasted as several strips laid end to end.

    With `rotate` the piece is pasted turned round 180 degrees: the bottom of
    the slice goes at the top, and if the piece doesn't all fit it is still the
    bottom of what's pasted (the top of the slice) that is cut off.

    Returns (the whole chop, its strips), or None if nothing would be pasted.
    The whole chop spans the source rows used and the destination area filled;
    the strips are empty unless whitespace was actually taken out.
    """
    (p, f0), (_, f1) = src_start, src_end
    sw, sh = sizes[p]
    y0, y1 = f0 * sh, f1 * sh
    d_page, d_frac = dst_start
    dw, dh = sizes[d_page]
    d_y = d_frac * dh
    s = dw / sw
    # The parts of the slice that are kept, top to bottom as displayed.
    kept: list[tuple[float, float]] = []
    y = y0
    if squeeze > 0:
        for a, b in sorted(blank):
            mid, half = (a + b) / 2, (b - a) * squeeze / 2
            a, b = max(mid - half, y), min(mid + half, y1)
            if b - a < 0.1:
                continue
            if a > y:
                kept.append((y, a))
            y = b
    if y1 > y:
        kept.append((y, y1))
    # Lay them end to end from dst_start, cut off at the bottom of the page.
    room = (dh - d_y) / s
    pieces: list[tuple[float, float, float]] = []   # (source top, source bottom, offset), in paste order
    used = 0.0
    for a, b in (reversed(kept) if rotate else kept):
        take = min(b - a, room - used)
        if take <= 0.01:
            break
        pieces.append((b - take, b, used) if rotate else (a, a + take, used))
        used += take
    if used <= 0.5:
        return None

    def placement(a: float, b: float, offset: float) -> Placement:
        # On a flipped page the rows shown at the top are the bottom ones in the
        # page's own orientation.
        own = (sh - b, sh - a) if flip else (a, b)
        return Placement(p, (0.0, own[0], sw, own[1]), d_page,
                         (0.0, d_y + offset * s, dw, d_y + (offset + b - a) * s), flip, rotate)

    whole = placement(min(pc[0] for pc in pieces), max(pc[1] for pc in pieces), 0.0)
    whole = whole._replace(dst_rect=(0.0, d_y, dw, d_y + used * s))
    strips = tuple(placement(*piece) for piece in pieces) if len(pieces) > 1 else ()
    return whole, strips


# Captions ("annotations"): text in a grey box just under a region of a destination page.
CAPTION_SIZE = 18          # font size, in PDF points
CAPTION_PAD = 6            # space round the text inside the box
CAPTION_LINE = 1.25        # line height, as a multiple of the font size
CAPTION_GREY = 0.82        # box colour (0 = black, 1 = white)


class Annotation(NamedTuple):
    id: int
    page: int
    rect: tuple[float, float, float, float]   # the grey box, as displayed, in PDF points
    text: str


def layout_caption(text: str, width_pt: float) -> tuple[list[str], float]:
    """Wrap a caption to a box `width_pt` wide: (lines, height of the box).

    Used by both the on-screen preview and the export, so they wrap the same.
    The export font (Helvetica) only covers Western European characters; anything
    else is shown as '?'."""
    avail = max(width_pt - 2 * CAPTION_PAD, CAPTION_SIZE)

    def length(piece: str) -> float:
        return pymupdf.get_text_length(piece, fontname="helv", fontsize=CAPTION_SIZE)

    lines: list[str] = []
    clean = text.strip().encode("cp1252", errors="replace").decode("cp1252")
    for paragraph in clean.splitlines() or [""]:
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        current = ""
        for word in words:
            trial = word if not current else f"{current} {word}"
            if length(trial) <= avail:
                current = trial
                continue
            if current:
                lines.append(current)
            while length(word) > avail and len(word) > 1:   # a word too long for a line is broken
                k = len(word)
                while k > 1 and length(word[:k]) > avail:
                    k -= 1
                lines.append(word[:k])
                word = word[k:]
            current = word
        lines.append(current)
    return lines, 2 * CAPTION_PAD + len(lines) * CAPTION_SIZE * CAPTION_LINE


def _draw_caption(page, rect: tuple[float, float, float, float], text: str) -> None:
    """Put a caption box on an export page. It is drawn on a small page of its own
    and placed like a pasted piece, so it comes out right on rotated pages too."""
    x0, y0, x1, y1 = rect
    width, height = x1 - x0, y1 - y0
    card = pymupdf.open()
    sheet = card.new_page(width=width, height=height)
    sheet.draw_rect(sheet.rect, color=None, fill=(CAPTION_GREY,) * 3)
    lines, _ = layout_caption(text, width)
    for i, line in enumerate(lines):
        line_width = pymupdf.get_text_length(line, fontname="helv", fontsize=CAPTION_SIZE)
        sheet.insert_text(
            (max(CAPTION_PAD, (width - line_width) / 2),
             CAPTION_PAD + i * CAPTION_SIZE * CAPTION_LINE + CAPTION_SIZE * 0.9),
            line, fontname="helv", fontsize=CAPTION_SIZE, color=(0, 0, 0))
    target = (pymupdf.Rect(*rect) * page.derotation_matrix).normalize()
    page.show_pdf_page(target, card, 0, rotate=page.rotation % 360, overlay=True)
    card.close()


class Chop(NamedTuple):
    id: int
    placement: Placement                  # the whole chop: source rows used, area filled
    strips: tuple[Placement, ...] = ()    # the pieces actually pasted, if whitespace was squeezed out

    def pieces(self) -> tuple[Placement, ...]:
        return self.strips or (self.placement,)


def _y_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    """Whether two full-width rects overlap vertically (touching is fine)."""
    return a[1] < b[3] - 0.5 and b[1] < a[3] - 0.5


class ClipOverlay:
    """A pasted piece on a destination page, rendered lazily from its source."""

    def __init__(self, oid: int, placement: Placement, strips: tuple[Placement, ...] = ()):
        self.oid = oid
        self.src_page = placement.src_page
        self.src_rect = placement.src_rect
        # With strips, only these source rows (page's own orientation, top to
        # bottom) are shown, stacked; turned over as a whole if flipped.
        self.rows = tuple(sorted((st.src_rect[1], st.src_rect[3]) for st in strips)) or None
        self.flip = placement.turned
        self.dst_page = placement.dst_page
        x0, y0, x1, y1 = placement.dst_rect
        self.dst = QRectF(x0, y0, x1 - x0, y1 - y0)
        self.pixmap: QPixmap | None = None
        self.scale = 0.0


# ---------------------------------------------------------------------------
# Scene item for one page
# ---------------------------------------------------------------------------

class PageItem(QGraphicsItem):
    """Draws a page's rendered image, or a placeholder until one arrives.

    A pixmap rendered for an older zoom level is drawn stretched to the
    current size, so resizing looks continuous while the sharp
    version is rendered in the background.
    """

    def __init__(self, index: int, width_pt: float, height_pt: float):
        super().__init__()
        self.index = index
        self.width_pt = width_pt
        self.height_pt = height_pt
        self.rect = QRectF()
        self.pixmap: QPixmap | None = None
        self.pixmap_scale = 0.0
        self.failed = False
        self.overlays: list[ClipOverlay] = []   # pasted pieces, drawn over the page
        self.hidden = False        # removed from the layout (zero size, never rendered)
        self.tint: QColor | None = None   # translucent overlay for discarded pages
        self.chopped: list[tuple[float, float]] = []   # chopped-out (y0, y1) in points
        self.flipped = False       # shown upside down (source side only)
        self.annotations: list[tuple[tuple, list[str]]] = []   # (box rect, wrapped lines) captions
        self.band_fn = None        # () -> (top, bottom) in scene y of the selected region, if any

    def set_display_scale(self, scale: float) -> None:
        self.prepareGeometryChange()
        self.rect = QRectF(0, 0, self.width_pt * scale, self.height_pt * scale)

    def scene_rect(self) -> QRectF:
        return self.rect.translated(self.pos())

    def set_pixmap(self, pixmap: QPixmap, scale: float) -> None:
        self.pixmap = pixmap
        self.pixmap_scale = scale
        self.update()

    def clear_pixmap(self) -> None:
        if self.pixmap is not None:
            self.pixmap = None
            self.pixmap_scale = 0.0
            self.update()

    def boundingRect(self) -> QRectF:
        # Slightly larger than the page so the 1px border is repainted cleanly.
        return self.rect.adjusted(-1, -1, 1, 1)

    @staticmethod
    def _draw_pixmap(painter: QPainter, target: QRectF, pixmap: QPixmap, turned: bool) -> None:
        """Draw a pixmap into `target`, upside down if `turned`."""
        if not turned:
            painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
            return
        painter.save()
        painter.translate(target.center())
        painter.rotate(180)
        painter.translate(-target.center())
        painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
        painter.restore()

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.fillRect(self.rect, QColor(255, 255, 255))
        if self.pixmap is not None:
            self._draw_pixmap(painter, self.rect, self.pixmap, self.flipped)
        else:
            painter.setPen(QColor(150, 150, 150))
            text = f"Page {self.index + 1}" + (" (render failed)" if self.failed else "")
            painter.drawText(self.rect, Qt.AlignmentFlag.AlignCenter, text)
        if self.overlays:
            k = self.rect.width() / self.width_pt   # screen px per point
            for ov in self.overlays:
                target = QRectF(ov.dst.x() * k, ov.dst.y() * k, ov.dst.width() * k, ov.dst.height() * k)
                if ov.pixmap is not None:
                    self._draw_pixmap(painter, target, ov.pixmap, ov.flip)
                else:
                    painter.fillRect(target, QColor(235, 235, 235))
                painter.fillRect(target, PASTE_TINT)   # preview shading only
        for (ax0, ay0, ax1, ay1), lines in self.annotations:
            k = self.rect.width() / self.width_pt
            box = QRectF(ax0 * k, ay0 * k, (ax1 - ax0) * k, (ay1 - ay0) * k)
            painter.fillRect(box, QColor.fromRgbF(CAPTION_GREY, CAPTION_GREY, CAPTION_GREY))
            font = QFont("Helvetica")
            font.setPixelSize(max(1, round(CAPTION_SIZE * k)))
            painter.setFont(font)
            painter.setPen(QColor(0, 0, 0))
            metrics = QFontMetricsF(font)
            for i, line in enumerate(lines):
                x = box.left() + max(CAPTION_PAD * k, (box.width() - metrics.horizontalAdvance(line)) / 2)
                y = box.top() + (CAPTION_PAD + i * CAPTION_SIZE * CAPTION_LINE + CAPTION_SIZE * 0.9) * k
                painter.drawText(QPointF(x, y), line)
        # The red shading is left off inside the selected region (when the view has
        # one), so the part being worked on is shown plainly.
        band = self.band_fn() if self.band_fn else None
        top = bottom = None
        if band:
            top, bottom = band[0] - self.pos().y(), band[1] - self.pos().y()

        def fill_red(r: QRectF) -> None:
            if top is None:
                painter.fillRect(r, RED_TINT)
                return
            if top > r.top():                      # the part above the region
                painter.fillRect(QRectF(r.left(), r.top(), r.width(), min(top, r.bottom()) - r.top()), RED_TINT)
            if bottom < r.bottom():                # the part below it
                start = max(bottom, r.top())
                painter.fillRect(QRectF(r.left(), start, r.width(), r.bottom() - start), RED_TINT)

        if self.tint is not None:
            if self.tint == RED_TINT:
                fill_red(self.rect)
            else:
                painter.fillRect(self.rect, self.tint)
        if self.chopped:
            # Green where something was chopped out, red for the remainder.
            k = self.rect.height() / self.height_pt
            w = self.rect.width()
            y = 0.0
            ranges = self.chopped
            if self.flipped:   # recorded in the page's own orientation
                ranges = [(self.height_pt - b, self.height_pt - a) for a, b in ranges]
            for a, b in sorted(ranges):
                a = max(a, y)
                if a > y:
                    fill_red(QRectF(0, y * k, w, (a - y) * k))
                if b > a:
                    painter.fillRect(QRectF(0, a * k, w, (b - a) * k), GREEN_TINT)
                    y = b
            if y < self.height_pt:
                fill_red(QRectF(0, y * k, w, (self.height_pt - y) * k))
        pen = QPen(QColor(0, 0, 0, 80))
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.drawRect(self.rect)


# ---------------------------------------------------------------------------
# Slice overlay, shared by the main views and the thumbnail columns
# ---------------------------------------------------------------------------

def paint_slice(widget: QWidget, y0: int, y1: int, dim_inside: bool,
                cut_y: int | None = None) -> None:
    """Dim the inside (or outside) of the band y0..y1 and draw its edge lines.

    Below `cut_y` (a page boundary) the band is darkened further: that part is
    ignored."""
    painter = QPainter(widget)
    w, h = widget.width(), widget.height()
    # The left (target) band is dimmed far less than the right (source) outside.
    dim = QColor(0, 0, 0, 35 if dim_inside else 110)
    if dim_inside:
        painter.fillRect(0, y0, w, y1 - y0, dim)
    else:
        painter.fillRect(0, 0, w, y0, dim)
        painter.fillRect(0, y1, w, h - y1, dim)
    if cut_y is not None and cut_y < y1:
        top = max(cut_y, y0)
        painter.fillRect(0, top, w, y1 - top, QColor(0, 0, 0, 150))
    pen = QPen(QColor(230, 40, 40))
    pen.setWidth(2)
    painter.setPen(pen)
    painter.drawLine(0, y0, w, y0)
    painter.drawLine(0, y1, w, y1)
    painter.end()


# ---------------------------------------------------------------------------
# One scrollable view of the document
# ---------------------------------------------------------------------------

class PdfView(QGraphicsView):
    """A vertically scrolling column of pages with lazy rendering.

    The scene is laid out in screen pixels, with each page scaled to fill
    the width of the view.
    """

    status_changed = Signal(str)
    view_changed = Signal()                # scrolled, resized or slice moved
    slice_height_changed = Signal(float)   # slice height as a fraction of the pane
    _render_done = Signal(object)   # (page_no, result or exception)
    _clip_done = Signal(object)     # (overlay id, result or exception)

    def __init__(self, page_sizes: list[tuple[float, float]],
                 pool: ProcessPoolExecutor, parent: QWidget | None = None,
                 slice_mode: str | None = None):
        super().__init__(parent)
        self.viewport().setMouseTracking(True)
        # Slice rulers: vertical positions as fractions of the pane height.
        # slice_mode: None = no rulers; "free" = both rulers draggable, outside
        # dimmed; "follow" = only the top moves (drag anywhere), the
        # height being set by another view through set_slice_height().
        self._slice_enabled = slice_mode is not None
        self._slice_follow = slice_mode == "follow"
        self._rulers = [1 / 3, 2 / 3]
        self._drag: int | None = None
        self.chop_allowed = True      # False while source and target are the same page
        self._hover_vy: int | None = None
        self._pan_y: int | None = None   # mouse y while middle-button panning
        self._drag_offset = 0         # ruler y minus mouse y at the start of a drag

        self._pool = pool
        self._sizes = page_sizes
        self._tops: list[float] = []  # scene y of each page's top edge
        self._pending: list[tuple[int, float]] = []
        self._in_flight: dict[int, float] = {}
        self._loaded: set[int] = set()
        self._overlays: dict[int, ClipOverlay] = {}   # by chop id
        self._clip_in_flight: dict[int, float] = {}

        scene = QGraphicsScene(self)
        scene.setItemIndexMethod(QGraphicsScene.ItemIndexMethod.NoIndex)
        self.setScene(scene)
        self._items = [PageItem(i, w, h) for i, (w, h) in enumerate(page_sizes)]
        if slice_mode == "free":   # the source side: no red inside the selected region
            for item in self._items:
                item.band_fn = self._slice_band_scene
        for item in self._items:
            scene.addItem(item)

        self.setBackgroundBrush(QColor(105, 105, 105))
        self.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        # Keeping the vertical scrollbar permanently visible stops the
        # viewport width (and so the fit-width layout) from oscillating.
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setFocusPolicy(Qt.FocusPolicy.WheelFocus)

        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.timeout.connect(self._update_renders)
        self._render_done.connect(self._on_render_done, Qt.ConnectionType.QueuedConnection)
        self._clip_done.connect(self._on_clip_done, Qt.ConnectionType.QueuedConnection)
        self.verticalScrollBar().valueChanged.connect(self._on_scrolled)
        self.horizontalScrollBar().valueChanged.connect(self._on_scrolled)

    # ----- layout ---------------------------------------------------------

    def _relayout(self, anchor_vpos: QPoint | None = None, anchor=None) -> None:
        """Size and stack the pages for the current width.

        The document point under `anchor_vpos` (a viewport position) stays
        put, so resizing doesn't lose your place. Alternatively pass an
        `anchor` captured earlier with `_capture_anchor`.
        """
        viewport_w = self.viewport().width()
        if viewport_w <= 2 * MARGIN:
            return
        if anchor is None and anchor_vpos is not None:
            anchor = self._capture_anchor(anchor_vpos)

        avail_w = viewport_w - 2 * MARGIN

        y = float(MARGIN)
        tops = [0.0] * len(self._items)
        for n, item in enumerate(self._items):
            if item.hidden:
                continue
            item.set_display_scale(avail_w / item.width_pt)   # each page fills the width
            item.setPos(-item.rect.width() / 2, y)   # centred on x = 0
            tops[n] = y
            y += item.rect.height() + PAGE_GAP
        # A hidden page has no size and takes the position of the next visible
        # one, which keeps `tops` sorted for page lookups.
        next_top = y
        for n in range(len(self._items) - 1, -1, -1):
            item = self._items[n]
            if item.hidden:
                item.set_display_scale(0.0)
                item.setPos(0, next_top)
                tops[n] = next_top
            else:
                next_top = tops[n]
        self._tops = tops

        scene_w = float(viewport_w)
        self.setSceneRect(-scene_w / 2, 0, scene_w, max(y - PAGE_GAP + MARGIN, float(MARGIN)))

        if anchor is not None:
            self._restore_anchor(anchor)
        self.viewport().update()
        self._schedule_render(debounce=True)
        self._emit_status()

    def _page_at_scene_y(self, y: float) -> int:
        """The (visible) page at scene y; the nearest one if y is in a gap."""
        i = min(max(0, bisect.bisect_right(self._tops, y) - 1), len(self._items) - 1)
        if self._items[i].hidden:   # only possible after the last visible page
            visible = [n for n, item in enumerate(self._items) if not item.hidden]
            if visible:
                i = max((n for n in visible if n < i), default=visible[0])
        return i

    def set_hidden(self, pages: set[int]) -> None:
        """Remove the given pages from the view; the rest close up.

        What's on screen stays put: the first page in view that survives keeps
        its place, so removing pages (even ones in view) doesn't make the view jump."""
        anchor = None
        if self._tops:
            view_top = self.mapToScene(0, 0).y()
            view_bottom = self.mapToScene(0, self.viewport().height()).y()
            for i, item in enumerate(self._items):
                if i in pages or item.hidden:
                    continue
                r = item.scene_rect()
                if r.bottom() < view_top:
                    continue
                if r.top() > view_bottom:
                    break
                y = max(r.top(), view_top)
                anchor = self._capture_anchor(QPoint(0, self.mapFromScene(0, y).y()))
                break
        for i, item in enumerate(self._items):
            item.hidden = i in pages
            item.setVisible(not item.hidden)
        self._relayout(anchor_vpos=QPoint(0, 0) if anchor is None else None, anchor=anchor)
        self.viewport().update()

    def _has_visible(self) -> bool:
        """Whether any page is shown (they can all be hidden, e.g. all discarded)."""
        return any(not item.hidden for item in self._items)

    def set_annotations(self, annotations: list[Annotation]) -> None:
        """Show these captions on their pages."""
        for item in self._items:
            item.annotations = []
        for a in annotations:
            item = self._items[a.page]
            item.annotations.append((a.rect, layout_caption(a.text, item.width_pt)[0]))
        for item in self._items:
            item.update()

    def set_flipped(self, pages: set[int]) -> None:
        """Show these pages upside down."""
        for i, item in enumerate(self._items):
            item.flipped = i in pages
            item.update()

    def shade_pages(self, red: set[int], chopped: dict[int, list[tuple[float, float]]]) -> None:
        """Tint excluded pages: red = discarded, green/red = chopped from."""
        for i, item in enumerate(self._items):
            item.tint = RED_TINT if i in red else None
            item.chopped = chopped.get(i, [])
            item.update()

    def scroll_state(self) -> dict | None:
        """Where the view is scrolled to, independent of window size: the page at
        the top of the view and how far down it the top edge is (a fraction of
        the page height), plus the first and last pages in view."""
        if not self._tops or not self._has_visible():
            return None
        y = self.mapToScene(0, 0).y()
        page = self._page_at_scene_y(y)
        first, last = self._page_range(0)
        return {"top_page": page,
                "top_offset": round((y - self._tops[page]) / self._items[page].rect.height(), 5),
                "first_visible_page": first, "last_visible_page": last}

    def restore_scroll_state(self, state: dict) -> None:
        page = min(max(int(state["top_page"]), 0), len(self._items) - 1)
        y = self._tops[page] + float(state["top_offset"]) * self._items[page].rect.height()
        vbar = self.verticalScrollBar()
        vbar.setValue(vbar.value() + round(y - self.mapToScene(0, 0).y()))

    def scroll_lines(self, lines: float) -> None:
        """Scroll by a number of text-line-sized steps (about 40 PDF points each),
        so panes showing the pages at different sizes move the same amount of page."""
        if not self._tops:
            return
        centre = self.mapToScene(self.viewport().rect().center()).y()
        item = self._items[self._page_at_scene_y(centre)]
        k = item.rect.width() / item.width_pt   # screen px per PDF point here
        vbar = self.verticalScrollBar()
        vbar.setValue(vbar.value() + round(lines * 40 * k))

    def scroll_pages(self, step: int) -> None:
        """Scroll `step` visible pages down (or up, if negative), so the page
        landed on has its top at the top of the view, as scroll_to_page leaves
        it. From partway down a page, one step up is that page's own top. It
        stops at the first or last page if there aren't that many."""
        if step == 0 or not self._tops or not self._has_visible():
            return
        view_top = self.mapToScene(0, 0).y()
        # Where each visible page's top would put the view's top.
        targets = [(self._tops[n] - MARGIN, n) for n, item in enumerate(self._items)
                   if not item.hidden]
        if step > 0:
            ahead = [n for t, n in targets if t > view_top + 0.5]
        else:
            ahead = [n for t, n in reversed(targets) if t < view_top - 0.5]
        if ahead:
            self.scroll_to_page(ahead[min(abs(step), len(ahead)) - 1])

    def top_page(self) -> int | None:
        """The page at the top of the view (ignoring the margin above a page
        whose top is at the top of the view), or None if nothing is shown."""
        if not self._tops or not self._has_visible():
            return None
        return self._page_at_scene_y(self.mapToScene(0, 0).y() + MARGIN + 1)

    def scroll_to_page(self, page: int) -> None:
        """Scroll so the top of `page` is at the top of the view."""
        if not self._tops:
            return
        vbar = self.verticalScrollBar()
        vbar.setValue(vbar.value() + round(self._tops[page] - MARGIN - self.mapToScene(0, 0).y()))

    # ----- slice rulers ---------------------------------------------------
    #
    # The rulers are fixed to the pane (stored as fractions of its height),
    # not to the document: scrolling moves the document underneath them, and
    # the slice is whatever lies between them.

    def _ruler_viewport_y(self, k: int) -> int:
        return round(self._rulers[k] * self.viewport().height())

    def _ruler_at(self, vy: int) -> int | None:
        if not self._rulers:
            return None
        y0, y1 = self._ruler_viewport_y(0), self._ruler_viewport_y(1)
        if self._slice_follow:
            return 0   # a drag anywhere in the pane moves the slice
        # The lines themselves, or anywhere in the dimmed region beyond them.
        if vy <= y0 + RULER_GRAB_PX and (vy <= y0 or abs(vy - y0) <= abs(vy - y1)):
            return 0
        if vy >= y1 - RULER_GRAB_PX:
            return 1
        return 2   # inside the slice: moves both rulers together

    def _drag_to(self, vy: int) -> None:
        """Move the dragged ruler so it stays the same distance from the mouse."""
        h = max(1, self.viewport().height())
        if self._slice_follow or self._drag == 2:
            height = self._rulers[1] - self._rulers[0]
            top = min(max((vy + self._drag_offset) / h, 0.0), 1.0 - height)
            self._rulers = [top, top + height]
            self.viewport().update()
            self._emit_status()
            return
        self._rulers[self._drag] = min(max((vy + self._drag_offset) / h, 0.0), 1.0)
        # Dragging one ruler past the other swaps their roles.
        if self._rulers[0] > self._rulers[1]:
            self._rulers.reverse()
            self._drag = 1 - self._drag
        self.viewport().update()
        self._emit_status()
        self.slice_height_changed.emit(self._rulers[1] - self._rulers[0])

    def set_slice_height(self, height: float) -> None:
        """Follow-mode views: keep the top ruler, set the distance to the bottom."""
        if not self._slice_follow:
            return
        height = min(max(height, 0.0), 1.0)
        top = min(self._rulers[0], 1.0 - height)
        self._rulers = [top, top + height]
        self.viewport().update()
        self._emit_status()

    def move_slice_top(self, page: int, frac: float) -> None:
        """Move the slice so its top is at `frac` of the way down `page` (or a
        hair below it). The ruler moves; the document only scrolls if the slice
        would otherwise run off the bottom of the pane."""
        if not (self._slice_enabled and self._tops):
            return
        vh = max(1, self.viewport().height())
        height = self._rulers[1] - self._rulers[0]
        y = self._tops[page] + frac * self._items[page].rect.height()   # scene y
        # (Rounded down the pane, never up, so the top doesn't land on what's above.)
        vy = math.ceil(y - self.mapToScene(0, 0).y() - 1e-6)
        lowest = math.floor((1.0 - height) * vh)
        if vy > lowest or vy < 0:
            bar = self.verticalScrollBar()
            bar.setValue(bar.value() + (vy - lowest if vy > lowest else vy))
            vy = math.ceil(y - self.mapToScene(0, 0).y() - 1e-6)
        vy = min(max(vy, 0), lowest)
        self._rulers = [vy / vh, vy / vh + height]
        self.viewport().update()
        self._emit_status()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self._pan_y = event.position().toPoint().y()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if self._slice_enabled and event.button() == Qt.MouseButton.LeftButton:
            vy = event.position().toPoint().y()
            k = self._ruler_at(vy)
            if k is not None:
                self._drag = k
                self._drag_offset = self._ruler_viewport_y(min(k, 1) if k < 2 else 0) - vy
                self._drag_to(vy)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._pan_y is not None:
            # Right-button drag scrolls: the document follows the mouse.
            y = event.position().toPoint().y()
            bar = self.verticalScrollBar()
            bar.setValue(bar.value() - (y - self._pan_y))
            self._pan_y = y
            event.accept()
            return
        if self._drag is not None:
            self._drag_to(event.position().toPoint().y())
            event.accept()
            return
        if self._slice_enabled:
            self._hover_vy = event.position().toPoint().y()
            self._update_cursor()
        super().mouseMoveEvent(event)

    def _update_cursor(self) -> None:
        if self._hover_vy is None or self._drag is not None:
            return
        k = self._ruler_at(self._hover_vy)
        if k is None:
            cursor = Qt.CursorShape.ArrowCursor
        elif k == 2 and not self._slice_follow and not self.chop_allowed:
            cursor = Qt.CursorShape.ForbiddenCursor   # chopping isn't allowed here
        elif k == 2 or self._slice_follow:
            cursor = Qt.CursorShape.OpenHandCursor
        else:
            cursor = Qt.CursorShape.SplitVCursor
        self.viewport().setCursor(cursor)

    def set_chop_allowed(self, allowed: bool) -> None:
        if allowed != self.chop_allowed:
            self.chop_allowed = allowed
            self._update_cursor()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.RightButton and self._pan_y is not None:
            self._pan_y = None
            self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
            self._update_cursor()
            event.accept()
            return
        if self._drag is not None:
            self._drag = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self._slice_enabled:
            return
        paint_slice(self.viewport(), self._ruler_viewport_y(0), self._ruler_viewport_y(1),
                    dim_inside=self._slice_follow, cut_y=self._slice_cut_vy())

    def _slice_top_page(self) -> tuple[int, float] | None:
        """(page, scene y of its bottom) for the page the slice starts on.

        A slice never spans pages. If the top ruler is in the gap between two
        pages, the slice starts on the next page."""
        if not (self._slice_enabled and self._tops):
            return None
        y = self.mapToScene(0, self._ruler_viewport_y(0)).y()
        i = self._page_at_scene_y(y)
        if self._items[i].hidden:   # every page is hidden
            return None
        if y >= self._tops[i] + self._items[i].rect.height():
            # In the gap below this page: the slice starts on the next visible one.
            nxt = next((n for n in range(i + 1, len(self._items)) if not self._items[n].hidden), None)
            if nxt is not None:
                i = nxt
        return i, self._tops[i] + self._items[i].rect.height()

    def _slice_band_scene(self) -> tuple[float, float] | None:
        """The selected region's top and bottom, as scene y: from the top ruler
        down to the bottom ruler or the end of the page, whichever comes first."""
        cut = self._slice_cut_vy()
        if cut is None:
            return None
        bottom = min(self._ruler_viewport_y(1), cut)
        return self.mapToScene(0, self._ruler_viewport_y(0)).y(), self.mapToScene(0, bottom).y()

    def _slice_cut_vy(self) -> int | None:
        """Viewport y of the page boundary below which the slice is ignored."""
        top = self._slice_top_page()
        if top is None:
            return None
        return self.mapFromScene(0, top[1]).y()

    def _slice_edges(self) -> tuple[tuple[int, float], tuple[int, float]] | None:
        """The slice as ((page, fraction), (page, fraction)), 0-based pages.

        Both ends are on the same page: the slice stops at the bottom of the
        page it starts on."""
        top = self._slice_top_page()
        if top is None:
            return None
        i, bottom = top
        h = self._items[i].rect.height()
        y0 = self.mapToScene(0, self._ruler_viewport_y(0)).y()
        y1 = self.mapToScene(0, self._ruler_viewport_y(1)).y()
        f0 = min(max((y0 - self._tops[i]) / h, 0.0), 1.0)
        f1 = min(max((y1 - self._tops[i]) / h, 0.0), 1.0)
        return (i, f0), (i, max(f0, f1))

    def slice_range(self) -> tuple[tuple[int, float], tuple[int, float]] | None:
        """The document slice currently between the rulers (see `_slice_edges`)."""
        return self._slice_edges()

    def _capture_anchor(self, vpos: QPoint):
        if not self._tops:
            return None
        sp = self.mapToScene(vpos)
        i = self._page_at_scene_y(sp.y())
        r = self._items[i].scene_rect()
        if r.width() <= 0 or r.height() <= 0:   # nothing to anchor to (every page hidden)
            return None
        return i, (sp.x() - r.left()) / r.width(), (sp.y() - r.top()) / r.height(), vpos

    def _restore_anchor(self, anchor) -> None:
        i, fx, fy, vpos = anchor
        r = self._items[i].scene_rect()
        target = QPointF(r.left() + fx * r.width(), r.top() + fy * r.height())
        current = self.mapToScene(vpos)
        hbar, vbar = self.horizontalScrollBar(), self.verticalScrollBar()
        hbar.setValue(hbar.value() + round(target.x() - current.x()))
        vbar.setValue(vbar.value() + round(target.y() - current.y()))

    def wheelEvent(self, event) -> None:
        # Manual zooming is disabled: swallow Ctrl + wheel (and pinch, which
        # some platforms report as Ctrl + wheel) instead of scrolling.
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            event.accept()
        else:
            super().wheelEvent(event)

    # ----- events ---------------------------------------------------------

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._relayout(anchor_vpos=QPoint(0, 0))

    def _on_scrolled(self, _value: int) -> None:
        # Scrolling blits the old viewport contents, which drags the rulers
        # along with it; repaint everything so they snap back into place.
        if self._slice_enabled:
            self.viewport().update()
        self._schedule_render(debounce=False)
        self._emit_status()

    def _emit_status(self) -> None:
        if not self._tops:
            return
        self.view_changed.emit()
        centre = self.mapToScene(self.viewport().rect().center())
        page = self._page_at_scene_y(centre.y()) + 1
        text = f"Page {page} of {len(self._items)}"
        self.status_changed.emit(text)

    # ----- lazy rendering -------------------------------------------------

    def _schedule_render(self, debounce: bool) -> None:
        if debounce:
            self._render_timer.start(150)       # restart: wait for resizing/zooming to settle
        elif not self._render_timer.isActive():
            self._render_timer.start(40)        # throttle: keep up while scrolling

    def _page_range(self, extra_screens: float) -> tuple[int, int]:
        visible = self.mapToScene(self.viewport().rect()).boundingRect()
        pad = visible.height() * extra_screens
        return (self._page_at_scene_y(visible.top() - pad),
                self._page_at_scene_y(visible.bottom() + pad))

    def _target_scale(self, i: int) -> float:
        """Render scale (device px per point) for page i at the current zoom."""
        w, h = self._sizes[i]
        scale = self._items[i].rect.width() / w * self.devicePixelRatioF()
        scale = min(scale, math.sqrt(MAX_RENDER_PIXELS / (w * h)))
        return round(scale, 4)

    def _update_renders(self) -> None:
        if not self._tops:
            return
        vis_first, vis_last = self._page_range(0)
        near_first, near_last = self._page_range(PREFETCH_SCREENS)
        keep_first, keep_last = self._page_range(KEEP_SCREENS)

        # Free memory held by pages that have scrolled well out of view.
        for i in list(self._loaded):
            if not keep_first <= i <= keep_last:
                self._items[i].clear_pixmap()
                self._loaded.discard(i)

        # Visible pages first, then the ones just below, then just above.
        order = (list(range(vis_first, vis_last + 1))
                 + list(range(vis_last + 1, near_last + 1))
                 + list(range(vis_first - 1, near_first - 1, -1)))
        self._pending = []
        for i in order:
            item = self._items[i]
            scale = self._target_scale(i)
            if item.hidden or item.failed or item.pixmap_scale == scale or self._in_flight.get(i) == scale:
                continue
            self._pending.append((i, scale))
        self._submit_more()
        self._update_clips()

    # ----- pasted pieces --------------------------------------------------

    def add_overlay(self, placement: Placement, oid: int, strips: tuple[Placement, ...] = ()) -> None:
        ov = ClipOverlay(oid, placement, strips)
        self._overlays[oid] = ov
        self._items[ov.dst_page].overlays.append(ov)
        self._items[ov.dst_page].update()
        self._schedule_render(debounce=False)

    def remove_overlay(self, oid: int) -> None:
        ov = self._overlays.pop(oid, None)
        if ov is not None:
            self._items[ov.dst_page].overlays.remove(ov)
            self._items[ov.dst_page].update()

    def _clip_scale(self, ov: ClipOverlay) -> float:
        sw = self._sizes[ov.src_page][0]
        x0, y0, x1, y1 = ov.src_rect
        scale = self._items[ov.dst_page].rect.width() / sw * self.devicePixelRatioF()
        if scale > 0:
            scale = min(scale, math.sqrt(MAX_RENDER_PIXELS / ((x1 - x0) * (y1 - y0))))
        return round(scale, 4)

    def _update_clips(self) -> None:
        near_first, near_last = self._page_range(PREFETCH_SCREENS)
        for ov in list(self._overlays.values()):
            if len(self._clip_in_flight) >= MAX_IN_FLIGHT_PER_VIEW:
                break
            if (ov.oid in self._clip_in_flight or self._items[ov.dst_page].hidden
                    or not near_first <= ov.dst_page <= near_last):
                continue
            scale = self._clip_scale(ov)
            if scale <= 0 or scale == ov.scale:
                continue
            try:
                future = self._pool.submit(_render_clip, ov.oid, ov.src_page, ov.src_rect, scale, ov.rows)
            except RuntimeError:          # pool already shut down (window closing)
                return
            self._clip_in_flight[ov.oid] = scale
            future.add_done_callback(lambda f, oid=ov.oid: self._clip_future_done(oid, f))

    def _clip_future_done(self, oid: int, future: Future) -> None:
        if future.cancelled():
            return
        try:
            result = future.result()
        except Exception as exc:
            result = exc
        try:
            self._clip_done.emit((oid, result))
        except RuntimeError:
            pass

    def _on_clip_done(self, payload) -> None:
        oid, result = payload
        self._clip_in_flight.pop(oid, None)
        ov = self._overlays.get(oid)
        if ov is None:   # undone while rendering
            self._update_clips()
            return
        if isinstance(result, Exception):
            ov.scale = float("inf")   # don't retry
            print(f"Pasted piece {oid}: render failed: {result!r}", file=sys.stderr)
        else:
            _, scale, width, height, stride, samples = result
            image = QImage(samples, width, height, stride, QImage.Format.Format_RGB888)
            ov.pixmap, ov.scale = QPixmap.fromImage(image), scale
            self._items[ov.dst_page].update()
        self._update_clips()

    def _submit_more(self) -> None:
        while self._pending and len(self._in_flight) < MAX_IN_FLIGHT_PER_VIEW:
            i, scale = self._pending.pop(0)
            if i in self._in_flight:
                continue   # an older request is still running; re-queued when it returns
            try:
                future = self._pool.submit(_render_page, i, scale)
            except RuntimeError:          # pool already shut down (window closing)
                self._pending.clear()
                return
            self._in_flight[i] = scale
            future.add_done_callback(lambda f, i=i: self._future_done(i, f))

    def _future_done(self, page_no: int, future: Future) -> None:
        # Runs on an executor thread: hand the result to the GUI thread.
        if future.cancelled():
            return
        try:
            result = future.result()
        except Exception as exc:  # worker raised, or the pool broke
            result = exc
        try:
            self._render_done.emit((page_no, result))
        except RuntimeError:
            pass   # view already destroyed during shutdown

    def _on_render_done(self, payload) -> None:
        page_no, result = payload
        self._in_flight.pop(page_no, None)
        item = self._items[page_no]
        if isinstance(result, Exception):
            item.failed = True
            item.update()
            print(f"Page {page_no + 1}: render failed: {result!r}", file=sys.stderr)
        else:
            scale, width, height, stride, samples = result
            if scale == self._target_scale(page_no):
                image = QImage(samples, width, height, stride, QImage.Format.Format_RGB888)
                item.set_pixmap(QPixmap.fromImage(image), scale)
                self._loaded.add(page_no)
            else:
                self._schedule_render(debounce=False)   # zoom changed meanwhile
        self._submit_more()


# ---------------------------------------------------------------------------
# Thumbnail column
# ---------------------------------------------------------------------------

class ThumbView(PdfView):
    """A narrow column of page thumbnails that tracks another PdfView.

    THUMBS_VISIBLE pages fit the column's height. It scrolls so that the
    document point at the centre of the source view sits at the same height
    as it does in the source, and shows that view's slice the same way.
    It can't be scrolled directly: the wheel is passed on to the source.

    Pages can be excluded (see set_excluded). In "hide" mode excluded pages
    are removed from the column; in "shade" mode they stay, tinted red, and
    In both modes a left click asks for the page to be shown in the main view.
    """

    page_jump = Signal(int)     # left click: show this page in the main view
    column_resized = Signal()   # the column's size changed (it adapts to the window height)

    def __init__(self, page_sizes: list[tuple[float, float]],
                 pool: ProcessPoolExecutor, source: PdfView, mode: str):
        super().__init__(page_sizes, pool)
        self._source = source
        self._mode = mode                      # "hide" or "shade"
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedWidth(THUMB_COLUMN_WIDTH)
        self.setFrameShape(QFrame.Shape.NoFrame)
        # The column is as wide as a typical (median-shaped) page thumbnail
        # at the current height, so it grows with the window.
        aspects = sorted(w / h for w, h in page_sizes)
        self._aspect = aspects[len(aspects) // 2]
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        source.view_changed.connect(self.sync)

    def _relayout(self, anchor_vpos: QPoint | None = None) -> None:
        viewport_w, viewport_h = self.viewport().width(), self.viewport().height()
        if viewport_w <= 2 * THUMB_MARGIN or viewport_h <= 0:
            return
        slot_h = viewport_h / THUMBS_VISIBLE
        avail_h = slot_h - 2 * THUMB_MARGIN
        wanted_w = round(self._aspect * avail_h) + 2 * THUMB_MARGIN
        if wanted_w != viewport_w:
            self.setFixedWidth(wanted_w)   # may trigger another relayout at the new width
            viewport_w = wanted_w
        avail_w = viewport_w - 2 * THUMB_MARGIN
        tops = [0.0] * len(self._items)
        slot = 0
        for n, item in enumerate(self._items):
            if item.hidden:
                continue
            item.set_display_scale(min(avail_w / item.width_pt, avail_h / item.height_pt))
            y = slot * slot_h + (slot_h - item.rect.height()) / 2   # centred in its slot
            item.setPos(-item.rect.width() / 2, y)
            tops[n] = y
            slot += 1
        # A hidden page takes the position of the next visible one (it has no
        # height), which keeps `tops` sorted for page lookups.
        next_top = slot * slot_h
        for n in range(len(self._items) - 1, -1, -1):
            if self._items[n].hidden:
                self._items[n].set_display_scale(0.0)
                self._items[n].setPos(0, next_top)
                tops[n] = next_top
            else:
                next_top = tops[n]
        self._tops = tops
        self.setSceneRect(-viewport_w / 2, 0, float(viewport_w), slot * slot_h)
        self.sync()
        self.viewport().update()
        self._schedule_render(debounce=True)

    def _emit_status(self) -> None:
        pass

    def set_excluded(self, red: set[int], chopped: dict[int, list[tuple[float, float]]],
                     pasted: set[int]) -> None:
        """Hide pages (left column: discarded and chopped ones; right column:
        ones pasted onto) and, in "shade" mode, tint the discarded/chopped ones."""
        for i, item in enumerate(self._items):
            if self._mode == "hide":
                item.hidden = i in red or i in chopped
            else:
                item.hidden = i in pasted
                item.tint = RED_TINT if i in red else None
                item.chopped = chopped.get(i, [])
            item.setVisible(not item.hidden)
            item.update()
        self._relayout()
        self.viewport().update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.column_resized.emit()

    def _page_at_viewport_y(self, vy: int) -> int | None:
        """The page whose slot contains viewport y (hidden pages have none)."""
        slot_h = self.viewport().height() / THUMBS_VISIBLE
        k = int(self.mapToScene(0, vy).y() // slot_h)
        visible = [i for i, item in enumerate(self._items) if not item.hidden]
        return visible[k] if 0 <= k < len(visible) else None

    def mousePressEvent(self, event) -> None:
        page = self._page_at_viewport_y(event.position().toPoint().y())
        if page is not None:
            if event.button() == Qt.MouseButton.LeftButton:
                self.page_jump.emit(page)
        event.accept()

    def _doc_point(self, source_scene_y: float) -> tuple[int, float]:
        src = self._source
        y = min(max(source_scene_y, src._tops[0]), src._tops[-1] + src._items[-1].rect.height())
        i = src._page_at_scene_y(y)
        return i, min(max((y - src._tops[i]) / src._items[i].rect.height(), 0.0), 1.0)

    def sync(self) -> None:
        src = self._source
        if not (self._tops and src._tops and src._slice_enabled and src._has_visible()):
            return
        # Track the document point at the centre of the source view, not the
        # slice: dragging the rulers must not scroll the thumbnails, and
        # scrolling the document moves them in proportion to their scale.
        centre_frac = 0.5
        i, frac = self._doc_point(src.mapToScene(0, round(centre_frac * src.viewport().height())).y())
        vpos = QPoint(0, round(centre_frac * self.viewport().height()))
        self._restore_anchor((i, 0.5, frac, vpos))
        self.viewport().update()

    def wheelEvent(self, event) -> None:
        QApplication.sendEvent(self._source.viewport(), event)

    def paintEvent(self, event) -> None:
        QGraphicsView.paintEvent(self, event)
        edges = self._source._slice_edges()
        if not (edges and self._tops):
            return
        ys = []
        for page, frac in edges:
            item = self._items[page]
            ys.append(self.mapFromScene(0, self._tops[page] + frac * item.rect.height()).y())
        paint_slice(self.viewport(), ys[0], ys[1], dim_inside=self._source._slice_follow)


# ---------------------------------------------------------------------------
# Panes and the open document
# ---------------------------------------------------------------------------

class Pane(QWidget):
    """A PdfView with a small status line above it."""

    def __init__(self, title: str, view: PdfView, status: bool = True):
        super().__init__()
        self.view = view
        label = QLabel(title or " ")   # a blank title keeps the row's height, so columns line up
        label.setStyleSheet("padding: 4px 8px;")
        # The text's length must never influence the column's width.
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        if status:
            view.status_changed.connect(lambda text: label.setText(f"{title}  ·  {text}"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(label)
        layout.addWidget(view, stretch=1)


class DocumentWidget(QWidget):
    """Everything for one open PDF: the four columns, its render processes and
    its saved state."""

    state_changed = Signal()   # what the toolbar's Chop / Discard / Undo can do has changed

    def __init__(self, pdf_path: str, page_sizes: list[tuple[float, float]]):
        super().__init__()

        # "spawn" on every platform: forking a process that has Qt loaded
        # is unsafe, and spawn is already the default on Windows and macOS.
        self._pool = ProcessPoolExecutor(
            max_workers=RENDER_WORKERS,
            mp_context=multiprocessing.get_context("spawn"),
            initializer=_init_worker,
            initargs=(pdf_path,),
        )

        self.left_view = PdfView(page_sizes, self._pool, slice_mode="follow")
        self.right_view = PdfView(page_sizes, self._pool, slice_mode="free")

        # The left slice always has the same height as the right one.
        self.right_view.slice_height_changed.connect(self.left_view.set_slice_height)
        self.left_view.set_slice_height(self.right_view._rulers[1] - self.right_view._rulers[0])

        # Thumbnail columns on the far left and far right, one per main view.
        self.left_thumbs = ThumbView(page_sizes, self._pool, self.left_view, "hide")
        self.right_thumbs = ThumbView(page_sizes, self._pool, self.right_view, "shade")

        # Excluded pages, tinted on the right and hidden from the left
        # thumbnails. Red: discarded whole (clicked on the right thumbnails).
        # Chopped: pages chopped from, with the (y0, y1) ranges taken, in points.
        # A chopped page can't also be red.
        self.red: set[int] = set()
        self.flipped: set[int] = set()   # source pages shown (and chopped) upside down
        self.annotations: list[Annotation] = []   # captions under regions of destination pages
        self._next_annotation_id = 0
        self.chopped: dict[int, list[tuple[float, float]]] = {}
        self._page_sizes = page_sizes
        self.chops: list[Chop] = []   # every chop made, for export
        self._next_chop_id = 0
        # Undo history, newest last. Entries: ("chop", chop, source_was_red),
        # ("red", page, was_red) and ("edit", chops_before, red_before,
        # chops_after, red_after).
        # Not saved with the state.
        self._history: list[tuple] = []
        self._redo: list[tuple] = []   # undone entries; cleared by any new action
        self._can_chop = False
        self._src_doc = None  # the PDF, opened here when a chop needs its whitespace scanned
        self._flight = None   # (flying picture, animation) while a chop is in flight
        self._frozen = False  # input is swallowed while the piece is flying
        self.right_view.view_changed.connect(self._update_chop_allowed)
        self.left_view.view_changed.connect(self._update_chop_allowed)
        self.left_thumbs.page_jump.connect(self.left_view.scroll_to_page)
        self.right_thumbs.page_jump.connect(self.right_view.scroll_to_page)

        # Up / Down scroll the destination and source together.
        for key, lines in ((Qt.Key.Key_Up, -1), (Qt.Key.Key_Down, 1)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(
                lambda lines=lines: [v.scroll_lines(lines) for v in (self.left_view, self.right_view)])

        # PageUp / PageDown step the pane under the mouse (or its thumbnails) a
        # whole page, leaving the page's top at the top of the view. With Shift
        # they step script_length pages (set from the toolbar), e.g. from one
        # script's first page to the next one's.
        self.script_length = 1
        self.script_length_saved = False   # whether the saved file had one
        shift = Qt.KeyboardModifier.ShiftModifier
        for key, step in ((Qt.Key.Key_PageUp, lambda: -1), (Qt.Key.Key_PageDown, lambda: 1),
                          (shift | Qt.Key.Key_PageUp, lambda: -self.script_length),
                          (shift | Qt.Key.Key_PageDown, lambda: self.script_length)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(
                lambda step=step: (view := self._view_under_mouse()) is not None
                and view.scroll_pages(step()))

        # Home brings the destination to the source's page; End the other way.
        for key, src, dst in ((Qt.Key.Key_Home, self.right_view, self.left_view),
                              (Qt.Key.Key_End, self.left_view, self.right_view)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(
                lambda src=src, dst=dst: (page := src.top_page()) is not None
                and dst.scroll_to_page(page))

        # The destination and source columns are always the same width (there is
        # deliberately no draggable divider between them).
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(Pane("", self.left_thumbs, status=False))
        row.addWidget(Pane("Destination", self.left_view), stretch=1)
        row.addWidget(Pane("Source", self.right_view), stretch=1)
        row.addWidget(Pane("", self.right_thumbs, status=False))
        self._row = row
        self.left_thumbs.column_resized.connect(self._balance_columns)
        self.right_thumbs.column_resized.connect(self._balance_columns)

        # State is saved next to the PDF (exam.pdf -> exam [CHOPPING IN PROGRESS].json) after every
        # change, and picked up again the next time the PDF is opened.
        self.pdf_path = pdf_path
        self._view_restored = False
        self._saved_view: dict = {}   # scroll positions from the saved file
        pdf = Path(pdf_path)
        self._state_path = pdf.with_name(f"{pdf.stem} [CHOPPING IN PROGRESS].json")
        self._legacy_state_path = pdf.with_suffix(".json")   # the earlier naming
        self._pdf_name = Path(pdf_path).name
        self._load_state()

    def jump_scripts(self, scripts: int) -> None:
        """Scroll both panes `scripts` whole scripts down (or up, if negative)."""
        for view in (self.left_view, self.right_view):
            view.scroll_pages(scripts * self.script_length)

    def set_script_length(self, pages: int) -> None:
        """Set the script length (from the toolbar) and save it with the state."""
        if pages != self.script_length:
            self.script_length = pages
            self._save_state()

    def _view_under_mouse(self) -> PdfView | None:
        """The main pane the mouse is over, counting each pane's thumbnail
        column as part of it; None if the mouse is over neither."""
        pos = QCursor.pos()
        for widgets, view in (((self.left_thumbs, self.left_view), self.left_view),
                              ((self.right_thumbs, self.right_view), self.right_view)):
            for w in widgets:
                if w.isVisible() and w.rect().contains(w.mapFromGlobal(pos)):
                    return view
        return None

    def _balance_columns(self) -> None:
        """Keep the destination and source exactly the same width: if the space
        between the thumbnail columns is an odd number of pixels, leave 1px spare."""
        free = self.width() - self.left_thumbs.width() - self.right_thumbs.width()
        self._row.setContentsMargins(0, 0, free % 2, 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._balance_columns()

    def _planned_chop(self) -> Placement | None:
        """The chop that Enter / the Chop button would make now, or None if it isn't allowed.

        Not allowed: a page onto itself, a page that's chopped from also being
        pasted onto (or the reverse), or any overlap with an existing
        chop's source area (right) or pasted area (left)."""
        src, dst = self.right_view.slice_range(), self.left_view.slice_range()
        if not (src and dst) or src[0][0] == dst[0][0]:
            return None
        planned = plan_chop(self._page_sizes, src[0], src[1], self._dst_start(dst), flip=src[0][0] in self.flipped)
        return planned[0] if planned and self._chop_fits(planned[0]) else None

    PUSH_ZONE = 0.25   # the bottom quarter of a pasted piece or caption

    def _dst_start(self, dst: tuple[tuple[int, float], tuple[int, float]]) -> tuple[int, float]:
        """Where a chop onto the destination slice starts: the slice's top, unless
        that is in the bottom quarter of something already pasted (or a caption),
        in which case it is pushed down to just underneath it. (Whether it then
        fits is checked like any other chop.)"""
        page, frac = dst[0]
        height = self._page_sizes[page][1]
        y = frac * height
        blocks = ([c.placement.dst_rect for c in self.chops if c.placement.dst_page == page]
                  + [a.rect for a in self.annotations if a.page == page])
        for _, top, _, bottom in blocks:
            if bottom - (bottom - top) * self.PUSH_ZONE <= y < bottom - 0.01:
                return page, bottom / height
        return page, frac

    def _rotated_chop(self) -> Placement | None:
        """The plain chop, but pasted turned round (Shift+Enter), or None if not allowed."""
        src, dst = self.right_view.slice_range(), self.left_view.slice_range()
        if not (src and dst) or src[0][0] == dst[0][0]:
            return None
        planned = plan_chop(self._page_sizes, src[0], src[1], self._dst_start(dst),
                            flip=src[0][0] in self.flipped, rotate=True)
        return planned[0] if planned and self._chop_fits(planned[0]) else None

    def _squeezed_chop(self, squeeze: float, tolerance: float, rotate: bool = False,
                       edge: float = 0.0) -> tuple[Placement, tuple[Placement, ...]] | None:
        """The chop with the source slice's whitespace squeezed out (see plan_chop),
        or None if that isn't possible or allowed."""
        src, dst = self.right_view.slice_range(), self.left_view.slice_range()
        if not (src and dst):
            return None
        (page, f0), (_, f1) = src
        sw, sh = self._page_sizes[page]
        flip = page in self.flipped
        y0, y1 = f0 * sh, f1 * sh
        own = (sh - y1, sh - y0) if flip else (y0, y1)
        try:
            if self._src_doc is None:
                self._src_doc = pymupdf.open(self.pdf_path)
            blank = find_blank_rows(self._src_doc[page], (0.0, own[0], sw, own[1]), tolerance, edge)
        except Exception as exc:
            print(f"Page {page + 1}: whitespace scan failed: {exc!r}", file=sys.stderr)
            return None
        if flip:   # measured on the page's own orientation; plan_chop wants them as displayed
            blank = [(sh - b, sh - a) for a, b in blank]
        planned = plan_chop(self._page_sizes, src[0], src[1], self._dst_start(dst), flip, blank, squeeze, rotate)
        return planned if planned and self._chop_fits(planned[0]) else None

    def _chop_fits(self, new: Placement) -> bool:
        """Whether a chop is allowed alongside the existing chops and captions."""
        # A page can't be both chopped from and pasted onto.
        # (A page with a caption on it counts as pasted onto.)
        if (new.dst_page in self.chopped or any(c.placement.dst_page == new.src_page for c in self.chops)
                or any(a.page == new.src_page for a in self.annotations)):
            return False
        if any(a.page == new.dst_page and _y_overlap(a.rect, new.dst_rect) for a in self.annotations):
            return False
        for chop in self.chops:
            old = chop.placement
            if old.src_page == new.src_page and _y_overlap(old.src_rect, new.src_rect):
                return False
            if old.dst_page == new.dst_page and _y_overlap(old.dst_rect, new.dst_rect):
                return False
        return True

    def _update_chop_allowed(self) -> None:
        self._can_chop = self._planned_chop() is not None
        self.right_view.set_chop_allowed(self._can_chop)
        self.state_changed.emit()

    def can_chop(self) -> bool:
        return self._can_chop

    def can_discard(self) -> bool:
        src = self.right_view.slice_range()
        return bool(src) and src[0][0] not in self.chopped

    def source_page_discarded(self) -> bool:
        """Whether the page the source slice is on is discarded whole (red)."""
        src = self.right_view.slice_range()
        return bool(src) and src[0][0] in self.red

    def can_undo(self) -> bool:
        return bool(self._history)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def can_reset(self) -> bool:
        return bool(self.chops or self.red or self.flipped or self.annotations)

    def _record(self, entry: tuple) -> None:
        """Remember an action for Undo. A new action ends any Redo chain."""
        self._history.append(entry)
        self._redo.clear()

    def _attach_chop(self, chop: Chop) -> None:
        self.chops.append(chop)
        self.left_view.add_overlay(chop.placement, chop.id, chop.strips)
        self.left_thumbs.add_overlay(chop.placement, chop.id, chop.strips)

    def _detach_chop(self, chop_id: int) -> None:
        self.chops = [c for c in self.chops if c.id != chop_id]
        self.left_view.remove_overlay(chop_id)
        self.left_thumbs.remove_overlay(chop_id)

    def chop(self, animate: bool = True, squeeze: float = 0.0, tolerance: float = 0.1,
             rotate: bool = False, edge: float = 0.0) -> None:
        """Copy the source slice onto the destination at its target position, and
        exclude the page it was taken from. The piece flies across first (input
        is frozen for the quarter of a second that takes).

        `squeeze` (0-1) shortens each run of empty rows of pixels in the slice by
        that fraction; `tolerance` (0-0.5) is how dark a pixel may be and still
        count as empty; `edge` (0-0.1) is the fraction of the width at each side
        that is ignored when looking. With `rotate` (Shift+Enter) the piece is pasted turned
        round 180 degrees."""
        if self._frozen:
            return
        placement = self._planned_chop()
        if placement is None:
            return
        if rotate:
            # (Only differs from the plain chop when it doesn't all fit: then
            # different source rows are used, which might not be allowed.)
            placement = self._rotated_chop()
            if placement is None:
                return
        strips: tuple[Placement, ...] = ()
        if squeeze > 0:
            # (If squeezing makes it reach something the plain chop wouldn't, it isn't squeezed.)
            squeezed = self._squeezed_chop(squeeze, tolerance, rotate, edge)
            if squeezed is not None:
                placement, strips = squeezed
        dst = self.left_view.slice_range()
        start = placement.dst_rect[1] / self._page_sizes[placement.dst_page][1]
        if dst and abs(start - dst[0][1]) * self._page_sizes[placement.dst_page][1] > 0.01:
            # Pushed down below something already there: the selection follows.
            self.left_view.move_slice_top(placement.dst_page, start)
        rects = self._flight_rects(placement) if animate else None
        if rects is not None and rotate:   # the flying picture turns round too
            pixmap, start, end = rects
            rects = (pixmap.transformed(QTransform().rotate(180)), start, end)
        if rects is None:
            self._apply_chop(placement, strips)
        else:
            self._start_flight(placement, strips, *rects)

    def _apply_chop(self, placement: Placement, strips: tuple[Placement, ...] = ()) -> int:
        chop = Chop(self._next_chop_id, placement, strips)
        self._next_chop_id += 1
        self._record(("chop", chop, placement.src_page in self.red))
        self._attach_chop(chop)
        self.red.discard(placement.src_page)
        self._chops_changed()
        return chop.id

    # ----- the flying piece -----------------------------------------------
    #
    # A picture of the source slice, as it looks on screen, is moved from where
    # it is to where it will land over CHOP_FLIGHT_MS. Only then is the chop made
    # (so a flight that gets cancelled changes nothing). Mouse presses, wheel
    # and keys are swallowed meanwhile (see eventFilter).

    _BLOCKED_WHILE_FLYING = {
        QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick, QEvent.Type.Wheel,
        QEvent.Type.KeyPress, QEvent.Type.KeyRelease, QEvent.Type.ShortcutOverride,
        QEvent.Type.Shortcut, QEvent.Type.ContextMenu,
    }

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        return self._frozen and event.type() in self._BLOCKED_WHILE_FLYING

    def _flight_rects(self, placement: Placement) -> tuple[QPixmap, QRect, QRect] | None:
        """(picture of the source slice, where it is, where it will land), the
        rects in this widget's coordinates; None if it can't be worked out."""
        src_view, dst_view = self.right_view, self.left_view
        edges = src_view.slice_range()
        cut = src_view._slice_cut_vy()
        if not edges or cut is None:
            return None
        s_item = src_view._items[placement.src_page]
        top_left = src_view.mapFromScene(s_item.scene_rect().topLeft())
        width = round(s_item.rect.width())
        y0 = src_view._ruler_viewport_y(0) + 2           # inside the red ruler lines
        y1 = min(src_view._ruler_viewport_y(1) - 2, cut) # and no further than the page's end
        box = QRect(top_left.x(), y0, width, y1 - y0).intersected(src_view.viewport().rect())
        if box.width() < 4 or box.height() < 4:
            return None
        pixmap = src_view.viewport().grab(box)
        start = QRect(src_view.viewport().mapTo(self, box.topLeft()), box.size())

        d_item = dst_view._items[placement.dst_page]
        k = d_item.rect.width() / d_item.width_pt
        x0, ty0, x1, ty1 = placement.dst_rect
        origin = dst_view.mapFromScene(QPointF(d_item.pos().x() + x0 * k, d_item.pos().y() + ty0 * k))
        end = QRect(dst_view.viewport().mapTo(self, origin), QSize(round((x1 - x0) * k), round((ty1 - ty0) * k)))
        return pixmap, start, end

    def _start_flight(self, placement: Placement, strips: tuple[Placement, ...],
                      pixmap: QPixmap, start: QRect, end: QRect) -> None:
        label = QLabel(self)
        label.setPixmap(pixmap)
        label.setScaledContents(True)
        label.setStyleSheet("border: 1px solid rgba(0, 0, 0, 110);")
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        label.setGeometry(start)
        label.show()
        label.raise_()
        animation = QPropertyAnimation(label, b"geometry", self)
        animation.setDuration(CHOP_FLIGHT_MS)
        animation.setStartValue(start)
        animation.setEndValue(end)
        animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        animation.finished.connect(lambda: self._land(placement, strips))
        self._flight = (label, animation)
        self._frozen = True
        QApplication.instance().installEventFilter(self)
        animation.start()

    def _unfreeze(self) -> None:
        if self._frozen:
            self._frozen = False
            QApplication.instance().removeEventFilter(self)

    def _land(self, placement: Placement, strips: tuple[Placement, ...] = ()) -> None:
        """The piece has arrived: input is live again and the chop is made. The
        flying picture stays (ignoring the mouse) for a moment, until the real
        pasted piece has been drawn underneath it."""
        if self._flight is None:
            return
        self._unfreeze()
        chop_id = self._apply_chop(placement, strips)
        self._wait_for_paste(chop_id, 8)

    def _wait_for_paste(self, chop_id: int, tries: int) -> None:
        overlay = self.left_view._overlays.get(chop_id)
        if tries > 0 and overlay is not None and overlay.pixmap is None and self._flight is not None:
            QTimer.singleShot(15, lambda: self._wait_for_paste(chop_id, tries - 1))
        else:
            self._end_flight()

    def _end_flight(self) -> None:
        if self._flight is None:
            return
        label, animation = self._flight
        self._flight = None
        self._unfreeze()
        animation.stop()
        label.hide()
        label.deleteLater()
        self.state_changed.emit()

    def _caption_rect(self, text: str) -> tuple[float, float, float, float] | None:
        """Where a caption would go: just under the selected region of the
        destination page (and under anything pasted there), or None if it would
        run off the page or overlap something."""
        edges = self.left_view.slice_range()
        if not edges:
            return None
        page, (_, top_frac), (_, bottom_frac) = edges[0][0], edges[0], edges[1]
        width, height = self._page_sizes[page]
        region = (0.0, top_frac * height, width, bottom_frac * height)
        y0 = region[3]
        for c in self.chops:   # sit under a pasted piece that reaches a little past the region
            if c.placement.dst_page == page and _y_overlap(c.placement.dst_rect, region):
                y0 = max(y0, c.placement.dst_rect[3])
        for a in self.annotations:
            if a.page == page and _y_overlap(a.rect, region):
                y0 = max(y0, a.rect[3])
        rect = (0.0, y0, width, y0 + layout_caption(text, width)[1])
        if rect[3] > height + 0.01:
            return None
        for c in self.chops:
            if c.placement.dst_page == page and _y_overlap(c.placement.dst_rect, rect):
                return None
        for a in self.annotations:
            if a.page == page and _y_overlap(a.rect, rect):
                return None
        return rect

    def can_annotate(self) -> bool:
        """There is room under the selected region for at least a one-line caption."""
        return self._caption_rect("X") is not None

    def can_clear_annotations(self) -> bool:
        """The destination page has at least one annotation."""
        page = self._page_of(self.left_view)
        return page is not None and any(a.page == page for a in self.annotations)

    def clear_page_annotations(self) -> None:
        """Remove every annotation on the destination page (one undoable step)."""
        if self.can_clear_annotations():
            page = self._page_of(self.left_view)
            self._edit(list(self.chops), set(self.red),
                       annotations=[a for a in self.annotations if a.page != page])

    def annotate(self, text: str) -> bool:
        """Add a caption under the selected region. False if it is empty or won't fit."""
        rect = self._caption_rect(text) if text.strip() else None
        if rect is None:
            return False
        annotation = Annotation(self._next_annotation_id, self._page_of(self.left_view), rect, text.strip())
        self._next_annotation_id += 1
        self._record(("annot", annotation))
        self.annotations.append(annotation)
        self._chops_changed()
        return True

    def can_rotate(self) -> bool:
        """The source page can be turned over unless something has been chopped
        from it (reset the page first)."""
        page = self._page_of(self.right_view)
        return page is not None and page not in self.chopped

    def rotate_source_page(self) -> None:
        """Turn the source page upside down (or back): for scans that came out
        flipped. Chops from it are then made upside down too, so they land upright."""
        if self.can_rotate():
            self._record(("flip", self._page_of(self.right_view)))
            self.flipped ^= {self._page_of(self.right_view)}
            self._chops_changed()

    def discard_current(self) -> None:
        """Discard (or restore) the page the source slice is on: a red exclusion."""
        src = self.right_view.slice_range()
        if src:
            self._toggle_excluded(src[0][0])

    def _apply_entry(self, entry: tuple, forward: bool) -> None:
        """Do (forward) or reverse an action from the history."""
        kind = entry[0]
        if kind == "chop":
            _, chop, was_red = entry
            if forward:
                self._attach_chop(chop)
                self.red.discard(chop.placement.src_page)
            else:
                self._detach_chop(chop.id)
                if was_red:
                    self.red.add(chop.placement.src_page)
        elif kind == "red":
            _, page, was_red = entry
            (self.red.add if was_red != forward else self.red.discard)(page)
        elif kind == "flip":
            self.flipped ^= {entry[1]}   # (turning it over again undoes it)
        elif kind == "annot":
            annotation = entry[1]
            if forward:
                self.annotations.append(annotation)
            else:
                self.annotations = [a for a in self.annotations if a.id != annotation.id]
        else:   # ("edit", chops, red, flipped, annotations before, then the same after)
            _, *states = entry
            self._set_state(*(states[4:] if forward else states[:4]))

    def _set_state(self, chops: list[Chop], red: set[int], flipped: set[int],
                   annotations: list[Annotation]) -> None:
        """Make the chops, discards, flips and annotations exactly these."""
        wanted = {c.id for c in chops}
        for chop in list(self.chops):
            if chop.id not in wanted:
                self._detach_chop(chop.id)
        have = {c.id for c in self.chops}
        for chop in chops:
            if chop.id not in have:
                self._attach_chop(chop)
        self.chops = list(chops)
        self.red = set(red)
        self.flipped = set(flipped)
        self.annotations = list(annotations)

    def _edit(self, chops: list[Chop], red: set[int], flipped: set[int] | None = None,
              annotations: list[Annotation] | None = None) -> None:
        """Change the chops, discards, flips and annotations in one undoable step."""
        flipped = set(self.flipped) if flipped is None else flipped
        annotations = list(self.annotations) if annotations is None else annotations
        self._record(("edit", list(self.chops), set(self.red), set(self.flipped), list(self.annotations),
                      list(chops), set(red), set(flipped), list(annotations)))
        self._set_state(chops, red, flipped, annotations)
        self._chops_changed()

    def undo(self) -> None:
        """Reverse the most recent action."""
        if self._history:
            entry = self._history.pop()
            self._apply_entry(entry, forward=False)
            self._redo.append(entry)
            self._chops_changed()

    def redo(self) -> None:
        """Do again what Undo last reversed."""
        if self._redo:
            entry = self._redo.pop()
            self._apply_entry(entry, forward=True)
            self._history.append(entry)
            self._chops_changed()

    def reset_all(self) -> None:
        """Remove every chop and discard. (Can be undone.)"""
        if self.can_reset():
            self._edit([], set(), set(), [])

    # Resetting one page. The destination page is the one the destination slice
    # is on, the source page the one the source slice is on.

    def _page_of(self, view: "PdfView") -> int | None:
        edges = view.slice_range()
        return edges[0][0] if edges else None

    def can_reset_destination(self) -> bool:
        page = self._page_of(self.left_view)
        return page is not None and (any(c.placement.dst_page == page for c in self.chops)
                                     or any(a.page == page for a in self.annotations))

    def can_reset_source(self) -> bool:
        page = self._page_of(self.right_view)
        return page is not None and (page in self.chopped or page in self.red or page in self.flipped)

    def reset_destination_page(self) -> None:
        """Remove everything pasted onto the destination page, and its annotations."""
        if self.can_reset_destination():
            page = self._page_of(self.left_view)
            self._edit([c for c in self.chops if c.placement.dst_page != page], set(self.red),
                       annotations=[a for a in self.annotations if a.page != page])

    def reset_source_page(self) -> None:
        """Undo all edits to the source page: chops taken from it (and where they
        were pasted), its discard and its flip."""
        if self.can_reset_source():
            page = self._page_of(self.right_view)
            self._edit([c for c in self.chops if c.placement.src_page != page], self.red - {page},
                       self.flipped - {page})

    def _chops_changed(self) -> None:
        """Rebuild the chopped areas from the chop list. A page with none left
        is no longer excluded."""
        self._rebuild_chopped()
        self._apply_excluded()
        self._update_chop_allowed()
        self._save_state()

    # ----- saving and loading ---------------------------------------------

    def _view_state(self) -> dict:
        views = {"left": self.left_view.scroll_state(), "right": self.right_view.scroll_state()}
        # Before the first layout there's nothing to report: keep what was loaded.
        return {k: v or self._saved_view.get(k) for k, v in views.items()}

    def _save_state(self) -> None:
        state = {
            "version": 1,
            "pdf": self._pdf_name,
            "page_count": len(self._page_sizes),
            "red": sorted(self.red),   # pages discarded whole (0-based)
            "flipped": sorted(self.flipped),   # source pages shown upside down
            "annotations": [{"id": a.id, "page": a.page, "rect": list(a.rect), "text": a.text}
                            for a in self.annotations],
            "view": self._view_state(),   # where each pane is scrolled to
            "script_length": self.script_length,   # pages per script (Shift + PageDown)
            "chops": [                 # rects are [x0, y0, x1, y1] in PDF points
                {"id": c.id,
                 "src_page": c.placement.src_page, "src_rect": list(c.placement.src_rect),
                 "dst_page": c.placement.dst_page, "dst_rect": list(c.placement.dst_rect),
                 "src_flip": c.placement.src_flip,
                 "rotated": c.placement.rotated,   # pasted turned round (Shift+Enter)
                 # the pieces actually pasted, when whitespace was squeezed out
                 "strips": [{"src_rect": list(st.src_rect), "dst_rect": list(st.dst_rect)} for st in c.strips]}
                for c in self.chops
            ],
        }
        tmp = self._state_path.with_name(self._state_path.name + ".tmp")
        try:
            tmp.write_text(json.dumps(state, indent=2))
            os.replace(tmp, self._state_path)   # atomic: never a half-written file
        except OSError as exc:
            print(f"Could not save {self._state_path}: {exc}", file=sys.stderr)

    def _load_state(self) -> bool:
        """Load the saved state, if there is a usable one. Returns whether it did."""
        # Pick up a file saved under the earlier name (exam.json) if there's no
        # new-style one yet; the next save writes the new name.
        read_path = self._state_path if self._state_path.is_file() else self._legacy_state_path
        if not read_path.is_file():
            return False
        n = len(self._page_sizes)
        try:
            state = json.loads(read_path.read_text())
            if state["page_count"] != n:
                raise ValueError(f"saved for a {state['page_count']}-page PDF, this one has {n}")
            red = {int(p) for p in state["red"]}
            chops = []
            for c in state["chops"]:
                pl = Placement(int(c["src_page"]), tuple(map(float, c["src_rect"])),
                               int(c["dst_page"]), tuple(map(float, c["dst_rect"])),
                               bool(c.get("src_flip", False)), bool(c.get("rotated", False)))
                if not (0 <= pl.src_page < n and 0 <= pl.dst_page < n):
                    raise ValueError("page out of range")
                strips = tuple(pl._replace(src_rect=tuple(map(float, st["src_rect"])),
                                           dst_rect=tuple(map(float, st["dst_rect"])))
                               for st in c.get("strips", []))
                chops.append(Chop(int(c["id"]), pl, strips))
            flipped = {int(p) for p in state.get("flipped", [])}
            annotations = [Annotation(int(a["id"]), int(a["page"]), tuple(map(float, a["rect"])), str(a["text"]))
                           for a in state.get("annotations", [])]
            if not all(0 <= a.page < n for a in annotations):
                raise ValueError("page out of range")
            # (re-measured, in case the caption size has changed since it was saved)
            annotations = [a._replace(rect=(a.rect[0], a.rect[1], a.rect[2],
                                            a.rect[1] + layout_caption(a.text, a.rect[2] - a.rect[0])[1]))
                           for a in annotations]
            if not all(0 <= p < n for p in red | flipped):
                raise ValueError("page out of range")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            backup = read_path.with_name(read_path.name + ".bak")
            print(f"Ignoring {read_path} ({exc!r}); keeping a copy as {backup.name}", file=sys.stderr)
            try:
                os.replace(read_path, backup)
            except OSError:
                pass
            return False
        view = state.get("view")
        self._saved_view = view if isinstance(view, dict) else {}
        # (A missing or unusable script length is just left to the toolbar.)
        try:
            self.script_length = min(max(int(state["script_length"]), 1), 100)
            self.script_length_saved = True
        except (KeyError, ValueError, TypeError):
            pass
        self.red = red
        self.flipped = flipped
        self.annotations = annotations
        self._next_annotation_id = max((a.id for a in annotations), default=-1) + 1
        self.chops = chops
        self._next_chop_id = max((c.id for c in chops), default=-1) + 1
        for chop in chops:
            self.left_view.add_overlay(chop.placement, chop.id, chop.strips)
            self.left_thumbs.add_overlay(chop.placement, chop.id, chop.strips)
        self._rebuild_chopped()
        self._apply_excluded()
        return True

    def _rebuild_chopped(self) -> None:
        self.chopped = {}
        for chop in self.chops:
            pl = chop.placement
            self.chopped.setdefault(pl.src_page, []).append((pl.src_rect[1], pl.src_rect[3]))

    def _toggle_excluded(self, page: int) -> None:
        if page in self.chopped:
            return   # chopped pages can't be discarded as a whole
        self._record(("red", page, page in self.red))
        self.red ^= {page}
        self._apply_excluded()
        self._save_state()
        self.state_changed.emit()

    def _apply_excluded(self) -> None:
        pasted = {c.placement.dst_page for c in self.chops} | {a.page for a in self.annotations}
        # Pages hidden from a thumbnail column are hidden from its main view too.
        self.left_view.set_hidden(self.red | set(self.chopped))
        self.right_view.set_hidden(pasted)
        self.left_thumbs.set_excluded(self.red, self.chopped, pasted)
        self.right_thumbs.set_excluded(self.red, self.chopped, pasted)
        self.right_view.shade_pages(self.red, self.chopped)
        self.left_view.set_annotations(self.annotations)
        self.left_thumbs.set_annotations(self.annotations)
        self.right_view.set_flipped(self.flipped)       # only the source side shows it
        self.right_thumbs.set_flipped(self.flipped)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._saved_view and not self._view_restored:
            self._view_restored = True
            QTimer.singleShot(0, self._restore_view)

    def _restore_view(self, attempts: int = 20) -> None:
        views = {"left": self.left_view, "right": self.right_view}
        if not all(v._tops for v in views.values()) and attempts > 0:
            QTimer.singleShot(50, lambda: self._restore_view(attempts - 1))   # not laid out yet
            return
        for name, view in views.items():
            try:
                if self._saved_view.get(name):
                    view.restore_scroll_state(self._saved_view[name])
            except (KeyError, TypeError, ValueError):
                pass   # bad scroll data: just start at the top

    def shutdown(self) -> None:
        if self._pool is not None:
            self._pool.shutdown(wait=True, cancel_futures=True)
            self._pool = None
        if self._src_doc is not None:
            self._src_doc.close()
            self._src_doc = None

    def export_spec(self) -> tuple[list[int], list[tuple], list[tuple]]:
        """What an export contains: the pages kept (all but the discarded and
        chopped-from ones) and the chops to apply, as plain data."""
        kept = [i for i in range(len(self._page_sizes)) if i not in self.red and i not in self.chopped]
        chops = [(pl.src_page, pl.src_rect, pl.dst_page, pl.dst_rect, pl.turned)
                 for c in self.chops for pl in c.pieces()]
        annotations = [(a.page, a.rect, a.text) for a in self.annotations]
        return kept, chops, annotations

    def close_document(self) -> None:
        """Save the state (including where each pane is scrolled to) and stop."""
        if self._flight is not None:   # never leave input frozen
            self._end_flight()
        self._save_state()
        self.shutdown()


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

def toolbar_icon(kind: str) -> QIcon:
    """A simple line icon drawn in the text colour (red for the reset buttons, green for export), so
    it suits light and dark themes and stays sharp on high-DPI screens."""
    size, ratio = 24, 2
    pixmap = QPixmap(size * ratio, size * ratio)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    colour = {
        "export": QColor(25, 150, 60),
        "reset": QColor(215, 45, 35),
        "reset_dst": QColor(215, 45, 35),
        "reset_src": QColor(215, 45, 35),
        "clear_annotate": QColor(215, 45, 35),
    }.get(kind, QApplication.palette().buttonText().color())
    painter.setPen(QPen(colour, 1.8, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)

    def line(*points: tuple[float, float], closed: bool = False) -> None:
        poly = QPolygonF([QPointF(x, y) for x, y in points])
        painter.drawPolygon(poly) if closed else painter.drawPolyline(poly)

    if kind == "open":      # a folder
        line((3, 6), (9, 6), (11, 9), (21, 9), (21, 19), (3, 19), closed=True)
    elif kind == "export":  # an arrow leaving a tray
        line((4, 14), (4, 20), (20, 20), (20, 14))
        line((12, 15), (12, 4))
        line((7, 9), (12, 4), (17, 9))
    elif kind == "close":   # a cross
        line((6, 6), (18, 18))
        line((18, 6), (6, 18))
    elif kind in ("chop", "chop_rotated"):    # scissors (upside down for the turned-round chop)
        if kind == "chop_rotated":
            painter.translate(12, 12)
            painter.rotate(180)
            painter.translate(-12, -12)
        painter.drawEllipse(QPointF(7, 18), 3, 3)
        painter.drawEllipse(QPointF(17, 18), 3, 3)
        line((9, 15.5), (18, 4))
        line((15, 15.5), (6, 4))
    elif kind == "discard": # a bin
        line((5, 7), (19, 7))
        line((10, 7), (10, 4.5), (14, 4.5), (14, 7))
        line((7, 7), (8, 20), (16, 20), (17, 7))
        line((10.5, 10.5), (10.5, 16.5))
        line((13.5, 10.5), (13.5, 16.5))
    elif kind == "redo":    # the undo arrow, mirrored
        line((19, 9), (11, 9))
        painter.drawArc(QRectF(6, 9, 10, 10), 90 * 16, 180 * 16)
        line((11, 19), (15, 19))
        line((16, 5), (19, 9), (16, 13))
    elif kind == "reset":   # a warning triangle with an exclamation mark
        line((12, 3), (22, 20.5), (2, 20.5), closed=True)
        line((12, 9), (12, 14.5))
        line((12, 17.4), (12, 17.5))
    elif kind in ("reset_dst", "reset_src"):   # a page marked D(estination) or S(ource)
        line((6, 3), (15, 3), (19, 7), (19, 21), (6, 21), closed=True)
        line((15, 3), (15, 7), (19, 7))
        font = painter.font()
        font.setPixelSize(10)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QRectF(6, 9, 13, 11), Qt.AlignmentFlag.AlignCenter,
                         "D" if kind == "reset_dst" else "S")
    elif kind == "annotate":    # a captioned picture
        line((3, 5), (21, 5), (21, 14), (3, 14), closed=True)
        line((3, 16.5), (21, 16.5), (21, 21), (3, 21), closed=True)
        line((7, 18.8), (17, 18.8))
    elif kind == "clear_annotate":   # the caption icon, crossed out
        line((3, 5), (21, 5), (21, 14), (3, 14), closed=True)
        line((3, 16.5), (21, 16.5), (21, 21), (3, 21), closed=True)
        line((8, 17.2), (16, 20.3))
        line((16, 17.2), (8, 20.3))
    elif kind == "rotate":  # a page turning over
        line((7, 4), (17, 4), (17, 14), (7, 14), closed=True)
        painter.drawArc(QRectF(4, 8, 16, 14), 200 * 16, 280 * 16)
        line((18.5, 17), (20, 21), (15.5, 20.5))
    elif kind == "restore": # a circular arrow
        painter.drawArc(QRectF(5, 5, 14, 14), 30 * 16, 300 * 16)
        line((18.1, 3.8), (18.06, 8.5), (13.6, 8.3))
    elif kind in ("prev_script", "next_script"):   # an arrow up (or down) to a bar
        if kind == "next_script":
            painter.translate(0, 24)
            painter.scale(1, -1)
        line((5, 4), (19, 4))
        line((12, 20), (12, 8))
        line((7, 13), (12, 8), (17, 13))
    elif kind == "undo":    # a curved arrow
        line((5, 9), (13, 9))
        painter.drawArc(QRectF(8, 9, 10, 10), 90 * 16, -180 * 16)
        line((13, 19), (9, 19))
        line((8, 5), (5, 9), (8, 13))
    painter.end()
    return QIcon(pixmap)


class EmptyColumns(QWidget):
    """The four columns with nothing in them, shown until a PDF is opened."""

    def __init__(self):
        super().__init__()

        def column(title: str, thumbs: bool) -> Pane:
            view = QGraphicsView()
            view.setBackgroundBrush(QColor(105, 105, 105))
            view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff if thumbs
                                            else Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
            if thumbs:
                view.setFrameShape(QFrame.Shape.NoFrame)
                view.setFixedWidth(THUMB_COLUMN_WIDTH)
            view.setEnabled(False)
            return Pane(title, view, status=False)

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(column("", True))
        row.addWidget(column("Destination", False), stretch=1)
        row.addWidget(column("Source", False), stretch=1)
        row.addWidget(column("", True))
        self._row = row

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # Same rule as the real columns: an odd leftover pixel is left spare.
        self._row.setContentsMargins(0, 0, (self.width() - 2 * THUMB_COLUMN_WIDTH) % 2, 0)


class FlowLayout(QLayout):
    """Lays its items out left to right, wrapping onto more lines when it runs
    out of width. Items are centred vertically on their line. Separators (marked
    with the property "separator") are left out at the start and end of a line."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 2):
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self.setSpacing(spacing)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._arrange(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._arrange(rect, apply=True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        # As narrow as the widest single item: everything else wraps.
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    @staticmethod
    def _is_separator(item: QLayoutItem) -> bool:
        widget = item.widget()
        return widget is not None and bool(widget.property("separator"))

    def _arrange(self, rect: QRect, apply: bool) -> int:
        """Place the items within `rect` (if `apply`); return the height needed."""
        m = self.contentsMargins()
        area = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        gap = self.spacing()
        items = [i for i in self._items if not i.isEmpty()]
        lines: list[list[QLayoutItem]] = []
        line: list[QLayoutItem] = []
        x = 0
        for k, item in enumerate(items):
            w = item.sizeHint().width()
            if self._is_separator(item):
                # Only between two items on the same line.
                nxt = items[k + 1] if k + 1 < len(items) else None
                if not line or nxt is None or x + gap + w + gap + nxt.sizeHint().width() > area.width():
                    if apply:
                        item.setGeometry(QRect())
                    continue
            elif line and x + gap + w > area.width():
                lines.append(line)
                line, x = [], 0
            x += (gap if line else 0) + w
            line.append(item)
        if line:
            lines.append(line)
        y = area.top()
        for line in lines:
            height = max(i.sizeHint().height() for i in line)
            x = area.left()
            for item in line:
                hint = item.sizeHint()
                if apply:
                    item.setGeometry(QRect(x, y + (height - hint.height()) // 2, hint.width(), hint.height()))
                x += hint.width() + gap
            y += height + gap
        return (y - gap if lines else y) - rect.top() + m.bottom()


class ToolbarSpinBox(QSpinBox):
    """A spin box that gives the keyboard back to the document when done with.

    While you're typing in it, Up / Down and Enter go to the box (not to
    scrolling and chopping); Enter or Escape then hands the focus back, as
    does clicking its arrows, so the keys go on working as usual."""

    _KEYS = (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Return, Qt.Key.Key_Enter,
             Qt.Key.Key_Escape)

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ShortcutOverride and event.key() in self._KEYS:
            event.accept()   # the window's shortcuts for these keys stand aside
            return True
        return super().event(event)

    def keyPressEvent(self, event) -> None:
        super().keyPressEvent(event)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Escape):
            event.accept()   # (or Enter would carry on up and could chop)
            self.clearFocus()

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        if not self.lineEdit().geometry().contains(event.position().toPoint()):
            self.clearFocus()   # an arrow was clicked, not the number


class FlowToolBar(QWidget):
    """A toolbar whose buttons wrap onto more lines when the window is too
    narrow for them all, instead of hiding the rest behind an overflow menu."""

    def __init__(self, icon_size: QSize):
        super().__init__()
        self._icon_size = icon_size
        self._flow = FlowLayout(self)
        self._flow.setContentsMargins(4, 3, 4, 3)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        policy = self.sizePolicy()
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def addAction(self, action: QAction) -> None:
        button = QToolButton()
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        button.setIconSize(self._icon_size)
        button.setAutoRaise(True)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._flow.addWidget(button)

    def addSeparator(self) -> None:
        line = QFrame()
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        line.setFixedSize(9, self._icon_size.height() + 4)
        line.setProperty("separator", True)
        self._flow.addWidget(line)

    def addWidget(self, widget: QWidget) -> None:
        self._flow.addWidget(widget)


class MainWindow(QMainWindow):
    """The toolbar, plus the open document (or empty columns if there is none)."""

    _export_done = Signal(object)   # (output path, finished future); from a callback thread

    def __init__(self, pdf_path: str | None = None):
        super().__init__()
        self.doc: DocumentWidget | None = None
        self._export_job = None   # (process pool, busy dialog) while exporting
        self._export_done.connect(self._on_export_done, Qt.ConnectionType.QueuedConnection)
        self._build_toolbar()
        self._show_empty()
        available = self.screen().availableGeometry()
        self.resize(int(available.width() * 0.8), int(available.height() * 0.85))
        if pdf_path:
            self.open_pdf(pdf_path)

    # ----- toolbar --------------------------------------------------------

    def _build_toolbar(self) -> None:
        """Add buttons here as the app grows. The toolbar sits above the
        document and wraps onto more lines in a narrow window."""
        bar = FlowToolBar(QSize(20, 20))
        self.toolbar = bar
        rule = QFrame()   # a line between the toolbar and the document
        rule.setFrameShape(QFrame.Shape.HLine)
        rule.setFrameShadow(QFrame.Shadow.Sunken)
        frame = QWidget()
        column = QVBoxLayout(frame)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(bar)
        column.addWidget(rule)
        self._body_layout = column
        self._body: QWidget | None = None
        self.setCentralWidget(frame)
        self._add_action("Open", self._open, [], "Open a PDF", "open")
        self._export_action = self._add_action(
            "Export", self._export, [],
            "Export the result as a new PDF: kept pages with the chops pasted in", "export")
        bar.addSeparator()
        self._chop_action = self._add_action(
            "Chop", self._chop,
            [QKeySequence(Qt.Key.Key_Return), QKeySequence(Qt.Key.Key_Enter)],
            "Copy the source slice onto the destination", "chop", shown="Enter")
        self._chop_rotated_action = self._add_action(
            "Australian Chop", lambda: self._chop(rotate=True),
            [QKeySequence(Qt.KeyboardModifier.ShiftModifier | Qt.Key.Key_Return),
             QKeySequence(Qt.KeyboardModifier.ShiftModifier | Qt.Key.Key_Enter)],
            "Copy the source slice onto the destination turned round 180 degrees (upside down)",
            "chop_rotated", shown="Shift + Enter")
        self._discard_action = self._add_action(
            "Discard source page", lambda: self.doc and self.doc.discard_current(),
            [QKeySequence(Qt.Key.Key_Backspace)],
            "Discard (or restore) the whole page the source slice is on", "discard", shown="Backspace")
        self._annotate_action = self._add_action(
            "Add annotation", self._add_annotation, [],
            "Add a caption, in a grey box, just under the selected region of the destination page", "annotate")
        self._rotate_action = self._add_action(
            "Rotate source page", lambda: self.doc and self.doc.rotate_source_page(), [],
            "Turn the source page upside down (or back), for scans that came out flipped: "
            "chops from it are then pasted upright", "rotate")
        self._discard_icons = {k: toolbar_icon(k) for k in ("discard", "restore")}
        self._undo_action = self._add_action(
            "Undo", lambda: self.doc and self.doc.undo(), [],
            "Undo the last chop or discard", "undo")
        self._redo_action = self._add_action(
            "Redo", lambda: self.doc and self.doc.redo(), [],
            "Redo what was just undone", "redo")
        bar.addSeparator()
        self._reset_dst_action = self._add_action(
            "Reset destination page", lambda: self.doc and self.doc.reset_destination_page(), [],
            "Remove everything pasted onto the page the destination slice is on", "reset_dst")
        self._clear_annotations_action = self._add_action(
            "Clear page annotations", lambda: self.doc and self.doc.clear_page_annotations(), [],
            "Remove the annotations from the destination page (Undo brings them back)", "clear_annotate")
        self._reset_src_action = self._add_action(
            "Reset source page", lambda: self.doc and self.doc.reset_source_page(), [],
            "Undo all edits to the page the source slice is on: its chops and its discard", "reset_src")
        self._reset_action = self._add_action(
            "Reset all pages", self._reset_all, [],
            "Remove every chop and discard (asks first)", "reset")
        bar.addSeparator()
        # How chops squeeze out whitespace.
        self._squeeze_slider = self._add_slider(
            bar, "Whitespace compression", 100, 0,
            "How much of each blank horizontal stripe in the source slice is removed when chopping "
            "(0% = none, 100% = all of it), e.g. to undo double spacing")
        self._tolerance_slider = self._add_slider(
            bar, "Whitespace tolerance", 50, 10,
            "How dark a pixel may be and still count as white when looking for blank stripes")
        self._edge_slider = self._add_slider(
            bar, "Whitespace edge", 10, 0,
            "How much of the page's width to ignore at the left and at the right when looking for "
            "blank stripes, e.g. to skip a dark border on a scan (10% here = 20% of the width in all)")
        bar.addSeparator()
        self._script_box = self._add_spin_box(
            bar, "Script length", 1, 100, 1,
            "How many pages each script has (1-100). Shift + PageDown jumps the pane under the "
            "mouse this many pages, e.g. from a script's first page to the next script's; "
            "Shift + PageUp jumps back the same")
        self._script_box.valueChanged.connect(
            lambda n: self.doc is not None and self.doc.set_script_length(n))
        self._prev_script_action = self._add_action(
            "Previous script", lambda: self.doc and self.doc.jump_scripts(-1), [],
            "Scroll both panes back by the script length", "prev_script")
        self._next_script_action = self._add_action(
            "Next script", lambda: self.doc and self.doc.jump_scripts(1), [],
            "Scroll both panes on by the script length", "next_script")
        bar.addSeparator()
        self._close_action = self._add_action(
            "Close", self.close_pdf, [],
            "Close this PDF (progress is already saved)", "close")

    def _add_slider(self, bar: FlowToolBar, text: str, maximum: int, value: int, tip: str) -> QSlider:
        """A percentage slider on the toolbar, labelled with its current value."""
        box = QWidget()
        box.setToolTip(tip)
        row = QHBoxLayout(box)
        row.setContentsMargins(6, 0, 6, 0)
        row.setSpacing(4)
        label = QLabel()
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, maximum)
        slider.setValue(value)
        slider.setFixedWidth(160)
        # No keyboard focus: the arrow keys and Enter keep scrolling and chopping.
        slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        # Wide enough for the longest value, so the toolbar doesn't shift as it changes.
        label.setMinimumWidth(label.fontMetrics().horizontalAdvance(f"{text}: {maximum}%"))

        def show(v: int) -> None:
            label.setText(f"{text}: {v}%")

        slider.valueChanged.connect(show)
        show(value)
        row.addWidget(label)
        row.addWidget(slider)
        box.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        bar.addWidget(box)
        return slider

    def _add_spin_box(self, bar: FlowToolBar, text: str, minimum: int, maximum: int, value: int,
                      tip: str) -> QSpinBox:
        """A labelled number box on the toolbar, with up / down arrows."""
        box = QWidget()
        box.setToolTip(tip)
        row = QHBoxLayout(box)
        row.setContentsMargins(6, 0, 6, 0)
        row.setSpacing(4)
        spin = ToolbarSpinBox()
        # Focus only when clicked: never on its own when the window opens, or
        # Up / Down would change the number instead of scrolling.
        spin.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        spin.setRange(minimum, maximum)
        spin.setValue(value)
        row.addWidget(QLabel(f"{text}:"))
        row.addWidget(spin)
        box.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        bar.addWidget(box)
        return spin

    def _chop(self, rotate: bool = False) -> None:
        if self.doc is not None:
            self.doc.chop(squeeze=self._squeeze_slider.value() / 100,
                          tolerance=self._tolerance_slider.value() / 100, rotate=rotate,
                          edge=self._edge_slider.value() / 100)

    def _add_action(self, text: str, slot, shortcuts: list[QKeySequence], tip: str, icon: str,
                    shown: str | None = None) -> QAction:
        """Add a toolbar button. Its shortcut is shown after the text in square
        brackets (`shown` overrides how the first shortcut is written)."""
        keys: list[QKeySequence] = []
        for shortcut in shortcuts:   # standard keys (Open, Undo...) expand to the platform's bindings
            keys += (QKeySequence.keyBindings(shortcut)
                     if isinstance(shortcut, QKeySequence.StandardKey) else [shortcut])
        shortcuts = keys
        if shortcuts:
            key = shown or shortcuts[0].toString(QKeySequence.SequenceFormat.NativeText)
            text = f"{text} [{key}]"
        action = QAction(toolbar_icon(icon), text, self)
        action.setShortcuts(shortcuts)
        action.setToolTip(tip)
        action.triggered.connect(lambda _checked=False: slot())
        self.addAction(action)   # (so its shortcut works wherever the focus is in the window)
        self.toolbar.addAction(action)
        return action

    def _refresh_actions(self) -> None:
        doc = self.doc
        has_doc = doc is not None
        self._close_action.setEnabled(has_doc)
        self._export_action.setEnabled(has_doc)
        self._prev_script_action.setEnabled(has_doc)
        self._next_script_action.setEnabled(has_doc)
        self._chop_action.setEnabled(has_doc and doc.can_chop())
        self._chop_rotated_action.setEnabled(has_doc and doc.can_chop())
        self._discard_action.setEnabled(has_doc and doc.can_discard())
        # The same button restores a page that is already discarded.
        restore = has_doc and doc.source_page_discarded()
        text = f"{'Restore' if restore else 'Discard'} source page [Backspace]"
        if self._discard_action.text() != text:
            self._discard_action.setText(text)
            self._discard_action.setIcon(self._discard_icons["restore" if restore else "discard"])
            self._discard_action.setToolTip("Restore the discarded page the source slice is on" if restore
                                            else "Discard the whole page the source slice is on")
        self._rotate_action.setEnabled(has_doc and doc.can_rotate())
        self._annotate_action.setEnabled(has_doc and doc.can_annotate())
        self._clear_annotations_action.setEnabled(has_doc and doc.can_clear_annotations())
        self._undo_action.setEnabled(has_doc and doc.can_undo())
        self._redo_action.setEnabled(has_doc and doc.can_redo())
        self._reset_action.setEnabled(has_doc and doc.can_reset())
        self._reset_dst_action.setEnabled(has_doc and doc.can_reset_destination())
        self._reset_src_action.setEnabled(has_doc and doc.can_reset_source())

    def _add_annotation(self) -> None:
        if self.doc is None or not self.doc.can_annotate():
            return
        # A one-line box: Enter is OK. (A long caption still wraps in the grey box.)
        text, ok = QInputDialog.getText(
            self, "Add annotation", "Caption (it goes in a grey box just under the selected region):")
        text = " ".join(text.split())
        if ok and text and not self.doc.annotate(text):
            QMessageBox.warning(self, "No room for the caption",
                                "That caption won't fit between the selected region and the bottom of the page "
                                "(or it would overlap something). Try shorter text, or move the selection up.")

    def _reset_all(self) -> None:
        if self.doc is None or not self.doc.can_reset():
            return
        box = QMessageBox(QMessageBox.Icon.Warning, "Reset all pages", "Are you really sure you want to do that?",
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        box.setInformativeText(f"This removes all {len(self.doc.chops)} chops and "
                               f"{len(self.doc.red)} discarded pages. You can still undo it afterwards.")
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() == QMessageBox.StandardButton.Yes:
            self.doc.reset_all()

    def _open(self) -> None:
        start = str(Path(self.doc.pdf_path).parent) if self.doc else str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Open PDF", start, "PDF files (*.pdf);;All files (*)")
        if path:
            self.open_pdf(path)

    def _export(self) -> None:
        if self.doc is None or self._export_job is not None:
            return
        src = Path(self.doc.pdf_path)
        default = src.with_name(f"{src.stem} [CHOPPED]{src.suffix}")
        path, _ = QFileDialog.getSaveFileName(self, "Export PDF", str(default), "PDF files (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        out = Path(path).resolve()
        if out == src.resolve():
            QMessageBox.warning(self, "Can't export", "That would overwrite the original PDF. Choose a different name.")
            return
        kept, chops, annotations = self.doc.export_spec()
        if not kept:
            QMessageBox.warning(self, "Nothing to export", "Every page has been discarded or chopped from.")
            return

        # Build the PDF in a separate process so the window stays responsive.
        pool = ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn"))
        busy = QProgressDialog(f"Exporting {out.name}…", None, 0, 0, self)
        busy.setWindowTitle("Exporting")
        busy.setWindowModality(Qt.WindowModality.WindowModal)
        busy.setMinimumDuration(0)
        busy.show()
        self._export_job = (pool, busy)
        future = pool.submit(export_pdf, str(src), str(out), kept, chops, annotations)
        future.add_done_callback(lambda f, out=out: self._export_done.emit((out, f)))

    def _on_export_done(self, payload) -> None:
        out, future = payload
        pool, busy = self._export_job
        self._export_job = None
        busy.close()
        pool.shutdown(wait=False)
        try:
            pages = future.result()
        except Exception as exc:
            QMessageBox.critical(self, "Export failed", f"Could not write {out.name}:\n{exc}")
        else:
            QMessageBox.information(self, "Export complete", f"Exported {pages} pages to\n{out}")

    # ----- documents ------------------------------------------------------

    def _show_empty(self) -> None:
        self.setWindowTitle(APP_NAME)
        self._set_body(EmptyColumns())
        self._refresh_actions()

    def _set_body(self, widget: QWidget) -> None:
        """Show `widget` under the toolbar in place of what was there (which is deleted)."""
        if self._body is not None:
            self._body_layout.removeWidget(self._body)
            self._body.hide()
            self._body.setParent(None)
            self._body.deleteLater()
        self._body = widget
        self._body_layout.addWidget(widget, stretch=1)

    def open_pdf(self, path: str) -> bool:
        """Open a PDF in place of the current one. Returns False if it can't be read."""
        path = str(Path(path).expanduser().resolve())
        try:
            sizes = read_page_sizes(path)
        except Exception as exc:
            QMessageBox.warning(self, "Can't open PDF", f"Could not open {Path(path).name}:\n{exc}")
            return False
        self._close_doc()
        self.doc = DocumentWidget(path, sizes)
        # The PDF's saved script length goes on the toolbar; with none saved,
        # it takes on whatever the toolbar shows.
        if self.doc.script_length_saved:
            self._script_box.setValue(self.doc.script_length)
        else:
            self.doc.script_length = self._script_box.value()
        self._set_body(self.doc)
        self.setWindowTitle(f"{APP_NAME} - {Path(path).name} ({len(sizes)} pages)")
        self.doc.state_changed.connect(self._refresh_actions)
        self._refresh_actions()
        return True

    def _close_doc(self) -> None:
        if self.doc is not None:
            self.doc.close_document()
            self.doc = None

    def close_pdf(self) -> None:
        """Close the open PDF and go back to the empty columns."""
        if self.doc is not None:
            self._close_doc()
            self._show_empty()

    def shutdown(self) -> None:
        if self.doc is not None:
            self.doc.shutdown()

    def closeEvent(self, event) -> None:
        if self._export_job is not None:
            self._export_job[0].shutdown(wait=False, cancel_futures=True)
        self._close_doc()
        super().closeEvent(event)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def read_page_sizes(path: str) -> list[tuple[float, float]]:
    """Page sizes in points, as displayed (i.e. with page rotation applied)."""
    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            raise ValueError("the PDF is password-protected")
        if doc.page_count == 0:
            raise ValueError("the PDF has no pages")
        return [(page.rect.width, page.rect.height) for page in doc]


def main() -> None:
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("pdf", type=Path, nargs="?",
                        help="PDF file to open (omit to start empty and use Open)")
    args, qt_args = parser.parse_known_args()

    if args.pdf is not None and not args.pdf.expanduser().is_file():
        parser.error(f"file not found: {args.pdf}")

    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName(APP_NAME)
    window = MainWindow(str(args.pdf) if args.pdf is not None else None)
    app.aboutToQuit.connect(window.shutdown)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    multiprocessing.freeze_support()   # needed if packaged with PyInstaller
    main()
