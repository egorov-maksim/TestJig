# Failure/Replacement History Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Group each wing's tests into failures/replacements, show a summary, table and voltage graph on the wing's page, add two warnings, and add a "Repeat wings" page.

**Architecture:** `episodes.py` turns one serial's tests into numbered failures/replacements (pure functions, no database). `alerts.evaluate` gains an optional `context` for two new rules. `charts.py` draws inline SVG. `app.py` loads a wing's tests with one query, builds the analysis, and passes it to templates.

**Tech Stack:** Python 3.10+, Flask/Jinja, SQLite, inline SVG, pytest (no new dependencies).

**Spec:** `docs/superpowers/specs/2026-12-05-failure-history-design.md`

## Global Constraints

- The words "visit" and "returned" must not appear in any user-visible text, README or code identifiers; use "failure/replacement" (plural "failures/replacements").
- New failure/replacement starts when a test is more than `failure_gap_hours` (default `12`) after the previous test of the same serial (both jigs, order by timestamp then id).
- Settings, all optional: top-level `failure_gap_hours` (12); `warnings.frequent_failures` `{"count": 3, "days": 90}` (`null` = off); `warnings.repeat_issue` `true`.
- Messages (exact): `This wing has had {n} failures/replacements in the last {days} days.` and `Same issue as before: low {battery|return} voltage was also recorded in failure/replacement #{k} ({date}).` where `{date}` is `YYYY-MM-DD`.
- No database change, no external libraries, nothing added to the COPY FOR IFS text.

## Review Focus

- Gap boundary: a test exactly 12:00:00 after the previous stays in the same failure/replacement; 12:00:01 starts a new one. A long retest session where each consecutive gap is under 12 h stays one group even if it spans more than 12 h.
- Wings with one test, or all tests in one failure/replacement: no summary of intervals, no division by zero, no repeat-issue warning.
- Missing voltages (None) on some tests: graph skips those points and still draws; all-None wing draws no lines but does not crash.
- Same serial across both jigs and identical timestamps: grouped together, stable order by id.
- Config: `failure_gap_hours` of 0, negative, text or boolean is rejected; `frequent_failures` with count/days that are not positive integers is rejected; `null` disables.

---

### Task 1: Settings

**Files:**
- Modify: `config.py`, `config.example.json`
- Test: `tests/test_failures.py` (create)

**Interfaces:**
- Produces: `cfg["failure_gap_hours"]` (positive number, default 12) validated in `load_config`; `resolve_warnings` output gains `frequent_failures: {"count": int, "days": int} | None` and `repeat_issue: bool`.

- [ ] **Step 1: Write failing tests:** defaults (`resolve_warnings(None)["frequent_failures"] == {"count": 3, "days": 90}`, `["repeat_issue"] is True`, `load_config(missing)["failure_gap_hours"] == 12`); `{"frequent_failures": None}` -> `None`; partial `{"frequent_failures": {"count": 5}}` keeps days 90; rejects `{"frequent_failures": {"count": 0}}`, `{"count": 2.5}`, `{"days": "x"}`, `{"repeat_issue": "yes"}`, unknown key inside `frequent_failures`; `failure_gap_hours` of `0`, `-1`, `"12"`, `true` raises `ValueError` from `load_config`.
- [ ] **Step 2: Run** `pytest tests/test_failures.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** in `config.py` (defaults, `resolve_warnings`, `load_config` validation); add both keys to `config.example.json`.
- [ ] **Step 4: Run** `pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git add config.py config.example.json tests/test_failures.py && git commit -m "Add failure/replacement settings"`

### Task 2: Grouping into failures/replacements

**Files:**
- Create: `episodes.py`
- Test: `tests/test_failures.py`

**Interfaces:**
- Consumes: `alerts.evaluate(row, settings) -> list[Warning]` (voltage codes `battery_voltage`, `return_voltage`), `report.is_pass(row, required)`.
- Produces: `class Episode(NamedTuple)`: `number: int`, `tests: list` (oldest first), `start: str`, `end: str`, `last: row`, `gap_days: int | None`, `issues: frozenset[str]`; `class Analysis(NamedTuple)`: `episodes: list[Episode]` (oldest first), `count: int`, `span_days: int`, `avg_interval_days: int | None`, `context: dict[int, dict]` (keyed by test id; each value `{"failures_in_window": int, "repeat_issues": list[tuple[str, int, str]]}` where the tuple is `(code, episode_number, "YYYY-MM-DD")` for the most recent earlier episode with that issue); `analyze(tests, settings: dict, gap_hours: float, required: list[str] | None = None) -> Analysis` for one serial's tests in any order; `summarize_wings(rows, gap_hours) -> list[dict]` where rows have `serial_no`, `test_timestamp`, `id`, and each result has `serial_no`, `count`, `first`, `last`, `avg_interval_days`, `last_id`.

- [ ] **Step 1: Write failing tests** with dict rows: `test_groups_by_gap` (3 tests within 3 h, then one 2 days later: 2 episodes, tests 3 and 1, `gap_days == 2`); `test_gap_boundary` (exactly 12:00:00 same group; 12:00:01 new group); `test_chain_longer_than_gap_stays_one_group`; `test_summary_numbers` (3 episodes over 46 days: `span_days == 46`, `avg_interval_days == 23`); `test_single_episode_and_single_test` (`avg_interval_days is None`, no context repeat issues); `test_issues_and_repeat_context` (battery 13.0 in episodes 1 and 3: episode 3 tests carry `repeat_issues == [("battery_voltage", 1, "2026-12-01")]`, episode 1 carries none; use the default warning settings); `test_frequent_window` (episodes 10, 40, 80 days apart: at episode 3 `failures_in_window == 3` with days 90, and `== 2` with days 50); `test_order_independent` (shuffled input gives the same result); `test_summarize_wings` (counts, first/last, `last_id`, sorted input not required).
- [ ] **Step 2: Run** `pytest tests/test_failures.py -v`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `episodes.py`; parse timestamps with `datetime.fromisoformat`; order by `(test_timestamp, id)`; `frequent_failures` days comes from `settings["frequent_failures"]["days"]` (use 90 when it is None, since the window is only consumed when the rule is on); compare window by calendar days between episode start dates (inclusive).
- [ ] **Step 4: Run** `pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git add episodes.py tests/test_failures.py && git commit -m "Group tests into failures/replacements"`

### Task 3: The two new warnings

**Files:**
- Modify: `alerts.py`
- Test: `tests/test_warnings.py`

**Interfaces:**
- Consumes: `Analysis.context[test_id]` from Task 2 (shape above), settings from Task 1.
- Produces: `evaluate(row, settings, context: dict | None = None) -> list[Warning]` (existing callers unaffected); codes `frequent_failures` and `repeat_issue`, both amber.

- [ ] **Step 1: Write failing tests:** `test_frequent_failures_warning` (context `{"failures_in_window": 3, "repeat_issues": []}` gives exact message with `days` from settings; 2 gives none; setting `None` gives none; `context=None` gives none); `test_repeat_issue_warning` (`[("battery_voltage", 1, "2026-12-01")]` gives `Same issue as before: low battery voltage was also recorded in failure/replacement #1 (2026-12-01).`; return voltage uses the word `return`; `repeat_issue` False gives none); `test_new_warnings_sort_after_red`.
- [ ] **Step 2: Run** `pytest tests/test_warnings.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** in `alerts.py`, appended after the existing rules; keep red-first ordering.
- [ ] **Step 4: Run** `pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git add alerts.py tests/test_warnings.py && git commit -m "Add frequent failures/replacements and same-issue warnings"`

### Task 4: Load a wing's tests and wire the analysis into the pages

**Files:**
- Modify: `models.py`, `app.py`, `templates/_marker.html`, `templates/_warnings.html`
- Test: `tests/test_smartwing.py`

**Interfaces:**
- Consumes: `episodes.analyze`, `alerts.evaluate(row, settings, context)`.
- Produces: `models.tests_for_serials(conn, serials: list[str]) -> dict[str, list[row]]`; `models.all_test_stubs(conn) -> list[row]` (columns `id`, `serial_no`, `test_timestamp` only); template helper `warnings_for(row)` now uses the wing analysis for the row's serial (cached per request); `app` exposes `analysis_for(serial)` to templates.

- [ ] **Step 1: Write failing tests** (fixtures + `client(cfg)`): `test_tests_for_serials_groups_and_orders`; `test_detail_shows_frequent_warning` (insert, via `models.insert_test`, three tests of one serial 10 days apart, then the detail page of the last shows the `3 failures/replacements in the last 90 days` message); `test_detail_shows_same_issue_warning` (two failures/replacements both with battery 13.0 V: later page shows `#1`); `test_list_marker_includes_new_warnings`; `test_new_warnings_not_in_ifs_text`.
- [ ] **Step 2: Run** `pytest tests/test_smartwing.py -k "frequent or same_issue or tests_for_serials" -v`. Expected: FAIL.
- [ ] **Step 3: Implement**: one `IN (...)` query for the list page's serials (at most 100) and one for the detail page's serial; `gap_hours = cfg.get("failure_gap_hours", 12)`.
- [ ] **Step 4: Run** `pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git add -A && git commit -m "Evaluate failure/replacement warnings on the pages"`

### Task 5: Summary, table and voltage graph on the wing page

**Files:**
- Create: `charts.py`, `templates/_history.html`
- Modify: `templates/detail.html`, `static/css/app.css`
- Test: `tests/test_failures.py`, `tests/test_smartwing.py`

**Interfaces:**
- Consumes: `Analysis`, warning settings (`battery_voltage`/`return_voltage` limits, may be None).
- Produces: `charts.voltage_chart(analysis: Analysis, settings: dict) -> markupsafe.Markup`: an `<svg>` string, or empty `Markup("")` when the wing has fewer than 2 tests. One `<circle class="pt-battery|pt-return ...">` per non-None value with a `<title>` (`2026-12-04 07:02:01 battery 16.35 V`); circles get class `breach-red` / `breach-amber` per the limits; `<line class="limit-red|limit-amber">` per configured limit; `<line class="divider">` between episodes; one date `<text>` per episode; all text escaped.

- [ ] **Step 1: Write failing tests:** chart tests (`test_chart_hidden_for_single_test`; circle counts equal the number of non-None values; `breach-red` at 13.5 and `breach-amber` at 14.9; limit lines present, absent when limits are None; dividers == episodes - 1; None values skipped; all-None wing has no circles and no crash; serial or text with `<script>` never appears unescaped); page tests (detail of a wing with 2 failures/replacements shows the summary line `2 failures/replacements`, table rows newest first, the current row highlighted, the svg; a one-test wing shows none of it; page contains neither "visit" nor "returned" in any case).
- [ ] **Step 2: Run** `pytest -k "chart or history" -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `charts.py` (fixed viewBox, y-range covering data and configured limits with padding, points evenly spaced by test order), `_history.html` (summary sentence `{count} failures/replacements in {span} days, every ~{avg} days on average`, singular `1 failure/replacement`), include it in `detail.html` below the warning box, and the CSS (red/amber/blue strokes, dashed limits).
- [ ] **Step 4: Run** `pytest -q`; start the app on the fixtures plus a few inserted multi-failure tests and screenshot the wing page. Expected: tests pass, graph readable.
- [ ] **Step 5: Commit** `git add -A && git commit -m "Show failure/replacement summary, table and voltage graph"`

### Task 6: Repeat wings page, README

**Files:**
- Modify: `app.py`, `templates/base.html`, `README.md`
- Create: `templates/wings.html`
- Test: `tests/test_smartwing.py`

**Interfaces:**
- Consumes: `models.all_test_stubs`, `episodes.summarize_wings`.
- Produces: route `GET /wings?min=N` (default 2, invalid values fall back to 2) listing wings with at least N failures/replacements, sorted by count then last date, newest first; nav link "Repeat wings".

- [ ] **Step 1: Write failing tests:** `test_wings_page_ranks_by_count` (inserted wings with 3 and 2 failures/replacements; one-test wings absent; order; links go to the wing's last test); `test_wings_min_param` (`?min=3`, `?min=abc`, `?min=0`); `test_wings_empty_state`; nav link present on the home page.
- [ ] **Step 2: Run** `pytest -k wings -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the route and template; document in README: the new settings, the two warnings, the graph, the Repeat wings page, and how a failure/replacement is defined (12 h default, tests from both jigs only).
- [ ] **Step 4: Run** `pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git add -A && git commit -m "Add Repeat wings page and docs"`, push, open a draft PR into `main`.

---

## Self-review

- Spec coverage: definitions and summary (Task 2), settings (Task 1), both warnings (Tasks 3-4), table/graph/summary (Task 5), Repeat wings page and docs (Task 6).
- Names match across tasks: `Episode`, `Analysis`, `analyze`, `summarize_wings`, `context`, `failures_in_window`, `repeat_issues`, `tests_for_serials`, `all_test_stubs`, `voltage_chart`.
- Naming rule: only "failure/replacement" appears in user-facing text.
