"""SmartWing test retrieval web app.  Start with:  python app.py"""
import logging
import logging.handlers
import os
import sys
from datetime import datetime

from urllib.parse import urlparse

from flask import Flask, abort, flash, g, redirect, render_template, request, url_for

import alerts
import charts
import episodes
import models
import report
import sync
import config as config_file
from config import BASE_DIR, load_config, resolve_warnings

PAGE_SIZE = 100


# Settings that the settings page applies straight away; any other change needs a restart.
LIVE_KEYS = ("warnings", "failure_gap_hours", "pass_requires")
RESTART_KEYS = ("jigs", "sync_interval_seconds", "remote_dir", "file_pattern", "host", "port", "database")


def create_app(config=None, start_scheduler=True, config_path=None):
    """``config_path`` is the file the settings page edits; by default the one load_config reads."""
    app = Flask(__name__)
    app.secret_key = os.urandom(24)  # only used for flash messages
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
            "gap_hours": live["gap_hours"],
            "pass_requires": cfg.get("pass_requires", report.APPROVAL_COLUMNS),
            "warnings_for": warnings_for,
            "analysis_for": analysis_for,
            "voltage_chart": lambda an: charts.voltage_chart(an, live["warnings"]),
            "worst_level": alerts.worst_level,
        }

    @app.route("/")
    def index():
        q = request.args.get("q", "").strip()
        page = max(request.args.get("page", 1, type=int), 1)
        rows, has_more = models.list_tests(db(), q, PAGE_SIZE, (page - 1) * PAGE_SIZE)
        preload([r["serial_no"] for r in rows])
        return render_template("index.html", rows=rows, q=q, page=page, has_more=has_more,
                               latest_id=models.latest_id(db()))

    @app.get("/api/latest")
    def api_latest():
        """Polled by the list page so new tests appear without pressing Sync now."""
        return {"id": models.latest_id(db())}

    @app.route("/wings")
    def wings():
        """Wings ranked by how many failures/replacements they have had."""
        minimum = max(request.args.get("min", 2, type=int), 1)  # not a number: 2; below 1: 1
        page = max(request.args.get("page", 1, type=int), 1)
        found = [w for w in episodes.summarize_wings(models.all_test_stubs(db()), live["gap_hours"])
                 if w["count"] >= minimum]
        found.sort(key=lambda w: (w["count"], w["last"]), reverse=True)
        has_more = len(found) > page * PAGE_SIZE
        found = found[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
        last_rows = models.tests_by_ids(db(), [w["last_id"] for w in found])
        return render_template("wings.html", wings=found, last_rows=last_rows, minimum=minimum,
                               page=page, has_more=has_more)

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
        return redirect(url_for("index"))

    def can_save():
        """Only the computer running the app may change settings (there is no login), and only
        from this app's own pages, so another website cannot post a change."""
        if request.remote_addr not in ("127.0.0.1", "::1"):
            return False
        origin = request.headers.get("Origin") or request.headers.get("Referer")
        return not origin or urlparse(origin).netloc == request.host

    def render_settings(text, error=None, status=200):
        return render_template("settings.html", text=text, error=error, rules=live["warnings"],
                               path=settings_file, exists=settings_file.exists(),
                               editable=request.remote_addr in ("127.0.0.1", "::1")), status

    @app.route("/settings")
    def settings():
        """The rules in force, and config.json to edit (jig passwords hidden)."""
        return render_settings(config_file.editable_text(settings_file))

    @app.post("/settings")
    def save_settings():
        if not can_save():
            abort(403)
        text = request.form.get("config", "")
        try:
            new = config_file.save_text(settings_file, text)
        except ValueError as e:
            return render_settings(text, error=str(e), status=400)
        for key in LIVE_KEYS:
            cfg[key] = new[key]
        live["warnings"], live["gap_hours"] = new["warnings"], new["failure_gap_hours"]
        g.pop("analyses", None)
        flash("Settings saved. Warnings, PASS/FAIL and failure grouping use them now.", "success")
        changed = [k for k in RESTART_KEYS if new.get(k) != cfg.get(k)]
        if changed:
            flash("Restart the app to apply the change to: " + ", ".join(changed) + ".", "warning")
        return redirect(url_for("settings"))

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
    try:
        application = create_app()
    except Exception:
        logging.exception("SmartWing failed to start")
        raise
    cfg = application.config["SW"]
    if not cfg["jigs"]:
        logging.warning("No jigs configured (config.json missing?). Showing stored data only.")
    application.run(host=cfg["host"], port=cfg["port"], debug=False, threaded=True)
