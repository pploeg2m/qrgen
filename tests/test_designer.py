"""The designer itself, run in node: what it saves, and that paper_pdf.py
draws the same pages from the saved file. Skipped without node."""
import json
import os

import pytest

import paper_pdf
from conftest import SAMPLE, run_designer

PAPERS = {
    "defaults": None,
    "not-graded circle on both sides": {"front": {"bar": {"nr": True}}, "back": {"bar": {"nr": True}}},
    "Times, no task bar on the back": {"g": {"font": "Times"}, "back": {"bar": {"on": False}}},
    "square cells, other file names": {"g": {"square": True}, "front": {"file": "a.pdf"}, "back": {"file": "b.pdf"}},
}


def read(path):
    with open(path, "rb") as f:
        return f.read()


@pytest.mark.parametrize("name", PAPERS)
def test_paper_pdf_draws_what_the_designer_draws(tmp_path, name):
    rep = run_designer(tmp_path / "designer", PAPERS[name])
    assert rep["initError"] is None and rep["savedAs"] == "paper.json"
    drawn = paper_pdf.write_templates(str(tmp_path / "designer" / "paper.json"), str(tmp_path))
    for side, path in zip(("front", "back"), drawn):
        assert os.path.basename(path) == rep[side]
        assert read(path) == read(tmp_path / "designer" / rep[side]), f"{side} page differs"


def test_saved_file_starts_with_format_and_version(tmp_path):
    run_designer(tmp_path)
    with open(tmp_path / "paper.json", encoding="utf-8") as f:
        d = json.load(f)
    assert list(d)[:2] == ["format", "format_version"]
    assert (d["format"], d["format_version"]) == (paper_pdf.FORMAT, paper_pdf.FORMAT_VERSION)
    assert list(d)[-2:] == ["layout", "pages"]


def test_sample_is_what_the_designer_saves_today(tmp_path):
    """tests/data/paper.json is the designer's defaults, saved. When this
    fails after a change to the designer: save the defaults again
    (node tests/designer_headless.js template_designer.html - tests/data)."""
    run_designer(tmp_path)
    assert read(tmp_path / "paper.json") == read(SAMPLE)


def test_layout_block_follows_the_task_bar(tmp_path):
    run_designer(tmp_path, {"front": {"bar": {"tasks": 5, "nr": True}}, "back": {"bar": {"on": False}}})
    with open(tmp_path / "paper.json", encoding="utf-8") as f:
        lay = json.load(f)["layout"]
    assert [c["task"] for c in lay["front"]["circles"]] == [1, 2, 3, 4, 5, 0]
    assert lay["back"]["circles"] == [] and lay["back"]["answer_top"] == lay["back"]["frame"]["top"]
    assert lay["tasks"] == 5 and lay["pages"] == 10
    assert lay["front"]["frame"]["top"] < lay["front"]["answer_top"] < lay["front"]["frame"]["bottom"]


def test_old_file_name_in_the_command_line_is_replaced(tmp_path):
    old = {"cli": {"paper": "template_designer_settings.json"}}
    assert run_designer(tmp_path / "file", old)["cliPaper"] == "paper.json"
    assert run_designer(tmp_path / "store", None, stored=old)["cliPaperFromStore"] == "paper.json"
    # a name the user chose stays
    assert run_designer(tmp_path / "own", {"cli": {"paper": "exam7/paper.json"}})["cliPaper"] == "exam7/paper.json"


# What the page stores for a number typed into a flag field: the text of the field.
TYPED = {"students": "100", "package_start": "427", "qr_x_cm": "1.5", "num_size": "14", "replicate": "8"}


def test_typed_numbers_of_the_flags_survive_load_and_reload(tmp_path):
    rep = run_designer(tmp_path / "file", {"cli": TYPED})
    with open(tmp_path / "file" / rep["savedAs"], encoding="utf-8") as f:
        saved = json.load(f)["cli"]
    assert {k: saved[k] for k in TYPED} == TYPED
    # the same after a reload of the page: the browser's store holds what was typed
    rep = run_designer(tmp_path / "store", None, stored={"cli": TYPED})
    assert {k: rep["cliFromStore"][k] for k in TYPED} == TYPED
    # and a saved file loads into itself
    again = run_designer(tmp_path / "again", {"cli": saved})
    with open(tmp_path / "again" / again["savedAs"], encoding="utf-8") as f:
        assert json.load(f)["cli"] == saved


def test_emptied_flag_stays_empty_and_junk_is_not_taken(tmp_path, sample):
    rep = run_designer(tmp_path, {"cli": {"students": "", "package_start": "", "num_size": "big",
                                          "border": [4], "qr_size_cm": 2.5}})
    with open(tmp_path / rep["savedAs"], encoding="utf-8") as f:
        cli = json.load(f)["cli"]
    assert cli["students"] == "" and cli["package_start"] == ""      # "not given"
    assert cli["num_size"] == sample["cli"]["num_size"]              # not a number: the default stays
    assert cli["border"] == sample["cli"]["border"]
    assert cli["qr_size_cm"] == 2.5                                  # a number in the file, as before
