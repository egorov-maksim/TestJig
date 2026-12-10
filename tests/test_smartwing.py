from markupsafe import escape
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


def test_badges_follow_config_and_can_be_hidden(cfg):
    cfg["pass_requires"] = ["calibration_approved"]
    html = client(cfg).get("/").get_data(as_text=True)
    assert "FAIL" not in html or "badge text-bg-danger" in html
    cfg["pass_requires"] = []
    html = client(cfg).get("/").get_data(as_text=True)
    assert "PASS" not in html and "FAIL" not in html


def test_bad_pass_requires_is_rejected(tmp_path):
    import json, pytest
    from config import load_config
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"pass_requires": ["nonsense"]}))
    with pytest.raises(ValueError):
        load_config(p)


# ---- web ------------------------------------------------------------------

def client(cfg):
    sync.sync_all(cfg)
    return create_app(cfg, start_scheduler=False).test_client()


def test_home_is_one_newest_first_list_across_jigs(cfg):
    html = client(cfg).get("/").get_data(as_text=True)
    assert html.index("W26738") < html.index("W40498") < html.index("W34505")
    assert "W99999" in html and "Jig 1" in html and "Jig 2" in html


def test_search_by_full_or_partial_serial_over_all_history(cfg):
    c = client(cfg)
    for q in ("W28378", "28378", "w28378"):
        html = c.get("/", query_string={"q": q}).get_data(as_text=True)
        assert html.count("/test/") == 3, q
    assert "No tests found" in c.get("/", query_string={"q": "nope"}).get_data(as_text=True)


def test_search_treats_wildcards_literally(cfg):
    assert "No tests found" in client(cfg).get("/", query_string={"q": "%"}).get_data(as_text=True)


def test_detail_page_has_copy_button_report_and_history(cfg):
    c = client(cfg)
    conn = models.connect(cfg["database"])
    tid = conn.execute("SELECT id FROM tests WHERE serial_no='W28378' ORDER BY test_timestamp LIMIT 1").fetchone()[0]
    html = c.get(f"/test/{tid}").get_data(as_text=True)
    assert "COPY FOR IFS" in html and "History for W28378" in html and "Copy full report" not in html
    assert html.count("/test/") >= 3
    assert c.get("/test/99999").status_code == 404


def test_sync_now_button(cfg):
    c = create_app(cfg, start_scheduler=False).test_client()
    r = c.post("/sync", headers={"Referer": "/wings"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/")   # always back to the main list
    r = c.post("/sync", follow_redirects=True)
    assert r.status_code == 200 and "Sync finished" in r.get_data(as_text=True)
    assert count(cfg) == 22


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


# ---- warnings in the pages -----------------------------------------------------

import re  # noqa: E402

from config import resolve_warnings  # noqa: E402

MAC_MSG = "PCB changed since the previous test of this wing (new MAC address)."


def _id(cfg, serial, ts):
    conn = models.connect(cfg["database"])
    return conn.execute("SELECT id FROM tests WHERE serial_no=? AND test_timestamp=?", (serial, ts)).fetchone()[0]


def test_detail_shows_warning_box(cfg):
    c = client(cfg)
    html = c.get(f"/test/{_id(cfg, 'W26738', '2026-12-04T22:35:46')}").get_data(as_text=True)
    assert "warning-box" in html and MAC_MSG in html and "Confirm the correct serial number" in html
    clean = c.get(f"/test/{_id(cfg, 'W34222', '2026-12-04T00:52:10')}").get_data(as_text=True)
    assert "warning-box" not in clean


def test_detail_shows_voltage_warnings_and_keeps_badge(cfg):
    c = client(cfg)
    html = c.get(f"/test/{_id(cfg, 'W40498', '2026-12-04T13:01:59')}").get_data(as_text=True)
    assert "Low battery voltage (13.5 V)." in html and "Low return voltage (11.51 V)." in html
    assert "PASS" in html  # warnings do not change PASS/FAIL


def test_list_and_history_show_marker_with_message(cfg):
    c = client(cfg)
    index = c.get("/").get_data(as_text=True)
    assert 'class="warn-marker warn-red"' in index and "Low battery voltage (13.5 V)." in index
    detail = c.get(f"/test/{_id(cfg, 'W22496', '2026-12-02T07:23:15')}").get_data(as_text=True)
    assert detail.count("warn-marker") >= 1  # history panel marks the test whose MAC changed


def test_warnings_are_not_in_ifs_text(cfg):
    c = client(cfg)
    html = c.get(f"/test/{_id(cfg, 'W40498', '2026-12-04T13:01:59')}").get_data(as_text=True)
    ifs = re.search(r'<pre id="ifs-report"[^>]*>(.*?)</pre>', html, re.S).group(1)
    assert "Low battery" not in ifs and "Confirm" not in ifs and "Humidity" in ifs  # the parameter, not the warning


def test_limits_follow_config(cfg):
    tid = lambda: _id(cfg, "W10941", "2026-12-03T10:25:36")  # humidity 66
    assert "Humidity 66%" in client(cfg).get(f"/test/{tid()}").get_data(as_text=True)
    cfg["warnings"] = resolve_warnings({"humidity_above": 70, "return_voltage": None})
    html = client(cfg).get(f"/test/{tid()}").get_data(as_text=True)
    assert "Humidity 66%" not in html and "Low return voltage" not in html


# ---- failure/replacement warnings on the pages ------------------------------

def _add(cfg, serial, ts, bat=16.4, ret=16.4, ip="10.31.146.130"):
    conn = models.init_db(cfg["database"])
    rec = _rec(serial, ts, "0005BE0001000001", ip=ip)
    rec.update(battery_voltage=bat, return_voltage=ret, firmware_version="1.05.06", humidity=40)
    models.insert_test(conn, rec)
    conn.commit()
    return conn.execute("SELECT id FROM tests WHERE serial_no=? AND test_timestamp=? AND source_ip=?",
                        (serial, ts, ip)).fetchone()[0]


def _box(html):
    """Text of the warning box on a detail page ('' when there is none)."""
    m = re.search(r'class="warning-box.*?<div class="row g-3">', html, re.S)
    return m.group(0) if m else ""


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


def test_detail_shows_frequent_warning(cfg):
    sync.sync_all(cfg)
    first = _add(cfg, "WFREQ", "2026-11-01T10:00:00")
    _add(cfg, "WFREQ", "2026-11-11T10:00:00")
    last = _add(cfg, "WFREQ", "2026-11-21T10:00:00")
    c = create_app(cfg, start_scheduler=False).test_client()
    msg = "This wing has had 3 failures/replacements in the last 90 days."
    assert msg in _box(c.get(f"/test/{last}").get_data(as_text=True))
    assert _box(c.get(f"/test/{first}").get_data(as_text=True)) == ""


def test_detail_shows_same_issue_warning(cfg):
    sync.sync_all(cfg)
    a = _add(cfg, "WSAME", "2026-12-01T10:00:00", bat=13.0)
    b = _add(cfg, "WSAME", "2026-12-10T10:00:00", bat=13.0)
    c = create_app(cfg, start_scheduler=False).test_client()
    box = _box(c.get(f"/test/{b}").get_data(as_text=True))
    assert ("Same issue as before: low battery voltage was also recorded in "
            "failure/replacement #1 (2026-12-01).") in box
    assert "Same issue as before" not in _box(c.get(f"/test/{a}").get_data(as_text=True))


def test_list_marker_includes_new_warnings_and_ifs_text_is_clean(cfg):
    sync.sync_all(cfg)
    for d in ("2026-11-01", "2026-11-11", "2026-11-21"):
        last = _add(cfg, "WFREQ", f"{d}T10:00:00")
    c = create_app(cfg, start_scheduler=False).test_client()
    index = c.get("/", query_string={"q": "WFREQ"}).get_data(as_text=True)
    assert "3 failures/replacements in the last 90 days" in index and "warn-marker" in index
    html = c.get(f"/test/{last}").get_data(as_text=True)
    ifs = re.search(r'<pre id="ifs-report"[^>]*>(.*?)</pre>', html, re.S).group(1)
    assert "failures/replacements" not in ifs


# ---- wing history section ------------------------------------------------------

def test_detail_shows_failure_replacement_history(cfg):
    sync.sync_all(cfg)
    _add(cfg, "WHIST", "2026-12-01T10:00:00", bat=13.0)
    _add(cfg, "WHIST", "2026-12-01T10:20:00")
    last = _add(cfg, "WHIST", "2026-12-15T09:00:00")
    c = create_app(cfg, start_scheduler=False).test_client()
    html = c.get(f"/test/{last}").get_data(as_text=True)
    assert "2 failures/replacements in 14 days, every ~14 days on average" in html
    assert "<svg" in html and 'class="voltage-chart"' in html
    assert html.index("#2") < html.index("#1")                  # newest first
    assert re.search(r"<tr[^>]*active-test", html)               # current one highlighted
    lowered = html.lower()
    assert "visit" not in lowered and "returned" not in lowered


def test_detail_hides_history_for_single_test(cfg):
    sync.sync_all(cfg)
    tid = _add(cfg, "WONCE", "2026-12-01T10:00:00")
    html = create_app(cfg, start_scheduler=False).test_client().get(f"/test/{tid}").get_data(as_text=True)
    assert "voltage-chart" not in html and "failure-table" not in html


def test_one_failure_with_retests_says_so(cfg):
    sync.sync_all(cfg)
    _add(cfg, "WRETEST", "2026-12-01T10:00:00")
    tid = _add(cfg, "WRETEST", "2026-12-01T10:30:00")
    html = create_app(cfg, start_scheduler=False).test_client().get(f"/test/{tid}").get_data(as_text=True)
    assert "1 failure/replacement (2 tests)" in html and "voltage-chart" in html


# ---- Repeat wings page -----------------------------------------------------------

def _wing_setup(cfg):
    sync.sync_all(cfg)
    for d in ("2026-12-01", "2026-12-10", "2026-12-20"):
        a_last = _add(cfg, "WAAA", f"{d}T10:00:00")
    for d in ("2026-12-10", "2026-12-12"):
        _add(cfg, "WBBB", f"{d}T10:00:00")
    _add(cfg, "WCCC", "2026-12-12T10:00:00")
    return a_last, create_app(cfg, start_scheduler=False).test_client()


def test_wings_page_ranks_by_count(cfg):
    a_last, c = _wing_setup(cfg)
    html = c.get("/wings").get_data(as_text=True)
    assert html.index("WAAA") < html.index("WBBB") < html.index("W26738")   # 3, then 2 (newest first)
    assert "WCCC" not in html and "W34222" not in html                     # a single failure/replacement is not listed
    assert f'href="/test/{a_last}"' in html                                 # links to the wing's last test
    assert "every ~10 days" in html or "~10 days" in html
    lowered = html.lower()
    assert "visit" not in lowered and "returned" not in lowered


def test_wings_min_param(cfg):
    _a, c = _wing_setup(cfg)
    three = c.get("/wings?min=3").get_data(as_text=True)
    assert "WAAA" in three and "WBBB" not in three
    for bad in ("abc", "0", "-4", ""):
        assert "WBBB" in c.get(f"/wings?min={bad}").get_data(as_text=True), bad


def test_wings_empty_state_and_nav_link(cfg):
    _a, c = _wing_setup(cfg)
    assert "No wings with 50 or more failures/replacements" in c.get("/wings?min=50").get_data(as_text=True)
    home = c.get("/").get_data(as_text=True)
    assert 'href="/wings"' in home and "List of frequently repaired or tested wings" in home
    assert "Repeat wings" not in home


def test_main_list_links_and_sortable_tables(cfg):
    a_last, c = _wing_setup(cfg)
    home = c.get("/").get_data(as_text=True)
    assert "text-primary" in re.search(r'<a class="navbar-brand[^>]*>', home).group(0)
    assert 'table-hover align-middle sortable' in home
    for url in (f"/test/{a_last}", "/wings"):
        html = c.get(url).get_data(as_text=True)
        assert "Go to main list" in html and "sortable" in html, url


def test_history_is_a_collapsed_panel_below_the_report(cfg):
    sync.sync_all(cfg)
    _add(cfg, "WLAYOUT", "2026-12-01T10:00:00")
    tid = _add(cfg, "WLAYOUT", "2026-12-15T10:00:00")
    html = create_app(cfg, start_scheduler=False).test_client().get(f"/test/{tid}").get_data(as_text=True)
    assert html.index('id="ifs-report"') < html.index("history-card")        # report first, history last
    tag = re.search(r"<details[^>]*history-card[^>]*>", html).group(0)
    assert " open" not in tag                                                  # collapsed by default
    summary = re.search(r"<summary.*?</summary>", html, re.S).group(0)
    assert "2 failures/replacements" in summary                                # headline visible when collapsed


# ---- deferred review items (pages) ------------------------------------------------

def _page(cfg, tid):
    return create_app(cfg, start_scheduler=False).test_client().get(f"/test/{tid}").get_data(as_text=True)


def test_day_wording_singular_and_same_day(cfg):
    sync.sync_all(cfg)
    _add(cfg, "WSD", "2026-12-01T00:00:00")
    sd = _add(cfg, "WSD", "2026-12-01T12:30:00")
    html = _page(cfg, sd)
    assert "2 failures/replacements on the same day" in html and "same day" in html.split("failure-table")[1]
    assert "0 days" not in html and "every ~0" not in html
    _add(cfg, "WONE", "2026-12-01T10:00:00")
    one = _add(cfg, "WONE", "2026-12-02T10:00:00")
    html = _page(cfg, one)
    assert "in 1 day, every ~1 day on average" in html and "1 days" not in html


def test_unreadable_timestamps_show_clean_summary(cfg):
    sync.sync_all(cfg)
    _add(cfg, "WBAD", "garbage-1")
    bad = _add(cfg, "WBAD", "garbage-2")
    html = _page(cfg, bad)
    assert "2 failures/replacements" in html
    assert "None" not in html and "in 0 days" not in html


def test_marker_order_and_no_duplicate_header_marker(cfg):
    sync.sync_all(cfg)
    tid = _id(cfg, "W26738", "2026-12-04T22:35:46")
    html = _page(cfg, tid)
    assert "warn-marker" not in html.split('class="row g-3"')[0]            # header: only the box, no extra sign
    panel = html.split("History for")[1]
    assert re.search(r'badge text-bg-[a-z]+">(PASS|FAIL)</span>\s*<span class="warn-marker', panel)  # badge, then sign


def test_wings_paging_and_min_zero(cfg):
    sync.sync_all(cfg)
    for i in range(105):
        _add(cfg, f"WPG{i:03d}", "2026-12-01T10:00:00")
        _add(cfg, f"WPG{i:03d}", "2026-12-05T10:00:00")
    _add(cfg, "WSINGLE", "2026-12-01T10:00:00")
    c = create_app(cfg, start_scheduler=False).test_client()
    p1 = c.get("/wings").get_data(as_text=True)
    p2 = c.get("/wings?page=2").get_data(as_text=True)
    assert p1.count('class="fw-semibold"') == 100 and "Next →" in p1 and "Previous" not in p1
    assert "page=2" in p1 and "← Previous" in p2 and "Next →" not in p2
    assert p2.count('class="fw-semibold"') == 6                              # 105 + W26738 = 106 repeat wings
    assert "WSINGLE" not in p1 + p2
    assert "WSINGLE" in c.get("/wings?min=0").get_data(as_text=True) or "WSINGLE" in c.get("/wings?min=0&page=2").get_data(as_text=True)
    assert "WSINGLE" not in c.get("/wings?min=abc").get_data(as_text=True) + c.get("/wings?min=abc&page=2").get_data(as_text=True)


def test_latest_endpoint_changes_when_tests_arrive(cfg):
    import app as appmod, sync
    c = appmod.create_app(cfg, start_scheduler=False).test_client()
    assert c.get("/api/latest").get_json() == {"id": 0}
    assert 'id="live"' in c.get("/").get_data(as_text=True)
    sync.sync_all(cfg)
    assert c.get("/api/latest").get_json()["id"] > 0
    assert 'id="live"' not in c.get("/?page=2").get_data(as_text=True)


# ---- JSON API (used by the React UI in web/) -------------------------------

def test_api_tests_is_the_home_list_as_json(cfg):
    data = client(cfg).get("/api/tests").get_json()
    serials = [t["serial_no"] for t in data["tests"]]
    assert serials.index("W26738") < serials.index("W40498") < serials.index("W34505")
    assert {t["jig"] for t in data["tests"]} == {"Jig 1", "Jig 2"}
    assert data["page"] == 1 and data["has_more"] is False
    assert [j["name"] for j in data["jigs"]] == ["Jig 1", "Jig 2"]
    assert all(j["last_success"] and not j["last_error"] for j in data["jigs"])
    w34505 = next(t for t in data["tests"] if t["serial_no"] == "W34505")
    assert w34505["result"] == "fail"  # environmental = 0
    assert w34505["firmware_version"] == w34505["firmware_version"].strip()


def test_api_tests_search_matches_the_html_search(cfg):
    c = client(cfg)
    for q in ("W28378", "28378", "w28378"):
        tests = c.get("/api/tests", query_string={"q": q}).get_json()["tests"]
        assert len(tests) == 3 and {t["serial_no"] for t in tests} == {"W28378"}, q
    assert c.get("/api/tests", query_string={"q": "%"}).get_json()["tests"] == []


def test_api_tests_result_follows_pass_requires(cfg):
    cfg["pass_requires"] = []
    tests = client(cfg).get("/api/tests").get_json()["tests"]
    assert tests and all(t["result"] is None for t in tests)


def test_api_tests_carries_the_same_warnings_as_the_page(cfg):
    c = client(cfg)
    tests = c.get("/api/tests").get_json()["tests"]
    warned = [t for t in tests if t["warnings"]]
    assert warned
    for t in warned:
        html = c.get(f"/test/{t['id']}").get_data(as_text=True)
        for w in t["warnings"]:
            assert w["level"] in ("red", "amber")
            assert str(escape(w["message"])) in html


def test_api_sync_reports_new_tests(cfg):
    c = create_app(cfg, start_scheduler=False).test_client()
    first = c.post("/api/sync").get_json()
    assert first["new_tests"] > 0 and first["errors"] == {}
    assert c.post("/api/sync").get_json()["new_tests"] == 0


def _first_id(cfg, serial):
    conn = models.connect(cfg["database"])
    return conn.execute("SELECT id FROM tests WHERE serial_no=? ORDER BY test_timestamp LIMIT 1",
                        (serial,)).fetchone()[0]


def test_api_test_detail_matches_the_html_page(cfg):
    c = client(cfg)
    tid = _first_id(cfg, "W28378")
    data = c.get(f"/api/tests/{tid}").get_json()
    html = c.get(f"/test/{tid}").get_data(as_text=True)
    assert data["test"]["id"] == tid and data["test"]["serial_no"] == "W28378"
    assert str(escape(data["ifs_report"])) in html
    assert len(data["fields"]) == len(data["ifs_report"].splitlines())
    assert ["SerialNo", "W28378"] in data["fields"]
    assert [h["id"] for h in data["history"]].count(tid) == 1
    assert len(data["history"]) == 3
    stamps = [h["test_timestamp"] for h in data["history"]]
    assert stamps == sorted(stamps, reverse=True)  # newest first, as on the page
    for w in data["test"]["warnings"]:
        assert str(escape(w["message"])) in html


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
    assert set(an["limits"]) == {"battery_voltage", "return_voltage"}
    low = [p for p in an["points"] if p["return_level"]]
    assert low and all(p["return_level"] in ("red", "amber") for p in low)


def test_api_test_detail_single_test_has_no_analysis(cfg):
    c = client(cfg)
    data = c.get(f"/api/tests/{_first_id(cfg, 'W99999')}").get_json()
    assert len(data["history"]) == 1 and data["analysis"] is None


def test_api_test_detail_404(cfg):
    r = client(cfg).get("/api/tests/99999")
    assert r.status_code == 404 and "error" in r.get_json()


def test_api_wings_matches_the_html_page(cfg):
    a_last, c = _wing_setup(cfg)
    data = c.get("/api/wings").get_json()
    assert data["min"] == 2 and data["page"] == 1 and data["has_more"] is False
    assert data["gap_hours"] == 12
    serials = [w["serial_no"] for w in data["wings"]]
    assert serials[:3] == ["WAAA", "WBBB", "W26738"]                        # same order as /wings
    assert "WCCC" not in serials
    waaa = data["wings"][0]
    assert waaa["count"] == 3 and waaa["last_id"] == a_last
    assert waaa["last_result"] in ("pass", "fail", None)
    assert round(waaa["avg_interval_days"]) == 10
    html = c.get("/wings").get_data(as_text=True)
    for w in data["wings"]:
        assert f'href="/test/{w["last_id"]}"' in html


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
    c = create_app(cfg, start_scheduler=False).test_client()
    p1 = c.get("/api/wings").get_json()
    p2 = c.get("/api/wings?page=2").get_json()
    assert len(p1["wings"]) == 100 and p1["has_more"] is True
    assert len(p2["wings"]) == 6 and p2["has_more"] is False
