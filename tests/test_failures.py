import json

import pytest

from config import load_config, resolve_warnings


# ---- Task 1: settings ------------------------------------------------------

def test_failure_defaults(tmp_path):
    w = resolve_warnings(None)
    assert w["frequent_failures"] == {"count": 3, "days": 90}
    assert w["repeat_issue"] is True
    assert load_config(tmp_path / "missing.json")["failure_gap_hours"] == 12


def test_frequent_failures_off_and_partial():
    assert resolve_warnings({"frequent_failures": None})["frequent_failures"] is None
    assert resolve_warnings({"frequent_failures": False})["frequent_failures"] is None
    assert resolve_warnings({"frequent_failures": {"count": 5}})["frequent_failures"] == {"count": 5, "days": 90}
    assert resolve_warnings({"repeat_issue": False})["repeat_issue"] is False
    again = resolve_warnings(resolve_warnings({"frequent_failures": {"days": 30}}))
    assert again["frequent_failures"] == {"count": 3, "days": 30}  # resolving twice is stable


@pytest.mark.parametrize("bad", [
    {"frequent_failures": {"count": 0}},
    {"frequent_failures": {"count": 2.5}},
    {"frequent_failures": {"days": "x"}},
    {"frequent_failures": {"days": -1}},
    {"frequent_failures": {"count": True}},
    {"frequent_failures": {"weeks": 2}},
    {"frequent_failures": 3},
    {"repeat_issue": "yes"},
])
def test_bad_failure_settings_rejected(bad):
    with pytest.raises(ValueError):
        resolve_warnings(bad)


@pytest.mark.parametrize("bad", [0, -1, "12", True, None])
def test_bad_gap_hours_rejected(tmp_path, bad):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"failure_gap_hours": bad}))
    with pytest.raises(ValueError):
        load_config(p)


def test_gap_hours_override(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"failure_gap_hours": 6.5}))
    assert load_config(p)["failure_gap_hours"] == 6.5


# ---- Task 2: grouping into failures/replacements ---------------------------

import random  # noqa: E402

import episodes  # noqa: E402

SET = resolve_warnings(None)


def t(i, ts, bat=16.4, ret=16.4, serial="W1"):
    return dict(id=i, serial_no=serial, test_timestamp=ts, battery_voltage=bat, return_voltage=ret,
                firmware_version="1.05.06", humidity=40, mac_address="AA", prev_mac=None)


def numbers(a):
    return [(e.number, len(e.tests)) for e in a.episodes]


def test_groups_by_gap():
    a = episodes.analyze([t(1, "2026-12-01T10:00:00"), t(2, "2026-12-01T10:30:00"), t(3, "2026-12-01T12:00:00"),
                          t(4, "2026-12-03T10:00:00")], SET, 12)
    assert numbers(a) == [(1, 3), (2, 1)]
    first, second = a.episodes
    assert first.gap_days is None and second.gap_days == 2
    assert (first.start, first.end) == ("2026-12-01T10:00:00", "2026-12-01T12:00:00")
    assert second.last["id"] == 4 and a.count == 2


def test_gap_boundary():
    same = episodes.analyze([t(1, "2026-12-01T00:00:00"), t(2, "2026-12-01T12:00:00")], SET, 12)
    new = episodes.analyze([t(1, "2026-12-01T00:00:00"), t(2, "2026-12-01T12:00:01")], SET, 12)
    assert numbers(same) == [(1, 2)] and numbers(new) == [(1, 1), (2, 1)]


def test_chain_longer_than_gap_stays_one_group():
    rows = [t(1, "2026-12-01T00:00:00"), t(2, "2026-12-01T10:00:00"), t(3, "2026-12-01T20:00:00"),
            t(4, "2026-12-02T06:00:00")]
    assert numbers(episodes.analyze(rows, SET, 12)) == [(1, 4)]


def test_summary_numbers():
    a = episodes.analyze([t(1, "2026-12-01T10:00:00"), t(2, "2026-12-24T10:00:00"), t(3, "2027-01-16T10:00:00")], SET, 12)
    assert (a.count, a.span_days, a.avg_interval_days) == (3, 46, 23)


def test_single_episode_and_single_test():
    one = episodes.analyze([t(1, "2026-12-01T10:00:00")], SET, 12)
    assert (one.count, one.span_days, one.avg_interval_days) == (1, 0, None)
    assert one.context[1] == {"failures_in_window": 1, "repeat_issues": []}
    several = episodes.analyze([t(1, "2026-12-01T10:00:00", bat=13.0), t(2, "2026-12-01T11:00:00", bat=13.0)], SET, 12)
    assert several.count == 1 and several.context[2]["repeat_issues"] == []  # same group, not a repeat
    assert episodes.analyze([], SET, 12).count == 0


def test_issues_and_repeat_context():
    rows = [t(1, "2026-12-01T10:00:00", bat=13.0), t(2, "2026-12-10T10:00:00"),
            t(3, "2026-12-20T10:00:00", bat=14.0, ret=13.0), t(4, "2026-12-20T11:00:00")]
    a = episodes.analyze(rows, SET, 12)
    assert a.episodes[0].issues == frozenset({"battery_voltage"})
    assert a.episodes[1].issues == frozenset()
    assert a.episodes[2].issues == frozenset({"battery_voltage", "return_voltage"})
    assert a.context[1]["repeat_issues"] == [] and a.context[2]["repeat_issues"] == []
    for test_id in (3, 4):  # every test of that group carries it
        assert a.context[test_id]["repeat_issues"] == [("battery_voltage", 1, "2026-12-01")]
    rows.append(t(5, "2027-01-05T10:00:00", bat=13.2))
    assert episodes.analyze(rows, SET, 12).context[5]["repeat_issues"] == [("battery_voltage", 3, "2026-12-20")]


def test_frequent_window():
    rows = [t(1, "2026-10-01T10:00:00"), t(2, "2026-10-11T10:00:00"), t(3, "2026-12-20T10:00:00")]
    assert episodes.analyze(rows, SET, 12).context[3]["failures_in_window"] == 3        # 90 days
    s75 = resolve_warnings({"frequent_failures": {"days": 75}})
    assert episodes.analyze(rows, s75, 12).context[3]["failures_in_window"] == 2
    s30 = resolve_warnings({"frequent_failures": {"days": 30}})
    assert episodes.analyze(rows, s30, 12).context[3]["failures_in_window"] == 1
    assert episodes.analyze(rows, resolve_warnings({"frequent_failures": None}), 12).context[3]["failures_in_window"] >= 1


def test_order_independent_and_ties_by_id():
    rows = [t(i, f"2026-12-{d:02d}T10:00:00") for i, d in enumerate([1, 1, 5, 9, 9, 20], start=1)]
    shuffled = rows[:]
    random.Random(7).shuffle(shuffled)
    assert episodes.analyze(rows, SET, 12) == episodes.analyze(shuffled, SET, 12)
    a = episodes.analyze([t(2, "2026-12-01T10:00:00"), t(1, "2026-12-01T10:00:00")], SET, 12)
    assert [r["id"] for r in a.episodes[0].tests] == [1, 2]


def test_unparseable_timestamp_does_not_crash():
    a = episodes.analyze([t(1, "2026-12-01T10:00:00"), t(2, "garbage"), t(3, "2026-12-01T11:00:00")], SET, 12)
    assert a.count >= 1 and sum(len(e.tests) for e in a.episodes) == 3


def test_summarize_wings():
    rows = [dict(id=5, serial_no="B", test_timestamp="2026-12-30T10:00:00"),
            dict(id=1, serial_no="A", test_timestamp="2026-12-01T10:00:00"),
            dict(id=2, serial_no="A", test_timestamp="2026-12-01T10:05:00"),
            dict(id=3, serial_no="A", test_timestamp="2026-12-11T10:00:00"),
            dict(id=4, serial_no="A", test_timestamp="2026-12-21T09:00:00")]
    by = {w["serial_no"]: w for w in episodes.summarize_wings(rows, 12)}
    assert by["A"] == dict(serial_no="A", count=3, first="2026-12-01T10:00:00", last="2026-12-21T09:00:00",
                           avg_interval_days=10, last_id=4)
    assert by["B"]["count"] == 1 and by["B"]["avg_interval_days"] is None and by["B"]["last_id"] == 5


# ---- Task 5: voltage graph -------------------------------------------------

import charts  # noqa: E402


def chart(rows, settings=SET):
    return str(charts.voltage_chart(episodes.analyze(rows, settings, 12), settings))


def test_chart_hidden_for_single_test():
    assert chart([t(1, "2026-12-01T10:00:00")]) == ""
    assert chart([]) == ""


def test_chart_points_lines_and_breach_classes():
    rows = [t(1, "2026-12-01T10:00:00", bat=13.5, ret=16.4), t(2, "2026-12-01T11:00:00", bat=14.9, ret=None),
            t(3, "2026-12-10T10:00:00", bat=16.4, ret=15.0)]
    svg = chart(rows)
    assert svg.startswith("<svg") and svg.count("<circle") == 5          # 3 battery + 2 return (None skipped)
    assert svg.count("breach-red") == 1 and svg.count("breach-amber") == 1  # 13.5 red, 14.9 amber; 15.0 is fine
    assert svg.count('class="limit-red"') == 1   # both reds are 13.5: shared value drawn once
    assert svg.count('class="limit-amber"') == 2  # battery 15.0 and return 14.0
    assert svg.count('class="divider"') == 1                              # two failures/replacements
    assert "2026-12-01" in svg and "2026-12-10" in svg
    assert "battery 13.5 V" in svg and "return 16.4 V" in svg


def test_chart_without_limits_and_with_missing_values():
    none = resolve_warnings({"battery_voltage": None, "return_voltage": None})
    svg = chart([t(1, "2026-12-01T10:00:00", bat=13.0), t(2, "2026-12-09T10:00:00")], none)
    assert "limit-red" not in svg and "limit-amber" not in svg and "breach" not in svg
    blank = chart([t(1, "2026-12-01T10:00:00", bat=None, ret=None), t(2, "2026-12-09T10:00:00", bat=None, ret=None)])
    assert blank.startswith("<svg") and "<circle" not in blank


def test_chart_escapes_text():
    svg = chart([t(1, "2026-12-01T10:00:00"), t(2, "2026-12-02T10:00:00<script>alert(1)</script>")])
    assert "<script>" not in svg and "&lt;script&gt;" in svg


# ---- review fixes ------------------------------------------------------------

def test_repeat_issue_null_turns_it_off():
    assert resolve_warnings({"repeat_issue": None})["repeat_issue"] is False


def test_timezone_aware_timestamps_do_not_crash():
    rows = [t(1, "2026-12-01T10:00:00"), t(2, "2026-12-01T11:00:00+01:00"), t(3, "2026-12-01T12:00:00")]
    a = episodes.analyze(rows, SET, 12)
    assert sum(len(e.tests) for e in a.episodes) == 3
    assert episodes.summarize_wings(rows, 12)[0]["count"] >= 1


# ---- deferred review items ----------------------------------------------------

@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity"])
def test_non_finite_numbers_rejected(tmp_path, literal):
    p = tmp_path / "c.json"
    p.write_text('{"failure_gap_hours": %s}' % literal)
    with pytest.raises(ValueError):
        load_config(p)
    for bad in ({"humidity_above": float(literal)}, {"battery_voltage": {"amber_below": float(literal)}}):
        with pytest.raises(ValueError):
            resolve_warnings(bad)


def test_repeat_issue_red_mode_setting():
    assert resolve_warnings({"repeat_issue": "red"})["repeat_issue"] == "red"
    assert resolve_warnings(resolve_warnings({"repeat_issue": "red"}))["repeat_issue"] == "red"
    for bad in ("blue", "any", 1):
        with pytest.raises(ValueError):
            resolve_warnings({"repeat_issue": bad})


def test_repeat_issue_red_mode_counts_only_red_issues():
    amber = [t(1, "2026-12-01T10:00:00", bat=14.0), t(2, "2026-12-10T10:00:00", bat=14.0)]
    red = [t(1, "2026-12-01T10:00:00", bat=13.0), t(2, "2026-12-10T10:00:00", bat=13.0)]
    red_only = resolve_warnings({"repeat_issue": "red"})
    assert episodes.analyze(amber, SET, 12).context[2]["repeat_issues"] == [("battery_voltage", 1, "2026-12-01")]
    assert episodes.analyze(amber, red_only, 12).context[2]["repeat_issues"] == []
    assert episodes.analyze(red, red_only, 12).context[2]["repeat_issues"] == [("battery_voltage", 1, "2026-12-01")]
    mixed = [t(1, "2026-12-01T10:00:00", bat=13.0), t(2, "2026-12-10T10:00:00", bat=14.0)]
    assert episodes.analyze(mixed, red_only, 12).context[2]["repeat_issues"] == []  # this one is only amber


def test_unreadable_dates_do_not_inflate_the_window_or_the_summary():
    rows = [t(1, "2026-12-01T10:00:00"), t(2, "garbage"), t(3, "garbage2")]
    a = episodes.analyze(rows, SET, 12)
    assert a.context[3]["failures_in_window"] == 1          # only itself: its date can't be placed
    unreadable = episodes.analyze([t(1, "garbage"), t(2, "garbage2")], SET, 12)
    assert unreadable.count == 2 and unreadable.span_days is None and unreadable.avg_interval_days is None


def test_chart_labels_thin_out_when_crowded():
    def many(n):
        return [t(i, f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}T10:00:00") for i in range(n)]
    three = chart([t(1, "2026-12-01T10:00:00"), t(2, "2026-12-09T10:00:00"), t(3, "2026-12-20T10:00:00")])
    assert ">#1 2026-12-01<" in three                          # roomy: number and date
    ten = chart(many(10))
    assert "#1 2026-" not in ten and ">#1<" in ten            # crowded: number only (date stays in the tooltip)
    assert "2026-01-02" in ten
    assert chart(many(40)).count('class="ep-label"') < 40      # very crowded: not every label is drawn
