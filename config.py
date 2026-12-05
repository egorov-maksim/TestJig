"""Configuration loading.

Settings live in ``config.json`` (gitignored, because it holds jig passwords).
Copy ``config.example.json`` to ``config.json`` and edit it. Set the
``SMARTWING_CONFIG`` environment variable to use a file elsewhere.
"""
import json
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
    "pass_requires": [
        "communication_approved",
        "calibration_approved",
        "power_approved",
        "environmental_approved",
    ],
    # Warnings shown on test pages. Every key is optional; null/false turns a rule off.
    "warnings": {
        "firmware_min": "1.03.01",
        "mac_change": True,
        "battery_voltage": {"red_at_or_below": 13.5, "amber_below": 15.0},
        "return_voltage": {"red_at_or_below": 13.5, "amber_below": 15.0},
        "humidity_above": 50,
    },
}

VOLTAGE_LEVELS = ("red_at_or_below", "amber_below")


def _number(value, where):
    """A number, or None to switch the rule/level off (false counts as off too)."""
    if value is None or value is False:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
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
