"""Configuration loading.

Settings live in ``config.json`` (gitignored, because it holds jig passwords).
Copy ``config.example.json`` to ``config.json`` and edit it. Set the
``SMARTWING_CONFIG`` environment variable to use a file elsewhere.
"""
import json
import math
import os
import re
import shutil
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
        # Battery capacity in %: red/amber below these.
        "battery_capacity": {"red_below": 20, "amber_below": 80},
        # Current draw in mA, as a size (the jig writes it negative): red/amber above these.
        "current_draw": {"red_above": 100, "amber_above": 60},
        # Charge current in mA: red below 0 (the battery drains instead of charging), amber
        # below 40. A blank charge current (not measured) gives no warning.
        "charge_current": {"red_below": 0, "amber_below": 44},
        # Amber when LQI (radio link quality) is below this.
        "lqi_below": 70,
        # Amber when any calibration offset is larger than this many degrees (either sign).
        # Off by default: set it once the jig's own limit is known.
        "calibration_offset_above": None,
    },
}

VOLTAGE_LEVELS = ("red_at_or_below", "amber_below")

# Two-level rules: rule name -> its level keys (the red one first).
LEVEL_RULES = {
    "battery_voltage": VOLTAGE_LEVELS,
    "return_voltage": VOLTAGE_LEVELS,
    "battery_capacity": ("red_below", "amber_below"),
    "current_draw": ("red_above", "amber_above"),
    "charge_current": ("red_below", "amber_below"),
}
# One-number rules (amber only).
SINGLE_RULES = ("humidity_above", "lqi_below", "calibration_offset_above")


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

    for rule, levels in LEVEL_RULES.items():
        given = user.get(rule, {})
        if given is None or given is False:
            given = {name: None for name in levels}
        if not isinstance(given, dict):
            raise ValueError(f"config.json warnings.{rule} must be an object with {levels}")
        bad = sorted(set(given) - set(levels))
        if bad:
            raise ValueError(f"config.json warnings.{rule} has unknown key(s) {bad}; allowed: {list(levels)}")
        out[rule] = {
            name: _number(given[name], f"{rule}.{name}") if name in given else defaults[rule][name]
            for name in levels
        }

    for rule in SINGLE_RULES:
        out[rule] = _number(user[rule], rule) if rule in user else defaults[rule]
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


def config_path(path=None):
    """The settings file: ``path``, else $SMARTWING_CONFIG, else config.json in the app folder."""
    return Path(path or os.environ.get("SMARTWING_CONFIG") or BASE_DIR / "config.json")


def load_config(path=None):
    path = config_path(path)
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
    if not isinstance(cfg["pass_requires"], list):
        raise ValueError("config.json pass_requires must be a list, e.g. [\"power_approved\"]")
    valid = {"communication_approved", "calibration_approved", "power_approved", "environmental_approved"}
    bad = [c for c in cfg["pass_requires"] if c not in valid]
    if bad:
        raise ValueError(f"config.json pass_requires has unknown name(s) {bad}; allowed: {sorted(valid)}")
    for key in ("sync_interval_seconds", "port"):
        v = cfg[key]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
            raise ValueError(f"config.json {key} must be a number above 0, got {v!r}")
    if not isinstance(cfg["jigs"], list) or not all(isinstance(j, dict) for j in cfg["jigs"]):
        raise ValueError("config.json jigs must be a list of {\"name\", \"host\", ...} objects")
    for jig in cfg["jigs"]:
        if "host" not in jig:
            raise ValueError("every jig in config.json needs a 'host' (its IP address)")
        jig.setdefault("name", jig["host"])
        jig.setdefault("port", 22)
    return cfg


# ---- Settings page --------------------------------------------------------

PASSWORD_MASK = "********"


def editable_text(path):
    """config.json as text for the settings page, with jig passwords hidden.

    When there is no config.json yet, config.example.json is shown instead (it holds no secrets).
    """
    path = Path(path)
    if not path.exists():
        return (BASE_DIR / "config.example.json").read_text(encoding="utf-8")
    text = path.read_text(encoding="utf-8")
    try:
        data = json.loads(text)
    except ValueError:
        return text  # broken by hand: show it as it is so it can be fixed here
    if isinstance(data, dict) and isinstance(data.get("jigs"), list):
        for jig in data["jigs"]:
            if isinstance(jig, dict) and jig.get("password"):
                jig["password"] = PASSWORD_MASK
    return json.dumps(data, indent=2, ensure_ascii=False)


def save_text(path, text):
    """Check the edited settings and write them to ``path``; returns the loaded config.

    A password left as ``********`` keeps the saved password of the jig with the same host.
    The previous file is kept as ``config.json.bak``. Raises ValueError, writing nothing,
    when the text is not valid settings.
    """
    path = Path(path)
    try:
        data = json.loads(text)
    except ValueError as e:
        line = f" (line {e.lineno}, column {e.colno})" if hasattr(e, "lineno") else ""
        raise ValueError(f"Not valid JSON: {getattr(e, 'msg', e)}{line}") from None
    if not isinstance(data, dict):
        raise ValueError("The settings must be one JSON object: { ... }")

    old = {}
    if path.exists():
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            old = {}
    old_jigs = old.get("jigs") if isinstance(old, dict) and isinstance(old.get("jigs"), list) else []
    for jig in data.get("jigs") if isinstance(data.get("jigs"), list) else []:
        if isinstance(jig, dict) and jig.get("password") == PASSWORD_MASK:
            saved = next((j for j in old_jigs if isinstance(j, dict)
                          and j.get("host") == jig.get("host") and "password" in j), None)
            if saved is None:
                raise ValueError(f"{jig.get('name') or jig.get('host')}: its IP address is new "
                                 f"({jig.get('host')}), so type its password again.")
            jig["password"] = saved["password"]

    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        cfg = load_config(tmp)
    except Exception as e:  # anything load_config trips on means the settings are not usable
        tmp.unlink()
        raise ValueError(str(e).replace(tmp.name, path.name)) from None
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    os.replace(tmp, path)
    return cfg


# Settings the Settings page edits as form fields. The rest (host, port, database, remote_dir,
# file_pattern) stay in config.json.
FORM_KEYS = ("warnings", "failure_gap_hours", "pass_requires", "sync_interval_seconds", "jigs")


def form_settings(path):
    """The form-editable settings in force, every rule spelled out, jig passwords hidden."""
    path = Path(path)
    cfg = load_config(path)
    data = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            data = {}
    jigs = []
    for jig in data.get("jigs", []) if isinstance(data, dict) and isinstance(data.get("jigs"), list) else []:
        if isinstance(jig, dict):
            jig = dict(jig)
            jig["password"] = PASSWORD_MASK if jig.get("password") else ""
            jigs.append(jig)
    return {
        "warnings": cfg["warnings"],
        "failure_gap_hours": cfg["failure_gap_hours"],
        "pass_requires": cfg["pass_requires"],
        "sync_interval_seconds": cfg["sync_interval_seconds"],
        "jigs": jigs,
    }


def save_form(path, changes):
    """Merge form changes into config.json and save it like ``save_text`` (same checks, same .bak).

    Only ``FORM_KEYS`` may change; every other setting in the file is kept as it is.
    """
    if not isinstance(changes, dict):
        raise ValueError("The settings must be an object.")
    unknown = sorted(set(changes) - set(FORM_KEYS))
    if unknown:
        raise ValueError(f"These settings cannot be changed here: {unknown}")
    path = Path(path)
    data = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            raise ValueError("config.json is not valid JSON; fix it in the file first.") from None
    data.update(changes)
    return save_text(path, json.dumps(data))
