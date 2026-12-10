"""Configuration loading.

Settings live in ``config.json`` (gitignored, because it holds jig passwords).
Copy ``config.example.json`` to ``config.json`` and edit it. Set the
``SMARTWING_CONFIG`` environment variable to use a file elsewhere.
"""
import json
import math
import os
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

DEFAULTS = {
    "database": "smartwing.db",
    "sync_interval_seconds": 15,
    "host": "127.0.0.1",
    "port": 5000,
    "remote_dir": "/PALM/Files/Activity",
    "file_pattern": "Activity_Test_*.txt",
    "jigs": [],
    # Approval columns that must all be 1 for a PASS. [] hides PASS/FAIL badges.
    # environmental_approved is left out: the jig fails it for humidity above 50 % or a sensor
    # that is not reading, and both only get an amber warning (see "warnings").
    "pass_requires": [
        "communication_approved",
        "calibration_approved",
        "power_approved",
    ],
    # A test more than this many hours after the previous test of the same wing starts a
    # new failure/replacement; closer tests are retests of the same one.
    "failure_gap_hours": 12,
    # Warnings shown on test pages. Every key is optional; null/false turns a rule off.
    "warnings": {
        "firmware_min": "1.03.01",
        "mac_change": True,
        "battery_voltage": {"red_at_or_below": 13.5, "amber_below": 15.0},
        # Return voltage on healthy wings is usually ~0.6 V below battery voltage. Wings that
        # passed with return voltage under 14 V came back with a problem much more often.
        "return_voltage": {"red_at_or_below": 13.5, "amber_below": 14.0},
        "humidity_above": 50,
        # Amber when humidity reads 0 % or temperature -20 °C or lower: the sensor is not reading.
        "sensor_not_reading": True,
        # Amber when this many failures/replacements happen within this many days.
        "frequent_failures": {"count": 3, "days": 90},
        # Amber when the same voltage issue happened in an earlier failure/replacement.
        # true = any level; "red" = only red-level issues count; false/null = off.
        "repeat_issue": True,
    },
}

VOLTAGE_LEVELS = ("red_at_or_below", "amber_below")


def _number(value, where):
    """A number, or None to switch the rule/level off (false counts as off too)."""
    if value is None or value is False:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"config.json warnings.{where} must be a number or null, got {value!r}")
    return value


def resolve_warnings(user):
    """Merge the user's optional ``warnings`` block over the defaults and validate it."""
    user = {} if user is None else user
    if not isinstance(user, dict):
        raise ValueError("config.json 'warnings' must be an object")
    defaults = DEFAULTS["warnings"]
    unknown = sorted(set(user) - set(defaults))
    if unknown:
        raise ValueError(f"config.json warnings has unknown key(s) {unknown}; allowed: {sorted(defaults)}")
    out = {}

    fw = user.get("firmware_min", defaults["firmware_min"])
    if fw is False:
        fw = None
    if fw is not None and not (isinstance(fw, str) and re.fullmatch(r"\d+(\.\d+)*", fw.strip())):
        raise ValueError(f"config.json warnings.firmware_min must look like \"1.03.01\" or be null, got {fw!r}")
    out["firmware_min"] = fw.strip() if fw else None

    mac = user.get("mac_change", defaults["mac_change"])
    if mac is not None and not isinstance(mac, bool):
        raise ValueError(f"config.json warnings.mac_change must be true or false, got {mac!r}")
    out["mac_change"] = bool(mac)

    sensor = user.get("sensor_not_reading", defaults["sensor_not_reading"])
    if sensor is not None and not isinstance(sensor, bool):
        raise ValueError(f"config.json warnings.sensor_not_reading must be true or false, got {sensor!r}")
    out["sensor_not_reading"] = bool(sensor)

    for rule in ("battery_voltage", "return_voltage"):
        given = user.get(rule, {})
        if given is None or given is False:
            given = {name: None for name in VOLTAGE_LEVELS}
        if not isinstance(given, dict):
            raise ValueError(f"config.json warnings.{rule} must be an object with {VOLTAGE_LEVELS}")
        bad = sorted(set(given) - set(VOLTAGE_LEVELS))
        if bad:
            raise ValueError(f"config.json warnings.{rule} has unknown key(s) {bad}; allowed: {list(VOLTAGE_LEVELS)}")
        out[rule] = {
            name: _number(given[name], f"{rule}.{name}") if name in given else defaults[rule][name]
            for name in VOLTAGE_LEVELS
        }

    out["humidity_above"] = (
        _number(user["humidity_above"], "humidity_above")
        if "humidity_above" in user else defaults["humidity_above"]
    )
    ff = user.get("frequent_failures", defaults["frequent_failures"])
    if ff is None or ff is False:
        out["frequent_failures"] = None
    else:
        if not isinstance(ff, dict):
            raise ValueError("config.json warnings.frequent_failures must be {\"count\": n, \"days\": n} or null")
        extra = sorted(set(ff) - {"count", "days"})
        if extra:
            raise ValueError(f"config.json warnings.frequent_failures has unknown key(s) {extra}; allowed: count, days")
        out["frequent_failures"] = {}
        for name in ("count", "days"):
            v = ff.get(name, defaults["frequent_failures"][name])
            if isinstance(v, bool) or not isinstance(v, int) or v < 1:
                raise ValueError(f"config.json warnings.frequent_failures.{name} must be a whole number of 1 or more, got {v!r}")
            out["frequent_failures"][name] = v

    ri = user.get("repeat_issue", defaults["repeat_issue"])
    if ri is None:
        ri = False  # null turns it off, like the other warnings
    if ri != "red" and not isinstance(ri, bool):
        raise ValueError(f'config.json warnings.repeat_issue must be true, false or "red", got {ri!r}')
    out["repeat_issue"] = ri
    return out


def load_config(path=None):
    path = Path(path or os.environ.get("SMARTWING_CONFIG") or BASE_DIR / "config.json")
    cfg = dict(DEFAULTS)
    if path.exists():
        cfg.update(json.loads(path.read_text(encoding="utf-8")))
    db = Path(cfg["database"])
    if not db.is_absolute():
        db = BASE_DIR / db
    cfg["database"] = str(db)
    cfg["warnings"] = resolve_warnings(cfg.get("warnings") if path.exists() else None)
    gap = cfg["failure_gap_hours"]
    if isinstance(gap, bool) or not isinstance(gap, (int, float)) or not math.isfinite(gap) or gap <= 0:
        raise ValueError(f"config.json failure_gap_hours must be a number above 0, got {gap!r}")
    valid = {"communication_approved", "calibration_approved", "power_approved", "environmental_approved"}
    bad = [c for c in cfg["pass_requires"] if c not in valid]
    if bad:
        raise ValueError(f"config.json pass_requires has unknown name(s) {bad}; allowed: {sorted(valid)}")
    for jig in cfg["jigs"]:
        if "host" not in jig:
            raise ValueError("every jig in config.json needs a 'host' (its IP address)")
        jig.setdefault("name", jig["host"])
        jig.setdefault("port", 22)
    return cfg
