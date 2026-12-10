import models
import report
import sync
from activity_parser import parse_text
from app import create_app
from conftest import FIXTURES

F04 = FIXTURES / "Activity_Test_6_eBird_Wing_2026_12_04.txt"
F02 = FIXTURES / "Activity_Test_6_eBird_Wing_2026_12_02.txt"


def count(cfg, where="1=1"):
    conn = models.connect(cfg["database"])
    n = conn.execute(f"SELECT COUNT(*) FROM tests WHERE {where}").fetchone()[0]
    conn.close()
    return n


# ---- parser ---------------------------------------------------------------

def test_parser_reads_every_record_and_converts_types():
    recs, malformed, complete = parse_text(F04.read_text(), "f.txt", "1.2.3.4")
    assert (len(recs), malformed, complete) == (7, 0, True)
    r = recs[0]
    assert r["serial_no"] == "W34505" and r["test_timestamp"] == "2026-12-04T00:44:16"
    assert r["firmware_version"] == "1.05.06"  # trailing spaces stripped
    assert r["lqi"] == 96 and r["battery_voltage"] == 16.40 and r["temperature"] == 23.0
    assert r["charge_current"] is None  # blank in the source file
    assert r["environmental_approved"] == 0 and r["calibration_approved"] == 1


def test_parser_keeps_repeat_tests_of_same_wing():
    recs, _, _ = parse_text(F04.read_text(), "f.txt", "1.2.3.4")
    assert [r["serial_no"] for r in recs].count("W28378") == 3


def test_parser_flags_half_written_last_line():
    text = F04.read_text().rstrip("\n")
    cut = text[: text.rfind("|", 0, len(text) - 30)]  # chop mid-record, no newline
    recs, malformed, complete = parse_text(cut, "f.txt", "1.2.3.4")
    assert malformed == 1 and complete is False and len(recs) == 6


def test_parser_ignores_garbage():
    assert parse_text("hello\nworld\n", "f.txt", "x") == ([], 2, True)
    assert parse_text("", "f.txt", "x") == ([], 0, True)


# ---- sync -----------------------------------------------------------------

def test_sync_imports_all_history(cfg):
    results = sync.sync_all(cfg)
    assert all(isinstance(v, int) for v in results.values())
    # jig1: 12-02 has 6 tests, 12-03 has 8, 12-04 has 7; jig2 has 1
    assert count(cfg, "source_ip='10.31.146.130'") == 21
    assert count(cfg, "source_ip='10.31.146.132'") == 1


def test_sync_is_idempotent_and_picks_up_appended_records(cfg, jig_dirs):
    sync.sync_all(cfg)
    before = count(cfg)
    sync.sync_all(cfg)
    assert count(cfg) == before
    # a technician tests a wing again; the jig appends a line
    a, _ = jig_dirs
    f = a / F04.name
    last = F04.read_text().splitlines()[-1]
    f.write_text(f.read_text() + last.replace("22:35:46", "23:10:00") + "\n")
    sync.sync_all(cfg)
    assert count(cfg) == before + 1
    assert count(cfg, "serial_no='W26738' AND source_ip='10.31.146.130'") == 3


def test_same_filename_on_both_jigs_does_not_collide(cfg):
    sync.sync_all(cfg)
    conn = models.connect(cfg["database"])
    rows = conn.execute(
        "SELECT source_ip, COUNT(*) n FROM tests WHERE source_file=? GROUP BY source_ip",
        (F04.name,),
    ).fetchall()
    assert {r["source_ip"]: r["n"] for r in rows} == {"10.31.146.130": 7, "10.31.146.132": 1}


def test_repeat_tests_all_stored_and_dedupe_key_is_ip_serial_timestamp(cfg):
    sync.sync_all(cfg)
    assert count(cfg, "serial_no='W28378'") == 3
    conn = models.connect(cfg["database"])
    rec, _, _ = parse_text(F04.read_text(), "other_name.txt", "10.31.146.130")
    assert models.insert_test(conn, rec[0]) is False  # same ip+serial+time, different filename
    rec[0]["source_ip"] = "10.31.146.132"
    assert models.insert_test(conn, rec[0]) is True    # same wing/time on the other jig is distinct


def test_one_unreachable_jig_does_not_block_the_other(cfg, jig_dirs):
    cfg["jigs"][0]["local_dir"] = "/nonexistent/path"
    results = sync.sync_all(cfg)
    assert isinstance(results["10.31.146.130"], str) and results["10.31.146.130"].startswith("error")
    assert results["10.31.146.132"] == 1
    conn = models.connect(cfg["database"])
    st = models.get_sync_status(conn)
    assert st["10.31.146.130"]["last_error"] and not st["10.31.146.132"]["last_error"]


# ---- report ---------------------------------------------------------------

def test_ifs_report_has_all_parameters_and_no_blank_lines(cfg):
    sync.sync_all(cfg)
    conn = models.connect(cfg["database"])
    row = conn.execute("SELECT * FROM tests WHERE serial_no='W34222' AND test_timestamp='2026-12-04T00:52:10'").fetchone()
    text = report.ifs_report(row)
    assert text.startswith("Product                         : eBird Wing\nSerialNo                        : W34222\n")
    assert "\n\n" not in text and not text.endswith("\n")
    for label in ("MAC Address", "Firmware version", "offsets at 15 [deg]", "Charge current [mA]",
                  "Return voltage", "Environmental Sensors Approved", "CompilerInfo",
                  "Test system - Hardware version"):
        assert f"\n{label.ljust(32)}: " in text, label
    assert "Free" not in text
    assert all(l[32] == ":" for l in text.splitlines())  # one parameter per line, labels 32 wide
    assert "Battery voltage                 : 16.12" in text


def test_ifs_report_keeps_blank_parameters(cfg):
    sync.sync_all(cfg)
    conn = models.connect(cfg["database"])
    row = conn.execute("SELECT * FROM tests WHERE serial_no='W34505'").fetchone()
    lines = report.ifs_report(row).splitlines()
    assert "Charge current [mA]             :" in lines  # blank in this record, still listed
    assert "User name                       :" in lines
    assert len(lines) == 31  # 37 columns minus 6 unnamed "Free" columns


def test_pass_fail_from_approvals(cfg):
    sync.sync_all(cfg)
    conn = models.connect(cfg["database"])
    get = lambda s, t: conn.execute("SELECT * FROM tests WHERE serial_no=? AND test_timestamp=?", (s, t)).fetchone()
    assert report.is_pass(get("W34222", "2026-12-04T00:52:10")) is True
    assert report.is_pass(get("W34505", "2026-12-04T00:44:16")) is False  # environmental = 0
    assert report.is_pass(get("W26738", "2026-12-03T16:16:24")) is False  # power = 0


def test_pass_rule_is_configurable(cfg):
    sync.sync_all(cfg)
    conn = models.connect(cfg["database"])
    row = conn.execute("SELECT * FROM tests WHERE serial_no='W34505'").fetchone()  # environmental = 0
    assert report.is_pass(row) is False
    assert report.is_pass(row, ["communication_approved", "calibration_approved", "power_approved"]) is True
    assert report.is_pass(row, []) is None



def test_results_follow_config_and_can_be_hidden(cfg):
    cfg["pass_requires"] = ["calibration_approved"]
    tests = client(cfg).get("/api/tests").get_json()["tests"]
    assert {t["result"] for t in tests} <= {"pass", "fail"}
    cfg["pass_requires"] = []
    tests = client(cfg).get("/api/tests").get_json()["tests"]
    assert tests and all(t["result"] is None for t in tests)


def test_bad_pass_requires_is_rejected(tmp_path):
    import json, pytest
    from config import load_config
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"pass_requires": ["nonsense"]}))
    with pytest.raises(ValueError):
        load_config(p)


# ---- the app: one React UI served by Flask ----------------------------------------

def client(cfg):
    sync.sync_all(cfg)
    return create_app(cfg, start_scheduler=False).test_client()


def test_pages_serve_the_react_app(cfg, monkeypatch, tmp_path):
    import app as appmod
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<!doctype html><div id="root"></div>')
    (dist / "assets" / "main.js").write_text("console.log(1)")
    monkeypatch.setattr(appmod, "DIST_DIR", dist)
    c = client(cfg)
    for url in ("/", "/wings", "/wings?min=3", "/test/1", "/settings"):
        r = c.get(url)
        assert r.status_code == 200 and 'id="root"' in r.get_data(as_text=True), url
        assert r.headers["Cache-Control"] == "no-cache", url
    asset = c.get("/assets/main.js")
    assert asset.status_code == 200 and "max-age" in asset.headers["Cache-Control"]
    assert c.get("/nope").status_code == 404
    r = c.get("/api/nope")
    assert r.status_code == 404 and r.get_json() == {"error": "Not found."}


def test_missing_build_says_how_to_build(cfg, monkeypatch, tmp_path):
    import app as appmod
    monkeypatch.setattr(appmod, "DIST_DIR", tmp_path / "missing")
    r = client(cfg).get("/")
    assert r.status_code == 503 and "npm run build" in r.get_data(as_text=True)


def test_old_server_pages_are_gone(cfg):
    c = client(cfg)
    assert c.post("/sync").status_code in (404, 405)
    assert c.post("/settings", data={"config": "{}"}).status_code in (404, 405)


def test_health(cfg):
    assert client(cfg).get("/api/health").get_json() == {"ok": True}


def test_search_by_full_or_partial_serial_over_all_history(cfg):
    c = client(cfg)
    for q in ("W28378", "28378", "w28378"):
        tests = c.get("/api/tests", query_string={"q": q}).get_json()["tests"]
        assert len(tests) == 3 and {t["serial_no"] for t in tests} == {"W28378"}, q
    for q in ("nope", "%"):
        assert c.get("/api/tests", query_string={"q": q}).get_json()["tests"] == [], q


def test_latest_endpoint_changes_when_tests_arrive(cfg):
    c = create_app(cfg, start_scheduler=False).test_client()
    assert c.get("/api/latest").get_json() == {"id": 0}
    sync.sync_all(cfg)
    assert c.get("/api/latest").get_json()["id"] > 0


# ---- previous MAC (used by the MAC-changed warning) ----------------------------

def _rec(serial, ts, mac, ip="10.31.146.130"):
    return {"source_ip": ip, "source_file": "x.txt", "serial_no": serial,
            "test_timestamp": ts, "mac_address": mac}


def test_prev_mac_across_tests(cfg):
    sync.sync_all(cfg)
    conn = models.connect(cfg["database"])
    newest, middle, first = models.history(conn, "W22496")
    assert first["prev_mac"] is None                      # first test of the wing
    assert middle["prev_mac"] == "0005BE0001003D3D"
    assert newest["prev_mac"] == "0005BE0001003D3D"       # previous test's MAC, not the wing's first
    assert newest["mac_address"] == "0005BE0001004D51"
    assert models.get_test(conn, newest["id"])["prev_mac"] == "0005BE0001003D3D"
    listed = {r["id"]: r for r in models.list_tests(conn, "W22496")[0]}
    assert listed[newest["id"]]["prev_mac"] == "0005BE0001003D3D"


def test_prev_mac_looks_across_jigs(cfg):
    sync.sync_all(cfg)
    conn = models.connect(cfg["database"])
    models.insert_test(conn, _rec("W22496", "2026-12-02T07:10:00", "0005BE000100AAAA", ip="10.31.146.132"))
    conn.commit()
    rows = {r["test_timestamp"]: r for r in models.history(conn, "W22496")}
    assert rows["2026-12-02T07:10:00"]["prev_mac"] == "0005BE0001003D3D"
    assert rows["2026-12-02T07:23:15"]["prev_mac"] == "0005BE000100AAAA"


def test_prev_mac_same_timestamp_uses_insert_order(cfg):
    conn = models.init_db(cfg["database"])
    models.insert_test(conn, _rec("WTIE", "2026-12-05T10:00:00", "M1", ip="1.1.1.1"))
    models.insert_test(conn, _rec("WTIE", "2026-12-05T10:00:00", "M2", ip="2.2.2.2"))
    conn.commit()
    second, first = models.history(conn, "WTIE")
    assert first["prev_mac"] is None and second["prev_mac"] == "M1"


def test_prev_mac_skips_blank_macs(cfg):
    conn = models.init_db(cfg["database"])
    models.insert_test(conn, _rec("WBLANK", "2026-12-05T10:00:00", "M1"))
    models.insert_test(conn, _rec("WBLANK", "2026-12-05T11:00:00", None))
    models.insert_test(conn, _rec("WBLANK", "2026-12-05T12:00:00", "M2"))
    conn.commit()
    rows = {r["test_timestamp"][11:13]: r for r in models.history(conn, "WBLANK")}
    assert rows["12"]["prev_mac"] == "M1"   # the blank-MAC test in between is ignored
    assert rows["11"]["prev_mac"] == "M1"


# ---- warnings -------------------------------------------------------------------

from config import resolve_warnings  # noqa: E402

MAC_MSG = "PCB changed since the previous test of this wing (new MAC address)."


def _id(cfg, serial, ts):
    conn = models.connect(cfg["database"])
    return conn.execute("SELECT id FROM tests WHERE serial_no=? AND test_timestamp=?", (serial, ts)).fetchone()[0]


def _detail(c, tid):
    return c.get(f"/api/tests/{tid}").get_json()


def _messages(c, tid):
    return [w["message"] for w in _detail(c, tid)["test"]["warnings"]]


def test_detail_has_warnings(cfg):
    c = client(cfg)
    msgs = _messages(c, _id(cfg, "W26738", "2026-12-04T22:35:46"))
    assert any(MAC_MSG in m and "Confirm the correct serial number" in m for m in msgs)
    assert _messages(c, _id(cfg, "W34222", "2026-12-04T00:52:10")) == []


def test_voltage_warnings_keep_pass(cfg):
    c = client(cfg)
    data = _detail(c, _id(cfg, "W40498", "2026-12-04T13:01:59"))
    msgs = [w["message"] for w in data["test"]["warnings"]]
    assert "Low battery voltage (13.5 V)." in msgs and "Low return voltage (11.51 V)." in msgs
    assert data["test"]["result"] == "pass"  # warnings do not change PASS/FAIL


def test_list_and_history_carry_warnings(cfg):
    c = client(cfg)
    listed = c.get("/api/tests").get_json()["tests"]
    assert any(w["level"] == "red" and w["message"] == "Low battery voltage (13.5 V)."
               for t in listed for w in t["warnings"])
    history = _detail(c, _id(cfg, "W22496", "2026-12-02T07:23:15"))["history"]
    assert any(h["warnings"] for h in history)  # the test whose MAC changed


def test_warnings_are_not_in_ifs_text(cfg):
    c = client(cfg)
    ifs = _detail(c, _id(cfg, "W40498", "2026-12-04T13:01:59"))["ifs_report"]
    assert "Low battery" not in ifs and "Confirm" not in ifs and "Humidity" in ifs


def test_limits_follow_config(cfg):
    tid = lambda: _id(cfg, "W10941", "2026-12-03T10:25:36")  # humidity 66
    assert any("Humidity 66%" in m for m in _messages(client(cfg), tid()))
    cfg["warnings"] = resolve_warnings({"humidity_above": 70, "return_voltage": None})
    msgs = _messages(client(cfg), tid())
    assert not any("Humidity 66%" in m or "Low return voltage" in m for m in msgs)


# ---- failure/replacement warnings and history --------------------------------------

def _add(cfg, serial, ts, bat=16.4, ret=16.4, ip="10.31.146.130"):
    conn = models.init_db(cfg["database"])
    rec = _rec(serial, ts, "0005BE0001000001", ip=ip)
    rec.update(battery_voltage=bat, return_voltage=ret, firmware_version="1.05.06", humidity=40)
    models.insert_test(conn, rec)
    conn.commit()
    return conn.execute("SELECT id FROM tests WHERE serial_no=? AND test_timestamp=? AND source_ip=?",
                        (serial, ts, ip)).fetchone()[0]


def _app(cfg):
    return create_app(cfg, start_scheduler=False).test_client()


def test_tests_for_serials_groups_and_orders(cfg):
    sync.sync_all(cfg)
    conn = models.connect(cfg["database"])
    got = models.tests_for_serials(conn, ["W28378", "W22496", "NOPE"])
    assert set(got) == {"W28378", "W22496"}
    assert [r["test_timestamp"][11:16] for r in got["W28378"]] == ["04:39", "04:42", "07:02"]
    assert len(got["W22496"]) == 3
    assert models.tests_for_serials(conn, []) == {}
    stubs = models.all_test_stubs(conn)
    assert len(stubs) == 22 and set(stubs[0].keys()) == {"id", "serial_no", "test_timestamp"}


def test_frequent_warning(cfg):
    sync.sync_all(cfg)
    first = _add(cfg, "WFREQ", "2026-11-01T10:00:00")
    _add(cfg, "WFREQ", "2026-11-11T10:00:00")
    last = _add(cfg, "WFREQ", "2026-11-21T10:00:00")
    c = _app(cfg)
    msg = "This wing has had 3 failures/replacements in the last 90 days."
    assert any(msg in m for m in _messages(c, last))
    assert _messages(c, first) == []
    listed = c.get("/api/tests", query_string={"q": "WFREQ"}).get_json()["tests"]
    assert any(msg in w["message"] for t in listed for w in t["warnings"])
    assert "failures/replacements" not in _detail(c, last)["ifs_report"]


def test_same_issue_warning(cfg):
    sync.sync_all(cfg)
    a = _add(cfg, "WSAME", "2026-12-01T10:00:00", bat=13.0)
    b = _add(cfg, "WSAME", "2026-12-10T10:00:00", bat=13.0)
    c = _app(cfg)
    assert ("Same issue as before: low battery voltage was also recorded in "
            "failure/replacement #1 (2026-12-01).") in _messages(c, b)
    assert not any("Same issue as before" in m for m in _messages(c, a))


def test_failure_replacement_history(cfg):
    sync.sync_all(cfg)
    _add(cfg, "WHIST", "2026-12-01T10:00:00", bat=13.0)
    _add(cfg, "WHIST", "2026-12-01T10:20:00")
    last = _add(cfg, "WHIST", "2026-12-15T09:00:00")
    an = _detail(_app(cfg), last)["analysis"]
    assert an["count"] == 2 and an["span_days"] == 14 and round(an["avg_interval_days"]) == 14
    assert [e["test_count"] for e in an["episodes"]] == [2, 1]
    assert [e["includes_current"] for e in an["episodes"]] == [False, True]
    assert an["episodes"][0]["issues"] == ["battery_voltage"]
    assert len(an["points"]) == 3


def test_single_test_has_no_history(cfg):
    sync.sync_all(cfg)
    tid = _add(cfg, "WONCE", "2026-12-01T10:00:00")
    assert _detail(_app(cfg), tid)["analysis"] is None


def test_one_failure_with_retests(cfg):
    sync.sync_all(cfg)
    _add(cfg, "WRETEST", "2026-12-01T10:00:00")
    tid = _add(cfg, "WRETEST", "2026-12-01T10:30:00")
    an = _detail(_app(cfg), tid)["analysis"]
    assert an["count"] == 1 and an["episodes"][0]["test_count"] == 2


def test_unreadable_timestamps_give_clean_numbers(cfg):
    sync.sync_all(cfg)
    _add(cfg, "WBAD", "garbage-1")
    bad = _add(cfg, "WBAD", "garbage-2")
    an = _detail(_app(cfg), bad)["analysis"]
    assert an["count"] == 2 and an["span_days"] in (None, 0)


# ---- frequently repaired or tested wings -------------------------------------------

def _wing_setup(cfg):
    sync.sync_all(cfg)
    for d in ("2026-12-01", "2026-12-10", "2026-12-20"):
        a_last = _add(cfg, "WAAA", f"{d}T10:00:00")
    for d in ("2026-12-10", "2026-12-12"):
        _add(cfg, "WBBB", f"{d}T10:00:00")
    _add(cfg, "WCCC", "2026-12-12T10:00:00")
    return a_last, _app(cfg)


# ---- JSON API -----------------------------------------------------------------

def test_api_tests_is_the_home_list_as_json(cfg):
    data = client(cfg).get("/api/tests").get_json()
    serials = [t["serial_no"] for t in data["tests"]]
    assert serials.index("W26738") < serials.index("W40498") < serials.index("W34505")
    assert "W99999" in serials
    assert {t["jig"] for t in data["tests"]} == {"Jig 1", "Jig 2"}
    assert data["page"] == 1 and data["has_more"] is False
    assert [j["name"] for j in data["jigs"]] == ["Jig 1", "Jig 2"]
    assert all(j["last_success"] and not j["last_error"] for j in data["jigs"])
    w34505 = next(t for t in data["tests"] if t["serial_no"] == "W34505")
    assert w34505["result"] == "fail"  # environmental = 0, and this config needs all four approvals
    assert w34505["firmware_version"] == w34505["firmware_version"].strip()


def test_api_tests_result_follows_pass_requires(cfg):
    cfg["pass_requires"] = []
    tests = client(cfg).get("/api/tests").get_json()["tests"]
    assert tests and all(t["result"] is None for t in tests)


def test_api_sync_reports_new_tests(cfg):
    c = create_app(cfg, start_scheduler=False).test_client()
    first = c.post("/api/sync").get_json()
    assert first["new_tests"] > 0 and first["errors"] == {}
    assert c.post("/api/sync").get_json()["new_tests"] == 0


def _first_id(cfg, serial):
    conn = models.connect(cfg["database"])
    return conn.execute("SELECT id FROM tests WHERE serial_no=? ORDER BY test_timestamp LIMIT 1",
                        (serial,)).fetchone()[0]


def test_api_test_detail(cfg):
    c = client(cfg)
    tid = _first_id(cfg, "W28378")
    data = c.get(f"/api/tests/{tid}").get_json()
    assert data["test"]["id"] == tid and data["test"]["serial_no"] == "W28378"
    assert len(data["fields"]) == len(data["ifs_report"].splitlines())
    assert ["SerialNo", "W28378"] in data["fields"]
    assert [h["id"] for h in data["history"]].count(tid) == 1
    assert len(data["history"]) == 3
    stamps = [h["test_timestamp"] for h in data["history"]]
    assert stamps == sorted(stamps, reverse=True)  # newest first


def test_api_test_detail_analysis(cfg):
    # W28378's return voltages are 14.3-14.7 V: under the default 14 V amber limit they are
    # fine, so use the older 15 V limit to see them flagged on the chart.
    from config import resolve_warnings
    cfg["warnings"] = resolve_warnings({"return_voltage": {"amber_below": 15.0}})
    c = client(cfg)
    tid = _first_id(cfg, "W28378")
    an = c.get(f"/api/tests/{tid}").get_json()["analysis"]
    assert an["count"] == len(an["episodes"]) >= 1
    assert [e["number"] for e in an["episodes"]] == list(range(1, an["count"] + 1))
    assert sum(e["test_count"] for e in an["episodes"]) == len(an["points"]) == 3
    assert sum(e["includes_current"] for e in an["episodes"]) == 1
    assert set(an["limits"]) == {"battery_voltage", "return_voltage", "current_draw", "charge_current"}
    low = [p for p in an["points"] if p["return_level"]]
    assert low and all(p["return_level"] in ("red", "amber") for p in low)
    # Currents: draw as a size (the jig writes it negative), charge as written.
    draws = sorted(p["current_draw"] for p in an["points"])
    assert draws == [24, 36, 44]
    assert sorted(p["charge_current"] for p in an["points"] if p["charge_current"] is not None) == [48, 56]
    first = min(an["points"], key=lambda p: p["test_timestamp"])
    assert first["charge_current"] is None and first["charge_current_level"] is None   # not measured
    assert all(p["current_draw_level"] is None for p in an["points"])


def test_current_levels_follow_limits(cfg):
    sync.sync_all(cfg)
    c = _app(cfg)
    an = c.get(f"/api/tests/{_first_id(cfg, 'W26738')}").get_json()["analysis"]
    hot = [p for p in an["points"] if p["current_draw"] == 108]
    assert hot and hot[0]["current_draw_level"] == "red"
    drained = [p for p in an["points"] if p["charge_current"] is not None and p["charge_current"] < 0]
    assert drained and drained[0]["charge_current_level"] == "red"


def test_api_test_detail_single_test_has_no_analysis(cfg):
    c = client(cfg)
    data = c.get(f"/api/tests/{_first_id(cfg, 'W99999')}").get_json()
    assert len(data["history"]) == 1 and data["analysis"] is None


def test_api_test_detail_404(cfg):
    r = client(cfg).get("/api/tests/99999")
    assert r.status_code == 404 and "error" in r.get_json()


def test_api_wings_ranks_by_count(cfg):
    a_last, c = _wing_setup(cfg)
    data = c.get("/api/wings").get_json()
    assert data["min"] == 2 and data["page"] == 1 and data["has_more"] is False
    assert data["gap_hours"] == 12
    serials = [w["serial_no"] for w in data["wings"]]
    assert serials[:3] == ["WAAA", "WBBB", "W26738"]                        # 3, then 2 (newest first)
    assert "WCCC" not in serials and "W34222" not in serials                # one failure/replacement: not listed
    waaa = data["wings"][0]
    assert waaa["count"] == 3 and waaa["last_id"] == a_last
    assert waaa["last_result"] in ("pass", "fail", None)
    assert round(waaa["avg_interval_days"]) == 10


def test_api_wings_min_param(cfg):
    _a, c = _wing_setup(cfg)
    three = c.get("/api/wings?min=3").get_json()
    assert three["min"] == 3 and [w["serial_no"] for w in three["wings"]] == ["WAAA"]
    for bad, expected in (("abc", 2), ("0", 1), ("-4", 1), ("", 2)):
        data = c.get(f"/api/wings?min={bad}").get_json()
        assert data["min"] == expected, bad
        assert "WBBB" in [w["serial_no"] for w in data["wings"]], bad
    assert c.get("/api/wings?min=50").get_json()["wings"] == []


def test_api_wings_paging(cfg):
    sync.sync_all(cfg)
    for i in range(105):
        _add(cfg, f"WPG{i:03d}", "2026-12-01T10:00:00")
        _add(cfg, f"WPG{i:03d}", "2026-12-05T10:00:00")
    _add(cfg, "WSINGLE", "2026-12-01T10:00:00")
    c = create_app(cfg, start_scheduler=False).test_client()
    p1 = c.get("/api/wings").get_json()
    p2 = c.get("/api/wings?page=2").get_json()
    assert len(p1["wings"]) == 100 and p1["has_more"] is True
    assert len(p2["wings"]) == 6 and p2["has_more"] is False

    assert "WSINGLE" not in [w["serial_no"] for w in p1["wings"] + p2["wings"]]
