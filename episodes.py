"""Group a wing's tests into failures/replacements.

A wing is often tested several times in one sitting. Tests of the same serial that are at most
``gap_hours`` apart (each test measured from the previous one, across both jigs) belong to one
failure/replacement; a longer gap starts a new one. Everything here is worked out from the
stored tests when a page is shown.
"""
from collections import defaultdict
from datetime import datetime
from typing import NamedTuple

import alerts

VOLTAGE_CODES = ("battery_voltage", "return_voltage")


class Episode(NamedTuple):
    number: int              # 1 = oldest
    tests: list              # oldest first
    start: str               # timestamp of the first test
    end: str                 # timestamp of the last test
    last: object             # the last test (row)
    gap_days: "int | None"   # calendar days since the previous failure/replacement ended
    issues: frozenset        # voltage codes that raised a warning in any of its tests
    red_issues: frozenset    # the same, counting only red-level warnings


class Analysis(NamedTuple):
    episodes: list           # oldest first
    count: int
    span_days: "int | None"  # first start to last start (None if the dates cannot be read)
    avg_interval_days: "int | None"
    context: dict            # test id -> {"failures_in_window": int, "repeat_issues": [(code, number, date)]}


def _parse(ts):
    """Timestamp as a naive datetime (a time zone, if present, is dropped), or None if unreadable."""
    try:
        parsed = datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None
    return parsed.replace(tzinfo=None)


def _day_gap(later, earlier):
    a, b = _parse(later), _parse(earlier)
    return None if a is None or b is None else (a.date() - b.date()).days


def _ordered(tests):
    return sorted(tests, key=lambda r: (r["test_timestamp"] or "", r["id"]))


def _groups(tests, gap_hours):
    """Split ordered tests into runs; an unreadable timestamp always starts a new run."""
    runs, previous = [], None
    for row in _ordered(tests):
        now = _parse(row["test_timestamp"])
        joined = (
            runs and previous is not None and now is not None
            and (now - previous).total_seconds() <= gap_hours * 3600
        )
        if joined:
            runs[-1].append(row)
        else:
            runs.append([row])
        previous = now
    return runs


def _average_interval(starts):
    if len(starts) < 2:
        return None
    span = _day_gap(starts[-1], starts[0])
    return None if span is None else round(span / (len(starts) - 1))


def analyze(tests, settings, gap_hours):
    """Failures/replacements of ONE wing. ``settings`` is ``config.resolve_warnings()``."""
    episodes = []
    for run in _groups(tests, gap_hours):
        found = [w for row in run for w in alerts.evaluate(row, settings) if w.code in VOLTAGE_CODES]
        issues = frozenset(w.code for w in found)
        red_issues = frozenset(w.code for w in found if w.level == alerts.RED)
        gap = _day_gap(run[0]["test_timestamp"], episodes[-1].end) if episodes else None
        episodes.append(Episode(len(episodes) + 1, run, run[0]["test_timestamp"], run[-1]["test_timestamp"],
                                run[-1], gap, issues, red_issues))

    window_days = (settings["frequent_failures"] or {"days": 90})["days"]
    context = {}
    for ep in episodes:
        distances = [_day_gap(ep.start, other.start) for other in episodes[: ep.number - 1]]
        in_window = 1 + sum(1 for d in distances if d is not None and d <= window_days)  # itself + earlier ones in range
        red_only = settings.get("repeat_issue") == "red"
        basis = (lambda e: e.red_issues) if red_only else (lambda e: e.issues)
        repeats = []
        for code in sorted(basis(ep)):
            earlier = next((o for o in reversed(episodes[: ep.number - 1]) if code in basis(o)), None)
            if earlier is not None:
                repeats.append((code, earlier.number, (earlier.start or "")[:10]))
        for row in ep.tests:
            context[row["id"]] = {"failures_in_window": in_window, "repeat_issues": repeats}

    starts = [e.start for e in episodes]
    span = _day_gap(starts[-1], starts[0]) if starts else 0
    if span is None and len(starts) < 2:
        span = 0
    return Analysis(episodes, len(episodes), span, _average_interval(starts), context)


def summarize_wings(rows, gap_hours):
    """One summary per wing from lightweight rows (``id``, ``serial_no``, ``test_timestamp``)."""
    by_serial = defaultdict(list)
    for row in rows:
        by_serial[row["serial_no"]].append(row)
    wings = []
    for serial, tests in by_serial.items():
        runs = _groups(tests, gap_hours)
        starts = [run[0]["test_timestamp"] for run in runs]
        last = runs[-1][-1]
        wings.append(dict(serial_no=serial, count=len(runs), first=starts[0], last=last["test_timestamp"],
                          avg_interval_days=_average_interval(starts), last_id=last["id"]))
    return wings
