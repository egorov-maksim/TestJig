import json
from pathlib import Path

import pytest

from config import load_config, resolve_warnings


# ---- Task 1: settings ------------------------------------------------------

def test_defaults_when_missing():
    w = resolve_warnings(None)
    assert w["humidity_above"] == 50
    assert w["firmware_min"] == "1.03.01"
    assert w["mac_change"] is True
    assert w["battery_voltage"] == {"red_at_or_below": 13.5, "amber_below": 15.0}
    assert w["return_voltage"] == {"red_at_or_below": 13.5, "amber_below": 14.0}
    assert w["sensor_not_reading"] is True


def test_override_one_level_keeps_other():
    w = resolve_warnings({"battery_voltage": {"amber_below": 14}})
    assert w["battery_voltage"] == {"red_at_or_below": 13.5, "amber_below": 14}
    assert w["return_voltage"]["amber_below"] == 14.0  # other rule untouched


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
    {"sensor_not_reading": "yes"},
    {"sensor_not_reading": 1},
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


# ---- Task 2: rules ---------------------------------------------------------

import alerts  # noqa: E402

DEFAULT = resolve_warnings(None)


def row(**kw):
    base = dict(firmware_version="1.05.06", battery_voltage=16.4, return_voltage=16.4,
                humidity=40, temperature=26.0, mac_address="0005BE0001003D3D", prev_mac=None)
    base.update(kw)
    return base


def codes(r, settings=DEFAULT):
    return [(w.level, w.code) for w in alerts.evaluate(r, settings)]


def test_clean_row_has_no_warnings():
    assert alerts.evaluate(row(), DEFAULT) == []


def test_old_firmware_message_and_level():
    (w,) = alerts.evaluate(row(firmware_version="1.02.09"), DEFAULT)
    assert (w.level, w.code) == ("red", "firmware_old")
    assert w.message == "This wing will not read on SmartCage. Ask Observers to upgrade the firmware."


@pytest.mark.parametrize("fw,expected", [
    ("1.05.06   ", []), ("1.03.01", []), ("1.10.00", []), ("2.0", []),
    ("1.02.09", [("red", "firmware_old")]), ("1.3.1", []), ("1.3.0", [("red", "firmware_old")]),
    ("1.03", [("red", "firmware_old")]),
    ("", [("amber", "firmware_unknown")]), (None, [("amber", "firmware_unknown")]),
    ("abc", [("amber", "firmware_unknown")]),
])
def test_firmware_versions(fw, expected):
    assert codes(row(firmware_version=fw)) == expected


def test_firmware_unknown_message():
    (w,) = alerts.evaluate(row(firmware_version=None), DEFAULT)
    assert w.message == "Firmware version not readable. Check the wing."


def test_parse_version():
    assert alerts.parse_version("1.05.06   ") == (1, 5, 6)
    assert alerts.parse_version("abc") is None and alerts.parse_version(None) is None


def test_mac_changed_message():
    (w,) = alerts.evaluate(row(prev_mac="0005BE0001004D51"), DEFAULT)
    assert (w.level, w.code) == ("amber", "mac_changed")
    assert w.message == ("PCB changed since the previous test of this wing (new MAC address). "
                         "Confirm the correct serial number is assigned.")


@pytest.mark.parametrize("mac,prev,expected", [
    ("0005BE0001003D3D", "0005be0001003d3d", []),   # same, ignoring case
    ("0005BE0001003D3D", None, []),                  # first test of this wing
    (None, "0005BE0001003D3D", []),                  # blank MAC
    ("", "0005BE0001003D3D", []),
    ("0005BE0001003D3D", "0005BE0001004D51", [("amber", "mac_changed")]),
])
def test_mac_rules(mac, prev, expected):
    assert codes(row(mac_address=mac, prev_mac=prev)) == expected


@pytest.mark.parametrize("v,expected", [
    (13.4, [("red", "battery_voltage")]), (13.5, [("red", "battery_voltage")]),
    (13.51, [("amber", "battery_voltage")]), (14.99, [("amber", "battery_voltage")]),
    (15.0, []), (16.4, []), (None, []),
])
def test_battery_boundaries(v, expected):
    assert codes(row(battery_voltage=v)) == expected


@pytest.mark.parametrize("v,expected", [
    (11.95, [("red", "return_voltage")]), (13.5, [("red", "return_voltage")]),
    (13.51, [("amber", "return_voltage")]), (13.99, [("amber", "return_voltage")]),
    (14.0, []), (14.5, []), (None, []),
])
def test_return_boundaries(v, expected):
    assert codes(row(return_voltage=v)) == expected


def test_return_voltage_messages():
    msgs = {w.code: w.message for w in alerts.evaluate(row(battery_voltage=13.5, return_voltage=13.8), DEFAULT)}
    assert msgs["battery_voltage"] == "Low battery voltage (13.5 V)."
    assert msgs["return_voltage"] == "Low return voltage (13.8 V)."


SENSOR_MSG = "Environmental sensor not reading (humidity {h}%, temperature {t} °C). Check the sensor."


@pytest.mark.parametrize("h,t,expected", [
    (0, -20.0, [("amber", "sensor_not_reading")]),   # both dead: one warning, not two
    (0, 27.0, [("amber", "sensor_not_reading")]),
    (60, -20.0, [("amber", "sensor_not_reading"), ("amber", "humidity")]),
    (1, 27.0, []), (40, -19.0, []), (None, None, []), (0, None, [("amber", "sensor_not_reading")]),
])
def test_sensor_not_reading(h, t, expected):
    assert codes(row(humidity=h, temperature=t)) == expected


def test_sensor_not_reading_message_and_off_switch():
    (w,) = alerts.evaluate(row(humidity=0, temperature=-20.0), DEFAULT)
    assert w.message == SENSOR_MSG.format(h=0, t=-20)
    (w,) = alerts.evaluate(row(humidity=0, temperature=None), DEFAULT)
    assert w.message == SENSOR_MSG.format(h=0, t="?")
    off = resolve_warnings({"sensor_not_reading": False})
    assert alerts.evaluate(row(humidity=0, temperature=-20.0), off) == []
    assert resolve_warnings({"sensor_not_reading": None})["sensor_not_reading"] is False


def test_row_without_temperature_column_does_not_crash():
    r = row(humidity=40)
    del r["temperature"]
    assert alerts.evaluate(r, DEFAULT) == []


@pytest.mark.parametrize("h,expected", [(50, []), (51, [("amber", "humidity")]), (31, []), (None, [])])
def test_humidity_boundaries(h, expected):
    assert codes(row(humidity=h)) == expected


def test_humidity_message():
    (w,) = alerts.evaluate(row(humidity=66), DEFAULT)
    assert w.message == "Humidity 66%. Try drying the wing, then inspect the PCB for signs of corrosion."


def test_disabled_rules_are_silent():
    off = resolve_warnings({"firmware_min": None, "mac_change": False, "humidity_above": None,
                            "battery_voltage": None, "return_voltage": {"amber_below": None}})
    r = row(firmware_version="1.0.0", prev_mac="X", humidity=99, battery_voltage=10, return_voltage=14)
    assert codes(r, off) == []  # 14 V is above the red level; the amber level is switched off
    assert codes(row(return_voltage=13.0), off) == [("red", "return_voltage")]  # red level still on


def test_order_red_first_and_worst_level():
    ws = alerts.evaluate(row(humidity=70, battery_voltage=13.0, prev_mac="OTHER"), DEFAULT)
    assert [w.level for w in ws] == ["red", "amber", "amber"]
    assert alerts.worst_level(ws) == "red"
    assert alerts.worst_level([w for w in ws if w.level == "amber"]) == "amber"
    assert alerts.worst_level([]) is None


def test_works_with_sqlite_row_missing_prev_mac():
    import sqlite3
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    r = c.execute("SELECT '1.05.06' AS firmware_version, 16.4 AS battery_voltage, 16.4 AS return_voltage, "
                  "40 AS humidity, 'AA' AS mac_address").fetchone()
    assert alerts.evaluate(r, DEFAULT) == []  # no prev_mac column: no MAC warning, no crash


# ---- failure/replacement warnings (context from episodes.analyze) -----------

def ctx(n=1, repeats=()):
    return {"failures_in_window": n, "repeat_issues": list(repeats)}


def test_frequent_failures_warning():
    (w,) = alerts.evaluate(row(), DEFAULT, ctx(3))
    assert (w.level, w.code) == ("amber", "frequent_failures")
    assert w.message == "This wing has had 3 failures/replacements in the last 90 days."
    assert alerts.evaluate(row(), DEFAULT, ctx(2)) == []
    assert alerts.evaluate(row(), DEFAULT, None) == []
    custom = resolve_warnings({"frequent_failures": {"count": 2, "days": 30}})
    assert alerts.evaluate(row(), custom, ctx(2))[0].message == \
        "This wing has had 2 failures/replacements in the last 30 days."
    off = resolve_warnings({"frequent_failures": None})
    assert alerts.evaluate(row(), off, ctx(9)) == []


def test_repeat_issue_warning():
    (w,) = alerts.evaluate(row(), DEFAULT, ctx(repeats=[("battery_voltage", 1, "2026-12-01")]))
    assert (w.level, w.code) == ("amber", "repeat_issue")
    assert w.message == ("Same issue as before: low battery voltage was also recorded in "
                         "failure/replacement #1 (2026-12-01).")
    (w,) = alerts.evaluate(row(), DEFAULT, ctx(repeats=[("return_voltage", 2, "2026-12-05")]))
    assert w.message.startswith("Same issue as before: low return voltage was also recorded in failure/replacement #2")
    off = resolve_warnings({"repeat_issue": False})
    assert alerts.evaluate(row(), off, ctx(repeats=[("battery_voltage", 1, "2026-12-01")])) == []


def test_new_warnings_sort_after_red():
    ws = alerts.evaluate(row(battery_voltage=13.0), DEFAULT, ctx(4, [("battery_voltage", 1, "2026-12-01")]))
    assert [w.level for w in ws] == ["red", "amber", "amber"]
    assert ws[0].code == "battery_voltage"


# ---- Capacity, current draw, charge current, LQI, calibration offsets -------

def _m(**values):
    row = {"firmware_version": "1.05.06", "battery_voltage": 16.4, "return_voltage": 16.4,
           "humidity": 30, "lqi": 100, "battery_capacity": 100, "current_draw": -40,
           "charge_current": 52, "fields_json": "[]"}
    row.update(values)
    return row


def _codes(row, **settings):
    from alerts import evaluate
    return [(w.level, w.code) for w in evaluate(row, resolve_warnings(settings))]


def test_new_rules_quiet_on_a_good_test():
    assert _codes(_m()) == []


@pytest.mark.parametrize("values, expected", [
    ({"battery_capacity": 1}, ("red", "battery_capacity")),
    ({"battery_capacity": 68}, ("amber", "battery_capacity")),
    ({"current_draw": -108}, ("red", "current_draw")),
    ({"current_draw": -70}, ("amber", "current_draw")),
    ({"charge_current": -60}, ("red", "charge_current")),
    ({"charge_current": 40}, ("amber", "charge_current")),
    ({"lqi": 65}, ("amber", "lqi")),
])
def test_new_rules_levels(values, expected):
    assert _codes(_m(**values)) == [expected]


def test_limits_are_edges_not_included():
    assert _codes(_m(battery_capacity=80, current_draw=-60, charge_current=44, lqi=70)) == []
    assert _codes(_m(battery_capacity=20)) == [("amber", "battery_capacity")]
    assert _codes(_m(charge_current=0)) == [("amber", "charge_current")]


def test_blank_charge_current_gives_no_warning():
    assert _codes(_m(charge_current=None)) == []


def test_calibration_offsets_off_by_default_and_either_sign():
    fields = json.dumps([["offsets at 15 [deg]", "0.1"], ["offsets at -7.5 [deg]", "-0.9"], ["Free", ""]])
    assert _codes(_m(fields_json=fields)) == []
    from alerts import evaluate
    w = evaluate(_m(fields_json=fields), resolve_warnings({"calibration_offset_above": 0.75}))
    assert [(x.level, x.code) for x in w] == [("amber", "calibration_offset")]
    assert "-0.9° at -7.5°" in w[0].message


def test_new_rules_can_be_turned_off():
    row = _m(battery_capacity=1, current_draw=-200, charge_current=-5, lqi=10)
    assert _codes(row, battery_capacity=None, current_draw=None, charge_current=None, lqi_below=None) == []
    assert ("amber", "battery_capacity") in _codes(row, battery_capacity={"red_below": None})


@pytest.mark.parametrize("bad", [
    {"battery_capacity": {"red_at_or_below": 5}},
    {"current_draw": {"amber_above": "x"}},
    {"lqi_below": True},
    {"calibration_offset_above": "big"},
])
def test_new_rules_bad_settings_rejected(bad):
    with pytest.raises(ValueError):
        resolve_warnings(bad)


def test_environmental_not_in_pass_by_default(tmp_path):
    # Humidity only gets a warning: the jig's environmental flag does not decide PASS/FAIL.
    assert load_config(tmp_path / "missing.json")["pass_requires"] == \
        ["communication_approved", "calibration_approved", "power_approved"]
    example = json.loads((Path(__file__).resolve().parent.parent / "config.example.json").read_text())
    assert "environmental_approved" not in example["pass_requires"]
