"""The paper file: the schema, the loader in paper_pdf.py, the reader that
PAPER_FORMAT.md shows."""
import copy
import json
import os
import re

import pytest

import paper_pdf
from conftest import ROOT, SAMPLE


def write(tmp_path, data, name="paper.json"):
    p = tmp_path / name
    p.write_text(json.dumps(data), encoding="utf-8")
    return str(p)


# ---- schema -----------------------------------------------------------------

@pytest.fixture(scope="module")
def validator():
    jsonschema = pytest.importorskip("jsonschema")
    with open(os.path.join(ROOT, "paper.schema.json"), encoding="utf-8") as f:
        schema = json.load(f)
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(schema)


def test_sample_fits_the_schema(validator, sample):
    assert [e.message for e in validator.iter_errors(sample)] == []


@pytest.mark.parametrize("damage", [
    lambda d: d.pop("format"),
    lambda d: d.update(format_version=2),
    lambda d: d["layout"]["front"].pop("answer_top"),
    lambda d: d["layout"]["back"]["circles"].append({"task": 1, "cx": 1, "cy": 1}),
    lambda d: d["pages"]["front"]["ops"].append({"t": "arc", "x": 1}),
    lambda d: d["pages"]["front"]["ops"].append({"t": "rect", "x": 1, "y": 1, "w": 1, "h": 1, "stroke": "#000000"}),
    lambda d: d["pages"].update(logo="data:image/png;base64,AAAA"),
])
def test_schema_refuses_a_damaged_file(validator, sample, damage):
    damage(sample)
    assert list(validator.iter_errors(sample))


def test_schema_leaves_the_designer_state_alone(validator, sample):
    for k in ("variant", "g", "front", "back", "cli", "logo", "ui"):
        sample.pop(k)
    sample["something_new"] = {"a": 1}
    assert list(validator.iter_errors(sample)) == []


# ---- paper_pdf.load_paper ---------------------------------------------------

def test_loader_takes_the_sample():
    assert set(paper_pdf.load_pages(SAMPLE)) >= {"front", "back", "fonts", "page"}


def test_loader_takes_a_file_from_before_the_format_had_a_name(tmp_path, sample):
    del sample["format"], sample["format_version"]
    assert "front" in paper_pdf.load_pages(write(tmp_path, sample, paper_pdf.OLD_SETTINGS_FILE))


@pytest.mark.parametrize("change, says", [
    (lambda d: d.update(format="something-else"), "not a paper file"),
    (lambda d: d.update(format_version=2), "older than the designer"),
    (lambda d: d.pop("format_version"), "format_version"),
    (lambda d: d.update(format_version="1"), "format_version"),
    (lambda d: d.update(format_version=True), "format_version"),
    (lambda d: d.pop("pages"), "no `pages` block"),
])
def test_loader_refuses(tmp_path, sample, change, says):
    change(sample)
    with pytest.raises(paper_pdf.PaperError, match=re.escape(says)):
        paper_pdf.load_pages(write(tmp_path, sample))


def test_loader_refuses_what_is_no_paper_file(tmp_path):
    for text in ("hello", "[1, 2]"):
        p = tmp_path / "x.json"
        p.write_text(text, encoding="utf-8")
        with pytest.raises(paper_pdf.PaperError, match="not a paper file"):
            paper_pdf.load_pages(str(p))
    with pytest.raises(paper_pdf.PaperError, match="not found"):
        paper_pdf.load_pages(str(tmp_path / "missing.json"))


def test_folder_takes_paper_json_then_the_old_name(tmp_path, sample):
    old = copy.deepcopy(sample)
    del old["format"], old["format_version"]
    write(tmp_path, old, paper_pdf.OLD_SETTINGS_FILE)
    assert os.path.basename(paper_pdf.settings_path(str(tmp_path))) == paper_pdf.OLD_SETTINGS_FILE
    write(tmp_path, sample)
    assert os.path.basename(paper_pdf.settings_path(str(tmp_path))) == "paper.json"
    empty = tmp_path / "empty"
    empty.mkdir()
    assert os.path.basename(paper_pdf.settings_path(str(empty))) == "paper.json"


def test_unknown_drawing_step_stops_the_drawing(tmp_path, sample):
    sample["pages"]["front"]["ops"].append({"t": "arc"})
    with pytest.raises(paper_pdf.PaperError, match="unknown drawing step"):
        paper_pdf.write_templates(write(tmp_path, sample), str(tmp_path))


def test_write_templates_names_the_files_as_the_paper_says(tmp_path, sample):
    front, back = paper_pdf.write_templates(SAMPLE, str(tmp_path))
    assert os.path.basename(front) == sample["pages"]["front"]["file"]
    assert os.path.basename(back) == sample["pages"]["back"]["file"]
    for p in (front, back):
        with open(p, "rb") as f:
            assert f.read(8).startswith(b"%PDF-1.4")


# ---- the reader shown in PAPER_FORMAT.md ------------------------------------

def test_reader_from_the_format_description(tmp_path, sample):
    with open(os.path.join(ROOT, "PAPER_FORMAT.md"), encoding="utf-8") as f:
        code = re.search(r"```python\n(.*?)```", f.read(), re.S).group(1)
    ns = {}
    exec(code, ns)
    assert ns["read_layout"](SAMPLE) == sample["layout"]
    old = copy.deepcopy(sample)
    del old["format"], old["format_version"]
    assert ns["read_layout"](write(tmp_path, old, "old.json")) == sample["layout"]
    with pytest.raises(ValueError):
        ns["read_layout"](write(tmp_path, dict(sample, format_version=2)))
    with pytest.raises(ValueError):
        ns["read_layout"](write(tmp_path, dict(sample, format="other")))
