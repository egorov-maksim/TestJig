"""SmartWing test retrieval web app.  Start with:  python app.py"""
import logging
import logging.handlers
import os
import sys
from datetime import datetime

from flask import Flask, abort, flash, g, redirect, render_template, request, url_for

import alerts
import charts
import episodes
import models
import report
import sync
from config import BASE_DIR, load_config, resolve_warnings

PAGE_SIZE = 100


def create_app(config=None, start_scheduler=True):
    app = Flask(__name__)
    app.secret_key = os.urandom(24)  # only used for flash messages
    cfg = config or load_config()
    app.config["SW"] = cfg
    models.init_db(cfg["database"]).close()
    jig_names = {j["host"]: j["name"] for j in cfg["jigs"]}
    # load_config already resolved these; resolving again is deliberate so a config dict handed
    # straight to create_app (tests, scripts) gets the same defaults and validation.
    warning_settings = resolve_warnings(cfg.get("warnings"))
    gap_hours = cfg.get("failure_gap_hours", 12)

    def analysis_for(serial):
        """Failures/replacements of one wing, worked out once per request."""
        cache = g.setdefault("analyses", {})
        if serial not in cache:
            tests = models.tests_for_serials(db(), [serial]).get(serial, [])
            cache[serial] = episodes.analyze(tests, warning_settings, gap_hours)
        return cache[serial]

    def preload(serials):
        """Fill the cache for many wings with a single query (for the list page)."""
        cache = g.setdefault("analyses", {})
        wanted = [s for s in dict.fromkeys(serials) if s not in cache]
        by_serial = models.tests_for_serials(db(), wanted)
        for serial in wanted:
            cache[serial] = episodes.analyze(by_serial.get(serial, []), warning_settings, gap_hours)

    def warnings_for(row):
        context = analysis_for(row["serial_no"]).context.get(row["id"])
        return alerts.evaluate(row, warning_settings, context)

    def db():
        if "db" not in g:
            g.db = models.connect(cfg["database"])
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    @app.template_filter("hhmm")
    def hhmm(ts):
        return ts[11:16] if ts and len(ts) >= 16 else ts

    @app.template_filter("days")
    def days(n):
        return "1 day" if n == 1 else f"{n} days"

    @app.template_filter("gap")
    def gap(n):
        return "same day" if n == 0 else days(n)

    @app.template_filter("day")
    def day(ts):
        return ts[:10] if ts else ""

    @app.context_processor
    def inject():
        status = models.get_sync_status(db())
        return {
            "jig_names": jig_names,
            "jig_status": [(j, status.get(j["host"])) for j in cfg["jigs"]],
            "is_pass": lambda row: report.is_pass(row, cfg.get("pass_requires", report.APPROVAL_COLUMNS)),
            "interval": cfg["sync_interval_seconds"],
            "gap_hours": gap_hours,
            "warnings_for": warnings_for,
            "analysis_for": analysis_for,
            "voltage_chart": lambda an: charts.voltage_chart(an, warning_settings),
            "worst_level": alerts.worst_level,
        }

    @app.route("/")
    def index():
        q = request.args.get("q", "").strip()
        page = max(request.args.get("page", 1, type=int), 1)
        rows, has_more = models.list_tests(db(), q, PAGE_SIZE, (page - 1) * PAGE_SIZE)
        preload([r["serial_no"] for r in rows])
        return render_template("index.html", rows=rows, q=q, page=page, has_more=has_more)

    @app.route("/wings")
    def wings():
        """Wings ranked by how many failures/replacements they have had."""
        minimum = max(request.args.get("min", 2, type=int), 1)  # not a number: 2; below 1: 1
        page = max(request.args.get("page", 1, type=int), 1)
        found, last_rows, has_more = ranked_wings(minimum, page)
        return render_template("wings.html", wings=found, last_rows=last_rows, minimum=minimum,
                               page=page, has_more=has_more)

    def ranked_wings(minimum, page):
        """One page of wings with ``minimum`` or more failures/replacements, most first."""
        found = [w for w in episodes.summarize_wings(models.all_test_stubs(db()), gap_hours)
                 if w["count"] >= minimum]
        found.sort(key=lambda w: (w["count"], w["last"]), reverse=True)
        has_more = len(found) > page * PAGE_SIZE
        found = found[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
        last_rows = models.tests_by_ids(db(), [w["last_id"] for w in found])
        return found, last_rows, has_more

    @app.route("/test/<int:test_id>")
    def detail(test_id):
        row = models.get_test(db(), test_id)
        if row is None:
            abort(404)
        return render_template(
            "detail.html",
            row=row,
            history=models.history(db(), row["serial_no"]),
            ifs=report.ifs_report(row),
        )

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
                    "battery_level": charts._level(t["battery_voltage"], warning_settings["battery_voltage"]),
                    "return_voltage": t["return_voltage"],
                    "return_level": charts._level(t["return_voltage"], warning_settings["return_voltage"]),
                })
        return {
            "count": an.count,
            "span_days": an.span_days,
            "avg_interval_days": an.avg_interval_days,
            "episodes": episodes_out,
            "points": points,
            "limits": {c: warning_settings[c] for c in ("battery_voltage", "return_voltage")},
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
        """The Repeat wings page as JSON (same ``min`` and ``page`` rules as /wings)."""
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
            "gap_hours": gap_hours,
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

    @app.post("/sync")
    def sync_now():
        results = sync.sync_all(cfg)
        if results is None:
            flash("A sync is already running.", "warning")
        else:
            errors = {h: r for h, r in results.items() if isinstance(r, str)}
            new = sum(r for r in results.values() if isinstance(r, int))
            if errors:
                flash("Sync problem: " + "; ".join(f"{jig_names.get(h, h)}: {e}" for h, e in errors.items()), "danger")
            flash(f"Sync finished: {new} new test(s).", "success")
        return redirect(request.referrer or url_for("index"))

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("404.html"), 404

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
    handlers = [logging.handlers.RotatingFileHandler(
        BASE_DIR / "smartwing.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(message)s")
    application = create_app()
    cfg = application.config["SW"]
    if not cfg["jigs"]:
        logging.warning("No jigs configured (config.json missing?). Showing stored data only.")
    application.run(host=cfg["host"], port=cfg["port"], debug=False, threaded=True)
