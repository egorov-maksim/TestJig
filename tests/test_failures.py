import json

import pytest

from config import load_config, resolve_warnings


# ---- Task 1: settings ------------------------------------------------------

def test_failure_defaults(tmp_path):
    w = resolve_warnings(None)
    assert w["frequent_failures"] == {"count": 3, "days": 90}
    assert w["repeat_issue"] is True
    assert load_config(tmp_path / "missing.json")["failure_gap_hours"] == 12


def test_frequent_failures_off_and_partial():
    assert resolve_warnings({"frequent_failures": None})["frequent_failures"] is None
    assert resolve_warnings({"frequent_failures": False})["frequent_failures"] is None
    assert resolve_warnings({"frequent_failures": {"count": 5}})["frequent_failures"] == {"count": 5, "days": 90}
    assert resolve_warnings({"repeat_issue": False})["repeat_issue"] is False
    again = resolve_warnings(resolve_warnings({"frequent_failures": {"days": 30}}))
    assert again["frequent_failures"] == {"count": 3, "days": 30}  # resolving twice is stable


@pytest.mark.parametrize("bad", [
    {"frequent_failures": {"count": 0}},
    {"frequent_failures": {"count": 2.5}},
    {"frequent_failures": {"days": "x"}},
    {"frequent_failures": {"days": -1}},
    {"frequent_failures": {"count": True}},
    {"frequent_failures": {"weeks": 2}},
    {"frequent_failures": 3},
    {"repeat_issue": "yes"},
])
def test_bad_failure_settings_rejected(bad):
    with pytest.raises(ValueError):
        resolve_warnings(bad)


@pytest.mark.parametrize("bad", [0, -1, "12", True, None])
def test_bad_gap_hours_rejected(tmp_path, bad):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"failure_gap_hours": bad}))
    with pytest.raises(ValueError):
        load_config(p)


def test_gap_hours_override(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"failure_gap_hours": 6.5}))
    assert load_config(p)["failure_gap_hours"] == 6.5
