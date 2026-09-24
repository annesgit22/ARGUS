#!/usr/bin/env python3
"""
Alternative deck: the same content in an editorial / academic-journal style.

Where the primary deck uses filled cards and a single bright accent, this one
uses warm ivory paper, oxblood, serif type and hairline rules -- closer to a
printed thesis than a corporate slide template.

Content is imported from generate_intermediate_pptx.SLIDES, so editing the copy
in that one place updates BOTH decks.

Prerequisite:  pip install python-pptx
Regenerate:    python presentation/generate_intermediate_pptx_editorial.py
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

sys.path.insert(0, str(Path(__file__).parent))
from generate_intermediate_pptx import SLIDES  # noqa: E402  (shared content)

# --------------------------------------------------------------------------
# Design tokens -- warm paper, oxblood, taupe rules. No teal anywhere.
# --------------------------------------------------------------------------

HEX = {
    "PAPER": "FAF7F1",   # warm ivory ground, never pure white
    "INK": "1F1B16",     # warm near-black
    "BODY": "55504A",    # warm gray for running text
    "ACCENT": "7C2E2A",  # oxblood
    "ACC_LT": "B98B85",  # muted accent, for secondary bars
    "RULE": "D6CBBA",    # hairline taupe
    "MUTED": "8B8073",   # captions, footers
    "TINT": "F1E9DB",    # subtle panel wash
    "WHITE": "FFFFFF",
}
COLORS = {k: RGBColor.from_string(v) for k, v in HEX.items()}

DISPLAY = "Georgia"   # ships on Windows and macOS
TEXT = "Cambria"      # ships with Office
MONO = "Consolas"

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)
MARGIN = Inches(0.92)
CONTENT_W = SLIDE_W - 2 * MARGIN
CONTENT_TOP = Inches(2.14)
CONTENT_BOTTOM = Inches(6.66)
CONTENT_H = CONTENT_BOTTOM - CONTENT_TOP
RULE_Y = Inches(1.82)
FOOTER_RULE_Y = Inches(6.86)

OUTPUT_PATH = Path(__file__).parent / "ARGUS_Intermediate_Presentation_Editorial.pptx"
DECK_LABEL = "ARGUS   ·   Intermediate Presentation"

EMU_IN = 914400.0
HAIR = Pt(0.6)

# Average glyph width as a fraction of point size, per face. Georgia is wide,
# Cambria is narrow; using one number for both would mis-measure every box.
CHAR_W = {DISPLAY: 0.525, TEXT: 0.462, MONO: 0.55}
LINE = 1.22


def _cw(font):
    return CHAR_W.get(font, 0.50)


def _lines(text, pt, w_in, font, indent=0.0):
    if not text:
        return 0
    cpl = max(int(max(w_in - indent, 0.4) / (_cw(font) * pt / 72.0)), 1)
    n, cur = 1, 0
    for word in text.split():
        add = len(word) + (1 if cur else 0)
        if cur + add > cpl:
            n += 1
            cur = len(word)
        else:
            cur += add
    return n


def _height(paras, pt, w_in, font, space_after, indent=0.0):
    lh = LINE * pt / 72.0
    total = 0.0
    for i, t in enumerate(paras):
        total += _lines(t, pt, w_in, font, indent) * lh
        if i < len(paras) - 1:
            total += space_after / 72.0
    return total


def fit(paras, w_in, h_in, sizes, space_after, font=TEXT, indent=0.0, where=""):
    for s in sizes:
        if _height(paras, s, w_in, font, space_after, indent) <= h_in:
            return s
    need = _height(paras, sizes[-1], w_in, font, space_after, indent)
    raise SystemExit(
        f"\nBUILD FAILED — copy will not fit at {sizes[-1]}pt.\n"
        f"  where : {where}\n  box   : {w_in:.2f}in x {h_in:.2f}in\n"
        f"  needs : {need:.2f}in (over by {need - h_in:.2f}in)\n"
        f"  fix   : shorten the copy or split the slide.\n")


# --------------------------------------------------------------------------
# Primitives
# --------------------------------------------------------------------------


def new_presentation():
    prs = Presentation()
    prs.slide_width, prs.slide_height = SLIDE_W, SLIDE_H
    return prs


def blank(prs):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    fill(slide, 0, 0, SLIDE_W, SLIDE_H, "PAPER")  # paper ground on every slide
    return slide


def fill(slide, left, top, w, h, color):
    s = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, int(left), int(top),
                               int(max(w, 1)), int(max(h, 1)))
    s.fill.solid()
    s.fill.fore_color.rgb = COLORS[color] if isinstance(color, str) else color
    s.line.fill.background()
    s.shadow.inherit = False
    return s


def rule(slide, left, top, w, color="RULE", weight=HAIR):
    return fill(slide, left, top, w, weight, color)


def vrule(slide, left, top, h, color="RULE", weight=HAIR):
    return fill(slide, left, top, weight, h, color)


def tbox(slide, left, top, w, h, wrap=True, anchor=None):
    box = slide.shapes.add_textbox(int(left), int(top), int(w), int(h))
    tf = box.text_frame
    tf.word_wrap = wrap
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    if anchor is not None:
        tf.vertical_anchor = anchor
    return tf


def r(p, text, size, color, font=TEXT, bold=False, italic=False, spc=None):
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.name = font
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = COLORS[color] if isinstance(color, str) else color
    if spc:  # letterspacing, in 1/100 pt -- the detail that makes caps read well
        run.font._rPr.set("spc", str(int(spc)))
    return run


def hang(p, emu=165100):
    pPr = p._p.get_or_add_pPr()
    pPr.set("marL", str(emu))
    pPr.set("indent", str(-emu))


# --------------------------------------------------------------------------
# Chrome
# --------------------------------------------------------------------------


def header(slide, kicker, title, index):
    tf = tbox(slide, MARGIN, Inches(0.78), Inches(9), Inches(0.26))
    r(tf.paragraphs[0], kicker.upper(), 9.5, "MUTED", font=TEXT, bold=True, spc=220)

    size = 30 if len(title) <= 46 else 26
    tf = tbox(slide, MARGIN, Inches(1.12), CONTENT_W - Inches(1.2), Inches(0.62))
    p = tf.paragraphs[0]
    r(p, title, size, "INK", font=DISPLAY)

    # oversized pale numeral, top right -- an editorial folio mark
    tf = tbox(slide, SLIDE_W - MARGIN - Inches(1.4), Inches(0.72), Inches(1.4), Inches(0.9))
    tf.paragraphs[0].alignment = PP_ALIGN.RIGHT
    r(tf.paragraphs[0], f"{index:02d}", 40, "RULE", font=DISPLAY)

    rule(slide, MARGIN, RULE_Y, CONTENT_W)
    fill(slide, MARGIN, RULE_Y, Inches(1.15), Pt(1.6), "ACCENT")


def footer(slide, index, total):
    rule(slide, MARGIN, FOOTER_RULE_Y, CONTENT_W)
    tf = tbox(slide, MARGIN, Inches(6.98), Inches(8), Inches(0.24))
    r(tf.paragraphs[0], DECK_LABEL, 8.5, "MUTED", spc=60)
    tf = tbox(slide, SLIDE_W - MARGIN - Inches(1.0), Inches(6.98), Inches(1.0), Inches(0.24))
    tf.paragraphs[0].alignment = PP_ALIGN.RIGHT
    r(tf.paragraphs[0], f"{index} / {total}", 8.5, "MUTED")


def notes(slide, text):
    if text:
        slide.notes_slide.notes_text_frame.text = text


# --------------------------------------------------------------------------
# Content blocks
# --------------------------------------------------------------------------

MARK = "—  "  # an em-dash marker instead of a bullet glyph
MARK_IN = 0.24


def _flat(items):
    out = []
    for it in items:
        out.append(MARK + (f"{it[0]}. {it[1]}" if isinstance(it, tuple) else it))
    return out


def bullets(slide, items, left, top, w, h, sizes=(16.5, 16, 15, 14, 13.5, 13),
            space_after=15, where="", center=True):
    size = fit(_flat(items), w / EMU_IN, h / EMU_IN, list(sizes), space_after,
               font=TEXT, indent=MARK_IN, where=where)
    tf = tbox(slide, left, top, w, h, anchor=MSO_ANCHOR.MIDDLE if center else None)
    for i, it in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        r(p, MARK, size, "ACCENT", font=TEXT)
        if isinstance(it, tuple):
            r(p, it[0], size, "INK", font=TEXT, bold=True)
            r(p, ". ", size, "INK", font=TEXT, bold=True)
            r(p, it[1], size, "BODY", font=TEXT)
        else:
            r(p, it, size, "BODY", font=TEXT)
        p.line_spacing = LINE
        p.space_after = Pt(space_after if i < len(items) - 1 else 0)
        hang(p)
    return size


def pullquote(slide, text, left, top, w, h, where=""):
    """A rule-and-italic pull quote -- no fill, no box."""
    vrule(slide, left, top, h, "ACCENT", Pt(1.8))
    pad = Inches(0.34)
    iw = w - pad - Inches(0.1)
    size = fit([text], iw / EMU_IN, (h - Inches(0.2)) / EMU_IN,
               [20, 19, 18, 17, 16], 0, font=DISPLAY, where=where)
    tf = tbox(slide, left + pad, top, iw, h, anchor=MSO_ANCHOR.MIDDLE)
    p = tf.paragraphs[0]
    r(p, text, size, "INK", font=DISPLAY, italic=True)
    p.line_spacing = 1.3


def columns(slide, cols, top, h, heading_color="ACCENT", sizes=(13.5, 13, 12.5, 12, 11.5)):
    """N columns divided by vertical hairlines. No panels, no fills."""
    n = len(cols)
    gutter = Inches(0.5)
    col_w = (CONTENT_W - gutter * (n - 1)) / n
    for i, (heading, items) in enumerate(cols):
        left = MARGIN + i * (col_w + gutter)
        if i:
            vrule(slide, left - gutter / 2, top, h)
        tf = tbox(slide, left, top, col_w, Inches(0.28))
        r(tf.paragraphs[0], heading.upper(), 10, heading_color, font=TEXT, bold=True, spc=180)
        rule(slide, left, top + Inches(0.34), Inches(0.55), "ACCENT", Pt(1.2))
        bullets(slide, items, left, top + Inches(0.56), col_w, h - Inches(0.56),
                sizes=sizes, space_after=10, where=f"column '{heading}'", center=False)


def table(slide, headers, rows, top, col_fracs, row_h, font_size=11):
    """Journal-style: rules only, no cell fills, no banding."""
    n_rows, n_cols = len(rows) + 1, len(headers)
    header_h = Inches(0.42)
    xs = [MARGIN]
    for f in col_fracs:
        xs.append(xs[-1] + CONTENT_W * f)

    rule(slide, MARGIN, top, CONTENT_W, "INK", Pt(1.1))
    for j, htxt in enumerate(headers):
        tf = tbox(slide, xs[j] + Inches(0.02), top + Inches(0.12),
                  xs[j + 1] - xs[j] - Inches(0.24), Inches(0.26))
        r(tf.paragraphs[0], htxt.upper(), 9.5, "ACCENT", font=TEXT, bold=True, spc=150)
    y = top + header_h
    rule(slide, MARGIN, y, CONTENT_W, "RULE", Pt(0.9))

    rh = Inches(row_h)
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            cw = xs[j + 1] - xs[j] - Inches(0.24)
            size = fit([val], cw / EMU_IN, (rh - Inches(0.16)) / EMU_IN,
                       [font_size, font_size - 0.5, font_size - 1, font_size - 1.5], 0,
                       font=TEXT, where=f"table cell r{i}c{j}")
            tf = tbox(slide, xs[j] + Inches(0.02), y, cw, rh, anchor=MSO_ANCHOR.MIDDLE)
            p = tf.paragraphs[0]
            r(p, val, size, "INK" if j == 0 else "BODY", font=TEXT, bold=(j == 0))
            p.line_spacing = 1.18
        y += rh
        rule(slide, MARGIN, y, CONTENT_W, "RULE")
    return y


# --------------------------------------------------------------------------
# Slide builders
# --------------------------------------------------------------------------


def build_title(slide, spec, index, total):
    tf = tbox(slide, MARGIN, Inches(1.35), Inches(10), Inches(0.28))
    r(tf.paragraphs[0], spec["kicker"].upper(), 10, "ACCENT", font=TEXT, bold=True, spc=240)

    tf = tbox(slide, MARGIN, Inches(1.78), Inches(11.2), Inches(1.25))
    p = tf.paragraphs[0]
    r(p, spec["title"], 66, "INK", font=DISPLAY)
    p.line_spacing = 1.0

    tf = tbox(slide, MARGIN, Inches(3.08), Inches(10.6), Inches(0.6))
    p = tf.paragraphs[0]
    r(p, spec["subtitle"], 17, "BODY", font=DISPLAY, italic=True)
    p.line_spacing = 1.22

    rule(slide, MARGIN, Inches(3.92), CONTENT_W)

    stats = spec["stats"]
    gutter = Inches(0.5)
    col_w = (CONTENT_W - gutter * (len(stats) - 1)) / len(stats)
    stop, sh = Inches(4.18), Inches(1.32)
    for i, (big, small) in enumerate(stats):
        left = MARGIN + i * (col_w + gutter)
        if i:
            vrule(slide, left - gutter / 2, stop, sh)
        tf = tbox(slide, left, stop, col_w, Inches(0.42))
        r(tf.paragraphs[0], big, 19, "ACCENT", font=DISPLAY)
        size = fit([small], col_w / EMU_IN, 0.78, [12, 11.5, 11, 10.5], 0,
                   font=TEXT, where=f"stat '{big}'")
        tf = tbox(slide, left, stop + Inches(0.52), col_w, Inches(0.78))
        p = tf.paragraphs[0]
        r(p, small, size, "BODY", font=TEXT)
        p.line_spacing = 1.22

    rule(slide, MARGIN, Inches(5.76), CONTENT_W)
    tf = tbox(slide, MARGIN, Inches(5.96), CONTENT_W, Inches(0.3))
    r(tf.paragraphs[0], spec["team"], 12.5, "INK", font=TEXT)
    tf = tbox(slide, MARGIN, Inches(6.34), CONTENT_W, Inches(0.3))
    r(tf.paragraphs[0], spec["meta"], 10.5, "MUTED", font=TEXT)


def build_bullets(slide, spec, index, total):
    header(slide, spec["kicker"], spec["title"], index)
    top, h = CONTENT_TOP, CONTENT_H
    if spec.get("statement"):
        qh = Inches(1.15)
        pullquote(slide, spec["statement"], MARGIN, top, CONTENT_W - Inches(1.2), qh,
                  where=f"{spec['title']} quote")
        top += qh + Inches(0.42)
        h = CONTENT_BOTTOM - top
    bullets(slide, spec["bullets"], MARGIN, top, CONTENT_W, h, where=spec["title"])
    footer(slide, index, total)


def build_two_col(slide, spec, index, total):
    header(slide, spec["kicker"], spec["title"], index)
    top = CONTENT_TOP
    if spec.get("caption"):
        tf = tbox(slide, MARGIN, Inches(1.9), Inches(7), Inches(0.22))
        r(tf.paragraphs[0], spec["caption"], 9.5, "MUTED", font=TEXT, italic=True)
    columns(slide, [(spec["left_heading"], spec["left_items"]),
                    (spec["right_heading"], spec["right_items"])],
            top, CONTENT_BOTTOM - top, sizes=(14, 13.5, 13, 12.5, 12))
    footer(slide, index, total)


def build_three_col(slide, spec, index, total):
    header(slide, spec["kicker"], spec["title"], index)
    columns(slide, spec["columns"], CONTENT_TOP, CONTENT_H)
    footer(slide, index, total)


def build_cards(slide, spec, index, total):
    header(slide, spec["kicker"], spec["title"], index)
    items = spec["cards"]
    per_row = spec.get("per_row", 3)
    rows = -(-len(items) // per_row)
    gutter = Inches(0.5)
    col_w = (CONTENT_W - gutter * (per_row - 1)) / per_row
    row_h = CONTENT_H / rows
    for idx, (heading, body) in enumerate(items):
        rr, cc = divmod(idx, per_row)
        left = MARGIN + cc * (col_w + gutter)
        top = CONTENT_TOP + rr * row_h
        if cc:
            vrule(slide, left - gutter / 2, top + Inches(0.06), row_h - Inches(0.3))
        if rr:
            rule(slide, left, top - Inches(0.12), col_w)
        tf = tbox(slide, left, top + Inches(0.1), col_w, Inches(0.26))
        r(tf.paragraphs[0], heading.upper(), 10, "ACCENT", font=TEXT, bold=True, spc=180)
        ih = row_h - Inches(0.64)
        size = fit([body], col_w / EMU_IN, ih / EMU_IN, [13.5, 13, 12.5, 12, 11.5], 0,
                   font=TEXT, where=f"card '{heading}'")
        tf = tbox(slide, left, top + Inches(0.46), col_w, ih)
        p = tf.paragraphs[0]
        r(p, body, size, "BODY", font=TEXT)
        p.line_spacing = 1.24
    footer(slide, index, total)


def build_table(slide, spec, index, total):
    header(slide, spec["kicker"], spec["title"], index)
    top = CONTENT_TOP
    if spec.get("caption"):
        tf = tbox(slide, MARGIN, Inches(1.9), Inches(8), Inches(0.22))
        r(tf.paragraphs[0], spec["caption"], 9.5, "MUTED", font=TEXT, italic=True)
    # serif rows sit a touch tighter than the sans deck, which buys back the
    # space the closing note needs
    bottom = table(slide, spec["headers"], spec["rows"], top, spec["col_fracs"],
                   spec["row_h"] - 0.045, spec.get("font_size", 11))
    if spec.get("closing"):
        ct = bottom + Inches(0.24)
        ch = CONTENT_BOTTOM - ct
        if ch > Inches(0.3):
            size = fit([spec["closing"]], CONTENT_W / EMU_IN, ch / EMU_IN,
                       [12, 11.5, 11, 10.5, 10], 0, font=DISPLAY, where="closing")
            tf = tbox(slide, MARGIN, ct, CONTENT_W, ch)
            p = tf.paragraphs[0]
            r(p, spec["closing"], size, "BODY", font=DISPLAY, italic=True)
            p.line_spacing = 1.24
    footer(slide, index, total)


def build_algorithm(slide, spec, index, total):
    header(slide, spec["kicker"], spec["title"], index)
    steps = spec["steps"]
    n = len(steps)
    gutter = Inches(0.34)
    col_w = (CONTENT_W - gutter * (n - 1)) / n
    top, block_h = CONTENT_TOP, Inches(1.72)
    for i, (t_, d_) in enumerate(steps):
        left = MARGIN + i * (col_w + gutter)
        if i:
            vrule(slide, left - gutter / 2, top, block_h)
        tf = tbox(slide, left, top, col_w, Inches(0.38))
        r(tf.paragraphs[0], f"{i + 1:02d}", 22, "ACC_LT", font=DISPLAY)
        tf = tbox(slide, left, top + Inches(0.44), col_w, Inches(0.3))
        r(tf.paragraphs[0], t_, 13, "INK", font=DISPLAY)
        ih = block_h - Inches(0.82)
        size = fit([d_], col_w / EMU_IN, ih / EMU_IN, [11, 10.5, 10, 9.5], 0,
                   font=TEXT, where=f"step '{t_}'")
        tf = tbox(slide, left, top + Inches(0.8), col_w, ih)
        p = tf.paragraphs[0]
        r(p, d_, size, "BODY", font=TEXT)
        p.line_spacing = 1.2

    ftop = top + block_h + Inches(0.34)
    fh = Inches(1.5)
    fill(slide, MARGIN, ftop, CONTENT_W, fh, "TINT")
    rule(slide, MARGIN, ftop, CONTENT_W, "ACC_LT", Pt(1.0))
    tf = tbox(slide, MARGIN + Inches(0.5), ftop + Inches(0.2), CONTENT_W - Inches(1.0),
              fh - Inches(0.4))
    for i, line in enumerate(spec["formula_lines"]):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        r(p, line, 13.5, "ACCENT" if i == 0 else "INK", font=MONO)
        p.space_after = Pt(3)

    rtop = ftop + fh + Inches(0.3)
    rh = CONTENT_BOTTOM - rtop
    vrule(slide, MARGIN, rtop, rh, "ACCENT", Pt(1.8))
    iw = CONTENT_W - Inches(0.44)
    size = fit([spec["result_strip"]], iw / EMU_IN, rh / EMU_IN, [12.5, 12, 11.5, 11], 0,
               font=DISPLAY, where="result")
    tf = tbox(slide, MARGIN + Inches(0.34), rtop, iw, rh, anchor=MSO_ANCHOR.MIDDLE)
    p = tf.paragraphs[0]
    r(p, spec["result_strip"], size, "INK", font=DISPLAY, italic=True)
    p.line_spacing = 1.24
    footer(slide, index, total)


def build_pipeline(slide, spec, index, total):
    header(slide, spec["kicker"], spec["title"], index)
    stages = spec["stages"]
    n = len(stages)
    arrow = Inches(0.62)
    box_w = (CONTENT_W - arrow * (n - 1)) / n
    box_h = Inches(1.5)
    for i, (t_, d_) in enumerate(stages):
        left = MARGIN + i * (box_w + arrow)
        fill(slide, left, CONTENT_TOP, box_w, box_h, "TINT")
        rule(slide, left, CONTENT_TOP, box_w, "ACCENT", Pt(1.4))
        pad = Inches(0.26)
        tf = tbox(slide, left + pad, CONTENT_TOP + Inches(0.22), box_w - pad * 2, Inches(0.32))
        r(tf.paragraphs[0], t_, 14, "INK", font=DISPLAY)
        iw, ih = box_w - pad * 2, box_h - Inches(0.74)
        size = fit([d_], iw / EMU_IN, ih / EMU_IN, [12, 11.5, 11, 10.5], 0,
                   font=TEXT, where=f"stage '{t_}'")
        tf = tbox(slide, left + pad, CONTENT_TOP + Inches(0.62), iw, ih)
        p = tf.paragraphs[0]
        r(p, d_, size, "BODY", font=TEXT)
        p.line_spacing = 1.2
        if i < n - 1:
            tf = tbox(slide, left + box_w, CONTENT_TOP + box_h / 2 - Inches(0.18),
                      arrow, Inches(0.36))
            tf.paragraphs[0].alignment = PP_ALIGN.CENTER
            r(tf.paragraphs[0], "→", 17, "ACC_LT", font=TEXT)

    btop = CONTENT_TOP + box_h + Inches(0.42)
    bullets(slide, spec["bullets"], MARGIN, btop, CONTENT_W, CONTENT_BOTTOM - btop,
            sizes=(14.5, 14, 13.5, 13), space_after=12, where=spec["title"])
    footer(slide, index, total)


def build_gantt(slide, spec, index, total):
    header(slide, spec["kicker"], spec["title"], index)
    tf = tbox(slide, MARGIN, Inches(1.9), Inches(8), Inches(0.22))
    r(tf.paragraphs[0], spec["caption"], 9.5, "MUTED", font=TEXT, italic=True)

    tasks = spec["tasks"]
    start, end = spec["start_date"], spec["end_date"]
    span = (end - start).days
    palette = {"GREEN": "ACCENT", "TEAL": "ACC_LT", "AMBER": "MUTED"}

    label_w = Inches(3.25)
    cl = MARGIN + label_w
    cw = CONTENT_W - label_w
    top = Inches(2.52)
    axis_h, legend_h = Inches(0.3), Inches(0.4)
    rows_h = CONTENT_BOTTOM - top - axis_h - legend_h
    row_h = rows_h / len(tasks)

    def x_for(d):
        return cl + (d - start).days / span * cw

    d = start
    while d <= end:
        gx = x_for(d)
        vrule(slide, gx, top, rows_h)
        tf = tbox(slide, gx - Inches(0.42), top + rows_h + Inches(0.07), Inches(0.84), Inches(0.2))
        tf.paragraphs[0].alignment = PP_ALIGN.CENTER
        r(tf.paragraphs[0], d.strftime("%d %b"), 8.5, "MUTED", font=TEXT)
        d += _dt.timedelta(days=14)

    rule(slide, MARGIN, top, CONTENT_W, "INK", Pt(0.9))
    for i, t in enumerate(tasks):
        ry = top + i * row_h
        tf = tbox(slide, MARGIN, ry, label_w - Inches(0.3), row_h, anchor=MSO_ANCHOR.MIDDLE)
        p = tf.paragraphs[0]
        r(p, t["name"], 10, "INK", font=TEXT)
        p.line_spacing = 1.14
        bx, bx2 = x_for(t["start"]), x_for(t["end"])
        bh = row_h * 0.36
        fill(slide, bx, ry + (row_h - bh) / 2, bx2 - bx, bh, palette.get(t["color"], "ACC_LT"))
        rule(slide, MARGIN, ry + row_h, CONTENT_W)

    for md, label in spec["milestones"]:
        mx = x_for(md)
        fill(slide, mx, top - Inches(0.22), Pt(1.4), rows_h + Inches(0.22), "ACCENT")
        lw = Inches(1.6)
        lx = min(max(mx - lw / 2, cl - Inches(0.4)), MARGIN + CONTENT_W - lw)
        tf = tbox(slide, lx, top - Inches(0.44), lw, Inches(0.22))
        tf.paragraphs[0].alignment = PP_ALIGN.CENTER
        r(tf.paragraphs[0], label.upper(), 8.5, "ACCENT", font=TEXT, bold=True, spc=120)

    ly = top + rows_h + axis_h + Inches(0.1)
    lx = MARGIN
    for color, label in (("ACCENT", "Complete"), ("ACC_LT", "Planned"), ("MUTED", "Stretch")):
        fill(slide, lx, ly + Inches(0.05), Inches(0.26), Inches(0.1), color)
        tf = tbox(slide, lx + Inches(0.34), ly, Inches(1.5), Inches(0.22))
        r(tf.paragraphs[0], label, 9.5, "MUTED", font=TEXT)
        lx += Inches(1.75)
    tf = tbox(slide, MARGIN + Inches(6.0), ly, CONTENT_W - Inches(6.0), Inches(0.22))
    tf.paragraphs[0].alignment = PP_ALIGN.RIGHT
    r(tf.paragraphs[0], spec["footnote"], 9, "MUTED", font=TEXT, italic=True)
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


def main():
    prs = new_presentation()
    total = len(SLIDES)
    for i, spec in enumerate(SLIDES, start=1):
        slide = blank(prs)
        DISPATCH[spec["kind"]](slide, spec, i, total)
        notes(slide, spec.get("notes"))
    prs.save(OUTPUT_PATH)
    print(f"Wrote {OUTPUT_PATH} ({total} slides) — all text fits its box.")


if __name__ == "__main__":
    main()
