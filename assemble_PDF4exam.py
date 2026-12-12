#!/usr/bin/env python3
"""Build a per-student exam PDF from lean seed page templates.

Pipeline:

  1. Take one or more lean raw PDFs, NO page numbers. In order they are the
     templates A, B, C, ... (1st positional = A, 2nd = B, ...).
     Or name no PDF and give --paper <paper.json>: the front (A) and the back
     (B) are then drawn from the paper file the template designer saved,
     exactly as the designer showed them (paper_pdf.py).
  2. Build one student booklet from those templates:
       - with --pattern ABBBBBBB: page 1 = A, then 7x B  -> 8 pages (the pattern
         IS the per-student page sequence; -x is ignored).
       - without --pattern (original behaviour): exactly two templates FRONT BACK
         replicated -x times -> [A B] * X.
  3. Stamp page numbers 1..N onto that booklet -> numbering RESTARTS per student
     (every student gets pages 1, 2, 3, ...).
  4. Replicate the numbered booklet for S students.
  5. Stamp a unique 2 cm QR code on every page. The payload for a regular sheet is
        <institution>-<doctype>-<template_version>-<package_prefix><pkg:06d>-S<sheet:02d>-<side>
     e.g. HRW-A-V1-P000427-S03-F, where the package id is per-student and the
     sheet/side are derived from the page assuming double-sided printing
     (2 pages per physical sheet: odd page = side F/front, even = side B/back).
  6. If a Matrikel file is given (--matrikel <file>, one number per line), print
     each student's Matrikel number to the right of the QR on every one of their pages.

Page numbers cannot be found and replaced in a finished template, which is
exactly why the templates must start numberless: we *add* numbers in step 3
rather than replace.

Positions are counted from the page's bottom-left corner in PostScript points
(1 cm = 28.3465 pt), the way the flags give them:
  * text "from bottom-left": the baseline starts at (x from the left, y from
    the bottom);
  * text "from bottom-right" / "from top-right": the right end stands dx from
    the right page edge, the baseline dy from the bottom / from the top;
  * the QR image fills the square (x, y)-(x+size, y+size).

Needs PyMuPDF and qrcode (requirements.txt). No other program is called.
"""
import argparse
import os
import shutil
import sys
import tempfile

import fitz  # PyMuPDF

# QR rendering is shared with the CSV generator living next to this file.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gen_qrcode_numbers import make_qr  # noqa: E402
import paper_pdf  # noqa: E402

PT_PER_CM = 72.0 / 2.54
# The 14 standard PDF fonts under the names the flags take -> PyMuPDF's names.
_FONTS = {
    "helvetica": "helv", "helvetica-bold": "hebo", "helvetica-oblique": "heit",
    "helvetica-boldoblique": "hebi",
    "courier": "cour", "courier-bold": "cobo", "courier-oblique": "coit",
    "courier-boldoblique": "cobi",
    "times-roman": "tiro", "times-bold": "tibo", "times-italic": "tiit",
    "times-bolditalic": "tibi", "symbol": "symb", "zapfdingbats": "zadb",
}


def _font(name):
    return _FONTS.get(name.lower(), name)


def page_count(pdf):
    with fitz.open(pdf) as d:
        return len(d)


def _prep(page):
    """Close the template's own drawing state, so that what we add is not
    moved, scaled or coloured by something the template left open."""
    if not page.is_wrapped:
        page.wrap_contents()


def stamp_qr(page, png, x_cm, y_cm, size_cm):
    """Draw `png` into the square at (x_cm, y_cm) from the page's bottom-left."""
    x = x_cm * PT_PER_CM
    y = y_cm * PT_PER_CM
    s = size_cm * PT_PER_CM
    h = page.rect.height
    _prep(page)
    page.insert_image(fitz.Rect(x, h - y - s, x + s, h - y), filename=png)


def text_bottomleft(page, text, x_pt, y_pt, font, size):
    """`text` with its baseline starting at (x_pt, y_pt) from the bottom-left."""
    _prep(page)
    page.insert_text(fitz.Point(x_pt, page.rect.height - y_pt), text,
                     fontname=_font(font), fontsize=size)


def text_bottomright(page, text, dx_pt, dy_pt, font, size):
    """`text` right-aligned dx from the right edge, baseline dy from the bottom."""
    w = fitz.get_text_length(text, fontname=_font(font), fontsize=size)
    _prep(page)
    page.insert_text(fitz.Point(page.rect.width - dx_pt - w, page.rect.height - dy_pt),
                     text, fontname=_font(font), fontsize=size)


def text_topright(page, text, dx_pt, dy_pt, font, size):
    """`text` right-aligned dx from the right edge, baseline dy from the top."""
    w = fitz.get_text_length(text, fontname=_font(font), fontsize=size)
    _prep(page)
    page.insert_text(fitz.Point(page.rect.width - dx_pt - w, dy_pt), text,
                     fontname=_font(font), fontsize=size)


def build_booklet(seq):
    """The template PDFs of `seq`, one after the other, as one document."""
    doc = fitz.open()
    for t in seq:
        with fitz.open(t) as src:
            doc.insert_pdf(src)
    return doc


def sheet_side(page):
    """Map a 1-based booklet page to (sheet_number, side).

    Assumes double-sided printing: 2 pages per physical sheet, odd page = side F
    (front), even page = side B (back). For single-sided templates instead, use
    `return page, "F"` here (each page becomes its own sheet, always side F)."""
    sheet = (page - 1) // 2 + 1
    side = "F" if page % 2 == 1 else "B"
    return sheet, side


def regular_payload(args, pkg_number, page):
    """Build the QR payload string for a regular sheet, e.g. HRW-A-V1-P000427-S03-F."""
    sheet, side = sheet_side(page)
    return (f"{args.institution}-{args.doctype}-{args.template_version}-"
            f"{args.package_prefix}{pkg_number:06d}-S{sheet:02d}-{side}")


def ensure_qr(qr_dir, payload, size_cm, dpi, border):
    """Return the path to the QR PNG for `payload`, generating it if missing."""
    path = os.path.join(qr_dir, f"{payload}.png")
    if not os.path.exists(path):
        make_qr(payload, path, size_cm, dpi, border)
    return path


def resolve_matrikels(args, parser):
    """Read Matrikel numbers from --matrikel: either one number per line, or a
    German CSV (';' separated) whose FIRST column holds the Matrikel number."""
    if not args.matrikel:
        return None
    if not os.path.isfile(args.matrikel):
        parser.error(f"--matrikel file not found: {args.matrikel}")
    nums = []
    with open(args.matrikel, encoding="utf-8-sig") as f:
        for ln in f:
            ln = ln.strip()
            if not ln:
                continue
            first = ln.split(";", 1)[0].strip().strip('"').strip()
            if first:
                nums.append(first)
    if not nums:
        parser.error(f"--matrikel file is empty: {args.matrikel}")
    return nums


def build_sequence(args, parser):
    """Return the ordered list of template paths making up one student booklet."""
    templates = args.templates
    if args.pattern:
        seq = []
        for ch in args.pattern.strip().upper():
            if not ("A" <= ch <= "Z"):
                parser.error(f"--pattern letter {ch!r} is not A-Z")
            idx = ord(ch) - ord("A")
            if idx >= len(templates):
                parser.error(f"--pattern uses '{ch}' but only {len(templates)} "
                             f"template(s) were given")
            seq.append(templates[idx])
        return seq, f"pattern {args.pattern.strip().upper()}"
    # original behaviour: FRONT BACK replicated X times
    if len(templates) != 2:
        parser.error("without --pattern you must pass exactly two templates: FRONT BACK")
    if not args.replicate:
        parser.error("-x/--replicate is required when --pattern is not given")
    return [templates[0], templates[1]] * args.replicate, f"front+back x{args.replicate}"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("templates", nargs="*",
                   help="lean seed PDFs with NO page numbers, in order A B C ... "
                        "(without --pattern: exactly two = FRONT BACK). "
                        "None at all: give --paper")
    p.add_argument("--paper", metavar="PAPER",
                   help="paper.json, the designer's paper file (or the folder holding it): "
                        "draw the front (A) and the back (B) from it instead of "
                        "naming template PDFs")
    p.add_argument("--pattern",
                   help="page sequence over template letters, e.g. ABBBBBBB "
                        "(A=1st template, B=2nd, ...). If omitted: FRONT BACK x -x.")
    p.add_argument("-s", "--students", type=int,
                   help="number of students (optional if --matrikel file given)")
    p.add_argument("-x", "--replicate", type=int,
                   help="sheet replications in default FRONT/BACK mode")
    p.add_argument("-o", "--output", required=True, help="final merged PDF path")
    # --- QR payload components (regular sheet) ---
    # payload = <institution>-<doctype>-<template_version>-<package_prefix><pkg:06d>-S<sheet:02d>-<side>
    #           e.g. HRW-A-V1-P000427-S03-F
    p.add_argument("--institution", default="HRW",
                   help="institution code, 1st QR field (default: HRW)")
    p.add_argument("--doctype", default="A",
                   help="document-type code, 2nd QR field (default: A)")
    p.add_argument("--template-version", default="V1",
                   help="template-version code, 3rd QR field (default: V1)")
    p.add_argument("--package-prefix", default="P",
                   help="prefix letter for the unique package id, 4th QR field (default: P)")
    p.add_argument("--package-start", type=int, default=1,
                   help="package number for the first student; increments by 1 per "
                        "student (e.g. --package-start 427 -> P000427, P000428, ...)")
    p.add_argument("--idsymbol",
                   help="(deprecated, ignored) old QR id prefix; kept so existing "
                        "command lines still parse")

    p.add_argument("--matrikel",
                   help="path to a Matrikel file: either one number per line, or a "
                        "German CSV (';' separated) whose first column is the Matrikel "
                        "number; sets the student count and is printed right of each QR")
    p.add_argument("--mat-font", default="Helvetica", help="Matrikel font")
    p.add_argument("--mat-size", type=int, default=11, help="Matrikel font size")
    p.add_argument("--mat-gap-cm", type=float, default=0.3,
                   help="gap between QR right edge and Matrikel text, cm (default: 0.3)")

    # --- human-readable QR payload printed next to the QR on every side ---
    p.add_argument("--no-qr-label", action="store_true",
                   help="do NOT print the QR payload as visible text next to the QR "
                        "(the label is printed by default as a fallback if the QR is "
                        "unreadable)")
    p.add_argument("--label-font", default="Helvetica", help="QR-label font")
    p.add_argument("--label-size", type=int, default=9, help="QR-label font size")

    # --- package number printed on each cover page (page 1 of every booklet) ---
    p.add_argument("--no-cover-number", action="store_true",
                   help="do NOT print the package number on the cover page")
    p.add_argument("--cover-num-prefix", default="",
                   help="text placed before the package number on the cover, "
                        "e.g. 'Paket ' -> 'Paket P000427' (default: none)")
    p.add_argument("--cover-num-font", default="Helvetica", help="cover package-number font")
    p.add_argument("--cover-num-size", type=int, default=14, help="cover package-number font size")
    p.add_argument("--cover-num-dx", type=float, default=36.0,
                   help="cover package-number offset from top-right corner, X pt (default: 36)")
    p.add_argument("--cover-num-dy", type=float, default=36.0,
                   help="cover package-number offset from top-right corner, Y pt (default: 36)")

    p.add_argument("--qr-dir", default="qrcodes", help="dir for QR PNGs (default: ./qrcodes)")
    # Defaults place the QR lower-left, right below the frame, flush to its left
    # border (HRW template: frame left = 0.95 cm, frame bottom = 2.22 cm from
    # page bottom; a 2 cm QR with a 0.1 cm gap sits at y = 0.12 cm).
    p.add_argument("--qr-x-cm", type=float, default=0.95,
                   help="QR bottom-left X from page-left, cm (default: 0.95 = frame left border)")
    p.add_argument("--qr-y-cm", type=float, default=0.12,
                   help="QR bottom-left Y from page-bottom, cm (default: 0.12 = below frame bottom)")
    p.add_argument("--qr-size-cm", type=float, default=2.0, help="QR edge length, cm")
    p.add_argument("--dpi", type=int, default=300, help="QR PNG resolution")
    p.add_argument("--border", type=int, default=4, help="QR quiet-zone modules")

    p.add_argument("--num-font", default="Helvetica", help="page-number font")
    p.add_argument("--num-size", type=int, default=12, help="page-number font size")
    p.add_argument("--num-dx", type=float, default=36.0,
                   help="page-number offset from bottom-right corner, X pt (default: 36)")
    p.add_argument("--num-dy", type=float, default=28.0,
                   help="page-number offset from bottom-right corner, Y pt (default: 28)")
    p.add_argument("--no-numbers", action="store_true", help="skip page numbering")

    p.add_argument("--keep-temp", action="store_true", help="keep the working directory")
    args = p.parse_args(argv)

    # the output is a PDF: name it so
    if os.path.splitext(args.output)[1].lower() != ".pdf":
        args.output += ".pdf"
        print(f"note: output has no .pdf extension, writing to {args.output}")

    # --- resolve students / matrikels ---
    matrikels = resolve_matrikels(args, p)
    if matrikels is not None:
        if args.students is not None and args.students != len(matrikels):
            p.error(f"--students ({args.students}) != number of Matrikel entries "
                    f"({len(matrikels)})")
        students = len(matrikels)
    else:
        if args.students is None:
            p.error("either -s/--students or --matrikel <file> is required")
        students = args.students
    if students < 1:
        p.error("need at least one student")

    # --- templates: PDFs named on the command line, or drawn from --paper ---
    paper_dir = None
    if args.templates and args.paper:
        p.error("name template PDFs or give --paper, not both")
    if not args.templates:
        if not args.paper:
            p.error("no templates: name the template PDFs or give --paper <paper.json>")
        paper_dir = tempfile.mkdtemp(prefix="klausur_paper_")
        try:
            args.templates = paper_pdf.write_templates(args.paper, paper_dir)
        except paper_pdf.PaperError as e:
            shutil.rmtree(paper_dir, ignore_errors=True)
            p.error(str(e))
        print(f"paper: front and back drawn from {paper_pdf.settings_path(args.paper)}")

    for t in args.templates:
        if not os.path.isfile(t):
            p.error(f"template not found: {t}")

    work = tempfile.mkdtemp(prefix="klausur_") if args.keep_temp else None
    try:
        # --- resolve the booklet page sequence ---
        seq, mode_desc = build_sequence(args, p)
        pages_per_student = sum(page_count(t) for t in seq)
        print(f"booklet: {mode_desc} -> {pages_per_student} pages/student"
              f"  x {students} students = {pages_per_student * students} pages total"
              f"{'  (+Matrikel)' if matrikels else ''}")

        os.makedirs(args.qr_dir, exist_ok=True)

        # 1. build the raw booklet from the template sequence (no numbers)
        # 2. stamp page numbers 1..pages_per_student -> restarts per student
        numbered = build_booklet(seq)
        if not args.no_numbers:
            for i, page in enumerate(numbered, start=1):
                text_bottomright(page, str(i), args.num_dx, args.num_dy,
                                 args.num_font, args.num_size)
        numbered_bytes = numbered.tobytes()
        numbered.close()
        if work:
            with open(os.path.join(work, "numbered.pdf"), "wb") as f:
                f.write(numbered_bytes)

        # Text placed to the right of the QR, vertically centred on it. When both
        # the Matrikel and the QR label are printed, stack them on two lines.
        text_x = (args.qr_x_cm + args.qr_size_cm + args.mat_gap_cm) * PT_PER_CM
        center_y = (args.qr_y_cm + args.qr_size_cm / 2) * PT_PER_CM
        want_label = not args.no_qr_label
        want_matrikel = bool(matrikels)
        if want_matrikel and want_label:
            line_h = max(args.mat_size, args.label_size) * 1.15
            mat_y = center_y + line_h / 2 - 0.35 * args.mat_size
            label_y = center_y - line_h / 2 - 0.35 * args.label_size
        else:
            mat_y = center_y - 0.35 * args.mat_size
            label_y = center_y - 0.35 * args.label_size

        # 3. per student: a copy of the numbered booklet, a unique QR on each page,
        #    plus (by default) the human-readable payload next to it as a fallback.
        # 4. all students, one after the other, into the final document
        final = fitz.open()
        for s in range(1, students + 1):
            pkg_number = args.package_start + (s - 1)
            sd = fitz.open("pdf", numbered_bytes)
            for pno, page in enumerate(sd, start=1):
                payload = regular_payload(args, pkg_number, pno)
                png = ensure_qr(args.qr_dir, payload,
                                args.qr_size_cm, args.dpi, args.border)
                stamp_qr(page, png, args.qr_x_cm, args.qr_y_cm, args.qr_size_cm)
                if want_label:
                    text_bottomleft(page, payload, text_x, label_y,
                                    args.label_font, args.label_size)
                if want_matrikel:
                    text_bottomleft(page, matrikels[s - 1], text_x, mat_y,
                                    args.mat_font, args.mat_size)
            if not args.no_cover_number:
                cover_text = f"{args.cover_num_prefix}{args.package_prefix}{pkg_number:06d}"
                text_topright(sd[0], cover_text, args.cover_num_dx, args.cover_num_dy,
                              args.cover_num_font, args.cover_num_size)
            if work:
                sd.save(os.path.join(work, f"student_{s:03d}.pdf"))
            final.insert_pdf(sd)
            sd.close()
            print(f"  student {s}/{students} done", end="\r", flush=True)
        print()

        # garbage=4 also joins what the per-student copies have in common (the
        # template's fonts and logo), so that many booklets stay a few MB.
        final.save(args.output, garbage=4, deflate=True)
        n = len(final)
        final.close()
        print(f"wrote {args.output}  ({n} pages)")
    finally:
        if work:
            print(f"work dir kept: {work}")
        if paper_dir:
            shutil.rmtree(paper_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
