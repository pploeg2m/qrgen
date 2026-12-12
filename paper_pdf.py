#!/usr/bin/env python3
"""Draw the two template pages from the paper file of the template designer.

template_designer.html saves the paper file, paper.json (PAPER_FORMAT.md
describes it). Beside the designer's own settings and the `layout` block for
scan pipelines it carries a `pages` block: per side the finished list of
drawing steps (lines, rectangles, circles, polygons, text, the logo), in
millimetres from the page's top-left corner, text sizes in points. It is the
list the designer draws its preview and its own PDF downloads from, so a page
written here is the page the designer showed when the file was saved. Nothing
is laid out here: change the paper in the designer and save again.

    python3 paper_pdf.py paper.json outdir/

writes the front and the back PDF under the file names the paper file carries.
assemble_PDF4exam.py --paper <paper file> uses write_templates() the same way.

A file saved before the format had a name (template_designer_settings.json,
no `format` entry) is read the same way.
"""
import base64
import json
import math
import os
import re
import sys

MM = 72 / 25.4            # points per millimetre
SETTINGS_FILE = "paper.json"
OLD_SETTINGS_FILE = "template_designer_settings.json"     # the name until December 2026
FORMAT = "qrgen-paper"
FORMAT_VERSION = 1        # the newest format version this script reads
# characters of Windows-1252 that the standard fonts carry outside Latin-1
WIN = {"…": 0x85, "–": 0x96, "—": 0x97, "„": 0x84, "“": 0x93, "”": 0x94, "‘": 0x91,
       "’": 0x92, "‚": 0x82, "€": 0x80, "•": 0x95, "‹": 0x8B, "›": 0x9B}


class PaperError(ValueError):
    """The settings file cannot be drawn; the message says what to do."""


def _n(v):
    """A number the way the designer writes it: 3 decimals, no trailing zeros."""
    r = math.floor(v * 1000 + 0.5) / 1000
    if r == int(r):
        return str(int(r))
    return repr(r)


def _rgb(hexcol):
    m = re.fullmatch(r"#?([0-9a-fA-F]{2})([0-9a-fA-F]{2})([0-9a-fA-F]{2})", hexcol or "")
    parts = m.groups() if m else ("00", "00", "00")
    return " ".join(_n(int(p, 16) / 255) for p in parts)


def _pdf_string(s):
    out = bytearray(b"(")
    for ch in str(s):
        c = WIN.get(ch, ord(ch))
        if ch not in WIN and (c > 255 or 0x80 <= c < 0xA0):
            c = 0x3F                                   # not in the font's encoding: "?"
        if c in (0x28, 0x29, 0x5C):
            out.append(0x5C)
        out.append(c)
    return bytes(out + b")")


def _jpeg_info(u):
    """(width, height, components) from the JPEG start-of-frame marker, or None."""
    if len(u) < 4 or u[0] != 0xFF or u[1] != 0xD8:
        return None
    i = 2
    while i + 9 < len(u):
        if u[i] != 0xFF:
            i += 1
            continue
        m = u[i + 1]
        if m == 0xFF:
            i += 1
            continue
        if 0xD0 <= m <= 0xD9:
            i += 2
            continue
        length = (u[i + 2] << 8) | u[i + 3]
        if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
            return ((u[i + 7] << 8) | u[i + 8], (u[i + 5] << 8) | u[i + 6], u[i + 9])
        i += 2 + length
    return None


def page_pdf(ops, page, fonts, logo_url, title):
    """One page as PDF bytes; the same content stream the designer writes."""
    width, height = page
    H = height * MM
    X = lambda v: _n(v * MM)
    Y = lambda v: _n(H - v * MM)
    font_id = {"R": "F1", "B": "F2", "I": "F3", "BI": "F4"}
    c = bytearray(b"0 J 0 j\n")
    has_img = False
    for o in ops:
        t = o.get("t")
        if t == "lines":
            c += f"{_rgb(o.get('c'))} RG {_n(o['w'] * MM)} w\n".encode()
            for s in o["segs"]:
                c += f"{X(s[0])} {Y(s[1])} m {X(s[2])} {Y(s[3])} l\n".encode()
            c += b"S\n"
        elif t == "rect":
            re_ = f"{X(o['x'])} {Y(o['y'] + o['h'])} {_n(o['w'] * MM)} {_n(o['h'] * MM)} re"
            if o.get("fill"):
                c += f"{_rgb(o['fill'])} rg {re_} f\n".encode()
            if o.get("stroke"):
                c += f"{_rgb(o['stroke'])} RG {_n(o['sw'] * MM)} w {re_} S\n".encode()
        elif t == "circle":
            x, y, r = o["cx"], o["cy"], o["r"]
            k = 0.5523 * r
            c += (f"0 0 0 RG {_n(o['sw'] * MM)} w {X(x + r)} {Y(y)} m "
                  f"{X(x + r)} {Y(y - k)} {X(x + k)} {Y(y - r)} {X(x)} {Y(y - r)} c "
                  f"{X(x - k)} {Y(y - r)} {X(x - r)} {Y(y - k)} {X(x - r)} {Y(y)} c "
                  f"{X(x - r)} {Y(y + k)} {X(x - k)} {Y(y + r)} {X(x)} {Y(y + r)} c "
                  f"{X(x + k)} {Y(y + r)} {X(x + r)} {Y(y + k)} {X(x + r)} {Y(y)} c h S\n").encode()
        elif t == "poly":
            pts = " ".join(f"{X(q[0])} {Y(q[1])} {'l' if i else 'm'}" for i, q in enumerate(o["pts"]))
            c += f"{_rgb(o['fill'])} rg {pts} h f\n".encode()
        elif t == "img":
            has_img = True
            c += f"q {_n(o['w'] * MM)} 0 0 {_n(o['h'] * MM)} {X(o['x'])} {Y(o['y'] + o['h'])} cm /Im1 Do Q\n".encode()
        elif t == "text":
            c += f"BT 0 0 0 rg {X(o['x'])} {Y(o['y'])} Td ".encode()
            c += b" ".join(f"/{font_id[r['f']]} {_n(o['size'])} Tf ".encode() + _pdf_string(r["s"]) + b" Tj"
                           for r in o["runs"])
            c += b" ET\n"
        else:
            raise PaperError(f"unknown drawing step {t!r}: this script is older than the designer that saved the file")
    logo = info = None
    if has_img:
        try:
            logo = base64.b64decode(logo_url[logo_url.index(",") + 1:])
            info = _jpeg_info(logo)
        except Exception:
            info = None
        if not info:
            raise PaperError("the page shows a logo, but the paper file carries no readable JPEG for it")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_n(width * MM)} {_n(H)}] /Resources << /Font "
             f"<< /F1 5 0 R /F2 6 0 R /F3 7 0 R /F4 8 0 R >>"
             + (" /XObject << /Im1 10 0 R >>" if logo else "") + " >> /Contents 4 0 R >>").encode(),
            (f"<< /Length {len(c)} >>".encode(), bytes(c))]
    for k in ("R", "B", "I", "BI"):
        objs.append(f"<< /Type /Font /Subtype /Type1 /BaseFont /{fonts[k]} /Encoding /WinAnsiEncoding >>".encode())
    objs.append(b"<< /Title " + _pdf_string(title) + b" /Producer (qrgen template designer) >>")
    if logo:
        w, h, nc = info
        objs.append((f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace "
                     f"/{'DeviceGray' if nc == 1 else 'DeviceRGB'} /BitsPerComponent 8 /Filter /DCTDecode "
                     f"/Length {len(logo)} >>".encode(), logo))
    out = bytearray(b"%PDF-1.4\n%\xE2\xE3\xCF\xD3\n")
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        if isinstance(o, tuple):
            out += f"{i} 0 obj\n".encode() + o[0] + b"\nstream\n" + o[1] + b"\nendstream\nendobj\n"
        else:
            out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offs:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R /Info 9 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def settings_path(path):
    """--paper may name the paper file or the folder it lies in. In a folder
    paper.json is taken, else the file under its older name."""
    if not os.path.isdir(path):
        return path
    old = os.path.join(path, OLD_SETTINGS_FILE)
    new = os.path.join(path, SETTINGS_FILE)
    return old if os.path.isfile(old) and not os.path.isfile(new) else new


def load_paper(path):
    """The paper file as a dict, after the checks PAPER_FORMAT.md asks of a
    reader: the format name if the file carries one, and its version."""
    path = settings_path(path)
    if not os.path.isfile(path):
        raise PaperError(f"paper file not found: {path}")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except ValueError as e:
        raise PaperError(f"{path} is not a paper file of the template designer ({e})")
    if not isinstance(data, dict):
        raise PaperError(f"{path} is not a paper file of the template designer")
    if "format" in data:                               # files saved before the format had a name carry none
        if data["format"] != FORMAT:
            raise PaperError(f"{path} is not a paper file of the template designer "
                             f"(format {data['format']!r}, expected {FORMAT!r})")
        version = data.get("format_version")
        if not isinstance(version, int) or isinstance(version, bool) or version < 1:
            raise PaperError(f"{path} carries no usable format_version ({version!r})")
        if version > FORMAT_VERSION:
            raise PaperError(f"{path} has format version {version}, this script reads up to "
                             f"{FORMAT_VERSION}: it is older than the designer that saved the file")
    return data


def load_pages(path):
    data = load_paper(path)
    path = settings_path(path)
    pages = data.get("pages")
    if not isinstance(pages, dict) or "front" not in pages or "back" not in pages:
        raise PaperError(f"{path} has no `pages` block: it was saved by an older designer. "
                         "Load it in the current template_designer.html and save it again.")
    return pages


def write_templates(path, outdir):
    """Write the front and the back page of the paper file `path` into
    `outdir`; returns the two PDF paths, front first (templates A and B)."""
    pages = load_pages(path)
    page = pages.get("page") or [210, 297]
    fonts = pages.get("fonts") or {"R": "Helvetica", "B": "Helvetica-Bold", "I": "Helvetica-Oblique",
                                   "BI": "Helvetica-BoldOblique"}
    out = []
    for side in ("front", "back"):
        name = os.path.basename(str(pages[side].get("file") or side + ".pdf"))
        if not name.lower().endswith(".pdf"):
            name += ".pdf"
        if out and os.path.basename(out[0]) == name:
            name = "back_" + name
        dest = os.path.join(outdir, name)
        with open(dest, "wb") as f:
            f.write(page_pdf(pages[side]["ops"], page, fonts, pages.get("logo"), re.sub(r"(?i)\.pdf$", "", name)))
        out.append(dest)
    return out


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    os.makedirs(sys.argv[2], exist_ok=True)
    try:
        for p in write_templates(sys.argv[1], sys.argv[2]):
            print("wrote", p)
    except PaperError as e:
        sys.exit(f"error: {e}")
