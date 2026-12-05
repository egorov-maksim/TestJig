"""Configuration loading.

Settings live in ``config.json`` (gitignored, because it holds jig passwords).
Copy ``config.example.json`` to ``config.json`` and edit it. Set the
``SMARTWING_CONFIG`` environment variable to use a file elsewhere.
"""
import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

DEFAULTS = {
    "database": "smartwing.db",
    "sync_interval_seconds": 120,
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
}


def load_config(path=None):
    path = Path(path or os.environ.get("SMARTWING_CONFIG") or BASE_DIR / "config.json")
    cfg = dict(DEFAULTS)
    if path.exists():
        cfg.update(json.loads(path.read_text(encoding="utf-8")))
    db = Path(cfg["database"])
    if not db.is_absolute():
        db = BASE_DIR / db
    cfg["database"] = str(db)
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
