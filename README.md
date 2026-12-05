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

## Configuration (`config.json`)

| Key | Default | Meaning |
|---|---|---|
| `jigs` | `[]` | List of `{name, host, port, username, password}` |
| `sync_interval_seconds` | `15` | Background sync period |
| `remote_dir` | `/PALM/Files/Activity` | Folder on the jigs |
| `file_pattern` | `Activity_Test_*.txt` | Which files to import |
| `pass_requires` | all four approvals | Flags that must be 1 for PASS (see above) |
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
