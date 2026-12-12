# qrgen — exam paper with a QR code on every page

qrgen makes the paper for a written exam: answer sheets with a frame, a
squared grid and, if wanted, a task bar with tick circles, and on **every page
its own QR code**. After the exam the scanned pages can be sorted by machine:
the code says which booklet a page belongs to, which sheet it is and which side.

Three steps:

1. **Design the page** in `template_designer.html` (a browser page, nothing to install).
2. **Save the paper** as `paper.json`.
3. **Build the print file**: `assemble_PDF4exam.py` writes one PDF with a
   numbered, QR-stamped booklet per student.

```bash
python3 assemble_PDF4exam.py --paper paper.json --pattern ABBBBBBB -s 50 -o exam.pdf
```

→ 50 booklets of 8 pages: the designer's front page, then 7 times its back
page; 400 pages, each with its own code.

## Install

```bash
python3 -m pip install -r requirements.txt     # qrcode, PyMuPDF
```

Python 3. No other program is needed.

## 1. The template designer

Open `template_designer.html` in a browser. It works from the file, without a
server, and keeps its state in the browser.

- **Preset**: plain pages, or pages with a task bar.
- **Page layout**: grid cells, frame, header lines, logo, the task bar (number
  of tasks, circle size and spacing, an extra circle "this page is not graded").
- **Script flags**: everything `assemble_PDF4exam.py` takes. The preview shows
  what the script will stamp (QR code, its text, page number, package number),
  and the box at the bottom holds the finished command line.
- **Save settings** writes `paper.json`. **Load settings** reads it back, also
  the older `template_designer_settings.json`.
- **Save paper to folder** (Chrome, Edge) writes `paper.json` and both page
  PDFs into one folder.
- The two blue buttons download the front and the back page as PDF.
- **Full screen** (key `F`) shows the preview alone.

## 2. The paper file

`paper.json` is all another program needs to know about the paper:

- `layout`: where the frame, the answer area and the tick circles are, in
  millimetres. A scan pipeline reads this.
- `pages`: the finished drawing steps of both pages. A printing tool draws
  them; `paper_pdf.py` does it with Python's standard library alone.

[PAPER_FORMAT.md](PAPER_FORMAT.md) describes every entry;
[paper.schema.json](paper.schema.json) is the JSON Schema. The file names its
format (`"format": "qrgen-paper"`) and its version.

```bash
python3 paper_pdf.py paper.json outdir/      # the two template PDFs, as the designer shows them
```

## 3. The print file: `assemble_PDF4exam.py`

```
assemble_PDF4exam.py --paper paper.json  -o OUT.pdf [options]
assemble_PDF4exam.py TEMPLATE.pdf ...    -o OUT.pdf [options]
```

What it does:

1. Takes the page templates: front (A) and back (B) drawn from `--paper`, or
   the PDFs named on the command line, in order A, B, C, …
2. Puts one booklet together (`--pattern`, or `FRONT BACK` × `-x`).
3. Numbers its pages 1…N. Every booklet starts at 1 again.
4. Repeats the booklet per student.
5. Stamps a QR code on every page, lower left, with its text beside it.
6. Prints the package number on the first page of each booklet, top right.
7. With `--matrikel`, prints each student's Matrikel number beside the code.

Templates must come without page numbers: the script adds them.

### What a QR code says

```
<institution>-<doctype>-<template_version>-<package_prefix><package:06d>-S<sheet:02d>-<side>
HRW-A-V1-P000427-S03-F
```

- `P000427` is the booklet ("package"). `--package-start 427` gives the first
  booklet that number; the next gets 428, and so on. Choose a range that no
  other exam uses.
- `S03` is the sheet, `F` or `B` its side. The script assumes double-sided
  printing: page 1 and 2 are sheet 1 front and back, page 3 and 4 sheet 2, …
- `--institution`, `--doctype`, `--template-version`, `--package-prefix` set
  the other fields (defaults `HRW`, `A`, `V1`, `P`).

The same text stands beside the code, readable by eye and by OCR if a code is
damaged (`--no-qr-label` leaves it out).

### Pages of a booklet

| | |
|---|---|
| `--pattern ABBBBBBB` | the booklet, page by page: A = first template, B = second, … |
| `-x 8` (no pattern) | exactly two templates `FRONT BACK`, repeated 8 times: 16 pages |

With `--paper`, A is the designer's front page and B its back page.

### Students

Give `-s N`, or `--matrikel FILE`. The file is a plain list, one number per
line, or a `;`-separated CSV with the Matrikel number in the first column
(`sample_roster.csv`). Its lines set the number of booklets, in that order.
There is no header line: remove it first.

### Examples

```bash
# 15 booklets: a cover and 7 answer pages
python3 assemble_PDF4exam.py --paper paper.json --pattern ABBBBBBB -s 15 -o exam.pdf

# one booklet per line of the roster, Matrikel number printed on every page
python3 assemble_PDF4exam.py --paper paper.json --pattern ABBBBBBB \
  --matrikel sample_roster.csv --package-start 427 -o exam.pdf

# own template PDFs, front and back 8 times
python3 assemble_PDF4exam.py front.pdf back.pdf -x 8 -s 50 -o exam.pdf

# three templates: cover, then two answer layouts in turn
python3 assemble_PDF4exam.py cover.pdf lined.pdf grid.pdf --pattern ABCBC -s 30 -o exam.pdf

# a draft: no page numbers, the code somewhere else
python3 assemble_PDF4exam.py front.pdf back.pdf -x 4 -s 5 --no-numbers \
  --qr-x-cm 17.0 --qr-y-cm 0.5 --qr-size-cm 1.5 -o draft.pdf
```

### Options

| Option | Default | Meaning |
|--------|---------|---------|
| `--paper` | — | `paper.json` or the folder holding it, in place of template PDFs |
| `-o/--output` | *(required)* | the print file |
| `--pattern` | — | pages of a booklet over the template letters |
| `-x/--replicate` | — | repeats of `FRONT BACK` when there is no pattern |
| `-s/--students` | — | number of booklets (or `--matrikel`) |
| `--matrikel` | — | roster file; sets the number of booklets |
| `--package-start` | `1` | package number of the first booklet |
| `--institution` / `--doctype` / `--template-version` / `--package-prefix` | `HRW` / `A` / `V1` / `P` | fields of the QR text |
| `--qr-x-cm` / `--qr-y-cm` | `0.95` / `0.12` | lower-left corner of the code, from the page's lower-left corner |
| `--qr-size-cm` | `2.0` | edge of the code |
| `--dpi` / `--border` | `300` / `4` | resolution of the code's picture / quiet zone in modules |
| `--qr-dir` | `qrcodes` | folder for the code pictures (made when missing, reused when there) |
| `--no-qr-label`, `--label-font`, `--label-size` | Helvetica 9 | the QR text beside the code |
| `--mat-font`, `--mat-size`, `--mat-gap-cm` | Helvetica 11, 0.3 | Matrikel number; gap between code and text |
| `--no-cover-number`, `--cover-num-prefix`, `--cover-num-font`, `--cover-num-size` | Helvetica 14 | package number on the first page |
| `--cover-num-dx` / `--cover-num-dy` | `36` / `36` | its distance from the top-right corner, points |
| `--no-numbers`, `--num-font`, `--num-size` | Helvetica 12 | page numbers |
| `--num-dx` / `--num-dy` | `36` / `28` | their distance from the bottom-right corner, points |
| `--keep-temp` | off | keep the numbered booklet and every student's PDF in a work folder |

Fonts are the 14 standard PDF fonts (`Helvetica`, `Helvetica-Bold`,
`Times-Roman`, `Courier`, …). `--idsymbol` from older command lines is still
accepted and ignored.

Lengths in cm are from the page's lower-left corner; 1 cm = 28.3465 points.
The default place of the code fits the bundled pages: below the frame, at
its left edge.

### Speed

Everything runs in one process. 50 booklets of 16 pages (800 pages) took 6
seconds on a 2021 laptop, 3 seconds when the code pictures were already there;
the file was 2.6 MB.

## Extra sheets: `assemble_supplementary.py`

For students who need more paper: loose sheets, each with its own number in
place of package and sheet.

```
HRW-X-V1-X000123-F        HRW-X-V1-X000123-B
```

```bash
python3 assemble_supplementary.py --paper paper.json -n 100 -o extra.pdf
python3 assemble_supplementary.py --paper paper.json --paper-pages BB -n 100 -o extra.pdf
python3 assemble_supplementary.py front.pdf back.pdf -n 100 --sup-start 500 -o extra.pdf
```

`--paper-pages` picks the designer page for the sheet's first and second side:
`FB` (default), `BB` (the page without the name header on both sides), `F` or
`B` for a one-sided sheet. `--sup-start` is the first sheet number,
`--sup-num-prefix "Zusatz "` puts a word before the number printed on the
sheet. The QR and label options are those of `assemble_PDF4exam.py`.

## Reading the codes back

Small tools from the first scan trials, kept for checking a print run
(`pip install -r requirements-readback.txt`):

| Script | Purpose |
|--------|---------|
| `qr_recover.py` | read a code from a scanned page: decoder, then OCR of the text beside it, then both again after straightening |
| `orient_pages.py` | turn every scanned page so that its code is lower left |
| `decode_audit_300.py` | decode every scanned page at 300 dpi and report what was read |
| `s01_qr_prototype.py` | first prototype: orientation and code per PDF page (`qr_results.json` is one of its outputs) |

`gen_qrcode_numbers.py` holds the QR renderer the assemblers use. Run on its
own it writes an index CSV with one code picture per row, in the first scheme
(`ID001-P01`), for a mail merge.

## Tests

```bash
python3 -m pip install -r requirements-dev.txt
python3 -m pytest tests
```

- the designer, run in node, and `paper_pdf.py` draw the same pages, byte for byte;
- `tests/data/paper.json` (the designer's defaults) fits the schema;
- the paper loader takes old files and refuses foreign or newer ones;
- both assemblers: every code is decoded from the rendered page, every stamp
  is measured.

The designer tests need `node` and are skipped without it.

## Files

- `template_designer.html` — the designer
- `PAPER_FORMAT.md`, `paper.schema.json` — the paper file
- `paper_pdf.py` — draws the two pages from a paper file
- `assemble_PDF4exam.py`, `assemble_supplementary.py` — the print files
- `front.pdf`, `back.pdf` — plain HRW answer pages as template PDFs;
  `frontFv2.docx` is the Word source of an earlier front page
- `sample_roster.csv` — an invented roster
- `tests/` — the tests

## Licence

MIT, see [LICENSE](LICENSE). The scripts use PyMuPDF, which is under the AGPL
(or a commercial licence from Artifex), and qrcode (BSD).
