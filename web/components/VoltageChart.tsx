/**
 * The wing's battery and return voltage over its tests (see TrendChart).
 * Battery is blue, solid, round dots; return is orange, dashed, squares.
 */
import {useMemo} from 'react';

import {VOLTAGE_LABEL} from '../api';
import type {Analysis} from '../api';
import {TrendChart, mergeLimits} from './TrendChart';
import type {TrendSeries} from './TrendChart';

const SERIES: TrendSeries[] = [
  {
    key: 'battery_voltage',
    label: VOLTAGE_LABEL.battery_voltage,
    color: 'var(--color-data-categorical-blue)',
    value: p => p.battery_voltage,
    level: p => p.battery_level,
    levelWords: {red: 'at or below red limit', amber: 'below amber limit'},
  },
  {
    key: 'return_voltage',
    label: VOLTAGE_LABEL.return_voltage,
    color: 'var(--color-data-categorical-orange)',
    isSecondary: true,
    value: p => p.return_voltage,
    level: p => p.return_level,
    levelWords: {red: 'at or below red limit', amber: 'below amber limit'},
  },
];

export function VoltageChart({analysis, currentId}: {analysis: Analysis; currentId: number}) {
  const limits = useMemo(
    () =>
      mergeLimits(
        (['battery_voltage', 'return_voltage'] as const).flatMap(code => [
          {series: VOLTAGE_LABEL[code], level: 'red' as const, value: analysis.limits[code].red_at_or_below},
          {series: VOLTAGE_LABEL[code], level: 'amber' as const, value: analysis.limits[code].amber_below},
        ]),
      ),
    [analysis],
  );
  return (
    <TrendChart
      analysis={analysis}
      currentId={currentId}
      series={SERIES}
      limits={limits}
      unit="V"
      label="Battery and return voltage"
      minRange={1}
    />
  );
}
