"""SmartWing test retrieval web app: the JSON API and the React UI (built into dist/).

Start with:  python app.py   (or run the Docker image; see README).
"""
import logging
import logging.handlers
import os
import sys
import time
from datetime import datetime

from urllib.parse import urlparse

from flask import Flask, g, request, send_from_directory

import alerts
import charts
import hmac
import episodes
import models
import report
import sync
import config as config_file
from config import BASE_DIR, load_config, resolve_warnings

PAGE_SIZE = 100

# The React UI (web/), built with `npm run build`. Flask serves it for every page.
DIST_DIR = BASE_DIR / "dist"
PAGES = ("/", "/wings", "/test/<int:test_id>", "/settings")


# Settings that the settings page applies straight away; any other change needs a restart.
LIVE_KEYS = ("warnings", "failure_gap_hours", "pass_requires")
RESTART_KEYS = ("jigs", "sync_interval_seconds", "remote_dir", "file_pattern", "host", "port", "database")


def settings_password():
    """The password that saving settings asks for: $SMARTWING_SETTINGS_PASSWORD, else "observer"."""
    return os.environ.get("SMARTWING_SETTINGS_PASSWORD") or "observer"


def create_app(config=None, start_scheduler=True, config_path=None):
    """``config_path`` is the file the settings page edits; by default the one load_config reads."""
    app = Flask(__name__, static_folder=None)
    cfg = config or load_config()
    app.config["SW"] = cfg
    models.init_db(cfg["database"]).close()
    jig_names = {j["host"]: j["name"] for j in cfg["jigs"]}
    # load_config already resolved these; resolving again is deliberate so a config dict handed
    # straight to create_app (tests, scripts) gets the same defaults and validation.
    # Kept in a dict so the settings page can change them while the app runs.
    live = {"warnings": resolve_warnings(cfg.get("warnings")),
            "gap_hours": cfg.get("failure_gap_hours", 12)}
    settings_file = config_file.config_path(config_path)

    def analysis_for(serial):
        """Failures/replacements of one wing, worked out once per request."""
        cache = g.setdefault("analyses", {})
        if serial not in cache:
            tests = models.tests_for_serials(db(), [serial]).get(serial, [])
            cache[serial] = episodes.analyze(tests, live["warnings"], live["gap_hours"])
        return cache[serial]

    def preload(serials):
        """Fill the cache for many wings with a single query (for the list page)."""
        cache = g.setdefault("analyses", {})
        wanted = [s for s in dict.fromkeys(serials) if s not in cache]
        by_serial = models.tests_for_serials(db(), wanted)
        for serial in wanted:
            cache[serial] = episodes.analyze(by_serial.get(serial, []), live["warnings"], live["gap_hours"])

    def warnings_for(row):
        context = analysis_for(row["serial_no"]).context.get(row["id"])
        return alerts.evaluate(row, live["warnings"], context)

    def db():
        if "db" not in g:
            g.db = models.connect(cfg["database"])
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    def react_app(**_kwargs):
        """Every page is the React app; it reads the data from /api/..."""
        if not (DIST_DIR / "index.html").exists():
            return ("The web UI is not built. Run `npm install` and `npm run build`, "
                    "or use the Docker image, which builds it.", 503, {"Content-Type": "text/plain"})
        resp = send_from_directory(DIST_DIR, "index.html")
        resp.headers["Cache-Control"] = "no-cache"   # new builds show up at once
        return resp

    for i, rule in enumerate(PAGES):
        app.add_url_rule(rule, f"page{i}", react_app)

    @app.get("/assets/<path:name>")
    def assets(name):
        """Built JS/CSS; their names change with every build, so they can be cached long."""
        resp = send_from_directory(DIST_DIR / "assets", name, max_age=31536000)
        return resp

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/latest")
    def api_latest():
        """Polled by the list page so new tests appear without pressing Sync now."""
        return {"id": models.latest_id(db())}

    def ranked_wings(minimum, page):
        """One page of wings with ``minimum`` or more failures/replacements, most first."""
        found = [w for w in episodes.summarize_wings(models.all_test_stubs(db()), live["gap_hours"])
                 if w["count"] >= minimum]
        found.sort(key=lambda w: (w["count"], w["last"]), reverse=True)
        has_more = len(found) > page * PAGE_SIZE
        found = found[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
        last_rows = models.tests_by_ids(db(), [w["last_id"] for w in found])
        return found, last_rows, has_more

    def jig_status_json():
        status = models.get_sync_status(db())
        out = []
        for j in cfg["jigs"]:
            st = status.get(j["host"])
            out.append({
                "name": j["name"],
                "host": j["host"],
                "last_success": st["last_success"] if st else None,
                "last_error": st["last_error"] if st else None,
            })
        return out

    def test_json(r):
        """One test as the React UI (web/) reads it."""
        verdict = report.is_pass(r, cfg.get("pass_requires", report.APPROVAL_COLUMNS))
        return {
            "id": r["id"],
            "serial_no": r["serial_no"],
            "test_timestamp": r["test_timestamp"],
            "product": r["product"],
            "firmware_version": (r["firmware_version"] or "").strip() or None,
            "mac_address": r["mac_address"],
            "lqi": r["lqi"],
            "battery_voltage": r["battery_voltage"],
            "return_voltage": r["return_voltage"],
            "battery_capacity": r["battery_capacity"],
            "jig": jig_names.get(r["source_ip"], r["source_ip"]),
            "result": None if verdict is None else ("pass" if verdict else "fail"),
            "warnings": [{"level": w.level, "code": w.code, "message": w.message}
                         for w in warnings_for(r)],
        }

    def analysis_json(serial, current_id):
        """Failures/replacements and voltage points of one wing (what _history.html shows)."""
        an = analysis_for(serial)
        w = live["warnings"]
        required = cfg.get("pass_requires", report.APPROVAL_COLUMNS)
        episodes_out, points = [], []
        for ep in an.episodes:
            verdict = report.is_pass(ep.last, required)
            episodes_out.append({
                "number": ep.number,
                "start": ep.start,
                "end": ep.end,
                "test_count": len(ep.tests),
                "last_id": ep.last["id"],
                "last_result": None if verdict is None else ("pass" if verdict else "fail"),
                "gap_days": ep.gap_days,
                "issues": sorted(ep.issues),
                "includes_current": any(t["id"] == current_id for t in ep.tests),
            })
            for t in ep.tests:
                points.append({
                    "id": t["id"],
                    "test_timestamp": t["test_timestamp"],
                    "episode": ep.number,
                    "battery_voltage": t["battery_voltage"],
                    "battery_level": charts.level(t["battery_voltage"], live["warnings"]["battery_voltage"]),
                    "return_voltage": t["return_voltage"],
                    "return_level": charts.level(t["return_voltage"], live["warnings"]["return_voltage"]),
                    # The jig writes current draw negative; the chart and warnings use its size.
                    "current_draw": abs(draw) if (draw := t["current_draw"]) is not None else None,
                    "current_draw_level": (charts.level_above(abs(draw), w["current_draw"])
                                           if draw is not None and w["current_draw"] else None),
                    "charge_current": t["charge_current"],
                    "charge_current_level": (charts.level_below(t["charge_current"], w["charge_current"])
                                             if w["charge_current"] else None),
                })
        return {
            "count": an.count,
            "span_days": an.span_days,
            "avg_interval_days": an.avg_interval_days,
            "episodes": episodes_out,
            "points": points,
            "limits": {c: live["warnings"][c] for c in
                       ("battery_voltage", "return_voltage", "current_draw", "charge_current")},
        }

    @app.get("/api/tests")
    def api_tests():
        """The home page's list as JSON (used by the React UI in web/)."""
        q = request.args.get("q", "").strip()
        page = max(request.args.get("page", 1, type=int), 1)
        rows, has_more = models.list_tests(db(), q, PAGE_SIZE, (page - 1) * PAGE_SIZE)
        preload([r["serial_no"] for r in rows])
        return {
            "q": q,
            "page": page,
            "has_more": has_more,
            "tests": [test_json(r) for r in rows],
            "jigs": jig_status_json(),
            "interval_seconds": cfg["sync_interval_seconds"],
        }

    @app.get("/api/tests/<int:test_id>")
    def api_test(test_id):
        """The detail page as JSON: the test, its IFS report, the wing's history and analysis."""
        row = models.get_test(db(), test_id)
        if row is None:
            return {"error": "No test with that id."}, 404
        history = models.history(db(), row["serial_no"])
        return {
            "test": test_json(row),
            "ifs_report": report.ifs_report(row),
            "fields": [[name, value] for name, value in models.fields(row)],
            "history": [test_json(h) for h in history],
            "analysis": analysis_json(row["serial_no"], row["id"]) if len(history) >= 2 else None,
        }

    @app.get("/api/wings")
    def api_wings():
        """The frequently repaired or tested wings page as JSON (same ``min`` and ``page`` rules as /wings)."""
        minimum = max(request.args.get("min", 2, type=int), 1)
        page = max(request.args.get("page", 1, type=int), 1)
        found, last_rows, has_more = ranked_wings(minimum, page)
        required = cfg.get("pass_requires", report.APPROVAL_COLUMNS)
        wings_out = []
        for w in found:
            verdict = report.is_pass(last_rows[w["last_id"]], required)
            wings_out.append({**w, "last_result": None if verdict is None else ("pass" if verdict else "fail")})
        return {
            "min": minimum,
            "page": page,
            "has_more": has_more,
            "gap_hours": live["gap_hours"],
            "wings": wings_out,
        }

    @app.post("/api/sync")
    def api_sync():
        """Sync both jigs now. 409 if a sync is already running."""
        results = sync.sync_all(cfg)
        if results is None:
            return {"error": "A sync is already running."}, 409
        return {
            "new_tests": sum(r for r in results.values() if isinstance(r, int)),
            "errors": {jig_names.get(h, h): r for h, r in results.items() if isinstance(r, str)},
            "jigs": jig_status_json(),
        }

    def same_site():
        """Only from this app's own pages, so another website cannot post a change."""
        origin = request.headers.get("Origin") or request.headers.get("Referer")
        return not origin or urlparse(origin).netloc == request.host

    def settings_json():
        return {
            "settings": config_file.form_settings(settings_file),
            "path": str(settings_file),
            "exists": settings_file.exists(),
            "editable": True,   # anyone can open Settings; saving asks for the password
        }

    def apply_form(changes):
        """Validate and save the Settings page's form fields, then use the live settings at once.

        Returns the restart-only keys that changed. Raises ValueError, saving nothing, when not valid.
        """
        new = config_file.save_form(settings_file, changes)
        for key in LIVE_KEYS:
            cfg[key] = new[key]
        live["warnings"], live["gap_hours"] = new["warnings"], new["failure_gap_hours"]
        g.pop("analyses", None)
        return [k for k in RESTART_KEYS if new.get(k) != cfg.get(k)]

    @app.get("/api/settings")
    def api_settings():
        """The settings the React Settings page edits (jig passwords hidden)."""
        return settings_json()

    @app.post("/api/settings")
    def api_save_settings():
        """Save ``{"settings": {...}, "password": "..."}`` (settings: any of config.FORM_KEYS).

        401 when the password is wrong, 400 with the reason when a value is not valid.
        """
        if not same_site():
            return {"error": "Settings can only be changed from this app's own pages."}, 403
        body = request.get_json(silent=True) or {}
        given = body.get("password")
        if not isinstance(given, str) or not hmac.compare_digest(given.encode(), settings_password().encode()):
            time.sleep(0.5)  # slow down guessing
            return {"error": "Wrong password.", "code": "wrong_password"}, 401
        changes = body.get("settings")
        if not isinstance(changes, dict):
            return {"error": 'Send {"settings": {...}}.'}, 400
        try:
            changed = apply_form(changes)
        except ValueError as e:
            return {"error": str(e)}, 400
        return {**settings_json(), "restart_needed": changed}

    @app.errorhandler(404)
    def not_found(_e):
        if request.path.startswith("/api/"):
            return {"error": "Not found."}, 404
        return "Not found.", 404, {"Content-Type": "text/plain"}

    if start_scheduler and cfg["jigs"]:
        from apscheduler.schedulers.background import BackgroundScheduler

        scheduler = BackgroundScheduler(daemon=True)
        scheduler.add_job(
            sync.sync_all, "interval", args=[cfg],
            seconds=cfg["sync_interval_seconds"],
            next_run_time=datetime.now(),  # first pass immediately at startup
            max_instances=1, coalesce=True, id="jig-sync",
        )
        scheduler.start()
        app.scheduler = scheduler
    return app


if __name__ == "__main__":
    # Log to smartwing.log (rotated) so problems are visible when running with no
    # window (start-hidden.vbs); also to the console when there is one.
    log_file = config_file.config_path().parent / "smartwing.log"   # next to config.json
    handlers = [logging.handlers.RotatingFileHandler(
        log_file, maxBytes=1_000_000, backupCount=3, encoding="utf-8")]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(message)s")
    try:
        application = create_app()
    except Exception:
        logging.exception("SmartWing failed to start")
        raise
    cfg = application.config["SW"]
    if not cfg["jigs"]:
        logging.warning("No jigs configured (config.json missing?). Showing stored data only.")
    from waitress import serve

    logging.info("SmartWing on http://%s:%s", cfg["host"], cfg["port"])
    serve(application, host=cfg["host"], port=cfg["port"], threads=8)
