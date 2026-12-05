import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FIXTURES = Path(__file__).parent / "fixtures"


def make_cfg(tmp_path, jigs):
    return {
        "database": str(tmp_path / "test.db"),
        "sync_interval_seconds": 120,
        "remote_dir": "/PALM/Files/Activity",
        "file_pattern": "Activity_Test_*.txt",
        "jigs": jigs,
    }


@pytest.fixture
def jig_dirs(tmp_path):
    """Two fake jigs. Both hold files with the SAME names, as the real jigs do."""
    a, b = tmp_path / "jig1", tmp_path / "jig2"
    a.mkdir(), b.mkdir()
    for f in FIXTURES.glob("Activity_Test_*.txt"):
        shutil.copy(f, a / f.name)
    # Jig 2 has the same-named 12-04 file but with a different wing tested.
    text = (FIXTURES / "Activity_Test_6_eBird_Wing_2026_12_04.txt").read_text()
    lines = text.splitlines()
    other = lines[0] + "\n" + lines[1].replace("W34505", "W99999") + "\n"
    (b / "Activity_Test_6_eBird_Wing_2026_12_04.txt").write_text(other)
    return a, b


@pytest.fixture
def cfg(tmp_path, jig_dirs):
    a, b = jig_dirs
    return make_cfg(tmp_path, [
        {"name": "Jig 1", "host": "10.31.146.130", "local_dir": str(a)},
        {"name": "Jig 2", "host": "10.31.146.132", "local_dir": str(b)},
    ])
