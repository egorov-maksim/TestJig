"""Inline-SVG voltage graph for one wing (no JavaScript, no downloads, works offline)."""
import math
from html import escape

from markupsafe import Markup

WIDTH, HEIGHT = 720, 280
LEFT, RIGHT, TOP, BOTTOM = 52, 16, 30, 46
SERIES = (("battery", "battery_voltage"), ("return", "return_voltage"))


def _level(value, limits):
    if value is None:
        return None
    if limits["red_at_or_below"] is not None and value <= limits["red_at_or_below"]:
        return "red"
    if limits["amber_below"] is not None and value < limits["amber_below"]:
        return "amber"
    return None


def voltage_chart(analysis, settings):
    """Battery and return voltage of every test, grouped by failure/replacement.

    Dots are evenly spaced by test order (so same-sitting retests are not squashed together),
    dividers separate failures/replacements, and the configured limits are drawn as dashed lines.
    Returns an empty ``Markup`` when the wing has fewer than 2 tests.
    """
    tests = [row for ep in analysis.episodes for row in ep.tests]
    if len(tests) < 2:
        return Markup("")

    limit_lines = sorted({
        (level, limits[key])
        for _label, column in SERIES for limits in [settings[column]]
        for level, key in (("red", "red_at_or_below"), ("amber", "amber_below"))
        if limits[key] is not None
    }, key=lambda item: item[1])
    values = [r[col] for r in tests for _l, col in SERIES if r[col] is not None]
    pool = values + [v for _level_name, v in limit_lines]
    lo, hi = (min(pool) - 0.5, max(pool) + 0.5) if pool else (10.0, 18.0)
    if hi - lo < 1:
        lo, hi = lo - 0.5, hi + 0.5

    plot_w, plot_h = WIDTH - LEFT - RIGHT, HEIGHT - TOP - BOTTOM
    x = lambda i: LEFT + (i + 0.5) * plot_w / len(tests)
    y = lambda v: TOP + (hi - v) / (hi - lo) * plot_h

    out = [f'<svg class="voltage-chart" viewBox="0 0 {WIDTH} {HEIGHT}" xmlns="http://www.w3.org/2000/svg" '
           f'role="img" aria-label="Battery and return voltage history">']
    step = 1 if hi - lo <= 8 else 2
    for v in range(math.ceil(lo), math.floor(hi) + 1, step):
        out.append(f'<line class="grid" x1="{LEFT}" x2="{WIDTH - RIGHT}" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
                   f'<text class="tick" x="{LEFT - 6}" y="{y(v) + 4:.1f}" text-anchor="end">{v}</text>')
    for level, value in limit_lines:
        out.append(f'<line class="limit-{level}" x1="{LEFT}" x2="{WIDTH - RIGHT}" y1="{y(value):.1f}" y2="{y(value):.1f}">'
                   f'<title>{level} limit {value:g} V</title></line>')
    out.append(f'<text class="legend" x="{LEFT}" y="16">● battery voltage    ○ return voltage    (V)</text>')

    index, labels = 0, []
    for ep in analysis.episodes:
        first = index
        for label, column in SERIES:
            points = [(x(first + k), y(r[column])) for k, r in enumerate(ep.tests) if r[column] is not None]
            if len(points) >= 2:
                out.append(f'<polyline class="line-{label}" points="' + " ".join(f"{px:.1f},{py:.1f}" for px, py in points) + '"/>')
        for k, row in enumerate(ep.tests):
            for label, column in SERIES:
                value = row[column]
                if value is None:
                    continue
                breach = _level(value, settings[column])
                classes = f"pt-{label}" + (f" breach-{breach}" if breach else "")
                stamp = escape(str(row["test_timestamp"]).replace("T", " "))
                out.append(f'<circle class="{classes}" cx="{x(first + k):.1f}" cy="{y(value):.1f}" r="4.5">'
                           f'<title>{stamp} {label} {value:g} V</title></circle>')
        index += len(ep.tests)
        labels.append((ep.number, (ep.start or "")[:10], (x(first) + x(index - 1)) / 2))
        if ep.number < len(analysis.episodes):
            gx = (x(index - 1) + x(index)) / 2
            out.append(f'<line class="divider" x1="{gx:.1f}" x2="{gx:.1f}" y1="{TOP}" y2="{HEIGHT - BOTTOM + 8}"/>')
    # Labels: number and date when there is room, just the number when crowded, every k-th when very crowded.
    spacing = min((b[2] - a[2] for a, b in zip(labels, labels[1:])), default=plot_w)
    full = spacing >= 100
    every = 1 if spacing >= 34 else math.ceil(34 / spacing)
    for k, (number, date, cx) in enumerate(labels):
        if k % every == 0:
            text = f"#{number} {escape(date)}" if full else f"#{number}"
            out.append(f'<text class="ep-label" x="{cx:.1f}" y="{HEIGHT - 12}" text-anchor="middle">'
                       f'{text}<title>{escape(date)}</title></text>')
    out.append("</svg>")
    return Markup("".join(out))
