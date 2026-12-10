# SmartWing Test Retrieval: setup guide for technicians

## 1. Install (once)

1. Install **Docker Desktop** (docker.com) and start it. On Windows, accept the WSL 2 setup it offers.
2. Download the app: open https://github.com/egorov-maksim/TestJig, click **Code → Download ZIP**, then right-click the ZIP → **Extract All** to e.g. `C:\SmartWing`.
3. Open **Command Prompt** in that folder (type `cmd` in the folder's address bar) and run:
   ```
   docker compose up -d --build
   ```
   The first time this takes a few minutes.
4. Open http://localhost:5000 → **Settings** → **Jigs**. Replace `CHANGE_ME` with each jig's username and password: Jig 1 `[name]`, Jig 2 `[name]`. Press **Save**, then run `docker compose restart`.

Updating later: download the ZIP again, extract it over the old folder, and run `docker compose up -d --build` again. The `data` folder (settings, passwords and all tests) is kept; back it up now and then.

## 2. Start and stop

- It starts by itself with Docker Desktop (and after a crash). Open http://localhost:5000 and bookmark it. Other PCs: `http://<this PC's IP>:5000`.
- **Stop:** `docker compose down`. **Start:** `docker compose up -d` (in the app folder).
- **Problems:** `docker compose logs -f` shows live output; `data\smartwing.log` keeps it.
- The top of **Latest tests** shows each jig's last sync (every 15 s). **Sync now** forces one. New tests appear on their own. Click a column heading to sort. A jig error means it is unreachable (check network/IP).
- Settings can be saved only on this PC. To allow other PCs, add them to `SMARTWING_SETTINGS_FROM` in `compose.yaml` and run `docker compose up -d`.

## 3. Daily use

1. Type the serial (`W39457` or just `39457`) in the search box → **Search**.
2. Click the test, press **Copy for IFS**, paste into the IFS work order. Every parameter is one line, blanks included.
3. Both jigs are shown together; repeat tests of the same wing are all kept.
4. Pass/Fail follows the approvals ticked under **Settings → Failures and PASS**.

## 4. Warnings (above the report, dot in lists)

Red = act now, amber = check.

| Warning | Meaning / action |
|---|---|
| Old firmware (below 1.03.01) | Red. Wing will not read on SmartCage. Ask Observers to upgrade the firmware. |
| MAC address changed | Confirm the correct serial number is assigned to this wing. |
| Battery voltage ≤ 13.5 V | Red. Below 15 V: amber. Healthy is about 16.4 V. |
| Return voltage ≤ 13.5 V | Red. Below 14 V: amber. |
| Sensor not reading | Humidity 0 % or temperature -20 °C or lower: check the environmental sensor. |
| Low battery capacity / high current draw / not charging / weak radio link | See the message; limits are on the Settings page. |
| Humidity above 50 | Try to dry the wing or inspect the PCB for corrosion. |
| N failures/replacements in 90 days | Amber. Wing keeps coming back. |
| Same issue as before | Low voltage was also recorded in an earlier failure/replacement. |

Limits can be changed or switched off on the **Settings** page; they apply at once.

## 5. History and frequently repaired or tested wings (new)

- **Failure/replacement:** tests of one wing less than 12 hours apart count as one; a longer gap starts a new one (`failure_gap_hours`).
- On a test page, the wing's history is on the right; below the report are its failures/replacements and the battery/return voltage graph (dashed lines = limits, coloured dots = breaches).
- **List of frequently repaired or tested wings** (small link below the latest tests) ranks wings by number of failures/replacements. Use `/wings?min=3` for a higher cut-off; 100 per page, Next/Previous at the bottom.
- If the "same issue" warning is too frequent, set **Same issue as before** to **Red only** on the Settings page.

## 6. Troubleshooting

- *Page won't open:* is Docker Desktop running? Run `docker compose ps` (should say `healthy`) and `docker compose logs`.
- *Jig shows error:* ping the jig IP (10.31.146.130 / .132), check its password under **Settings → Jigs**.
- *Settings are read-only:* you are on another PC; see "Settings can be saved only on this PC" above.
