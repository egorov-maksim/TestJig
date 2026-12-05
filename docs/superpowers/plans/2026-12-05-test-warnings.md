# Test Warnings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show configurable, plain-language warnings (old firmware, MAC change, low battery/return voltage, high humidity) on each test's detail page and as a marker in the lists.

**Architecture:** A pure function `warnings.evaluate(row, cfg)` turns a stored test row into a list of warnings, computed when a page is shown. The previous MAC of the same serial is supplied by the SQL that loads rows (`prev_mac` column), so the rule function needs no database access. Limits come from a new optional `warnings` block in `config.json`, merged over defaults and validated at startup.

**Tech Stack:** Python 3.10+, Flask/Jinja, SQLite, pytest (existing project; no new dependencies).

**Spec:** `docs/superpowers/specs/2026-12-05-test-warnings-design.md`

## Global Constraints

- Every limit is optional in `config.json`; a missing key uses the default; `null` or `false` turns that rule (or one voltage level) off.
- Defaults: `firmware_min` `"1.03.01"`, `mac_change` `true`, `battery_voltage` and `return_voltage` `{"red_at_or_below": 13.5, "amber_below": 15.0}`, `humidity_above` `50`.
- Levels are `"red"` and `"amber"`; red is listed before amber.
- Warnings are separate from PASS/FAIL, are not added to the COPY FOR IFS text, and need no database schema change or re-import.
- Firmware versions compare number by number (`1.10.00` is newer than `1.03.01`).
- Messages (exact text, `{v}` is the value):
  - Old firmware (red): `This wing will not read on SmartCage. Ask Observers to upgrade the firmware.`
  - Firmware unknown (amber): `Firmware version not readable. Check the wing.`
  - MAC changed (amber): `MAC address differs from the previous test of this wing. Confirm the correct serial number is assigned.`
  - Battery (red/amber): `Low battery voltage ({v} V).`  Return: `Low return voltage ({v} V).`
  - Humidity (amber): `Humidity {v}%. Try drying the wing, then inspect the PCB for signs of corrosion.`

## Review Focus

- Boundaries: battery/return exactly `13.5` is red; exactly `15.0` is not amber; humidity exactly `50` gives no warning. A value that is red gives only the red warning, not red plus amber.
- Firmware strings as the files really contain them: `"1.05.06   "` (trailing spaces), `"1.3.1"`, `"1.10.00"`, `""`/None, `"abc"`.
- Blank numeric fields (None voltage/humidity) give no warning and no crash.
- Same serial on both jigs: the MAC comparison uses the previous test by timestamp regardless of jig; a first test has no warning; a later test with the same new MAC does not warn again; MAC compare ignores case and blank MACs.
- Partial config: overriding one voltage level keeps the other default; `null` disables; unknown keys or wrong types stop startup with a clear error.

---

### Task 1: Warning settings in config

**Files:**
- Modify: `config.py`, `config.example.json`
- Test: `tests/test_warnings.py` (create)

**Interfaces:**
- Produces: `config.DEFAULTS["warnings"]` (dict with the five default settings above) and `config.resolve_warnings(user: dict | None) -> dict`, returning the full effective settings with disabled rules as `None`/`False`. `load_config` stores the result in `cfg["warnings"]` and raises `ValueError` for unknown keys or wrong types.

- [ ] **Step 1: Write failing tests** in `tests/test_warnings.py`: `test_defaults_when_missing` (`resolve_warnings(None)["humidity_above"] == 50`, firmware `"1.03.01"`), `test_override_one_level_keeps_other` (`{"battery_voltage": {"amber_below": 14}}` gives red `13.5`, amber `14`), `test_null_disables_rule_and_level`, `test_unknown_key_rejected`, `test_wrong_type_rejected` (`{"humidity_above": "high"}`, `{"firmware_min": "abc"}`, bool for a number), `test_load_config_exposes_warnings` (via `load_config(tmp file)`).
- [ ] **Step 2: Run** `pytest tests/test_warnings.py -v`. Expected: FAIL (`resolve_warnings` missing).
- [ ] **Step 3: Implement** `resolve_warnings` and call it from `load_config`; numbers are int/float but not bool; `firmware_min` must parse as dotted integers. Add the `warnings` block with defaults to `config.example.json`.
- [ ] **Step 4: Run** `pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git add config.py config.example.json tests/test_warnings.py && git commit -m "Add configurable warning settings"`

### Task 2: Rule evaluation

**Files:**
- Create: `warnings.py`
- Test: `tests/test_warnings.py`

**Interfaces:**
- Consumes: `config.resolve_warnings(...)` output; a row with columns `firmware_version`, `battery_voltage`, `return_voltage`, `humidity`, `mac_address` and `prev_mac` (a `sqlite3.Row` or dict).
- Produces: `class Warning(NamedTuple)` with `level: str`, `code: str`, `message: str`; `parse_version(text: str | None) -> tuple[int, ...] | None`; `evaluate(row, settings: dict) -> list[Warning]` (red first, then amber); `worst_level(warnings) -> str | None`. Codes: `firmware_old`, `firmware_unknown`, `mac_changed`, `battery_voltage`, `return_voltage`, `humidity`.

- [ ] **Step 1: Write failing tests** (dict rows are fine): one test per rule and per message; `test_boundaries` (13.5 red, 15.0 none, 14.99 amber, humidity 50 none, 51 amber); `test_red_excludes_amber_for_same_value`; `test_firmware_versions` (`"1.05.06   "` none, `"1.03.01"` none, `"1.02.09"` red, `"1.10.00"` none, `"1.3.1"` red, `""`/None/`"abc"` amber unknown); `test_none_values_give_no_warning`; `test_mac_rules` (different → amber, same ignoring case → none, `prev_mac` None → none, blank mac → none); `test_disabled_rules_silent`; `test_order_and_worst_level`.
- [ ] **Step 2: Run** `pytest tests/test_warnings.py -v`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** the functions above in `warnings.py` (name the module `warnings.py`; if it shadows the stdlib module in any import, use `test_warnings_rules` naming conflicts as a signal to rename it `alerts.py` and update this plan's references).
- [ ] **Step 4: Run** `pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git add warnings.py tests/test_warnings.py && git commit -m "Add warning rules"`

### Task 3: Previous MAC from the database

**Files:**
- Modify: `models.py` (`list_tests`, `get_test`, `history`)
- Test: `tests/test_smartwing.py`

**Interfaces:**
- Produces: rows returned by `list_tests`, `get_test` and `history` carry an extra `prev_mac` column: the MAC of the most recent earlier test of the same `serial_no` (any `source_ip`, ordered by `test_timestamp` then `id`, ignoring NULL MACs), or NULL.

- [ ] **Step 1: Write failing tests** using the existing `cfg` fixture after `sync.sync_all(cfg)`: `test_prev_mac_across_tests` (W22496's third test has `prev_mac` ending `3D3D`... use the real chronology: its 07:23 test has the 07:00 test's MAC; its first test has NULL), `test_prev_mac_across_jigs` (insert the same serial with a different MAC from the other jig's IP between two tests and check the later row sees it), `test_same_timestamp_tiebreak_uses_id`.
- [ ] **Step 2: Run** `pytest tests/test_smartwing.py -k prev_mac -v`. Expected: FAIL (`no such column`/KeyError).
- [ ] **Step 3: Implement** one shared SELECT with a correlated subquery for `prev_mac`, used by all three functions.
- [ ] **Step 4: Run** `pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `git add models.py tests/test_smartwing.py && git commit -m "Load previous MAC with each test"`

### Task 4: Show warnings in the pages, document

**Files:**
- Create: `templates/_warnings.html`
- Modify: `app.py`, `templates/detail.html`, `templates/index.html`, `static/css/app.css`, `README.md`
- Test: `tests/test_smartwing.py`

**Interfaces:**
- Consumes: `warnings.evaluate`, `warnings.worst_level`, `cfg["warnings"]`, rows with `prev_mac`.
- Produces: template helper `warnings_for(row)` (context processor, uses `cfg.get("warnings", config.resolve_warnings(None))`).

- [ ] **Step 1: Write failing web tests** with the `cfg` fixture: `test_detail_shows_warning_box` (W26738's 12-04 22:35 test shows the MAC-changed text; page for a test with no warnings has no `warning-box`); `test_list_shows_marker_with_title` (⚠ with a `title` containing the message); `test_warnings_not_in_ifs_text` (the `ifs-report` block contains none of the messages); `test_limits_follow_config` (set `humidity_above` to `null`, humidity warning disappears); `test_pass_badge_unchanged`.
- [ ] **Step 2: Run** `pytest tests/test_smartwing.py -k "warning or marker" -v`. Expected: FAIL.
- [ ] **Step 3: Implement** a red/amber box above the report on the detail page (one line per warning, red first), a small ⚠ coloured by `worst_level` next to the badge in the test list and the history panel with all messages in `title`, and the CSS. Document the `warnings` block in `README.md` (table of keys, defaults, how to disable) and note that return voltage defaults flag many tests.
- [ ] **Step 4: Run** `pytest -q`, then start the app on the fixtures (`SMARTWING_CONFIG` pointing at a local-dir jig) and screenshot a detail page and the list to check the look. Expected: tests pass; boxes readable.
- [ ] **Step 5: Commit** `git add -A && git commit -m "Show test warnings in the UI"`, push the branch, open a draft PR into `main`.

---

## Self-review

- Spec coverage: rules and defaults (Tasks 1–2), config optional/disable/validation (Task 1), MAC across jigs and first-test case (Task 3), UI placement and not-in-IFS (Task 4), no DB schema change (Task 3 is query-only), docs (Task 4).
- Types: `Warning`, `evaluate`, `worst_level`, `resolve_warnings`, `prev_mac` are named identically in every task that uses them.
- Return voltage default (amber below 15 V) is marked in the spec as awaiting the owner's confirmation; it is a single setting, no task depends on its value.
