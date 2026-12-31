"""Load unchanged literal fixtures extracted from the regression tests."""

import json
from pathlib import Path


def load_regression_fixture(name):
    return json.loads((Path(__file__).parent / "testdata/regressions" / name).read_text())
