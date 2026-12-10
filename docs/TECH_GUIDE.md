# SmartWing Test Retrieval: setup guide for technicians

## 1. Install (once)

1. Install **Python 3.10 or newer** from python.org. On the first screen tick **"Add python.exe to PATH"**.
2. Download the app: open https://github.com/egorov-maksim/TestJig, click **Code → Download ZIP**, then right-click the ZIP → **Extract All** to e.g. `C:\SmartWing`. (Updating later: download the ZIP again, extract over the old folder. Keep your `config.json` and `smartwing.db`; they are not in the ZIP.)
3. Open **Command Prompt** in that folder (type `cmd` in the folder's address bar) and run:
   ```
   python -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   copy config.example.json config.json
   ```
4. Open `config.json` in Notepad. For each jig replace `CHANGE_ME` with the password: Jig 1 `[name]`, Jig 2 `[name]`. Save.
5. Check the connection (optional): `.venv\Scripts\python sync.py`. It should list new tests without errors.

## 2. Start and stop

- **`start-hidden.vbs`** (double-click): runs invisibly. Open http://127.0.0.1:5000 and bookmark it.
- **`stop.bat`**: stops it.
- **Start at login:** `Win+R` → `shell:startup` → put a shortcut to `start-hidden.vbs` there.
- Problems: run `start.bat` instead (shows live output) or read `smartwing.log`.
- The footer shows each jig's last sync (every 15 s). **Sync now** forces one and returns to the main list. Click any column heading to sort a table. Red dot = jig unreachable (check network/IP).

## 3. Daily use

1. Type the serial (`W39457` or just `39457`) in the search box → **Search**.
2. Click the test, press **COPY FOR IFS**, paste into the IFS work order. Every parameter is one line, blanks included.
3. Both jigs are shown together; repeat tests of the same wing are all kept.
4. The PASS/FAIL badge follows the rule in `config.json` (`pass_requires`).

## 4. Warnings (box above the report, ⚠ marker in lists)

Red = act now, amber = check.

| Warning | Meaning / action |
|---|---|
| Old firmware (below 1.03.01) | Red. Wing will not read on SmartCage. Ask Observers to upgrade the firmware. |
| MAC address changed | Confirm the correct serial number is assigned to this wing. |
| Battery / return voltage ≤ 13.5 V | Red. Below 15 V: amber. Healthy is about 16.4 V. |
| Humidity above 50 | Try to dry the wing or inspect the PCB for corrosion. |
| N failures/replacements in 90 days | Amber. Wing keeps coming back. |
| Same issue as before | Low voltage was also recorded in an earlier failure/replacement. |

Limits can be changed or switched off (`null`) under `warnings` in `config.json`. Restart (stop.bat, then start) after editing.

## 5. History and frequently repaired or tested wings (new)

- **Failure/replacement:** tests of one wing less than 12 hours apart count as one; a longer gap starts a new one (`failure_gap_hours`).
- At the bottom of a test page, expand **History** to see the failures/replacements table and the battery/return voltage graph (dashed lines = limits, coloured dots = breaches). It is collapsed by default so COPY FOR IFS stays first.
- **List of frequently repaired or tested wings** (small link in the footer) ranks wings by number of failures/replacements. Use `/wings?min=3` for a higher cut-off; 100 per page, Next/Previous at the bottom.
- If the "same issue" warning is too frequent, set `"repeat_issue": "red"` so only voltage ≤ 13.5 V counts.

## 6. Troubleshooting

- *Page won't open:* run `start.bat` and read the message; check `smartwing.log`.
- *Jig shows error:* ping the jig IP (10.31.146.130 / .132), check password in `config.json`.
- *"python not found":* reinstall Python with "Add to PATH" ticked.
