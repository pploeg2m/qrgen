#!/usr/bin/env python3
"""Build a stack of supplementary answer sheets, each with its own unique QR code.

Unlike the per-student exam booklets from assemble_PDF4exam.py, a supplementary
sheet is a STANDALONE physical sheet with two sides: a cover (front) and a back.
It has NO sheet-number field -- its unique id lives in the package-id field -- so
every side of every sheet carries its OWN QR code:

    <institution>-<doctype>-<template_version>-<prefix><id:06d>-<side>

e.g. HRW-X-V1-X000123-F (cover/front) and HRW-X-V1-X000123-B (back), both sharing
the same sheet id X000123 and differing only in the side letter.

The sheet is built front-then-back, exactly like `--pattern AB` in the main
assembler: pass a FRONT template and a BACK template (each 1 page), or a single
2-page template. Page 1 -> front side (default F), page 2 -> back side (default B).
The side letters are configurable via --front-side / --back-side.

The QR renderer and the stamping helpers are shared with assemble_PDF4exam.py,
which must sit next to this file (as must gen_qrcode_numbers.py).

    assemble_supplementary.py FRONT [BACK] -n N -o OUT.pdf [options]

Or name no template and give --paper <paper.json>: the two sides are drawn
from the paper file the template designer saved (paper_pdf.py),
as in assemble_PDF4exam.py. --paper-pages picks which designer page goes on which
side: FB (default) = designer front + designer back, BB = the back page on both
sides (a sheet without the name header), F or B = a one-sided sheet.

    assemble_supplementary.py --paper paper.json -n N -o OUT.pdf
"""
import argparse
import os
import shutil
import sys
import tempfile

import fitz  # PyMuPDF

# Reuse the stamping helpers and QR renderer from the main assembler next to us.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from assemble_PDF4exam import (  # noqa: E402
    build_booklet, page_count, stamp_qr, text_bottomleft, text_topright, ensure_qr, PT_PER_CM,
)
import paper_pdf  # noqa: E402


def sup_payload(args, sheet_id, side):
    """Build the QR payload for one side of a supplementary sheet.

    e.g. HRW-X-V1-X000123-F (front) or HRW-X-V1-X000123-B (back)."""
    return (f"{args.institution}-{args.doctype}-{args.template_version}-"
            f"{args.sup_prefix}{sheet_id:06d}-{side}")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--paper", metavar="PAPER",
                   help="paper.json, the designer's paper file (or the folder holding it): "
                        "draw the sheet from it instead of naming template PDFs")
    p.add_argument("--paper-pages", default="FB", metavar="FB|BB|FF|BF|F|B",
                   help="with --paper: the designer page (F = its front, B = its back) "
                        "for the sheet's first and second side (default: FB)")
    p.add_argument("templates", nargs="*",
                   help="supplementary sheet template(s): either FRONT BACK (two "
                        "1-page PDFs, = pattern AB) or a single 1- or 2-page PDF. "
                        "The combined sheet must be 1 or 2 pages.")
    p.add_argument("-n", "--count", type=int, required=True,
                   help="number of supplementary sheets to generate")
    p.add_argument("-o", "--output", required=True, help="final merged PDF path")

    # --- QR payload fields (see module docstring) ---
    p.add_argument("--institution", default="HRW", help="1st QR field (default: HRW)")
    p.add_argument("--doctype", default="X", help="2nd QR field (default: X)")
    p.add_argument("--template-version", default="V1", help="3rd QR field (default: V1)")
    p.add_argument("--sup-prefix", default="X",
                   help="prefix letter for the unique sheet id (default: X)")
    p.add_argument("--sup-start", type=int, default=1,
                   help="id for the first sheet; increments by 1 "
                        "(e.g. --sup-start 123 -> X000123, X000124, ...)")
    p.add_argument("--front-side", default="F",
                   help="side letter for the cover/front (page 1) (default: F)")
    p.add_argument("--back-side", default="B",
                   help="side letter for the back (page 2) (default: B)")

    # --- QR placement / rendering (same defaults as assemble_PDF4exam.py) ---
    p.add_argument("--qr-dir", default="qrcodes", help="dir for QR PNGs (default: ./qrcodes)")
    p.add_argument("--qr-x-cm", type=float, default=0.95,
                   help="QR bottom-left X from page-left, cm (default: 0.95)")
    p.add_argument("--qr-y-cm", type=float, default=0.12,
                   help="QR bottom-left Y from page-bottom, cm (default: 0.12)")
    p.add_argument("--qr-size-cm", type=float, default=2.0, help="QR edge length, cm")
    p.add_argument("--dpi", type=int, default=300, help="QR PNG resolution")
    p.add_argument("--border", type=int, default=4, help="QR quiet-zone modules")

    # --- readable payload label printed next to the QR (fallback if QR unreadable) ---
    p.add_argument("--no-qr-label", action="store_true",
                   help="do NOT print the QR payload as readable text next to the QR")
    p.add_argument("--label-font", default="Helvetica", help="QR-label font")
    p.add_argument("--label-size", type=int, default=9, help="QR-label font size")
    p.add_argument("--mat-gap-cm", type=float, default=0.3,
                   help="gap between QR right edge and label text, cm (default: 0.3)")

    # --- unique sheet id printed on the front (cover) page ---
    p.add_argument("--no-sup-number", action="store_true",
                   help="do NOT print the sheet id on the cover page")
    p.add_argument("--sup-num-prefix", default="",
                   help="text before the sheet id on the cover, e.g. 'Zusatz ' "
                        "-> 'Zusatz X000123' (default: none)")
    p.add_argument("--sup-num-font", default="Helvetica", help="cover sheet-id font")
    p.add_argument("--sup-num-size", type=int, default=14, help="cover sheet-id font size")
    p.add_argument("--sup-num-dx", type=float, default=36.0,
                   help="cover sheet-id offset from top-right corner, X pt (default: 36)")
    p.add_argument("--sup-num-dy", type=float, default=36.0,
                   help="cover sheet-id offset from top-right corner, Y pt (default: 36)")

    p.add_argument("--keep-temp", action="store_true", help="keep the working directory")
    args = p.parse_args(argv)

    # the output is a PDF: name it so
    if os.path.splitext(args.output)[1].lower() != ".pdf":
        args.output += ".pdf"
        print(f"note: output has no .pdf extension, writing to {args.output}")

    if args.count < 1:
        p.error("need at least one supplementary sheet (-n >= 1)")
    paper_dir = None
    if args.templates and args.paper:
        p.error("name template PDFs or give --paper, not both")
    if not args.templates:
        if not args.paper:
            p.error("no templates: name the template PDF(s) or give --paper <paper.json>")
        pick = args.paper_pages.strip().upper()
        if not (1 <= len(pick) <= 2) or set(pick) - set("FB"):
            p.error("--paper-pages takes one or two of the letters F and B, e.g. FB or BB")
        paper_dir = tempfile.mkdtemp(prefix="zusatz_paper_")
        try:
            front, back = paper_pdf.write_templates(args.paper, paper_dir)
        except paper_pdf.PaperError as e:
            shutil.rmtree(paper_dir, ignore_errors=True)
            p.error(str(e))
        args.templates = [front if ch == "F" else back for ch in pick]
        print(f"paper: pages {pick} drawn from {paper_pdf.settings_path(args.paper)}")
    if len(args.templates) > 2:
        p.error("give at most two templates: FRONT BACK (or a single 1-/2-page PDF)")
    for t in args.templates:
        if not os.path.isfile(t):
            p.error(f"template not found: {t}")

    total_pages = sum(page_count(t) for t in args.templates)
    if total_pages not in (1, 2):
        p.error(f"combined template is {total_pages} pages; a supplementary sheet must "
                f"be 1 (front only) or 2 (front+back). The payload has no sheet-number "
                f"field, so extra pages would collide -- give each sheet its own id.")

    # Side letter per page: page 1 = front, page 2 = back.
    side_of = {1: args.front_side, 2: args.back_side}

    os.makedirs(args.qr_dir, exist_ok=True)

    # Label position: to the right of the QR, vertically centred on it.
    text_x = (args.qr_x_cm + args.qr_size_cm + args.mat_gap_cm) * PT_PER_CM
    label_y = (args.qr_y_cm + args.qr_size_cm / 2) * PT_PER_CM - 0.35 * args.label_size
    want_label = not args.no_qr_label

    sides_desc = "+".join(side_of[i] for i in range(1, total_pages + 1))
    print(f"supplementary: {total_pages}-side sheet ({sides_desc}) x {args.count} "
          f"sheets = {total_pages * args.count} pages total  "
          f"(ids {args.sup_prefix}{args.sup_start:06d}.."
          f"{args.sup_prefix}{args.sup_start + args.count - 1:06d})")

    work = tempfile.mkdtemp(prefix="supp_") if args.keep_temp else None
    try:
        # Build the base sheet once (front then back), then copy it per sheet.
        base = build_booklet(args.templates)
        base_bytes = base.tobytes()
        base.close()
        if work:
            with open(os.path.join(work, "sheet_base.pdf"), "wb") as f:
                f.write(base_bytes)

        final = fitz.open()
        for i in range(args.count):
            sheet_id = args.sup_start + i
            sd = fitz.open("pdf", base_bytes)
            for pno, page in enumerate(sd, start=1):
                payload = sup_payload(args, sheet_id, side_of[pno])
                png = ensure_qr(args.qr_dir, payload,
                                args.qr_size_cm, args.dpi, args.border)
                stamp_qr(page, png, args.qr_x_cm, args.qr_y_cm, args.qr_size_cm)
                if want_label:
                    text_bottomleft(page, payload, text_x, label_y,
                                    args.label_font, args.label_size)
            if not args.no_sup_number:
                num_text = f"{args.sup_num_prefix}{args.sup_prefix}{sheet_id:06d}"
                text_topright(sd[0], num_text, args.sup_num_dx, args.sup_num_dy,
                              args.sup_num_font, args.sup_num_size)
            if work:
                sd.save(os.path.join(work, f"supp_{sheet_id:06d}.pdf"))
            final.insert_pdf(sd)
            sd.close()
            print(f"  sheet {i + 1}/{args.count} "
                  f"(id {args.sup_prefix}{sheet_id:06d}) done", end="\r", flush=True)
        print()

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
