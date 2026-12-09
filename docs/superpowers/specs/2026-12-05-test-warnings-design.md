# Test warnings: design

Status: awaiting approval

## Intent and why

A PASS/FAIL badge does not tell a technician what to *do*. Examples from the sample data:
a wing passes with a 1% battery at 13.5 V; a wing fails only because the air is humid; the
same serial shows up with a different MAC address. The technician pastes the result into IFS
and moves on, so problems that need a human decision must be visible on the result itself.

Add warnings to each test, with plain instructions on what to do.

## Goals

- Show warnings on the test detail page, and a warning marker in the test list.
- Every limit is a setting in `config.json`. Each is optional: a missing key uses the default,
  and a rule can be switched off.
- Warnings are separate from PASS/FAIL (a PASS can carry a red warning).

## Non-goals

- Warnings are not added to the COPY FOR IFS text.
- No acknowledging/"confirm" button and no stored confirmations (no logins, so no audit trail).
- No email/popup notifications, no charts or trend analysis (possible later).
- No change to the database, import or sync.

## Rules and defaults

| Warning | Level | Fires when | Message |
|---|---|---|---|
| Old firmware | red | firmware older than `firmware_min` (1.03.01) | This wing will not read on SmartCage. Ask Observers to upgrade the firmware. |
| Firmware unknown | amber | firmware blank or not a version number | Firmware version not readable. Check the wing. |
| MAC changed | amber | MAC differs from the previous test of the same serial (any jig, by timestamp) | PCB changed since the previous test of this wing (new MAC address). Confirm the correct serial number is assigned. |
| Battery voltage | red / amber | at or below `red_at_or_below` (13.5 V) / below `amber_below` (15 V) | Low battery voltage (x V). |
| Return voltage | red / amber | same limits, set separately | Low return voltage (x V). |
| High humidity | amber | above `humidity_above` (50 %) | Humidity x%. Try drying the wing, then inspect the PCB for signs of corrosion. |

Notes:
- Firmware versions are compared number by number (1.10.00 is newer than 1.03.01).
- The first test of a serial has no previous MAC, so no MAC warning.
- Missing numeric values (blank voltage/humidity) give no warning for that rule.
- The return voltage default follows the technician's first instruction (flag below 15 V).
  It would flag over half of the sample tests (typical return voltage is 14.3 to 14.7 V), so
  the owner will confirm it, and it is one setting to change.

## Configuration

```json
"warnings": {
  "firmware_min": "1.03.01",
  "mac_change": true,
  "battery_voltage": {"red_at_or_below": 13.5, "amber_below": 15.0},
  "return_voltage":  {"red_at_or_below": 13.5, "amber_below": 15.0},
  "humidity_above": 50
}
```

Any key may be left out (default used). `null` or `false` turns that rule off; inside a
voltage rule, `null` turns off just that level. Wrong types or unknown names stop the app at
startup with a clear message, like `pass_requires` does.

## Approaches considered

1. **Work out warnings when a page is shown, from the stored data (chosen, my call).**
   Changing a limit in `config.json` applies to all history at the next restart; no re-import,
   nothing stored that can go stale.
2. Work out warnings during import and store them in the database. Faster lists, but old tests
   keep old warnings when a limit changes and the database needs a migration.
3. A rules file or editable rules in the web page. More flexible, but far more than 5 rules need.

## UI

- Detail page: a coloured box above the report, one line per warning, red before amber.
- List page: a small ⚠ (red or amber, whichever is worst) next to the PASS/FAIL badge,
  with the warning text on hover.
- No warnings: nothing extra is shown.

## Left to the builder

Exact wording and styling, the `warnings.py` module layout, and the tests (rule by rule,
boundaries such as exactly 13.5 V and exactly 50 %, version comparison, config validation).
