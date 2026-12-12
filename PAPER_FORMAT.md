# The paper file: `paper.json`

`paper.json` describes one exam paper: its front page and its back page.
`template_designer.html` writes it ("Save settings", "Save paper to folder").
Any program may read it. A scan pipeline learns from it where the frame, the
answer area and the tick circles are. A printing tool draws both pages from it.

The file is JSON, UTF-8. `paper.schema.json` is its JSON Schema.

## What a reader may rely on

| Entry | Meaning |
|-------|---------|
| `format` | always `"qrgen-paper"` |
| `format_version` | whole number, `1` today (see [Versions](#versions)) |
| `layout` | where things are on the page: for reading scans |
| `pages` | what is drawn on the page: for printing |

Every other top-level entry (`variant`, `g`, `front`, `back`, `cli`, `logo`,
`ui`) is the designer's own state. "Load settings" restores a session from it.
It may change with any release of the designer: do not read it.

The `cli` entry holds what was typed into the designer's "Script flags", file
names included. Look at it before you pass a paper file on.

## Coordinates

In `layout` and in `pages`:

- lengths and positions are millimetres (`"unit": "mm"`);
- the origin is the page's top-left corner, y grows downwards
  (`"origin": "top-left"`);
- `page` is `[width, height]` of the page, `[210, 297]` for A4;
- text sizes are points (1 pt = 25.4 / 72 mm);
- colours are `"#rrggbb"`.

## `layout`: the page for reading scans

```json
"layout": {
  "unit": "mm", "origin": "top-left", "page": [210, 297],
  "tasks": 7, "pages": 14,
  "front": {
    "file": "frontFv2.pdf",
    "frame": { "left": 10.2, "right": 200.2, "top": 55.65, "bottom": 272.93 },
    "answer_top": 69.25,
    "circles": [ { "task": 1, "cx": 42.1, "cy": 59.468, "r": 1.4 },
                 { "task": 0, "cx": 147.1, "cy": 59.468, "r": 1.4 } ]
  },
  "back": { "file": "backFv2.pdf", "frame": { }, "answer_top": 28.47, "circles": [ ] }
}
```

| Entry | Meaning |
|-------|---------|
| `tasks` | number of tasks the task bar offers; `0` when no side has a task bar |
| `pages` | pages of one booklet as the designer plans it: 2 × `tasks`, one sheet per task |
| `front`, `back` | the two sides of a sheet |
| `file` | file name of this side's PDF |
| `frame` | the printed frame around task bar and answer area: the centre lines of its four rules |
| `answer_top` | y of the answer area's top rule. From here down to `frame.bottom` the students write. Without a task bar it equals `frame.top` |
| `circles` | the tick circles of the task bar, left to right; empty without a task bar |
| `circles[].task` | the task a tick in this circle names, counted from 1. `0` is the circle "this page is not graded" |
| `circles[].cx`, `cy`, `r` | centre and radius of the circle |

The two sides can differ: each has its own frame, and the "not graded" circle
may be on one side only.

## `pages`: the page for printing

```json
"pages": {
  "unit": "mm", "origin": "top-left", "page": [210, 297],
  "fonts": { "R": "Helvetica", "B": "Helvetica-Bold", "I": "Helvetica-Oblique", "BI": "Helvetica-BoldOblique" },
  "logo": "data:image/jpeg;base64,…",
  "front": { "file": "frontFv2.pdf", "ops": [ ] },
  "back":  { "file": "backFv2.pdf",  "ops": [ ] }
}
```

| Entry | Meaning |
|-------|---------|
| `fonts` | the PDF base font per text style: regular, bold, italic, bold italic. Always one of the 14 standard PDF fonts |
| `logo` | the picture of the `img` steps, a JPEG (grey or RGB) as a data URL; `null` when no page shows one |
| `file` | file name of this side's PDF |
| `ops` | the drawing steps of the side, drawn in this order (later steps lie on top) |

The steps are finished: every position is worked out, nothing is left to lay
out. Draw them as they are and the page is the one the designer showed.
The template PDFs the designer writes itself contain exactly these steps.

### Drawing steps

Each step is an object; `t` names its kind.

| `t` | Entries | Drawn as |
|-----|---------|----------|
| `lines` | `c` colour, `w` line width, `segs` list of `[x1, y1, x2, y2]` | straight lines, butt ends |
| `rect` | `x`, `y` top-left corner, `w`, `h`; `fill` colour and/or `stroke` colour with `sw` line width | rectangle, filled first, then outlined; the outline is centred on the edge |
| `circle` | `cx`, `cy`, `r`, `sw` line width | black outline, not filled |
| `poly` | `pts` list of `[x, y]`, `fill` colour | closed polygon, filled, no outline |
| `img` | `x`, `y` top-left corner, `w`, `h` | the `logo` picture, stretched to this box |
| `text` | `x`, `y`, `size` in points, `runs` list of `{ "s": text, "f": "R" \| "B" \| "I" \| "BI" }` | black text; `x`, `y` is the left end of the baseline; the runs follow each other on the line |

A `text` step may carry `maxX`: the x the text should stay left of. The
designer warns when it does not; a printing tool ignores the entry.

Text is limited to the characters of Windows-1252 (the encoding of the
standard PDF fonts). `paper_pdf.py` draws any other character as `?`.

A reader that meets a `t` it does not know must stop, not skip the step: the
page would come out incomplete.

## Versions

`format_version` is a whole number. It goes up by one when a reader of the old
version would read a new file wrongly:

- an entry of `layout` or `pages` is removed, renamed, or changes its meaning
  or unit;
- a new kind of drawing step appears.

It stays when entries are added. So a reader

1. takes a file whose `format` is `"qrgen-paper"`;
2. refuses a `format_version` above the one it was written for;
3. ignores entries it does not know.

## Older files

Until December 2026 the designer saved the file as
`template_designer_settings.json`, without `format` and `format_version`. Its
blocks are the ones described here, so a reader may take a file without
`format` as version 1, provided the block it needs is there:

| Saved | `layout` | `pages` | `format` |
|-------|----------|---------|----------|
| before 27 Nov 2026 | no | no | no |
| 27 Nov – 9 Dec 2026 | yes | no | no |
| 10 Dec 2026 until `paper.json` | yes | yes | no |
| as `paper.json` | yes | yes | yes |

"Load settings" in the current designer takes every one of them; saving again
writes a complete `paper.json`.

## Reading the file

Nothing but a JSON parser is needed:

```python
import json

def read_layout(path):
    with open(path, encoding="utf-8") as f:
        paper = json.load(f)
    if paper.get("format", "qrgen-paper") != "qrgen-paper":
        raise ValueError(f"{path} is not a paper file")
    if paper.get("format_version", 1) > 1:
        raise ValueError(f"{path} is newer than this reader")
    return paper["layout"]          # KeyError: saved before 27 Nov 2026
```

To draw the pages, see `paper_pdf.py`: it turns `pages` into the two PDFs and
needs only Python's standard library.

    python3 paper_pdf.py paper.json outdir/

## Checking a file

    python3 -c "import json, jsonschema; jsonschema.validate(json.load(open('paper.json')), json.load(open('paper.schema.json')))"

No output means the file fits format version 1 (needs `pip install jsonschema`).
The schema checks the four entries above and leaves the designer's state alone.
