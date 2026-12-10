# SmartWing Test Retrieval

A small web app that replaces the FileZilla + Excel-macro workflow for looking up
SmartWing test results. It pulls the daily activity files from both test jigs every
15 seconds, stores every test in SQLite, and lets technicians find a wing and copy the
formatted report straight into an IFS work order.

## How it works

- `sync.py` connects to each jig over SSH/SFTP (read-only), reads
  `/PALM/Files/Activity/Activity_Test_*.txt`, and imports new records.
- Records are never deleted and repeat tests of the same wing are all kept.
- A record is skipped only if it was already imported, identified by
  **jig IP + serial number + test timestamp**. The filename is never used for identity,
  because both jigs write identically named files.
- `app.py` serves the web UI and runs the sync in the background (APScheduler).

## Setup (workshop / vessel laptop)

Needs Python 3.10+ and network access to the jigs.

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt        # Windows: .venv\Scripts\pip install -r requirements.txt
cp config.example.json config.json               # Windows: copy config.example.json config.json
```

Edit `config.json`: set each jig's `username` and `password`. `config.json` and
`smartwing.db` are gitignored, so passwords never go to GitHub.

Check the connection to the jigs (optional but recommended the first time):

```bash
.venv/bin/python sync.py
```

Start the app:

```bash
.venv/bin/python app.py                          # Windows: .venv\Scripts\python app.py
```

On Windows you can double-click `start.bat` instead: it starts the app and opens the browser.

### Running without a window (Windows)

Double-click `start-hidden.vbs` to run the app invisibly, then open http://127.0.0.1:5000
(bookmark it). To start it automatically at login, put a shortcut to `start-hidden.vbs`
in the Startup folder (`Win+R`, then `shell:startup`). Double-click `stop.bat` to stop it.
Errors and sync problems are written to `smartwing.log` in the app folder. Use `start.bat`
instead when troubleshooting, since it shows output live.

Open http://127.0.0.1:5000. The first sync imports all history, which may take a few
seconds. To let other computers on the network open it, set `"host": "0.0.0.0"` in
`config.json` (there is no login, so only do this on a trusted network).

## Using it

- **Home**: all tests from both jigs in one list, newest first.
- **Search**: any part of the serial (`W39457` or `39457`) across all history.
- **Detail**: click a serial. **COPY FOR IFS** copies every parameter of that test
  (one line each, `Battery voltage                 : 16.35`). Blank values are
  kept. The history panel lists every test of that wing; click one to open it.
- **Sync now** fetches immediately. The footer shows when each jig last synced, or why it failed.

## PASS / FAIL

Set `pass_requires` in `config.json` to the approval flags that must all be 1 for a PASS.
The default is all four. Allowed names: `communication_approved`, `calibration_approved`,
`power_approved`, `environmental_approved`. For example, to ignore the environmental sensors:

```json
"pass_requires": ["communication_approved", "calibration_approved", "power_approved"]
```

Use `[]` to hide PASS/FAIL badges entirely. Restart the app after changing it.

## Warnings

Each test page shows warnings with what to do, and the test list shows a ⚠ (red or amber,
the worst one) next to the PASS/FAIL badge. Warnings are separate from PASS/FAIL.

| Warning | Level | When | Setting (default) |
|---|---|---|---|
| Old firmware: "will not read on SmartCage, ask Observers to upgrade" | red | firmware older than the limit | `firmware_min` (`"1.03.01"`) |
| Firmware unreadable | amber | blank or not a version number | same setting |
| MAC changed: "confirm the correct serial number is assigned" | amber | MAC differs from the previous test of the same serial (either jig) | `mac_change` (`true`) |
| Low battery voltage | red / amber | at or below / below the limits | `battery_voltage` (`13.5` / `15.0`) |
| Low return voltage | red / amber | same | `return_voltage` (`13.5` / `15.0`) |
| High humidity: "try drying it, inspect the PCB for corrosion" | amber | above the limit | `humidity_above` (`50`) |

Every setting is optional. Leave it out to use the default, or use `null` (or `false`) to turn
it off. Put them in a `warnings` block in `config.json`, or change them on the Settings page
(they apply at once there; after editing the file by hand, restart the app):

```json
"warnings": {
  "firmware_min": "1.03.01",
  "mac_change": true,
  "battery_voltage": {"red_at_or_below": 13.5, "amber_below": 15.0},
  "return_voltage": {"red_at_or_below": 13.5, "amber_below": null},
  "humidity_above": 50
}
```

Note: typical return voltages in the sample data are about 14.3 to 14.7 V, so the default
amber limit of 15 V on return voltage flags many tests. Lower or disable it if that is noisy.
Warnings are not included in the COPY FOR IFS text.

## Failures/replacements and voltage history

A wing is often tested several times in one sitting. Tests of the same serial (from both jigs)
that are within `failure_gap_hours` (default 12) of the previous test count as **one
failure/replacement**; a longer gap starts a new one.

On a wing's page (when it has 2 or more tests) you get:
- a summary, e.g. `3 failures/replacements in 46 days, every ~23 days on average`;
- a table of its failures/replacements (date, number of tests, last result, days since the
  previous one, which voltage issues occurred);
- a graph of battery and return voltage for every test, with dividers between failures/replacements,
  the voltage limits as dashed lines, and points coloured when they breach a limit.

Two extra warnings use this:

| Warning | Level | When | Setting (default) |
|---|---|---|---|
| This wing has had N failures/replacements in the last D days | amber | N is at least `count` within `days` | `frequent_failures` (`{"count": 3, "days": 90}`) |
| Same issue as before: low battery/return voltage was also recorded in failure/replacement #k | amber | the same voltage issue happened in an earlier failure/replacement | `repeat_issue` (`true`) |

Both are `warnings` settings; `null` (or `false`) turns them off. `repeat_issue` can also be
`"red"`: then only red-level voltage issues (13.5 V or below by default) count as a repeat, which
is quieter because the default amber limit of 15 V flags most return voltages.

The **List of frequently repaired or tested wings** (small link at the bottom of every page) ranks wings by number of failures/replacements, with first
and last seen, average interval and last result. It lists wings with 2 or more by default;
use `/wings?min=3` for a higher cut-off. The list shows 100 wings per page. Only tests seen on the two jigs are counted.

Click any column heading to sort a table by it; click again to reverse. Sorting applies to the rows on the current page.

## Settings page

**Settings** (link at the bottom of every page) shows the rules in force (the warning thresholds above, the
failure/replacement gap and what PASS needs) and lets you edit `config.json` in the browser.
**Save** checks the settings first and saves nothing if they are wrong (the page says why).
The previous file is kept as `config.json.bak`. Jig passwords show as `********`; leave them
like that to keep them. Warnings, PASS/FAIL and `failure_gap_hours` apply as soon as you save;
jigs, sync interval, host, port and database need a restart.

Settings can only be saved from the computer running the app. Other computers on the
network (with `"host": "0.0.0.0"`) see the page read-only.

## Configuration (`config.json`)

| Key | Default | Meaning |
|---|---|---|
| `jigs` | `[]` | List of `{name, host, port, username, password}` |
| `sync_interval_seconds` | `15` | Background sync period |
| `remote_dir` | `/PALM/Files/Activity` | Folder on the jigs |
| `file_pattern` | `Activity_Test_*.txt` | Which files to import |
| `pass_requires` | all four approvals | Flags that must be 1 for PASS (see above) |
| `warnings` | see Warnings | Limits for the warnings (all optional) |
| `failure_gap_hours` | `12` | Tests of a wing closer together than this are one failure/replacement |
| `host` / `port` | `127.0.0.1` / `5000` | Where the web app listens |
| `database` | `smartwing.db` | SQLite file |

A jig can also have `"local_dir": "/some/folder"` instead of a network connection;
this is useful for trying the app with copies of activity files.

## Development

```bash
pip install -r requirements-dev.txt
pytest
```

Tests use real activity files in `tests/fixtures` and a fake jig folder, so they need no
network. Columns are matched by header name, so reordered or extra columns in a jig's
files still import correctly.
