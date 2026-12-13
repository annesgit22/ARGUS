#!/usr/bin/env python3
"""
Generates ARGUS_Intermediate_Presentation.pptx from the SLIDES data below.

Prerequisite:  pip install python-pptx
Regenerate:    python presentation/generate_intermediate_pptx.py

All slide content lives in the SLIDES list near the bottom of this file --
edit that (text, table rows, Gantt dates) and re-run to rebuild the deck.

Text is measured at build time (see fit_text_size). If a block of copy cannot
fit its box even at the minimum font size, the build FAILS loudly rather than
silently rendering text that overflows off the slide.
"""
from __future__ import annotations

import datetime as _dt
import sys
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_AUTO_SIZE, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

# --------------------------------------------------------------------------
# Design tokens
# --------------------------------------------------------------------------

HEX = {
    "INK": "1B2430",       # headings
    "BODY": "515C6B",      # body copy (softer than headings = hierarchy)
    "WHITE": "FFFFFF",
    "PANEL": "F4F7F9",     # cards, alt rows
    "TEAL": "0E8F94",      # primary accent
    "TEAL_DK": "0A6D71",
    "AMBER": "C77B1F",     # attention / stretch
    "GREEN": "2F8F4E",     # done
    "GRID": "DDE3E8",
    "FOOTER": "8A94A0",
}
COLORS = {k: RGBColor.from_string(v) for k, v in HEX.items()}

FONT_HEAD = "Calibri"
FONT_LIGHT = "Calibri Light"
FONT_BODY = "Calibri"
FONT_MONO = "Consolas"

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)

MARGIN = Inches(0.78)
CONTENT_W = SLIDE_W - 2 * MARGIN
CONTENT_TOP = Inches(2.02)
CONTENT_BOTTOM = Inches(6.78)
CONTENT_H = CONTENT_BOTTOM - CONTENT_TOP
FOOTER_Y = Inches(6.98)

OUTPUT_PATH = Path(__file__).parent / "ARGUS_Intermediate_Presentation.pptx"
DECK_LABEL = "ARGUS  ·  Intermediate Presentation"

EMU_IN = 914400.0

# --------------------------------------------------------------------------
# Text measurement -- the guard that stops overflowing copy from shipping
# --------------------------------------------------------------------------

# Conservative average glyph width for Calibri, as a fraction of font size.
# Deliberately over-estimates so the checker errs toward "won't fit".
_CHAR_W = 0.50
_LINE_SPACING = 1.16


def _wrapped_lines(text: str, font_pt: float, box_w_in: float, indent_in: float = 0.0) -> int:
    if not text:
        return 0
    char_w_in = _CHAR_W * font_pt / 72.0
    usable = max(box_w_in - indent_in, 0.5)
    cpl = max(int(usable / char_w_in), 1)
    # wrap on words, not mid-token, which is what actually happens on screen
    lines, cur = 1, 0
    for word in text.split():
        wlen = len(word) + (1 if cur else 0)
        if cur + wlen > cpl:
            lines += 1
            cur = len(word)
        else:
            cur += wlen
    return lines


def _block_height_in(paras, font_pt, box_w_in, space_after_pt, indent_in=0.0) -> float:
    """paras: list of plain strings (already flattened)."""
    line_h = _LINE_SPACING * font_pt / 72.0
    gap = space_after_pt / 72.0
    total = 0.0
    for i, text in enumerate(paras):
        total += _wrapped_lines(text, font_pt, box_w_in, indent_in) * line_h
        if i < len(paras) - 1:
            total += gap
    return total


def fit_text_size(paras, box_w_in, box_h_in, sizes, space_after_pt, indent_in=0.0, where=""):
    """Pick the largest size in `sizes` whose rendered block fits box_h_in."""
    for size in sizes:
        h = _block_height_in(paras, size, box_w_in, space_after_pt, indent_in)
        if h <= box_h_in:
            return size, h
    smallest = sizes[-1]
    h = _block_height_in(paras, smallest, box_w_in, space_after_pt, indent_in)
    raise SystemExit(
        f"\nBUILD FAILED — copy does not fit at minimum size {smallest}pt.\n"
        f"  where : {where}\n"
        f"  box   : {box_w_in:.2f}in wide x {box_h_in:.2f}in tall\n"
        f"  needs : {h:.2f}in  (over by {h - box_h_in:.2f}in)\n"
        f"  fix   : shorten the copy, or split this section across two slides.\n"
    )


# --------------------------------------------------------------------------
# Primitives
# --------------------------------------------------------------------------


def new_presentation():
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H
    return prs


def blank_slide(prs):
    return prs.slides.add_slide(prs.slide_layouts[6])


def textbox(slide, left, top, width, height, wrap=True, anchor=None):
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = wrap
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    if anchor is not None:
        tf.vertical_anchor = anchor
    return tf


def run(p, text, size, color, bold=False, italic=False, font=FONT_BODY):
    r = p.add_run()
    r.text = text
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.italic = italic
    r.font.name = font
    r.font.color.rgb = COLORS[color] if isinstance(color, str) else color
    return r


def rect(slide, left, top, width, height, fill, shape=MSO_SHAPE.RECTANGLE, radius=None):
    s = slide.shapes.add_shape(shape, int(left), int(top), int(max(width, 1)), int(max(height, 1)))
    if radius is not None:
        try:
            s.adjustments[0] = radius
        except Exception:
            pass
    s.fill.solid()
    s.fill.fore_color.rgb = COLORS[fill] if isinstance(fill, str) else fill
    s.line.fill.background()
    s.shadow.inherit = False
    return s


def rounded(slide, left, top, width, height, fill, radius=0.12):
    return rect(slide, left, top, width, height, fill, MSO_SHAPE.ROUNDED_RECTANGLE, radius)


# --------------------------------------------------------------------------
# Slide chrome
# --------------------------------------------------------------------------


def header(slide, kicker, title, index, total):
    rect(slide, 0, 0, SLIDE_W, Inches(0.1), "TEAL")

    tf = textbox(slide, MARGIN, Inches(0.52), Inches(10), Inches(0.28))
    run(tf.paragraphs[0], f"{index:02d} — {kicker.upper()}", 11.5, "TEAL", bold=True)

    size = 30 if len(title) <= 52 else 26
    tf = textbox(slide, MARGIN, Inches(0.88), CONTENT_W, Inches(0.9))
    p = tf.paragraphs[0]
    run(p, title, size, "INK", bold=True, font=FONT_HEAD)

    rect(slide, MARGIN, Inches(1.74), Inches(0.85), Inches(0.05), "TEAL")


def footer(slide, index, total):
    rect(slide, MARGIN, FOOTER_Y, CONTENT_W, Pt(0.75), "GRID")
    tf = textbox(slide, MARGIN, Inches(7.08), Inches(8), Inches(0.26))
    run(tf.paragraphs[0], DECK_LABEL, 9, "FOOTER")
    tf = textbox(slide, SLIDE_W - MARGIN - Inches(1.0), Inches(7.08), Inches(1.0), Inches(0.26))
    tf.paragraphs[0].alignment = PP_ALIGN.RIGHT
    run(tf.paragraphs[0], f"{index} / {total}", 9, "FOOTER")


def notes(slide, text):
    if text:
        slide.notes_slide.notes_text_frame.text = text


# --------------------------------------------------------------------------
# Bullets  (supports plain strings OR ("Lead", "detail") tuples)
# --------------------------------------------------------------------------

GLYPH = "▪  "
GLYPH_INDENT = 0.22
_HANG_EMU = 190500  # 0.208in -- roughly the glyph's advance width


def _hanging_indent(p):
    """Wrapped lines should align under the text, not under the bullet glyph.

    python-pptx has no API for this, so set marL/indent on the paragraph's
    pPr directly -- the one small piece of raw XML in this file.
    """
    pPr = p._p.get_or_add_pPr()
    pPr.set("marL", str(_HANG_EMU))
    pPr.set("indent", str(-_HANG_EMU))


def _flatten(items):
    out = []
    for it in items:
        if isinstance(it, tuple):
            out.append(f"{GLYPH}{it[0]} — {it[1]}")
        else:
            out.append(f"{GLYPH}{it}")
    return out


def bullets(slide, items, left, top, width, height, sizes=(17, 16, 15, 14, 13),
            space_after=13, where="", center=True):
    w_in, h_in = width / EMU_IN, height / EMU_IN
    size, _ = fit_text_size(_flatten(items), w_in, h_in, list(sizes), space_after,
                            indent_in=GLYPH_INDENT, where=where)
    # MIDDLE anchor lets PowerPoint centre the real rendered height, so a short
    # block sits balanced in its region instead of hugging the top.
    tf = textbox(slide, left, top, width, height,
                 anchor=MSO_ANCHOR.MIDDLE if center else None)
    for i, it in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        run(p, GLYPH, size, "TEAL", bold=True)
        if isinstance(it, tuple):
            run(p, it[0], size, "INK", bold=True)
            run(p, " — ", size, "GRID")
            run(p, it[1], size, "BODY")
        else:
            run(p, it, size, "BODY")
        p.line_spacing = _LINE_SPACING
        # no trailing gap after the last bullet, or centring skews upward
        p.space_after = Pt(space_after if i < len(items) - 1 else 0)
        _hanging_indent(p)
    return size


def statement(slide, text, left, top, width, height, sizes=(19, 18, 17, 16), where=""):
    """A short framed statement -- used where a sentence reads better than bullets."""
    rounded(slide, left, top, width, height, "PANEL", radius=0.06)
    rect(slide, left, top, Inches(0.055), height, "TEAL")
    pad = Inches(0.32)
    inner_w = width - pad * 2
    size, _ = fit_text_size([text], inner_w / EMU_IN, (height - Inches(0.36)) / EMU_IN,
                            list(sizes), 0, where=where)
    tf = textbox(slide, left + pad, top + Inches(0.18), inner_w, height - Inches(0.36),
                 anchor=MSO_ANCHOR.MIDDLE)
    p = tf.paragraphs[0]
    run(p, text, size, "INK")
    p.line_spacing = 1.25


# --------------------------------------------------------------------------
# Composite layouts
# --------------------------------------------------------------------------


def two_col(slide, spec, top, height):
    gap = Inches(0.55)
    col_w = (CONTENT_W - gap) / 2
    for i, key in enumerate(("left", "right")):
        left = MARGIN + i * (col_w + gap)
        color = "INK" if i == 0 else "AMBER"
        tf = textbox(slide, left, top, col_w, Inches(0.32))
        run(tf.paragraphs[0], spec[f"{key}_heading"], 15.5, color, bold=True, font=FONT_HEAD)
        rect(slide, left, top + Inches(0.38), Inches(0.5), Inches(0.04),
             "TEAL" if i == 0 else "AMBER")
        # top-aligned, not centred: columns of unequal length must start on the
        # same line as each other or the slide reads as misaligned
        bullets(slide, spec[f"{key}_items"], left, top + Inches(0.58), col_w,
                height - Inches(0.58), sizes=(14.5, 14, 13.5, 13, 12.5), space_after=10,
                where=f"{spec['title']} / {key} column", center=False)


def three_col(slide, columns, top, height):
    gap = Inches(0.34)
    col_w = (CONTENT_W - gap * 2) / 3
    for i, (heading, items) in enumerate(columns):
        left = MARGIN + i * (col_w + gap)
        rounded(slide, left, top, col_w, height, "PANEL", radius=0.05)
        tf = textbox(slide, left + Inches(0.24), top + Inches(0.22), col_w - Inches(0.48), Inches(0.3))
        run(tf.paragraphs[0], heading.upper(), 12.5, "TEAL", bold=True, font=FONT_HEAD)
        bullets(slide, items, left + Inches(0.24), top + Inches(0.62),
                col_w - Inches(0.48), height - Inches(0.86),
                sizes=(13.5, 13, 12.5, 12, 11.5), space_after=9,
                where=f"column '{heading}'", center=False)


def cards(slide, items, top, height, per_row=3, card_h=None):
    """items: list of (heading, body). Laid out as a grid of panel cards.

    Cards are sized to their content, not stretched to fill the region -- a
    2.3in card holding two lines of text reads as a layout mistake. The grid is
    then centred vertically in whatever space is available.
    """
    gap = Inches(0.3)
    rows = -(-len(items) // per_row)
    card_w = (CONTENT_W - gap * (per_row - 1)) / per_row
    if card_h is None:
        card_h = min(Inches(1.62), (height - gap * (rows - 1)) / rows)
    grid_h = card_h * rows + gap * (rows - 1)
    top = top + max((height - grid_h) / 2, 0)

    for idx, (heading, body) in enumerate(items):
        r, c = divmod(idx, per_row)
        left = MARGIN + c * (card_w + gap)
        top_i = top + r * (card_h + gap)
        rounded(slide, left, top_i, card_w, card_h, "PANEL", radius=0.06)
        rect(slide, left, top_i, Inches(0.05), card_h, "TEAL")
        pad = Inches(0.26)
        tf = textbox(slide, left + pad, top_i + Inches(0.22), card_w - pad * 2, Inches(0.3))
        run(tf.paragraphs[0], heading.upper(), 12, "TEAL", bold=True, font=FONT_HEAD)
        inner_w = card_w - pad * 2
        inner_h = card_h - Inches(0.68)
        size, _ = fit_text_size([body], inner_w / EMU_IN, inner_h / EMU_IN,
                                [13.5, 13, 12.5, 12, 11.5, 11], 0, where=f"card '{heading}'")
        tf = textbox(slide, left + pad, top_i + Inches(0.6), inner_w, inner_h,
                     anchor=MSO_ANCHOR.TOP)
        p = tf.paragraphs[0]
        run(p, body, size, "BODY")
        p.line_spacing = 1.18


def table(slide, headers, rows, top, col_fracs, row_h, font_size=11.5, header_size=12):
    n_rows, n_cols = len(rows) + 1, len(headers)
    header_h = 0.42
    height = Inches(header_h + row_h * len(rows))
    gs = slide.shapes.add_table(n_rows, n_cols, MARGIN, top, CONTENT_W, height)
    t = gs.table
    t.first_row = False
    t.horz_banding = False
    for j, frac in enumerate(col_fracs):
        t.columns[j].width = Emu(int(CONTENT_W * frac))
    t.rows[0].height = Inches(header_h)
    for i in range(1, n_rows):
        t.rows[i].height = Inches(row_h)

    def style(cell, text, size, color, bold, fill):
        cell.fill.solid()
        cell.fill.fore_color.rgb = COLORS[fill]
        cell.margin_left = cell.margin_right = Inches(0.14)
        cell.margin_top = cell.margin_bottom = Inches(0.05)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf = cell.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        run(p, text, size, color, bold=bold)
        p.line_spacing = 1.12

    for j, h in enumerate(headers):
        style(t.cell(0, j), h, header_size, "WHITE", True, "TEAL")
    for i, row_vals in enumerate(rows, start=1):
        fill = "WHITE" if i % 2 else "PANEL"
        for j, val in enumerate(row_vals):
            style(t.cell(i, j), val, font_size, "BODY" if j else "INK", j == 0, fill)
    return top + height


# --------------------------------------------------------------------------
# Slide builders
# --------------------------------------------------------------------------


def build_title(slide, spec, index, total):
    rect(slide, 0, 0, SLIDE_W, Inches(0.1), "TEAL")
    rect(slide, 0, 0, Inches(0.1), SLIDE_H, "TEAL")

    body_w = Inches(11.4)

    tf = textbox(slide, MARGIN, Inches(1.28), Inches(10), Inches(0.3))
    run(tf.paragraphs[0], spec["kicker"].upper(), 12, "TEAL", bold=True)

    tf = textbox(slide, MARGIN, Inches(1.66), body_w, Inches(1.1))
    p = tf.paragraphs[0]
    run(p, spec["title"], 56, "INK", font=FONT_LIGHT)
    p.line_spacing = 1.0

    rect(slide, MARGIN, Inches(2.86), Inches(1.1), Inches(0.05), "TEAL")

    tf = textbox(slide, MARGIN, Inches(3.1), body_w, Inches(0.55))
    p = tf.paragraphs[0]
    run(p, spec["subtitle"], 17.5, "BODY")
    p.line_spacing = 1.15

    # three quick proof-point stats
    gap = Inches(0.3)
    card_w = (body_w - gap * 2) / 3
    card_top, card_h = Inches(3.98), Inches(1.5)
    for i, (big, small) in enumerate(spec["stats"]):
        left = MARGIN + i * (card_w + gap)
        rounded(slide, left, card_top, card_w, card_h, "PANEL", radius=0.07)
        rect(slide, left, card_top, Inches(0.05), card_h, "TEAL")
        pad = Inches(0.28)
        tf = textbox(slide, left + pad, card_top + Inches(0.2), card_w - pad * 2, Inches(0.44))
        run(tf.paragraphs[0], big, 21, "TEAL", bold=True, font=FONT_HEAD)
        iw = card_w - pad * 2
        ih = card_h - Inches(0.78)
        size, _ = fit_text_size([small], iw / EMU_IN, ih / EMU_IN, [12, 11.5, 11, 10.5], 0,
                                where=f"title stat '{big}'")
        tf = textbox(slide, left + pad, card_top + Inches(0.68), iw, ih)
        p = tf.paragraphs[0]
        run(p, small, size, "BODY")
        p.line_spacing = 1.15

    rect(slide, MARGIN, Inches(6.02), body_w, Pt(0.75), "GRID")
    tf = textbox(slide, MARGIN, Inches(6.22), body_w, Inches(0.3))
    run(tf.paragraphs[0], spec["team"], 12.5, "INK")
    tf = textbox(slide, MARGIN, Inches(6.6), body_w, Inches(0.3))
    run(tf.paragraphs[0], spec["meta"], 11, "FOOTER")


def build_bullets(slide, spec, index, total):
    header(slide, spec["kicker"], spec["title"], index, total)
    top, height = CONTENT_TOP, CONTENT_H
    if spec.get("statement"):
        sh = Inches(spec.get("statement_h", 1.15))
        statement(slide, spec["statement"], MARGIN, top, CONTENT_W, sh,
                  where=f"{spec['title']} statement")
        top += sh + Inches(0.34)
        height = CONTENT_BOTTOM - top
    bullets(slide, spec["bullets"], MARGIN, top, CONTENT_W, height,
            space_after=spec.get("space_after", 14), where=spec["title"])
    footer(slide, index, total)


def build_two_col(slide, spec, index, total):
    header(slide, spec["kicker"], spec["title"], index, total)
    top = CONTENT_TOP
    if spec.get("caption"):
        tf = textbox(slide, MARGIN, Inches(1.83), Inches(7), Inches(0.24))
        run(tf.paragraphs[0], spec["caption"], 10.5, "FOOTER", italic=True)
        top += Inches(0.1)
    two_col(slide, spec, top, CONTENT_BOTTOM - top)
    footer(slide, index, total)


def build_three_col(slide, spec, index, total):
    header(slide, spec["kicker"], spec["title"], index, total)
    three_col(slide, spec["columns"], CONTENT_TOP, CONTENT_H)
    footer(slide, index, total)


def build_cards(slide, spec, index, total):
    header(slide, spec["kicker"], spec["title"], index, total)
    cards(slide, spec["cards"], CONTENT_TOP, CONTENT_H, per_row=spec.get("per_row", 3))
    footer(slide, index, total)


def build_table(slide, spec, index, total):
    header(slide, spec["kicker"], spec["title"], index, total)
    top = CONTENT_TOP
    if spec.get("caption"):
        tf = textbox(slide, MARGIN, Inches(1.86), Inches(8), Inches(0.24))
        run(tf.paragraphs[0], spec["caption"], 10.5, "FOOTER", italic=True)
        top += Inches(0.2)  # keep the caption clear of the table header
    bottom = table(slide, spec["headers"], spec["rows"], top, spec["col_fracs"],
                   spec["row_h"], spec.get("font_size", 11.5))
    if spec.get("closing"):
        ct = bottom + Inches(0.24)
        ch = CONTENT_BOTTOM - ct
        if ch > Inches(0.3):
            size, _ = fit_text_size([spec["closing"]], CONTENT_W / EMU_IN, ch / EMU_IN,
                                    [12.5, 12, 11.5, 11], 0, where=f"{spec['title']} closing")
            tf = textbox(slide, MARGIN, ct, CONTENT_W, ch)
            p = tf.paragraphs[0]
            run(p, spec["closing"], size, "BODY", italic=True)
            p.line_spacing = 1.16
    footer(slide, index, total)


def build_algorithm(slide, spec, index, total):
    header(slide, spec["kicker"], spec["title"], index, total)
    # step cards
    n = len(spec["steps"])
    gap = Inches(0.18)
    card_w = (CONTENT_W - gap * (n - 1)) / n
    card_h = Inches(1.72)
    for i, (t_, d_) in enumerate(spec["steps"]):
        left = MARGIN + i * (card_w + gap)
        rounded(slide, left, CONTENT_TOP, card_w, card_h, "PANEL", radius=0.07)
        rect(slide, left, CONTENT_TOP, card_w, Inches(0.05), "TEAL")
        pad = Inches(0.18)
        tf = textbox(slide, left + pad, CONTENT_TOP + Inches(0.16), card_w - pad * 2, Inches(0.28))
        run(tf.paragraphs[0], f"STEP {i + 1}", 9.5, "TEAL", bold=True)
        tf = textbox(slide, left + pad, CONTENT_TOP + Inches(0.44), card_w - pad * 2, Inches(0.34))
        run(tf.paragraphs[0], t_, 12.5, "INK", bold=True, font=FONT_HEAD)
        iw, ih = card_w - pad * 2, card_h - Inches(0.86)
        size, _ = fit_text_size([d_], iw / EMU_IN, ih / EMU_IN, [11, 10.5, 10, 9.5], 0,
                                where=f"step card '{t_}'")
        tf = textbox(slide, left + pad, CONTENT_TOP + Inches(0.8), iw, ih)
        p = tf.paragraphs[0]
        run(p, d_, size, "BODY")
        p.line_spacing = 1.14

    # formula
    ftop = CONTENT_TOP + card_h + Inches(0.3)
    fh = Inches(1.52)
    rounded(slide, MARGIN, ftop, CONTENT_W, fh, "INK", radius=0.05)
    tf = textbox(slide, MARGIN + Inches(0.42), ftop + Inches(0.2), CONTENT_W - Inches(0.84),
                 fh - Inches(0.4))
    for i, line in enumerate(spec["formula_lines"]):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        run(p, line, 14, "WHITE" if i else "TEAL", font=FONT_MONO)
        p.space_after = Pt(3)

    # result strip
    rtop = ftop + fh + Inches(0.28)
    rh = CONTENT_BOTTOM - rtop
    rounded(slide, MARGIN, rtop, CONTENT_W, rh, "PANEL", radius=0.06)
    rect(slide, MARGIN, rtop, Inches(0.055), rh, "GREEN")
    iw = CONTENT_W - Inches(0.64)
    size, _ = fit_text_size([spec["result_strip"]], iw / EMU_IN, (rh - Inches(0.24)) / EMU_IN,
                            [13, 12.5, 12, 11.5, 11], 0, where="result strip")
    tf = textbox(slide, MARGIN + Inches(0.32), rtop + Inches(0.12), iw, rh - Inches(0.24),
                 anchor=MSO_ANCHOR.MIDDLE)
    p = tf.paragraphs[0]
    run(p, spec["result_strip"], size, "INK")
    p.line_spacing = 1.18
    footer(slide, index, total)


def build_pipeline(slide, spec, index, total):
    header(slide, spec["kicker"], spec["title"], index, total)
    stages = spec["stages"]
    n = len(stages)
    arrow_w = Inches(0.46)
    box_w = (CONTENT_W - arrow_w * (n - 1)) / n
    box_h = Inches(1.38)
    for i, (t_, d_) in enumerate(stages):
        left = MARGIN + i * (box_w + arrow_w)
        rounded(slide, left, CONTENT_TOP, box_w, box_h, "TEAL", radius=0.07)
        pad = Inches(0.24)
        tf = textbox(slide, left + pad, CONTENT_TOP + Inches(0.2), box_w - pad * 2, Inches(0.34))
        run(tf.paragraphs[0], t_, 14, "WHITE", bold=True, font=FONT_HEAD)
        iw, ih = box_w - pad * 2, box_h - Inches(0.78)
        size, _ = fit_text_size([d_], iw / EMU_IN, ih / EMU_IN, [12, 11.5, 11, 10.5, 10], 0,
                                where=f"pipeline stage '{t_}'")
        tf = textbox(slide, left + pad, CONTENT_TOP + Inches(0.6), iw, ih)
        p = tf.paragraphs[0]
        run(p, d_, size, "WHITE")
        p.line_spacing = 1.16
        if i < n - 1:
            tf = textbox(slide, left + box_w, CONTENT_TOP + box_h / 2 - Inches(0.2),
                         arrow_w, Inches(0.4))
            tf.paragraphs[0].alignment = PP_ALIGN.CENTER
            run(tf.paragraphs[0], "→", 20, "TEAL", bold=True)

    btop = CONTENT_TOP + box_h + Inches(0.34)
    bullets(slide, spec["bullets"], MARGIN, btop, CONTENT_W, CONTENT_BOTTOM - btop,
            sizes=(14.5, 14, 13.5, 13), space_after=11, where=spec["title"])
    footer(slide, index, total)


def build_gantt(slide, spec, index, total):
    header(slide, spec["kicker"], spec["title"], index, total)
    tf = textbox(slide, MARGIN, Inches(1.83), Inches(8), Inches(0.24))
    run(tf.paragraphs[0], spec["caption"], 10.5, "FOOTER", italic=True)

    tasks = spec["tasks"]
    start, end = spec["start_date"], spec["end_date"]
    total_days = (end - start).days
    for t in tasks:
        if t["end"] <= t["start"]:
            raise SystemExit(f"BUILD FAILED — Gantt task '{t['name']}' ends before it starts.")

    label_w = Inches(3.15)
    chart_left = MARGIN + label_w
    chart_w = CONTENT_W - label_w
    top = Inches(2.42)
    legend_h = Inches(0.42)
    axis_h = Inches(0.3)
    rows_h = CONTENT_BOTTOM - top - axis_h - legend_h
    row_h = rows_h / len(tasks)

    def x_for(d):
        return chart_left + (d - start).days / total_days * chart_w

    # row bands
    for i in range(len(tasks)):
        if i % 2:
            rect(slide, MARGIN, top + i * row_h, CONTENT_W, row_h, "PANEL")

    # gridlines + axis labels
    d = start
    while d <= end:
        gx = x_for(d)
        rect(slide, gx, top, Pt(0.75), rows_h, "GRID")
        tf = textbox(slide, gx - Inches(0.42), top + rows_h + Inches(0.07), Inches(0.84), Inches(0.22))
        tf.paragraphs[0].alignment = PP_ALIGN.CENTER
        run(tf.paragraphs[0], d.strftime("%b %d"), 8.5, "FOOTER")
        d += _dt.timedelta(days=14)

    # task labels + bars
    for i, t in enumerate(tasks):
        ry = top + i * row_h
        tf = textbox(slide, MARGIN + Inches(0.06), ry, label_w - Inches(0.22), row_h,
                     anchor=MSO_ANCHOR.MIDDLE)
        p = tf.paragraphs[0]
        run(p, t["name"], 10, "INK")
        p.line_spacing = 1.1

        bx, bx2 = x_for(t["start"]), x_for(t["end"])
        bh = row_h * 0.52
        by = ry + (row_h - bh) / 2
        rounded(slide, bx, by, bx2 - bx, bh, t["color"], radius=0.4)
        tf = textbox(slide, bx, by, bx2 - bx, bh, wrap=False, anchor=MSO_ANCHOR.MIDDLE)
        tf.paragraphs[0].alignment = PP_ALIGN.CENTER
        run(tf.paragraphs[0], t["status"], 8.5, "WHITE", bold=True)

    # milestones on top
    for md, label in spec["milestones"]:
        mx = x_for(md)
        rect(slide, mx, top - Inches(0.2), Pt(1.5), rows_h + Inches(0.2), "AMBER")
        lw = Inches(1.5)
        lx = min(max(mx - lw / 2, chart_left - Inches(0.3)), MARGIN + CONTENT_W - lw)
        tf = textbox(slide, lx, top - Inches(0.42), lw, Inches(0.24))
        tf.paragraphs[0].alignment = PP_ALIGN.CENTER
        run(tf.paragraphs[0], label, 9.5, "AMBER", bold=True)

    # legend
    ly = top + rows_h + axis_h + Inches(0.08)
    lx = MARGIN
    for color, label in (("GREEN", "Done"), ("TEAL", "Planned"), ("AMBER", "Stretch / Milestone")):
        rect(slide, lx, ly + Inches(0.03), Inches(0.2), Inches(0.14), color)
        tf = textbox(slide, lx + Inches(0.28), ly, Inches(1.7), Inches(0.22))
        run(tf.paragraphs[0], label, 9.5, "FOOTER")
        lx += Inches(1.85)

    tf = textbox(slide, MARGIN + Inches(6.2), ly, CONTENT_W - Inches(6.2), Inches(0.22))
    tf.paragraphs[0].alignment = PP_ALIGN.RIGHT
    run(tf.paragraphs[0], spec["footnote"], 9, "FOOTER", italic=True)
    footer(slide, index, total)


DISPATCH = {
    "title": build_title,
    "bullets": build_bullets,
    "two_col": build_two_col,
    "three_col": build_three_col,
    "cards": build_cards,
    "table": build_table,
    "algorithm": build_algorithm,
    "pipeline": build_pipeline,
    "gantt": build_gantt,
}

# --------------------------------------------------------------------------
# CONTENT — edit here
# --------------------------------------------------------------------------

D = _dt.date

SLIDES = [
    dict(
        kind="title",
        kicker="Intermediate Presentation  ·  03 September 2026",
        title="ARGUS",
        subtitle="Agentic Self-Exploring Database Intelligence for Autonomous Query Generation",
        stats=[
            ("Zero documentation", "Discovers table relationships with no schema docs, no declared keys"),
            ("F1 = 1.000", "Relationship discovery across four Spider schemas (12 of 12 correct)"),
            ("187 tests passing", "Deterministic core complete and reproducible offline"),
        ],
        team="Abraham Thomas Edakkara  ·  Amrith Saras  ·  Annabel Marianne Victor  ·  Ayyappadas S",
        meta="U2303014  ·  U2303035  ·  U2303050  ·  U2303067          Guide: Mr. Sebin Jose",
    ),
    dict(
        kind="bullets",
        kicker="Motivation",
        title="Why This Problem",
        statement="Every Text-to-SQL system assumes someone already documented the schema. "
                  "In practice, nobody did.",
        bullets=[
            ("Undocumented by default", "foreign keys undeclared, names inconsistent, no data dictionary"),
            ("Manual mapping does not scale", "and goes stale the moment the schema moves"),
            ("Schemas drift silently", "columns added, keys retyped — a static prompt never notices"),
            ("The opening", "explore a database the way a new engineer does: sample it, test hypotheses"),
        ],
        space_after=18,
        notes="Frame the gap: the field optimises SQL generation, not schema understanding.",
    ),
    dict(
        kind="bullets",
        kicker="Problem",
        title="Problem Statement",
        statement="Answer natural-language questions over a relational database that has no "
                  "documentation, no declared foreign keys, and a schema that changes over time.",
        statement_h=1.3,
        bullets=[
            ("Discover", "value overlap alone is not evidence — any key numbered 1..N 'contains' another"),
            ("Remember and revise", "knowledge must survive between questions, and update when wrong"),
            ("Notice change", "stale schema knowledge silently targets columns that no longer exist"),
            ("Stay safe", "never write, never hang, never exceed a bounded result"),
        ],
        space_after=18,
    ),
    dict(
        kind="bullets",
        kicker="Objectives",
        title="Goals and Objectives",
        bullets=[
            ("Discover", "undeclared foreign-key relationships at high precision, with no documentation"),
            ("Remember", "store findings as testable hypotheses that strengthen and weaken with use"),
            ("Detect drift", "catalog-only fingerprints; invalidate only the knowledge actually affected"),
            ("Retrieve", "select just the slice of schema each question needs, so prompts stay small"),
            ("Generate", "safe, explainable SQL with bounded self-correction and a confidence score"),
            ("Prove it", "measured precision and recall on public benchmarks, not assertions"),
        ],
        space_after=15,
    ),
    dict(
        kind="two_col",
        kicker="Planning",
        title="Assumptions and Risks",
        caption="Draft — to confirm with the team.",
        left_heading="Assumptions",
        left_items=[
            ("Catalog is readable", "information_schema / sqlite_master, read-only access"),
            ("Names carry some signal", "no convention at all is a genuine hard case"),
            ("API key available", "for LLM stages only; the core runs fully offline"),
            ("Benchmarks are representative", "Spider and BIRD stand in for real schemas"),
        ],
        right_heading="Risks and Mitigations",
        right_items=[
            ("Composite keys", "found column-by-column; grouping is a follow-up"),
            ("Ambiguous direction", "naming decides; otherwise scored undirected"),
            ("Very wide tables", "name filtering keeps the candidate space tractable"),
            ("Paid API dependency", "the deterministic half demos with no key at all"),
            ("Schedule", "LLM hardening and BIRD runs still open — tracked in the work plan"),
        ],
        notes="Risks are drawn from the README's Known Limitations. Confirm with the team.",
    ),
    dict(
        kind="three_col",
        kicker="Scope",
        title="Project Scope and Target Group",
        columns=[
            ("In scope", [
                "SQLite and PostgreSQL via standard catalog metadata",
                "Relationship discovery, persistent memory, drift detection",
                "Schema-RAG retrieval and NL to SQL with self-correction",
                "Read-only operation, enforced at three layers",
                "Web interface: Ask, Schema, Graph, Memory, Pipeline",
            ]),
            ("Out of scope", [
                "Writes from natural language (INSERT, UPDATE, DELETE)",
                "Non-relational stores: document, graph, key-value",
                "PostgreSQL schemas beyond public",
                "Manual schema annotation by the user",
            ]),
            ("Target group", [
                "Teams querying legacy or inherited databases",
                "Ad-hoc reporting over third-party or acquired systems",
                "Researchers benchmarking schema discovery, not just SQL fluency",
            ]),
        ],
    ),
    dict(
        kind="cards",
        kicker="Resources",
        title="Resources Needed",
        per_row=3,
        cards=[
            ("Core stack", "Python 3.11, SQLAlchemy, NetworkX, sqlglot for safe parsing"),
            ("Orchestration", "LangGraph state machine, with a dependency-free fallback engine"),
            ("Retrieval", "BM25 over table documents, plus FAISS and NumPy for vector rescue"),
            ("Interface and tests", "FastAPI, Uvicorn and Pydantic; pytest across 187 tests"),
            ("Data", "SQLite fixtures, a PostgreSQL instance, and the Spider and BIRD datasets"),
            ("External and compute", "DeepSeek V4 Flash API — the only paid dependency. One laptop, no GPU."),
        ],
    ),
    dict(
        kind="table",
        kicker="Related Work",
        title="Literature Survey",
        headers=["System", "Approach", "Gap ARGUS addresses"],
        col_fracs=[0.15, 0.40, 0.45],
        row_h=0.575,
        font_size=11.5,
        rows=[
            ["DIN-SQL", "Decomposes generation into schema linking, classification and generation",
             "Needs an accurate schema as input; does not discover one"],
            ["DAIL-SQL", "Improved prompt design and few-shot example selection",
             "Assumes complete metadata up front; no concept of drift"],
            ["MAC-SQL", "Multi-agent collaboration: selector, decomposer, refiner",
             "Agents reason over a supplied schema, never re-derive it"],
            ["CHESS", "Retrieval-augmented schema linking with LLM generation",
             "Shrinks the prompt but still trusts the declared schema"],
            ["C3-SQL", "Zero-shot prompting with self-consistency voting",
             "No schema discovery and no persistent knowledge"],
            ["AutoGen", "General-purpose multi-agent conversation framework",
             "Not schema-aware; ARGUS adds discovery and retrieval on top"],
        ],
        closing="Surveys by Liu et al. (2024) and Pan et al. (2023) confirm the pattern: the field has "
                "optimised SQL generation quality while treating schema knowledge as a given. "
                "ARGUS targets exactly that gap.",
    ),
    dict(
        kind="algorithm",
        kicker="Algorithms",
        title="Relationship Discovery",
        steps=[
            ("Narrow", "Only effectively-unique columns can be a parent. Filter on type and domain size."),
            ("Measure", "Sample distinct values; compute how much of the child is contained in the parent."),
            ("Discount", "Halve the weight for dense integer keys — full inclusion there is arithmetic."),
            ("Name", "Tokenise and singularise identifiers; score the distinguishing tokens only."),
            ("Prune", "Keep the best parent per child; resolve two-way ties toward the stronger side."),
        ],
        formula_lines=[
            "confidence = 0.45 × (inclusion × coincidence_factor)",
            "           + 0.42 × name_similarity",
            "           + 0.08 × parent_uniqueness",
            "           + 0.05 × type_compatibility",
        ],
        result_strip="Measured on four Spider schemas: precision 1.000, recall 1.000, F1 1.000 "
                     "(12 true positives, 0 false). Includes network_1, where the key column is "
                     "named only 'ID' and every value is an integer.",
    ),
    dict(
        kind="pipeline",
        kicker="Algorithms",
        title="Schema-RAG Retrieval",
        stages=[
            ("BM25 lexical", "Scores table names, column names and sampled low-cardinality values."),
            ("Graph expansion", "Top tables seed the graph, which pulls in whatever a join must pass through."),
            ("FAISS rescue", "Deterministic hashed embeddings recover synonym-phrased questions. Offline."),
        ],
        bullets=[
            ("Deterministic first", "BM25 and graph expansion need no model, keeping benchmarks reproducible"),
            ("Vector layer is additive", "it only fills leftover slots — never reorders or drops a lexical pick"),
            ("Runs as a LangGraph pipeline", "drift_check, retrieve, generate, reflect — self-correction inside generate"),
        ],
    ),
    dict(
        kind="table",
        kicker="Team",
        title="Roles Assigned to Each Member",
        caption="Draft split by architecture layer — to confirm with the team.",
        headers=["Member", "Role", "Primary ownership"],
        col_fracs=[0.30, 0.26, 0.44],
        row_h=0.72,
        font_size=11.5,
        rows=[
            ["Abraham Thomas Edakkara", "Discovery and algorithms",
             "explorer.py, naming.py, schema_graph.py"],
            ["Amrith Saras", "Retrieval and memory",
             "retriever.py, vector_index.py, memory.py, drift.py"],
            ["Annabel Marianne Victor", "LLM, orchestration and web",
             "llm.py, generator.py, orchestrator.py, web/"],
            ["Ayyappadas S", "Testing, benchmarks and docs",
             "tests/ (187 tests), benchmarks/, README.md"],
        ],
        closing="Everyone contributes across layers — this records primary ownership for review, "
                "not exclusive responsibility.",
        notes="Draft split inferred from module structure. Confirm with the team before presenting.",
    ),
    dict(
        kind="gantt",
        kicker="Work Plan",
        title="Work Plan",
        caption="Draft schedule — confirm the final submission date with the department.",
        start_date=D(2026, 8, 17),
        end_date=D(2026, 12, 11),
        tasks=[
            dict(name="Deterministic core + 187 tests", start=D(2026, 8, 17), end=D(2026, 9, 2),
                 color="GREEN", status="Done"),
            dict(name="Intermediate presentation", start=D(2026, 8, 24), end=D(2026, 9, 3),
                 color="GREEN", status="Done"),
            dict(name="LLM hardening and prompt tuning", start=D(2026, 9, 3), end=D(2026, 9, 23),
                 color="TEAL", status="Planned"),
            dict(name="PostgreSQL end-to-end testing", start=D(2026, 9, 17), end=D(2026, 10, 7),
                 color="TEAL", status="Planned"),
            dict(name="BIRD execution-accuracy benchmark", start=D(2026, 10, 5), end=D(2026, 10, 26),
                 color="TEAL", status="Planned"),
            dict(name="Web interface polish", start=D(2026, 10, 19), end=D(2026, 11, 9),
                 color="TEAL", status="Planned"),
            dict(name="Composite keys, wide tables", start=D(2026, 11, 2), end=D(2026, 11, 16),
                 color="AMBER", status="Stretch"),
            dict(name="Final report", start=D(2026, 11, 16), end=D(2026, 12, 4),
                 color="TEAL", status="Planned"),
            dict(name="Final presentation prep", start=D(2026, 12, 4), end=D(2026, 12, 11),
                 color="TEAL", status="Planned"),
        ],
        milestones=[
            (D(2026, 9, 3), "Intermediate"),
            (D(2026, 12, 11), "Final"),
        ],
        footnote="Dates proposed, not fixed by the department.",
        notes="Gantt dates are a draft plan. Confirm the real final date and adjust.",
    ),
    dict(
        kind="bullets",
        kicker="Conclusion",
        title="Conclusion",
        bullets=[
            ("Relationships can be derived, not assumed", "precision 1.000 and recall 1.000 on adversarial Spider schemas"),
            ("The deterministic core is complete", "exploration, memory, drift and retrieval, with 187 passing tests"),
            ("Symbolic plus LLM beats either alone", "the schema layer grounds generation; self-correction bounds failure"),
            ("Safety is structural", "three independent layers make writes impossible, not merely discouraged"),
            ("Remaining work is scoped", "LLM hardening, PostgreSQL at scale, and BIRD execution accuracy"),
        ],
        space_after=17,
    ),
    dict(
        kind="bullets",
        kicker="References",
        title="References",
        bullets=[
            "Liu, Q., et al. A Survey of Text-to-SQL in the Era of LLMs. arXiv:2408.05109, 2024.",
            "Pan, W., et al. Automatically Correcting Large Language Models: A Survey of "
            "Self-Correction Strategies. arXiv:2308.03188, 2023.",
            "MAC-SQL: A Multi-Agent Collaborative Framework for Text-to-SQL. arXiv:2312.11242, 2023.",
            "AutoGen: Enabling Next-Gen LLM Applications via Multi-Agent Conversation. "
            "arXiv:2308.08155, 2023.",
            "DIN-SQL, DAIL-SQL, CHESS and C3-SQL — full citations to be confirmed.",
            "Spider (Yu et al., EMNLP 2018) and BIRD (Li et al., NeurIPS 2023) — benchmark "
            "citations to be verified.",
        ],
        space_after=16,
        notes="Verify the pending citations before the final submission.",
    ),
]


def main():
    prs = new_presentation()
    total = len(SLIDES)
    for i, spec in enumerate(SLIDES, start=1):
        slide = blank_slide(prs)
        DISPATCH[spec["kind"]](slide, spec, i, total)
        notes(slide, spec.get("notes"))
    prs.save(OUTPUT_PATH)
    print(f"Wrote {OUTPUT_PATH} ({total} slides) — all text fits its box.")


if __name__ == "__main__":
    main()
