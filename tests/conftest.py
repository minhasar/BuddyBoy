import copy
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from buddy.config import DEFAULT_SETTINGS  # noqa: E402
from buddy.models import GB, Drive, RecycleBin, Snapshot  # noqa: E402


def pytest_addoption(parser):
    parser.addoption("--live", action="store_true",
                     help="also run tests that briefly show a real window")


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Tests must never touch the real settings folder."""
    monkeypatch.setenv("BUDDY_HOME", str(tmp_path / "home"))


@pytest.fixture
def settings():
    return copy.deepcopy(DEFAULT_SETTINGS)


@pytest.fixture
def snap():
    """Builds a healthy snapshot; pass keyword arguments to break something."""
    def build(at=0.0, **changes):
        values = dict(
            monotonic=at, cpu=10.0, ram=40.0,
            drives=(Drive("C:", 500 * GB, 250 * GB),),
            recycle=RecycleBin(0, 0), uptime=3600.0, online=True,
        )
        # Camera, frozen apps, devices and volumes stay "not measured" unless given.
        values.update(changes)
        return Snapshot(**values)
    return build
