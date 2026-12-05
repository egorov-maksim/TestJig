import json

import pytest

from config import load_config, resolve_warnings


# ---- Task 1: settings ------------------------------------------------------

def test_defaults_when_missing():
    w = resolve_warnings(None)
    assert w["humidity_above"] == 50
    assert w["firmware_min"] == "1.03.01"
    assert w["mac_change"] is True
    assert w["battery_voltage"] == {"red_at_or_below": 13.5, "amber_below": 15.0}
    assert w["return_voltage"] == {"red_at_or_below": 13.5, "amber_below": 15.0}


def test_override_one_level_keeps_other():
    w = resolve_warnings({"battery_voltage": {"amber_below": 14}})
    assert w["battery_voltage"] == {"red_at_or_below": 13.5, "amber_below": 14}
    assert w["return_voltage"]["amber_below"] == 15.0  # other rule untouched


def test_null_disables_rule_and_level():
    w = resolve_warnings({"humidity_above": None, "firmware_min": None, "mac_change": False,
                          "battery_voltage": {"red_at_or_below": None}})
    assert w["humidity_above"] is None and w["firmware_min"] is None
    assert not w["mac_change"]
    assert w["battery_voltage"] == {"red_at_or_below": None, "amber_below": 15.0}
    assert resolve_warnings({"return_voltage": None})["return_voltage"] == \
        {"red_at_or_below": None, "amber_below": None}


@pytest.mark.parametrize("bad", [
    {"nonsense": 1},
    {"battery_voltage": {"green_at": 1}},
    {"humidity_above": "high"},
    {"humidity_above": True},
    {"firmware_min": "abc"},
    {"firmware_min": 1.03},
    {"mac_change": "yes"},
    {"battery_voltage": 15},
    {"battery_voltage": {"amber_below": "x"}},
])
def test_bad_settings_rejected(bad):
    with pytest.raises(ValueError):
        resolve_warnings(bad)


def test_load_config_exposes_warnings(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"warnings": {"humidity_above": 60}}))
    cfg = load_config(p)
    assert cfg["warnings"]["humidity_above"] == 60
    assert cfg["warnings"]["firmware_min"] == "1.03.01"
    assert load_config(tmp_path / "missing.json")["warnings"]["humidity_above"] == 50
    p.write_text(json.dumps({"warnings": {"typo": 1}}))
    with pytest.raises(ValueError):
        load_config(p)
