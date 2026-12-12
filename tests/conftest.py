"""Shared paths and helpers of the qrgen tests."""
import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

DESIGNER = os.path.join(ROOT, "template_designer.html")
DRIVER = os.path.join(ROOT, "tests", "designer_headless.js")
SAMPLE = os.path.join(ROOT, "tests", "data", "paper.json")   # the designer's defaults, saved


def run_designer(outdir, settings=None, stored=None):
    """Run the designer's own script in node: load `settings` (a dict, may be
    partial; None = the defaults), save. Returns what the driver reports; the
    paper file and the two PDFs lie in `outdir`. `stored` is what the browser's
    store holds at start-up."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed: the designer cannot be run")
    os.makedirs(outdir, exist_ok=True)
    arg, env = "-", dict(os.environ)
    if settings is not None:
        arg = os.path.join(outdir, "_in.json")
        with open(arg, "w", encoding="utf-8") as f:
            json.dump(settings, f)
    if stored is not None:
        env["STORED"] = os.path.join(outdir, "_stored.json")
        with open(env["STORED"], "w", encoding="utf-8") as f:
            json.dump(stored, f)
    out = subprocess.run([node, DRIVER, DESIGNER, arg, str(outdir)], env=env,
                         check=True, capture_output=True, text=True).stdout
    return json.loads(out.strip().splitlines()[-1])


@pytest.fixture
def sample():
    with open(SAMPLE, encoding="utf-8") as f:
        return json.load(f)
