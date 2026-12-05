# Failure/replacement history and voltage graphs: design

Status: approved by the owner in conversation (12 h gap confirmed; naming given)

## Intent and why

The owner wants to see whether the same wing keeps coming back because of the same
(voltage) problem, and how often it comes back. A wing is often tested several times in one
sitting, so counting every test would make one failure look like three. Tests are grouped into
**failures/replacements**: that is the owner's own name for each time a wing shows up for
testing. The words "visit" and "returned" are not used anywhere in the product.

## Goals

- On a wing's detail page: a summary, a table of its failures/replacements, and a voltage graph.
- Flag when the same voltage issue happens again, and when a wing fails/is replaced often.
- A "Repeat wings" page ranking wings by number of failures/replacements.

## Non-goals

- No other measurements graphed (capacity, humidity) for now. No fleet-wide trend charts.
- No database change or re-import. No external chart library (graphs are inline SVG, so they
  work offline).
- Only tests seen on these two jigs are counted.

## Definitions

- **Failure/replacement**: a group of one serial's tests where each test is at most
  `failure_gap_hours` (default 12) after the previous test of that serial. A longer gap starts a
  new one. Numbered #1 (oldest), #2, ... Tests are ordered by timestamp then id, across both jigs.
- Per failure/replacement: first and last test time, number of tests, result of its last test
  (PASS/FAIL as configured), days since the previous one (calendar days from the previous one's
  last test to this one's first test), and which voltage issues occurred in it (a battery or
  return voltage warning of any level, using the existing voltage limits).
- Summary: count, span in days from first to last start, and the average interval
  (span / (count - 1), rounded) when there are at least 2.

## Settings (`config.json`, all optional)

- `failure_gap_hours`: 12.
- `warnings.frequent_failures`: `{"count": 3, "days": 90}`; `null` turns it off.
- `warnings.repeat_issue`: `true`.

## New warnings (amber)

- **Frequent**: this test's failure/replacement is the Nth within the last `days` days, with
  N >= `count`. Message: `This wing has had {n} failures/replacements in the last {days} days.`
- **Same issue again**: a battery or return voltage issue in this failure/replacement that also
  happened in an earlier one. Message (one per kind, naming the most recent earlier one):
  `Same issue as before: low {battery|return} voltage was also recorded in failure/replacement #{k} ({date}).`
Both appear in the existing warning box and the ⚠ marker, and are not in the COPY FOR IFS text.

## UI

- Detail page, shown when the wing has 2 or more tests, below the warning box:
  1. Summary line: `3 failures/replacements in 46 days, every ~23 days on average`.
  2. Table, newest first: `#`, dates, tests, last result badge, days since previous, voltage issues.
     The current test's row is highlighted; each row links to that group's last test.
  3. Graph: one dot per test, battery and return voltage as two lines, evenly spaced by test order
     (so a same-day retest is not squashed), dividers and date labels between failures/replacements,
     the configured amber/red limits as dashed lines, points coloured red/amber when they breach.
     Hover shows the time and value.
- "Repeat wings" page (nav link): wings with 2 or more failures/replacements (`?min=N` to change),
  columns serial, count, first seen, last seen, average interval, last result; most first.

## Approaches considered

1. Work everything out when pages are shown from the stored tests (chosen, my call): no schema
   change, changes to the gap or limits apply to all history. One extra query per page.
2. Store failure/replacement numbers in the database: faster, but goes stale when the gap changes.
3. A JavaScript chart library: nicer interaction, but a download and a dependency for one graph.

## Left to the builder

Layout details, colours, exact SVG geometry, module layout (`episodes.py`, `charts.py`),
and tests.
