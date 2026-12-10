/**
 * Types, fetchers and formatting for the Flask JSON API (app.py, `/api/...`).
 * Field names match the `tests` table in models.py.
 */

export type Result = 'pass' | 'fail' | null;
export type Level = 'red' | 'amber';

export interface TestWarning {
  level: Level;
  code: string;
  message: string;
}

export interface TestRow extends Record<string, unknown> {
  id: number;
  serial_no: string;
  /** ISO local time, e.g. 2026-12-02T06:57:14. Sorts as text. */
  test_timestamp: string;
  product: string | null;
  firmware_version: string | null;
  mac_address: string | null;
  lqi: number | null;
  battery_voltage: number | null;
  return_voltage: number | null;
  battery_capacity: number | null;
  jig: string;
  /** null when no PASS rule is configured (`pass_requires: []`). */
  result: Result;
  /** Red first, as the server orders them. */
  warnings: TestWarning[];
}

export interface JigStatus {
  name: string;
  host: string;
  last_success: string | null;
  last_error: string | null;
}

export interface TestsResponse {
  q: string;
  page: number;
  has_more: boolean;
  tests: TestRow[];
  jigs: JigStatus[];
  interval_seconds: number;
}

export interface SyncResponse {
  new_tests: number;
  errors: Record<string, string>;
}

export type VoltageCode = 'battery_voltage' | 'return_voltage';

export interface Episode extends Record<string, unknown> {
  number: number;
  start: string;
  end: string;
  test_count: number;
  last_id: number;
  last_result: Result;
  /** Calendar days since the previous failure/replacement ended. */
  gap_days: number | null;
  issues: VoltageCode[];
  includes_current: boolean;
}

/** One test of the wing, as plotted in the voltage and current charts. */
export interface TrendPoint extends Record<string, unknown> {
  id: number;
  test_timestamp: string;
  episode: number;
  battery_voltage: number | null;
  battery_level: Level | null;
  return_voltage: number | null;
  return_level: Level | null;
  /** mA, as a size (the jig writes it negative). */
  current_draw: number | null;
  current_draw_level: Level | null;
  /** mA; below 0 means the battery drained instead of charging. */
  charge_current: number | null;
  charge_current_level: Level | null;
}

export interface VoltageLimits {
  red_at_or_below: number | null;
  amber_below: number | null;
}

export interface Analysis {
  count: number;
  span_days: number | null;
  avg_interval_days: number | null;
  /** Oldest first. */
  episodes: Episode[];
  /** Every test of the wing, oldest first. */
  points: TrendPoint[];
  limits: Record<VoltageCode, VoltageLimits> & {
    current_draw: {red_above: number | null; amber_above: number | null};
    charge_current: {red_below: number | null; amber_below: number | null};
  };
}

export interface TestDetailResponse {
  test: TestRow;
  ifs_report: string;
  /** The report's lines as [name, value], in file order. */
  fields: [string, string][];
  /** Newest first. */
  history: TestRow[];
  /** null when the wing has fewer than 2 tests. */
  analysis: Analysis | null;
}

/** One wing on the frequently repaired or tested wings page (/api/wings). */
export interface WingRow extends Record<string, unknown> {
  serial_no: string;
  /** Failures/replacements: groups of tests within gap_hours of each other. */
  count: number;
  first: string;
  last: string;
  /** null with one failure/replacement; 0 when they were on the same day. */
  avg_interval_days: number | null;
  last_id: number;
  last_result: Result;
}

export interface WingsResponse {
  min: number;
  page: number;
  has_more: boolean;
  gap_hours: number;
  /** Most failures/replacements first, then most recent. */
  wings: WingRow[];
}

async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (res.status === 404) {
    throw new NotFoundError();
  }
  if (!res.ok) {
    throw new Error(`The server answered ${res.status}.`);
  }
  return res.json();
}

export class NotFoundError extends Error {
  constructor() {
    super('Not found.');
  }
}

/** Id of the newest stored test (0 when none). Polled so the list shows new tests by itself. */
export function fetchLatestId(): Promise<{id: number}> {
  return getJson('/api/latest');
}

export function fetchTests(q: string, page: number): Promise<TestsResponse> {
  const params = new URLSearchParams({page: String(page)});
  if (q !== '') {
    params.set('q', q);
  }
  return getJson(`/api/tests?${params}`);
}

export function fetchTest(id: number): Promise<TestDetailResponse> {
  return getJson(`/api/tests/${id}`);
}

export function fetchWings(min: number, page: number): Promise<WingsResponse> {
  return getJson(`/api/wings?${new URLSearchParams({min: String(min), page: String(page)})}`);
}

export const testUrl = (id: number) => `/test/${id}`;

// ============= FORMATTING =============

export const day = (ts: string) => ts.slice(0, 10);
export const hhmm = (ts: string) => ts.slice(11, 16);
/** "2026-12-02T06:57:14" -> "2026-12-02 06:57" */
export const stamp = (ts: string) => `${day(ts)} ${hhmm(ts)}`;

export const RESULT_LABEL: Record<'pass' | 'fail', string> = {
  pass: 'Pass',
  fail: 'Fail',
};

export const VOLTAGE_LABEL: Record<VoltageCode, string> = {
  battery_voltage: 'Battery voltage',
  return_voltage: 'Return voltage',
};

export function worstLevel(warnings: TestWarning[]): Level | null {
  if (warnings.some(w => w.level === 'red')) {
    return 'red';
  }
  return warnings.length > 0 ? 'amber' : null;
}

export function measurement(value: number | null, unit = ''): string {
  return value == null ? '—' : `${value}${unit}`;
}

export const days = (n: number) => (n === 1 ? '1 day' : `${n} days`);

// ============= SETTINGS =============

export interface WarningRules {
  firmware_min: string | null;
  mac_change: boolean;
  battery_voltage: VoltageLimits;
  return_voltage: VoltageLimits;
  humidity_above: number | null;
  /** Amber when humidity reads 0 % or temperature -20 °C or lower. */
  sensor_not_reading: boolean;
  frequent_failures: {count: number; days: number} | null;
  /** true = any level counts as a repeat; 'red' = only red-level issues. */
  repeat_issue: boolean | 'red';
  /** Battery capacity, %. */
  battery_capacity: {red_below: number | null; amber_below: number | null};
  /** Current draw, mA, as a size (the jig writes it negative). */
  current_draw: {red_above: number | null; amber_above: number | null};
  /** Charge current, mA. Red below 0 means the battery drains instead of charging. */
  charge_current: {red_below: number | null; amber_below: number | null};
  lqi_below: number | null;
  /** Degrees, either sign. */
  calibration_offset_above: number | null;
}

/** A jig as config.json holds it. `password` is ******** when one is saved (kept unless retyped). */
export interface JigSettings extends Record<string, unknown> {
  name: string;
  host: string;
  username?: string;
  password?: string;
}

/** The settings the Settings page edits (the rest of config.json stays as it is). */
export interface FormSettings {
  warnings: WarningRules;
  failure_gap_hours: number;
  pass_requires: string[];
  sync_interval_seconds: number;
  jigs: JigSettings[];
}

export const PASSWORD_MASK = '********';

/** /api/settings */
export interface SettingsResponse {
  settings: FormSettings;
  path: string;
  /** false: config.json does not exist yet (saving creates it). */
  exists: boolean;
  /** Only the computer running the app may save. */
  editable: boolean;
}

export interface SettingsSaved extends SettingsResponse {
  /** Settings that changed but only apply after a restart. */
  restart_needed: string[];
}

export function fetchSettings(): Promise<SettingsResponse> {
  return getJson('/api/settings');
}

/** Thrown by saveSettings when the settings password is wrong. */
export class WrongPasswordError extends Error {}

/** Save the settings with the settings password. Throws WrongPasswordError, or an Error with
 * the server's reason (a bad value). */
export async function saveSettings(settings: FormSettings, password: string): Promise<SettingsSaved> {
  const res = await fetch('/api/settings', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({settings, password}),
  });
  const body = await res.json().catch(() => null);
  if (res.status === 401) {
    throw new WrongPasswordError(body?.error ?? 'Wrong password.');
  }
  if (!res.ok) {
    throw new Error(body?.error ?? `The server answered ${res.status}.`);
  }
  return body;
}
