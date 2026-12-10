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
Allowed names: `communication_approved`, `calibration_approved`, `power_approved`,
`environmental_approved`. The default is the first three:

```json
"pass_requires": ["communication_approved", "calibration_approved", "power_approved"]
```

`environmental_approved` is left out on purpose. The jig fails it when humidity is above 50 % or
the sensor is not reading, and in the real history that was nothing else (no temperature-only
failures). High humidity is not a fault in itself, so both only get an amber warning instead
(see Warnings). Add `environmental_approved` back to make them FAIL again.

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
| Low return voltage | red / amber | same | `return_voltage` (`13.5` / `14.0`) |
| Environmental sensor not reading: "check the sensor" | amber | humidity reads 0 %, or temperature reads -20 °C or lower | `sensor_not_reading` (`true`) |
| High humidity: "try drying it, inspect the PCB for corrosion" | amber | above the limit | `humidity_above` (`50`) |
| Low battery capacity | red / amber | below the limits | `battery_capacity` (`{"red_below": 20, "amber_below": 80}`, %) |
| High current draw | red / amber | the size of the draw above the limits (the jig writes it negative) | `current_draw` (`{"red_above": 100, "amber_above": 60}`, mA) |
| Battery not charging / low charge current | red / amber | below the limits; red below 0 means the battery drains; no warning when not measured | `charge_current` (`{"red_below": 0, "amber_below": 44}`, mA; the jig needs 44–60) |
| Weak radio link | amber | LQI below the limit (the jig approves the link from about 70) | `lqi_below` (`70`) |
| Large calibration offset | amber | any "offsets at ... [deg]" column larger than the limit, either sign | `calibration_offset_above` (`null`: off until the jig's limit is known) |

Every setting is optional. Leave it out to use the default, or use `null` (or `false`) to turn
it off. Put them in a `warnings` block in `config.json`, or change them on the Settings page
(they apply at once there; after editing the file by hand, restart the app):

```json
"warnings": {
  "firmware_min": "1.03.01",
  "mac_change": true,
  "battery_voltage": {"red_at_or_below": 13.5, "amber_below": 15.0},
  "return_voltage": {"red_at_or_below": 13.5, "amber_below": 14.0},
  "humidity_above": 50,
  "sensor_not_reading": true,
  "battery_capacity": {"red_below": 20, "amber_below": 80},
  "current_draw": {"red_above": 100, "amber_above": 60},
  "charge_current": {"red_below": 0, "amber_below": 44},
  "lqi_below": 70,
  "calibration_offset_above": null
}
```

The voltage limits come from the real test history (June to December 2026, about 800 wings).
The jig's own PASS is not a reliable guide: wings that passed came back to the jig at least as
often as wings that failed. Wings also come back for routine tests and for repairs the jig cannot
detect, so the rates are rough, but low voltage clearly made a return more likely. Passed wings
with return voltage at or below 13.5 V came back about twice as often as the rest, and under
14 V clearly more often; between 14 and 15 V the difference was small. Healthy wings read about 16.2 to 16.6 V battery
voltage, with return voltage about 0.6 V lower. A battery voltage of exactly 13.5 V is the
lowest the jig reports (a flat battery).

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
is quieter.

The **List of frequently repaired or tested wings** (small link at the bottom of every page) ranks wings by number of failures/replacements, with first
and last seen, average interval and last result. It lists wings with 2 or more by default;
use `/wings?min=3` for a higher cut-off. The list shows 100 wings per page. Only tests seen on the two jigs are counted.

Click any column heading to sort a table by it; click again to reverse. Sorting applies to the rows on the current page.

## Settings page

**Settings** changes the warning limits, failure/replacement grouping, the PASS rule and the
jigs without opening `config.json`.

- In the React UI (`/settings`, in the top bar): a form. Each limit has an on/off switch; the
  save bar at the bottom shows when there are unsaved changes. Saved jig passwords are never
  shown: leave the password empty to keep it, or type a new one. A jig whose IP address
  changes needs its password typed again.
- In the server-rendered pages (link at the bottom of every page): the rules in force, and
  `config.json` as text.

Either way the settings are checked before saving and nothing is saved if one is wrong (the
page says why). The previous file is kept as `config.json.bak`. Warnings, PASS/FAIL and
`failure_gap_hours` apply as soon as you save; jigs and the sync interval after a restart.
Host, port, database and file locations are only in `config.json`.

Settings can only be saved from the computer running the app. Other computers on the
network (with `"host": "0.0.0.0"`) see them read-only.

## Configuration (`config.json`)

| Key | Default | Meaning |
|---|---|---|
| `jigs` | `[]` | List of `{name, host, port, username, password}` |
| `sync_interval_seconds` | `15` | Background sync period |
| `remote_dir` | `/PALM/Files/Activity` | Folder on the jigs |
| `file_pattern` | `Activity_Test_*.txt` | Which files to import |
| `pass_requires` | communication, calibration, power | Flags that must be 1 for PASS (see above) |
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

### React UI (in progress)

`web/` holds a new UI built with the [Astryx](https://www.npmjs.com/package/@astryxdesign/core)
design system (neutral theme): the latest-tests list (`/`), the test detail page
(`/test/<id>`: warnings, Copy for IFS, the wing's history, failures/replacements and a
voltage chart), the frequently repaired or tested wings (`/wings?min=3`, linked below the latest tests) and Settings (`/settings`). It reads the same data as the Flask
pages through `GET /api/tests`, `GET /api/tests/<id>`, `GET /api/wings`,
`POST /api/sync` and `GET`/`POST /api/settings`. Needs Node.js 20+.

```bash
npm install
.venv/bin/python app.py       # Flask on :5000, in one terminal
npm run dev                   # React UI on :5173, in another; /api goes to Flask
npm run typecheck             # TypeScript check
npm run build                 # production bundle in dist/
```

Agent guidance for working on it is in `AGENTS.md`.
