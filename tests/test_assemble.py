"""The two assemblers, run on the sample paper: every page carries its own QR
code, and every stamp sits where the flags say.

The PDFs are read back with PyMuPDF; the QR codes are decoded with OpenCV from
the rendered page, as a scanner would see them.
"""
import pytest

fitz = pytest.importorskip("fitz")
cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

import assemble_PDF4exam          # noqa: E402
import assemble_supplementary     # noqa: E402
from conftest import SAMPLE       # noqa: E402

PT_PER_CM = 72 / 2.54
TOL = 0.6            # points


def spans(page):
    """Every text span of the page: text -> (x0, x1, baseline y from the top)."""
    out = {}
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for s in line["spans"]:
                if s["text"].strip():
                    out[s["text"].strip()] = (s["origin"][0], s["bbox"][2], s["origin"][1])
    return out


def qr_on(page, x_cm=0.95, y_cm=0.12, size_cm=2.0):
    """Decode the QR in its square (a little margin around it), rendered at 300 dpi."""
    h, m = page.rect.height, 4
    x, y, s = x_cm * PT_PER_CM, y_cm * PT_PER_CM, size_cm * PT_PER_CM
    clip = fitz.Rect(x - m, h - y - s - m, x + s + m, h - y + m) & page.rect
    pix = page.get_pixmap(dpi=300, clip=clip, colorspace=fitz.csGRAY)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    img = cv2.copyMakeBorder(img, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=255)
    return cv2.QRCodeDetector().detectAndDecode(img)[0]


def square_image(page):
    """Bounding box of the page's one square picture (the QR code)."""
    boxes = [fitz.Rect(i["bbox"]) for i in page.get_image_info()]
    boxes = [b for b in boxes if abs(b.width - b.height) < 0.5]
    assert len(boxes) == 1
    return boxes[0]


def near(a, b):
    return abs(a - b) <= TOL


@pytest.fixture(scope="module")
def exam(tmp_path_factory):
    d = tmp_path_factory.mktemp("exam")
    (d / "roster.csv").write_text("90000001;Alster;Anna\n90000002;Bergmann;Ben\n", encoding="utf-8")
    out = d / "exam.pdf"
    assemble_PDF4exam.main(["--paper", SAMPLE, "--pattern", "ABAB", "--matrikel", str(d / "roster.csv"),
                            "--package-start", "427", "--qr-dir", str(d / "qr"), "-o", str(out)])
    with fitz.open(out) as doc:
        yield doc


def test_exam_has_a_booklet_per_student(exam):
    assert len(exam) == 2 * 4
    assert all(near(p.rect.width, 595.276) and near(p.rect.height, 841.89) for p in exam)


def test_exam_every_page_has_its_own_qr(exam):
    want = [f"HRW-A-V1-P{pkg:06d}-S{sheet:02d}-{side}"
            for pkg in (427, 428) for sheet in (1, 2) for side in "FB"]
    assert [qr_on(p) for p in exam] == want
    for p, payload in zip(exam, want):          # the payload stands beside the code as text
        assert payload in spans(p)


def test_exam_qr_square_is_where_the_flags_put_it(exam):
    for p in exam:
        box = square_image(p)
        assert near(box.x0, 0.95 * PT_PER_CM) and near(p.rect.height - box.y1, 0.12 * PT_PER_CM)
        assert near(box.width, 2.0 * PT_PER_CM)


def test_exam_page_numbers_restart_per_student(exam):
    for i, p in enumerate(exam):
        x0, x1, base = spans(p)[str(i % 4 + 1)]
        assert near(p.rect.width - x1, 36) and near(p.rect.height - base, 28)


def test_exam_label_and_matrikel_beside_the_qr(exam):
    text_x = (0.95 + 2.0 + 0.3) * PT_PER_CM
    centre = (0.12 + 2.0 / 2) * PT_PER_CM
    line = 11 * 1.15                             # two lines: Matrikel above, payload below
    for i, p in enumerate(exam):
        sp, h = spans(p), p.rect.height
        x0, _, base = sp["90000001" if i < 4 else "90000002"]
        assert near(x0, text_x) and near(h - base, centre + line / 2 - 0.35 * 11)
        x0, _, base = next(v for k, v in sp.items() if k.startswith("HRW-A-V1-"))
        assert near(x0, text_x) and near(h - base, centre - line / 2 - 0.35 * 9)


def test_exam_package_number_on_the_cover_only(exam):
    for i, p in enumerate(exam):
        sp, pkg = spans(p), "P000427" if i < 4 else "P000428"
        if i % 4 == 0:
            x0, x1, base = sp[pkg]
            assert near(p.rect.width - x1, 36) and near(base, 36)
        else:
            assert pkg not in sp


def test_exam_pages_follow_the_pattern(exam):
    # the sample's front page carries the name header, its back page does not
    assert ["Name:" in p.get_text() for p in exam] == [True, False] * 4


def test_exam_flags_switch_the_stamps_off(tmp_path):
    out = tmp_path / "plain.pdf"
    assemble_PDF4exam.main(["--paper", SAMPLE, "--pattern", "AB", "-s", "1", "--no-numbers", "--no-qr-label",
                            "--no-cover-number", "--qr-x-cm", "17", "--qr-y-cm", "0.5", "--qr-size-cm", "1.5",
                            "--qr-dir", str(tmp_path / "qr"), "-o", str(out)])
    with fitz.open(out) as doc:
        assert len(doc) == 2
        for p, side in zip(doc, "FB"):
            assert qr_on(p, 17, 0.5, 1.5) == f"HRW-A-V1-P000001-S01-{side}"
            sp = spans(p)
            assert not any(k.startswith(("HRW-", "P0000")) for k in sp) and "1" not in sp and "2" not in sp
            box = square_image(p)
            assert near(box.x0, 17 * PT_PER_CM) and near(box.width, 1.5 * PT_PER_CM)


def test_exam_from_template_pdfs_without_pattern(tmp_path):
    import paper_pdf
    front, back = paper_pdf.write_templates(SAMPLE, str(tmp_path))
    out = tmp_path / "x.pdf"
    assemble_PDF4exam.main([front, back, "-x", "3", "-s", "2", "--qr-dir", str(tmp_path / "qr"), "-o", str(out)])
    with fitz.open(out) as doc:
        assert len(doc) == 2 * 6
        assert qr_on(doc[11]) == "HRW-A-V1-P000002-S03-B"
        assert ["Name:" in p.get_text() for p in doc] == [True, False] * 6


@pytest.mark.parametrize("argv, says", [
    (["-s", "1", "-o", "o.pdf"], "no templates"),
    (["--paper", SAMPLE, "-o", "o.pdf", "--pattern", "AB"], "either -s/--students or --matrikel"),
    (["--paper", SAMPLE, "-s", "1", "-o", "o.pdf", "--pattern", "ABC"], "only 2 template"),
    (["--paper", SAMPLE, "-s", "1", "-o", "o.pdf"], "-x/--replicate is required"),
])
def test_exam_refuses_a_wrong_command_line(tmp_path, capsys, monkeypatch, argv, says):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit):
        assemble_PDF4exam.main(argv)
    assert says in capsys.readouterr().err


# ---- extra sheets -----------------------------------------------------------

def test_extra_sheets_carry_their_id_on_both_sides(tmp_path):
    out = tmp_path / "extra.pdf"
    assemble_supplementary.main(["--paper", SAMPLE, "-n", "2", "--sup-start", "123", "--sup-num-prefix", "Zusatz ",
                                 "--qr-dir", str(tmp_path / "qr"), "-o", str(out)])
    with fitz.open(out) as doc:
        assert len(doc) == 4
        want = ["HRW-X-V1-X000123-F", "HRW-X-V1-X000123-B", "HRW-X-V1-X000124-F", "HRW-X-V1-X000124-B"]
        assert [qr_on(p) for p in doc] == want
        label_y = (0.12 + 1.0) * PT_PER_CM - 0.35 * 9
        for i, (p, payload) in enumerate(zip(doc, want)):
            sp = spans(p)
            x0, _, base = sp[payload]
            assert near(x0, 3.25 * PT_PER_CM) and near(p.rect.height - base, label_y)
            sheet = f"Zusatz X{123 + i // 2:06d}"
            if i % 2 == 0:
                _, x1, base = sp[sheet]
                assert near(p.rect.width - x1, 36) and near(base, 36)
            else:
                assert sheet not in sp
        assert ["Name:" in p.get_text() for p in doc] == [True, False] * 2


def test_extra_sheets_with_the_back_page_on_both_sides(tmp_path):
    out = tmp_path / "extra.pdf"
    assemble_supplementary.main(["--paper", SAMPLE, "--paper-pages", "BB", "-n", "1",
                                 "--qr-dir", str(tmp_path / "qr"), "-o", str(out)])
    with fitz.open(out) as doc:
        assert len(doc) == 2 and not any("Name:" in p.get_text() for p in doc)
        assert [qr_on(p) for p in doc] == ["HRW-X-V1-X000001-F", "HRW-X-V1-X000001-B"]


def test_extra_sheet_one_sided(tmp_path):
    out = tmp_path / "extra.pdf"
    assemble_supplementary.main(["--paper", SAMPLE, "--paper-pages", "B", "-n", "3",
                                 "--qr-dir", str(tmp_path / "qr"), "-o", str(out)])
    with fitz.open(out) as doc:
        assert [qr_on(p) for p in doc] == [f"HRW-X-V1-X{i:06d}-F" for i in (1, 2, 3)]
