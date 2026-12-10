/**
 * Battery and return voltage of every test of one wing, grouped by
 * failure/replacement. The React counterpart of charts.py.
 *
 * - Tests are evenly spaced by order, so same-sitting retests are not squashed.
 * - Lines join tests within one failure/replacement; a dotted divider separates them.
 * - Configured warning limits are dashed reference lines, labelled at the end.
 * - Identity is never color alone: battery = solid line + round dot,
 *   return = dashed line + square, both named in the legend.
 * - A point below a limit gets a ring in that status color; the readout and the
 *   table view say so in words.
 * - Hover or arrow keys move a crosshair that snaps to the nearest test; the
 *   readout above the plot shows that test (the current test when idle).
 *
 * Colors are theme tokens (prebuilt astryx.css defines them), so the chart
 * follows light/dark mode with no code.
 */
import {useMemo, useRef, useState} from 'react';
import type {KeyboardEvent, PointerEvent} from 'react';

import {HStack, VStack} from '@astryxdesign/core/Layout';
import {Text} from '@astryxdesign/core/Text';

import {stamp, VOLTAGE_LABEL} from '../api';
import type {Analysis, Level, VoltageCode, VoltagePoint} from '../api';

const WIDTH = 720;
const HEIGHT = 260;
const LEFT = 40;
const RIGHT = 84; // room for limit labels
const TOP = 12;
const BOTTOM = 40;
const PLOT_W = WIDTH - LEFT - RIGHT;
const PLOT_H = HEIGHT - TOP - BOTTOM;

const SERIES_COLOR: Record<VoltageCode, string> = {
  // First two hues of the theme's categorical order.
  battery_voltage: 'var(--color-data-categorical-blue)',
  return_voltage: 'var(--color-data-categorical-orange)',
};
const RETURN_DASH = '6 4';
const LIMIT_COLOR: Record<Level, string> = {
  red: 'var(--color-border-error)',
  amber: 'var(--color-border-warning)',
};
const LEVEL_WORD: Record<Level, string> = {red: 'red limit', amber: 'amber limit'};
const SURFACE = 'var(--color-background-body)';
const GRID = 'var(--color-border)';
const INK_SECONDARY = 'var(--color-text-secondary)';
const SVG_TEXT = {fontSize: 11, fill: INK_SECONDARY, fontFamily: 'var(--font-family-body)'};

const valueOf = (p: VoltagePoint, code: VoltageCode) =>
  code === 'battery_voltage' ? p.battery_voltage : p.return_voltage;
const levelOf = (p: VoltagePoint, code: VoltageCode) =>
  code === 'battery_voltage' ? p.battery_level : p.return_level;

interface LimitLine {
  level: Level;
  value: number;
  codes: VoltageCode[];
}

function limitLines(analysis: Analysis): LimitLine[] {
  const byKey = new Map<string, LimitLine>();
  for (const code of ['battery_voltage', 'return_voltage'] as VoltageCode[]) {
    const limits = analysis.limits[code];
    const pairs: [Level, number | null][] = [
      ['red', limits.red_at_or_below],
      ['amber', limits.amber_below],
    ];
    for (const [level, value] of pairs) {
      if (value == null) {
        continue;
      }
      const key = `${level}:${value}`;
      const line = byKey.get(key) ?? {level, value, codes: []};
      line.codes.push(code);
      byKey.set(key, line);
    }
  }
  return [...byKey.values()].sort((a, b) => a.value - b.value);
}

function Readout({point}: {point: VoltagePoint}) {
  return (
    <HStack gap={4} vAlign="center" wrap="wrap">
      <Text weight="semibold" hasTabularNumbers>
        {`${stamp(point.test_timestamp)} · #${point.episode}`}
      </Text>
      {(['battery_voltage', 'return_voltage'] as VoltageCode[]).map(code => {
        const value = valueOf(point, code);
        const level = levelOf(point, code);
        return (
          <HStack key={code} gap={2} vAlign="center">
            <SeriesKey code={code} />
            <Text weight="semibold" hasTabularNumbers>
              {value == null ? '—' : `${value} V`}
            </Text>
            <Text color="secondary">
              {VOLTAGE_LABEL[code] + (level ? ` (below ${LEVEL_WORD[level]})` : '')}
            </Text>
          </HStack>
        );
      })}
    </HStack>
  );
}

/** A short stroke of the series, with its marker shape. */
function SeriesKey({code}: {code: VoltageCode}) {
  return (
    <svg width={24} height={12} viewBox="0 0 24 12" aria-hidden>
      <line
        x1={1}
        x2={23}
        y1={6}
        y2={6}
        style={{stroke: SERIES_COLOR[code], strokeWidth: 2}}
        strokeDasharray={code === 'return_voltage' ? '4 3' : undefined}
      />
      <Marker code={code} cx={12} cy={6} />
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

function Marker({code, cx, cy}: {code: VoltageCode; cx: number; cy: number}) {
  const style = {fill: SERIES_COLOR[code], stroke: SURFACE, strokeWidth: 2};
  return code === 'battery_voltage' ? (
    <circle cx={cx} cy={cy} r={4.5} style={style} />
  ) : (
    <rect x={cx - 4.5} y={cy - 4.5} width={9} height={9} rx={1.5} style={style} />
  );
}

export function VoltageChart({
  analysis,
  currentId,
}: {
  analysis: Analysis;
  currentId: number;
}) {
  const points = analysis.points;
  const svgRef = useRef<SVGSVGElement>(null);
  const currentIndex = Math.max(
    points.findIndex(p => p.id === currentId),
    0,
  );
  const [hover, setHover] = useState<number | null>(null);
  const active = hover ?? currentIndex;

  const limits = useMemo(() => limitLines(analysis), [analysis]);

  const scale = useMemo(() => {
    const values = points.flatMap(p =>
      [p.battery_voltage, p.return_voltage].filter((v): v is number => v != null),
    );
    const pool = [...values, ...limits.map(l => l.value)];
    let lo = pool.length ? Math.min(...pool) - 0.5 : 10;
    let hi = pool.length ? Math.max(...pool) + 0.5 : 18;
    if (hi - lo < 1) {
      lo -= 0.5;
      hi += 0.5;
    }
    return {lo, hi};
  }, [points, limits]);

  const x = (i: number) => LEFT + ((i + 0.5) * PLOT_W) / points.length;
  const y = (v: number) => TOP + ((scale.hi - v) / (scale.hi - scale.lo)) * PLOT_H;

  const ticks: number[] = [];
  const step = scale.hi - scale.lo <= 8 ? 1 : 2;
  for (let v = Math.ceil(scale.lo); v <= Math.floor(scale.hi); v += step) {
    ticks.push(v);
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

  const current = points[currentIndex];
  const levelsShown = [...new Set(limits.map(l => l.level))];

  return (
    <VStack gap={3}>
      <HStack gap={5} vAlign="center" wrap="wrap">
        {(['battery_voltage', 'return_voltage'] as VoltageCode[]).map(code => (
          <HStack key={code} gap={2} vAlign="center">
            <SeriesKey code={code} />
            <Text color="secondary">{`${VOLTAGE_LABEL[code]} (V)`}</Text>
          </HStack>
        ))}
        {levelsShown.map(level => (
          <HStack key={level} gap={2} vAlign="center">
            <LimitKey level={level} />
            <Text color="secondary">{level === 'red' ? 'Red limit' : 'Amber limit'}</Text>
          </HStack>
        ))}
      </HStack>

      <Readout point={points[active]} />

      <svg
        ref={svgRef}
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={`Battery and return voltage of ${points.length} tests in ${analysis.count} failures/replacements. Use the left and right arrow keys to read each test.`}
        tabIndex={0}
        style={{width: '100%', height: 'auto', display: 'block', touchAction: 'pan-y'}}
        onPointerMove={onPointerMove}
        onPointerLeave={() => setHover(null)}
        onKeyDown={onKeyDown}
        onBlur={() => setHover(null)}>
        {/* The current test's column. */}
        {current && (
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
              <title>{`${l.level === 'red' ? 'Red' : 'Amber'} limit ${l.value} V (${l.codes.map(c => VOLTAGE_LABEL[c].toLowerCase()).join(', ')})`}</title>
            </line>
            {limitLabels[k] && (
              <text x={WIDTH - RIGHT + 6} y={y(l.value) + 4} style={SVG_TEXT}>
                {`${l.level === 'red' ? 'Red' : 'Amber'} ${l.value}`}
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
          (['battery_voltage', 'return_voltage'] as VoltageCode[]).map(code => {
            const pts = points
              .slice(g.first, g.last + 1)
              .map((p, k) => [g.first + k, valueOf(p, code)] as const)
              .filter((pair): pair is readonly [number, number] => pair[1] != null);
            if (pts.length < 2) {
              return null;
            }
            return (
              <polyline
                key={`${code}-${g.ep.number}`}
                points={pts.map(([i, v]) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ')}
                style={{
                  fill: 'none',
                  stroke: SERIES_COLOR[code],
                  strokeWidth: 2,
                  strokeLinejoin: 'round',
                  strokeLinecap: 'round',
                }}
                strokeDasharray={code === 'return_voltage' ? RETURN_DASH : undefined}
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

        {/* Markers, with a status ring where a value is below a limit. */}
        {points.flatMap((p, i) =>
          (['battery_voltage', 'return_voltage'] as VoltageCode[]).map(code => {
            const v = valueOf(p, code);
            if (v == null) {
              return null;
            }
            const level = levelOf(p, code);
            return (
              <g key={`${p.id}-${code}`}>
                {level && (
                  <circle
                    cx={x(i)}
                    cy={y(v)}
                    r={8}
                    style={{fill: 'none', stroke: LIMIT_COLOR[level], strokeWidth: 2}}
                  />
                )}
                <Marker code={code} cx={x(i)} cy={y(v)} />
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
