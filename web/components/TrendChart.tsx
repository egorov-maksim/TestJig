/**
 * One wing's readings over its tests, grouped by failure/replacement: the shared chart
 * behind the voltage and current graphs.
 *
 * - Tests are evenly spaced by order, so same-sitting retests are not squashed.
 * - Lines join tests within one failure/replacement; a dotted divider separates them.
 * - Configured warning limits are dashed reference lines, labelled at the end.
 * - Identity is never color alone: the first series is a solid line + round dot, the
 *   second a dashed line + square, both named in the legend and the readout.
 * - A point past a limit gets a ring in that status color; the readout and the
 *   table view say so in words.
 * - Hover or arrow keys move a crosshair that snaps to the nearest test; the
 *   readout above the plot shows that test (the current test when idle).
 * - One unit, one axis: different units get separate charts.
 *
 * Colors are theme tokens, so the chart follows light/dark mode with no code.
 */
import {useMemo, useRef, useState} from 'react';
import type {KeyboardEvent, PointerEvent} from 'react';

import {HStack, VStack} from '@astryxdesign/core/Layout';
import {Text} from '@astryxdesign/core/Text';

import {stamp} from '../api';
import type {Analysis, Level, TrendPoint} from '../api';

const WIDTH = 720;
const HEIGHT = 260;
const LEFT = 44;
const RIGHT = 112; // room for limit labels
const TOP = 12;
const BOTTOM = 40;
const PLOT_W = WIDTH - LEFT - RIGHT;
const PLOT_H = HEIGHT - TOP - BOTTOM;

const LIMIT_COLOR: Record<Level, string> = {
  red: 'var(--color-border-error)',
  amber: 'var(--color-border-warning)',
};
const SURFACE = 'var(--color-background-body)';
const GRID = 'var(--color-border)';
const INK_SECONDARY = 'var(--color-text-secondary)';
const SVG_TEXT = {fontSize: 11, fill: INK_SECONDARY, fontFamily: 'var(--font-family-body)'};
const DASH = '6 4';

export interface TrendSeries {
  key: string;
  label: string;
  /** A categorical data token, e.g. var(--color-data-categorical-blue). */
  color: string;
  /** Second series: dashed line and square markers. */
  isSecondary?: boolean;
  value: (p: TrendPoint) => number | null;
  level: (p: TrendPoint) => Level | null;
  /** How a point past a limit is described, e.g. {red: 'below red limit', ...}. */
  levelWords: Record<Level, string>;
}

export interface TrendLimit {
  level: Level;
  value: number;
  /** Which series it applies to, for the line's tooltip. */
  appliesTo: string[];
  /** Short series name shown in the label, when the line is one series'. */
  tag?: string;
}

/** Limits of several series as one line each, merging equal ones. */
export function mergeLimits(
  limits: {series: string; level: Level; value: number | null; tag?: string}[],
): TrendLimit[] {
  const byKey = new Map<string, TrendLimit>();
  for (const {series, level, value, tag} of limits) {
    if (value == null) {
      continue;
    }
    const key = `${level}:${value}`;
    const old = byKey.get(key);
    const line = old ?? {level, value, appliesTo: [], tag};
    if (old && old.tag !== tag) {
      line.tag = undefined;
    }
    line.appliesTo.push(series);
    byKey.set(key, line);
  }
  return [...byKey.values()].sort((a, b) => a.value - b.value);
}

/** A round step giving at most ~6 grid lines. */
function niceStep(range: number): number {
  const raw = range / 5;
  const power = 10 ** Math.floor(Math.log10(raw));
  const unit = [1, 2, 5, 10].find(m => m * power >= raw) ?? 10;
  return unit * power;
}

function SeriesKey({series}: {series: TrendSeries}) {
  return (
    <svg width={24} height={12} viewBox="0 0 24 12" aria-hidden>
      <line
        x1={1}
        x2={23}
        y1={6}
        y2={6}
        style={{stroke: series.color, strokeWidth: 2}}
        strokeDasharray={series.isSecondary ? '4 3' : undefined}
      />
      <Marker series={series} cx={12} cy={6} />
    </svg>
  );
}

function LimitKey({level}: {level: Level}) {
  return (
    <svg width={24} height={12} viewBox="0 0 24 12" aria-hidden>
      <line
        x1={1}
        x2={23}
        y1={6}
        y2={6}
        style={{stroke: LIMIT_COLOR[level], strokeWidth: 1.5}}
        strokeDasharray="4 3"
      />
    </svg>
  );
}

function Marker({series, cx, cy}: {series: TrendSeries; cx: number; cy: number}) {
  const style = {fill: series.color, stroke: SURFACE, strokeWidth: 2};
  return series.isSecondary ? (
    <rect x={cx - 4.5} y={cy - 4.5} width={9} height={9} rx={1.5} style={style} />
  ) : (
    <circle cx={cx} cy={cy} r={4.5} style={style} />
  );
}

export function TrendChart({
  analysis,
  currentId,
  series,
  limits,
  unit,
  label,
  minRange = 1,
}: {
  analysis: Analysis;
  currentId: number;
  series: TrendSeries[];
  limits: TrendLimit[];
  /** Unit shown with values, e.g. "V" or "mA". */
  unit: string;
  /** What the chart shows, for screen readers. */
  label: string;
  /** Smallest value range on the axis, so flat readings are not magnified. */
  minRange?: number;
}) {
  const points = analysis.points;
  const svgRef = useRef<SVGSVGElement>(null);
  const currentIndex = Math.max(
    points.findIndex(p => p.id === currentId),
    0,
  );
  const [hover, setHover] = useState<number | null>(null);
  const active = hover ?? currentIndex;

  const scale = useMemo(() => {
    const values = points.flatMap(p =>
      series.map(s => s.value(p)).filter((v): v is number => v != null),
    );
    const pool = [...values, ...limits.map(l => l.value)];
    let lo = pool.length ? Math.min(...pool) : 0;
    let hi = pool.length ? Math.max(...pool) : minRange;
    if (hi - lo < minRange) {
      const mid = (hi + lo) / 2;
      lo = mid - minRange / 2;
      hi = mid + minRange / 2;
    }
    const pad = (hi - lo) * 0.08;
    return {lo: lo - pad, hi: hi + pad};
  }, [points, series, limits, minRange]);

  const x = (i: number) => LEFT + ((i + 0.5) * PLOT_W) / points.length;
  const y = (v: number) => TOP + ((scale.hi - v) / (scale.hi - scale.lo)) * PLOT_H;

  const step = niceStep(scale.hi - scale.lo);
  const ticks: number[] = [];
  for (let v = Math.ceil(scale.lo / step) * step; v <= scale.hi; v += step) {
    ticks.push(Number(v.toFixed(6)));
  }

  // Index ranges of each failure/replacement (points are oldest first).
  const groups = analysis.episodes.map(ep => {
    const first = points.findIndex(p => p.episode === ep.number);
    return {ep, first, last: first + ep.test_count - 1};
  });

  // Episode labels: number and date when there is room, else number, else every k-th.
  const centers = groups.map(g => (x(g.first) + x(g.last)) / 2);
  const spacing = centers.slice(1).reduce((m, c, i) => Math.min(m, c - centers[i]), PLOT_W);
  const full = spacing >= 100;
  const every = spacing >= 34 ? 1 : Math.ceil(34 / spacing);

  // Limit labels: skip one that would overlap the label below it.
  let lastLabelY = Infinity;
  const limitLabels = limits.map(l => {
    const ly = y(l.value);
    const show = Math.abs(lastLabelY - ly) >= 12;
    if (show) {
      lastLabelY = ly;
    }
    return show;
  });

  const indexAt = (clientX: number) => {
    const rect = svgRef.current!.getBoundingClientRect();
    const sx = ((clientX - rect.left) / rect.width) * WIDTH;
    const i = Math.floor(((sx - LEFT) / PLOT_W) * points.length);
    return Math.min(Math.max(i, 0), points.length - 1);
  };
  const onPointerMove = (e: PointerEvent<SVGSVGElement>) => setHover(indexAt(e.clientX));
  const onKeyDown = (e: KeyboardEvent<SVGSVGElement>) => {
    const moves: Record<string, number> = {ArrowLeft: -1, ArrowRight: 1};
    if (e.key in moves) {
      e.preventDefault();
      setHover(Math.min(Math.max(active + moves[e.key], 0), points.length - 1));
    } else if (e.key === 'Home' || e.key === 'End') {
      e.preventDefault();
      setHover(e.key === 'Home' ? 0 : points.length - 1);
    }
  };

  const point = points[active];
  const levelsShown = [...new Set(limits.map(l => l.level))];

  return (
    <VStack gap={3}>
      <HStack gap={5} vAlign="center" wrap="wrap">
        {series.map(s => (
          <HStack key={s.key} gap={2} vAlign="center">
            <SeriesKey series={s} />
            <Text color="secondary">{`${s.label} (${unit})`}</Text>
          </HStack>
        ))}
        {levelsShown.map(level => (
          <HStack key={level} gap={2} vAlign="center">
            <LimitKey level={level} />
            <Text color="secondary">{level === 'red' ? 'Red limit' : 'Amber limit'}</Text>
          </HStack>
        ))}
      </HStack>

      {point && (
        <HStack gap={4} vAlign="center" wrap="wrap">
          <Text weight="semibold" hasTabularNumbers>
            {`${stamp(point.test_timestamp)} · #${point.episode}`}
          </Text>
          {series.map(s => {
            const value = s.value(point);
            const level = s.level(point);
            return (
              <HStack key={s.key} gap={2} vAlign="center">
                <SeriesKey series={s} />
                <Text weight="semibold" hasTabularNumbers>
                  {value == null ? 'not measured' : `${value} ${unit}`}
                </Text>
                <Text color="secondary">{s.label + (level ? ` (${s.levelWords[level]})` : '')}</Text>
              </HStack>
            );
          })}
        </HStack>
      )}

      <svg
        ref={svgRef}
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={`${label} of ${points.length} tests in ${analysis.count} failures/replacements. Use the left and right arrow keys to read each test.`}
        tabIndex={0}
        style={{width: '100%', height: 'auto', display: 'block', touchAction: 'pan-y'}}
        onPointerMove={onPointerMove}
        onPointerLeave={() => setHover(null)}
        onKeyDown={onKeyDown}
        onBlur={() => setHover(null)}>
        {/* The current test's column. */}
        {points[currentIndex] && (
          <rect
            x={x(currentIndex) - PLOT_W / points.length / 2}
            y={TOP}
            width={PLOT_W / points.length}
            height={PLOT_H}
            style={{fill: 'var(--color-background-muted)'}}
          />
        )}

        {ticks.map(v => (
          <g key={v}>
            <line x1={LEFT} x2={WIDTH - RIGHT} y1={y(v)} y2={y(v)} style={{stroke: GRID, strokeWidth: 1}} />
            <text x={LEFT - 6} y={y(v) + 4} textAnchor="end" style={SVG_TEXT}>
              {v}
            </text>
          </g>
        ))}

        {limits.map((l, k) => (
          <g key={`${l.level}-${l.value}`}>
            <line
              x1={LEFT}
              x2={WIDTH - RIGHT}
              y1={y(l.value)}
              y2={y(l.value)}
              style={{stroke: LIMIT_COLOR[l.level], strokeWidth: 1.5}}
              strokeDasharray="5 4">
              <title>{`${l.level === 'red' ? 'Red' : 'Amber'} limit ${l.value} ${unit} (${l.appliesTo.join(', ').toLowerCase()})`}</title>
            </line>
            {limitLabels[k] && (
              <text x={WIDTH - RIGHT + 6} y={y(l.value) + 4} style={SVG_TEXT}>
                {l.tag ? `${l.tag} ${l.level} ${l.value}` : `${l.level === 'red' ? 'Red' : 'Amber'} ${l.value}`}
              </text>
            )}
          </g>
        ))}

        {/* Dividers between failures/replacements. */}
        {groups.slice(0, -1).map(g => {
          const gx = (x(g.last) + x(g.last + 1)) / 2;
          return (
            <line
              key={`div-${g.ep.number}`}
              x1={gx}
              x2={gx}
              y1={TOP}
              y2={HEIGHT - BOTTOM + 8}
              style={{stroke: INK_SECONDARY, strokeWidth: 1}}
              strokeDasharray="2 3"
            />
          );
        })}

        {/* Lines within each failure/replacement. */}
        {groups.flatMap(g =>
          series.map(s => {
            const pts = points
              .slice(g.first, g.last + 1)
              .map((p, k) => [g.first + k, s.value(p)] as const)
              .filter((pair): pair is readonly [number, number] => pair[1] != null);
            if (pts.length < 2) {
              return null;
            }
            return (
              <polyline
                key={`${s.key}-${g.ep.number}`}
                points={pts.map(([i, v]) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ')}
                style={{
                  fill: 'none',
                  stroke: s.color,
                  strokeWidth: 2,
                  strokeLinejoin: 'round',
                  strokeLinecap: 'round',
                }}
                strokeDasharray={s.isSecondary ? DASH : undefined}
              />
            );
          }),
        )}

        {/* Crosshair. */}
        {hover != null && (
          <line
            x1={x(hover)}
            x2={x(hover)}
            y1={TOP}
            y2={TOP + PLOT_H}
            style={{stroke: INK_SECONDARY, strokeWidth: 1}}
          />
        )}

        {/* Markers, with a status ring where a value is past a limit. */}
        {points.flatMap((p, i) =>
          series.map(s => {
            const v = s.value(p);
            if (v == null) {
              return null;
            }
            const level = s.level(p);
            return (
              <g key={`${p.id}-${s.key}`}>
                {level && (
                  <circle
                    cx={x(i)}
                    cy={y(v)}
                    r={8}
                    style={{fill: 'none', stroke: LIMIT_COLOR[level], strokeWidth: 2}}
                  />
                )}
                <Marker series={s} cx={x(i)} cy={y(v)} />
              </g>
            );
          }),
        )}

        {groups.map((g, k) =>
          k % every === 0 ? (
            <text
              key={`label-${g.ep.number}`}
              x={centers[k]}
              y={HEIGHT - 12}
              textAnchor="middle"
              style={SVG_TEXT}>
              {full ? `#${g.ep.number} ${g.ep.start.slice(0, 10)}` : `#${g.ep.number}`}
              <title>{g.ep.start.slice(0, 10)}</title>
            </text>
          ) : null,
        )}
      </svg>
    </VStack>
  );
}
