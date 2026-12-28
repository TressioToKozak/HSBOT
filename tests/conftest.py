"""Skip only integration cases with known external fixture requirements.

The manifest names test cases and required local paths. Tests run normally if
their prerequisites are present. No failure is converted to a skip.
"""
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = json.loads((Path(__file__).parent / "local_fixture_requirements.json").read_text(encoding="utf-8"))


def pytest_addoption(parser):
    parser.addoption("--require-local-fixtures", action="store_true", default=False,
                     help="Fail if selected external integration test data is missing.")


def pytest_collection_modifyitems(config, items):
    for item in items:
        name = item.nodeid.split("[", 1)[0].replace("\\", "/")
        required = REQUIREMENTS.get(name, [])
        missing = [pattern for pattern in required if not any(p.is_file() for p in ROOT.glob(pattern))]
        if not missing:
            continue
        reason = "Missing local fixtures: " + ", ".join(missing)
        if config.getoption("--require-local-fixtures"):
            raise pytest.UsageError(f"{name}: {reason}")
        item.add_marker(pytest.mark.skip(reason=reason))
