/**
 * The wing's current draw and charge current over its tests (see TrendChart).
 * Both are mA, so they share one axis. Current draw is shown as a size (the jig
 * writes it negative); charge current keeps its sign, so a drain shows below 0.
 * Current draw is purple, solid, round dots; charge current is green, dashed, squares.
 */
import {useMemo} from 'react';

import type {Analysis} from '../api';
import {TrendChart, mergeLimits} from './TrendChart';
import type {TrendSeries} from './TrendChart';

export const CURRENT_LABEL = {
  current_draw: 'Current draw',
  charge_current: 'Charge current',
} as const;

const SERIES: TrendSeries[] = [
  {
    key: 'current_draw',
    label: CURRENT_LABEL.current_draw,
    color: 'var(--color-data-categorical-purple)',
    value: p => p.current_draw,
    level: p => p.current_draw_level,
    levelWords: {red: 'above red limit', amber: 'above amber limit'},
  },
  {
    key: 'charge_current',
    label: CURRENT_LABEL.charge_current,
    color: 'var(--color-data-categorical-green)',
    isSecondary: true,
    value: p => p.charge_current,
    level: p => p.charge_current_level,
    levelWords: {red: 'below red limit', amber: 'below amber limit'},
  },
];

/** Whether any test of the wing has a current reading. */
export function hasCurrent(analysis: Analysis): boolean {
  return analysis.points.some(p => p.current_draw != null || p.charge_current != null);
}

export function CurrentChart({analysis, currentId}: {analysis: Analysis; currentId: number}) {
  const limits = useMemo(() => {
    const draw = analysis.limits.current_draw;
    const charge = analysis.limits.charge_current;
    return mergeLimits([
      {series: CURRENT_LABEL.current_draw, level: 'red', value: draw?.red_above ?? null, tag: 'Draw'},
      {series: CURRENT_LABEL.current_draw, level: 'amber', value: draw?.amber_above ?? null, tag: 'Draw'},
      {series: CURRENT_LABEL.charge_current, level: 'red', value: charge?.red_below ?? null, tag: 'Charge'},
      {series: CURRENT_LABEL.charge_current, level: 'amber', value: charge?.amber_below ?? null, tag: 'Charge'},
    ]);
  }, [analysis]);
  return (
    <TrendChart
      analysis={analysis}
      currentId={currentId}
      series={SERIES}
      limits={limits}
      unit="mA"
      label="Current draw and charge current"
      minRange={20}
    />
  );
}
