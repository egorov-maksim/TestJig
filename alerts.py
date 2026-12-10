"""Warnings for a test, worked out from its stored values when a page is shown.

Named ``alerts`` (not ``warnings``) so it does not shadow Python's standard module.
"""
import json
import re
from typing import NamedTuple

RED, AMBER = "red", "amber"
SENSOR_DEAD_TEMPERATURE = -20  # °C; the lowest value the jig reports


class Warning(NamedTuple):
    level: str    # "red" or "amber"
    code: str     # firmware_old, firmware_unknown, mac_changed, battery_voltage, return_voltage,
                  # sensor_not_reading, humidity, frequent_failures, repeat_issue,
                  # battery_capacity, current_draw, charge_current, lqi, calibration_offset
    message: str


def parse_version(text):
    """``"1.05.06   "`` -> ``(1, 5, 6)``; None when it is not a dotted version number."""
    if text is None:
        return None
    text = str(text).strip()
    if not re.fullmatch(r"\d+(\.\d+)*", text):
        return None
    return tuple(int(p) for p in text.split("."))


def _older(version, minimum):
    n = max(len(version), len(minimum))
    pad = lambda v: v + (0,) * (n - len(v))
    return pad(version) < pad(minimum)


def _get(row, key):
    try:
        return row[key]
    except (KeyError, IndexError):
        return None


def _voltage(row, column, rule, label, levels):
    value = _get(row, column)
    if value is None:
        return None
    message = f"Low {label} voltage ({value:g} V)."
    if levels["red_at_or_below"] is not None and value <= levels["red_at_or_below"]:
        return Warning(RED, rule, message)
    if levels["amber_below"] is not None and value < levels["amber_below"]:
        return Warning(AMBER, rule, message)
    return None


def _below(value, red, amber):
    """"red" when below ``red``, "amber" when below ``amber`` (a None limit is off)."""
    if red is not None and value < red:
        return RED
    if amber is not None and value < amber:
        return AMBER
    return None


def calibration_offsets(row):
    """[(column name, degrees), ...] for the "offsets at ... [deg]" columns that hold a number."""
    try:
        pairs = json.loads(_get(row, "fields_json") or "[]")
    except (TypeError, ValueError):
        return []
    out = []
    for name, value in pairs:
        if str(name).lower().startswith("offsets at"):
            try:
                out.append((name, float(str(value).strip())))
            except ValueError:
                pass
    return out


def _measurements(row, settings):
    """Warnings from capacity, current draw, charge current, LQI and calibration offsets."""
    found = []
    capacity, lim = _get(row, "battery_capacity"), settings.get("battery_capacity")
    if capacity is not None and lim:
        level = _below(capacity, lim["red_below"], lim["amber_below"])
        if level:
            found.append(Warning(level, "battery_capacity",
                                 f"Low battery capacity ({capacity:g} %). Check or replace the battery."))

    draw, lim = _get(row, "current_draw"), settings.get("current_draw")
    if draw is not None and lim:
        size = abs(draw)
        level = (RED if lim["red_above"] is not None and size > lim["red_above"]
                 else AMBER if lim["amber_above"] is not None and size > lim["amber_above"] else None)
        if level:
            found.append(Warning(level, "current_draw",
                                 f"High current draw ({size:g} mA). Check the wing for a short or a faulty board."))

    charge, lim = _get(row, "charge_current"), settings.get("charge_current")
    if charge is not None and lim:
        level = _below(charge, lim["red_below"], lim["amber_below"])
        if level == RED and lim["red_below"] == 0:
            found.append(Warning(RED, "charge_current",
                                 f"Battery not charging (charge current {charge:g} mA). Check the charging circuit."))
        elif level:
            found.append(Warning(level, "charge_current",
                                 f"Low charge current ({charge:g} mA). Check the charging circuit."))

    lqi, limit = _get(row, "lqi"), settings.get("lqi_below")
    if lqi is not None and limit is not None and lqi < limit:
        found.append(Warning(AMBER, "lqi",
                             f"Weak radio link (LQI {lqi}). Check the antenna and its connector."))

    limit = settings.get("calibration_offset_above")
    if limit is not None:
        worst = max(calibration_offsets(row), key=lambda p: abs(p[1]), default=None)
        if worst and abs(worst[1]) > limit:
            where = worst[0].replace("offsets at", "at").replace(" [deg]", "°").strip()
            found.append(Warning(AMBER, "calibration_offset",
                                 f"Large calibration offset ({worst[1]:g}° {where}). Consider recalibrating."))
    return found


def evaluate(row, settings, context=None):
    """Warnings for one test row, red first. ``settings`` is ``config.resolve_warnings()``.

    ``context`` is the test's entry from ``episodes.analyze(...).context`` (how often this wing
    has failed/been replaced, and repeated voltage issues); without it only the per-test rules run.
    """
    found = []

    minimum = parse_version(settings["firmware_min"])
    if minimum is not None:
        version = parse_version(_get(row, "firmware_version"))
        if version is None:
            found.append(Warning(AMBER, "firmware_unknown", "Firmware version not readable. Check the wing."))
        elif _older(version, minimum):
            found.append(Warning(
                RED, "firmware_old",
                "This wing will not read on SmartCage. Ask Observers to upgrade the firmware."))

    mac, previous = _get(row, "mac_address"), _get(row, "prev_mac")
    if settings["mac_change"] and mac and previous and mac.upper() != previous.upper():
        found.append(Warning(
            AMBER, "mac_changed",
            "PCB changed since the previous test of this wing (new MAC address). "
            "Confirm the correct serial number is assigned."))

    for column, rule, label in (("battery_voltage", "battery_voltage", "battery"),
                                ("return_voltage", "return_voltage", "return")):
        w = _voltage(row, column, rule, label, settings[rule])
        if w:
            found.append(w)

    # Humidity 0 % and temperature -20 °C are what the jig reports when the sensor gives nothing.
    humidity, temperature = _get(row, "humidity"), _get(row, "temperature")
    if settings.get("sensor_not_reading") and (
            humidity == 0 or (temperature is not None and temperature <= SENSOR_DEAD_TEMPERATURE)):
        shown_h = "?" if humidity is None else humidity
        shown_t = "?" if temperature is None else f"{temperature:g}"
        found.append(Warning(
            AMBER, "sensor_not_reading",
            f"Environmental sensor not reading (humidity {shown_h}%, temperature {shown_t} °C). "
            "Check the sensor."))

    limit = settings["humidity_above"]
    if humidity is not None and limit is not None and humidity > limit:
        found.append(Warning(
            AMBER, "humidity",
            f"Humidity {humidity}%. Try drying the wing, then inspect the PCB for signs of corrosion."))

    found.extend(_measurements(row, settings))

    frequent = settings.get("frequent_failures")
    if context and frequent and context["failures_in_window"] >= frequent["count"]:
        found.append(Warning(
            AMBER, "frequent_failures",
            f"This wing has had {context['failures_in_window']} failures/replacements "
            f"in the last {frequent['days']} days."))

    if context and settings.get("repeat_issue"):
        for code, number, date in context["repeat_issues"]:
            label = "battery" if code == "battery_voltage" else "return"
            found.append(Warning(
                AMBER, "repeat_issue",
                f"Same issue as before: low {label} voltage was also recorded in "
                f"failure/replacement #{number} ({date})."))

    return sorted(found, key=lambda w: w.level != RED)  # stable: red first, rule order kept


def worst_level(warnings):
    """"red" if any red, else "amber" if any, else None."""
    levels = {w.level for w in warnings}
    return RED if RED in levels else AMBER if AMBER in levels else None
