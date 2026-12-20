#!/usr/bin/env python3
"""svgplot.py — minimal pure-stdlib SVG chart primitives for Phase 11 figures
(TASK-A7-004, plan §11.1).

matplotlib/numpy are NOT available in this environment (declared boundary —
no new deps without A0 ruling), so figures are code-generated SVG + CSV data
tables. Every chart carries: axis labels with units, a legend, tick labels,
and a source note (source run IDs / generating script). Charts are generated,
never manually edited afterwards.

Coordinate convention: SVG y grows downward; each primitive takes data-space
values and maps them onto the plot rectangle.
"""

from __future__ import annotations

# --- palette (colorblind-safe, dark on white) ------------------------------
PALETTE = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9"]


def _esc(s) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def document(
    width: int,
    height: int,
    title: str,
    source_note: str,
    extra_notes: list[str] | None = None,
) -> str:
    """SVG document shell: title, plot area header, source note footer."""
    notes = list(extra_notes or [])
    foot_y = height - 34
    note_lines = [source_note] + notes
    head = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="DejaVu Sans, Arial, sans-serif">',
        f'<rect width="{width}" height="{height}" fill="white"/>',
        f'<text x="{width / 2}" y="24" text-anchor="middle" font-size="16" '
        f'font-weight="bold">{_esc(title)}</text>',
    ]
    foot = [
        f'<text x="12" y="{foot_y + i * 13}" font-size="10" fill="#333333">'
        f"{_esc(n)}</text>"
        for i, n in enumerate(note_lines)
    ]
    return "\n".join(head) + "\n" + "\n".join(foot) + "\n</svg>\n"


def assemble(
    width: int,
    height: int,
    title: str,
    source_note: str,
    body: str,
    extra_notes: list[str] | None = None,
) -> str:
    """Complete SVG document: title header + body fragments + source footer."""
    notes = list(extra_notes or [])
    foot_y = height - 34
    note_lines = [source_note] + notes
    head = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="DejaVu Sans, Arial, sans-serif">',
        f'<rect width="{width}" height="{height}" fill="white"/>',
        f'<text x="{width / 2}" y="24" text-anchor="middle" font-size="16" '
        f'font-weight="bold">{_esc(title)}</text>',
    ]
    foot = [
        f'<text x="12" y="{foot_y + i * 13}" font-size="10" fill="#333333">'
        f"{_esc(n)}</text>"
        for i, n in enumerate(note_lines)
    ]
    return "\n".join(head) + "\n" + body + "\n" + "\n".join(foot) + "\n</svg>\n"


def _frame(l: int, r: int, t: int, b: int) -> str:
    return (
        f'<line x1="{l}" y1="{t}" x2="{l}" y2="{b}" stroke="#333"/>'
        f'<line x1="{l}" y1="{b}" x2="{r}" y2="{b}" stroke="#333"/>'
    )


def _ylabel(x: int, ymid: int, text: str) -> str:
    return (
        f'<text x="{x}" y="{ymid}" font-size="12" text-anchor="middle" '
        f'transform="rotate(-90 {x} {ymid})">{_esc(text)}</text>'
    )


def _ticks(vals, lo, hi, out_w, out_h, bottom, left, fmt="{:.2f}", n=5) -> list[str]:
    g = []
    for i in range(n + 1):
        v = lo + (hi - lo) * i / n
        y = bottom - (v - lo) / (hi - lo) * out_h if hi > lo else bottom
        g.append(
            f'<line x1="{left - 4}" y1="{y:.1f}" x2="{left}" y2="{y:.1f}" stroke="#333"/>'
        )
        g.append(
            f'<text x="{left - 6}" y="{y + 4:.1f}" font-size="10" text-anchor="end">{fmt.format(v)}</text>'
        )
    return g


def categorical_bars(
    values,
    labels,
    errors=None,
    *,
    width=860,
    height=460,
    xlabel="",
    ylabel="",
    title_extra=None,
    legend=None,
    fmt_y="{:.3f}",
    color_by_label=False,
    note_fmt=None,
):
    """One categorical value per label with optional symmetric error bars.

    values/errors: sequences of floats (or None entries -> no bar/error).
    Returns (svg_fragment, ). Legend: list of (label, color) or None.
    """
    l, r, t, b = 80, width - 30, 46, height - 96
    out_w, out_h = r - l, b - t
    vmax = max(
        [v for v in values if v is not None]
        + [
            (v + (e or 0))
            for v, e in zip(values, errors or [0] * len(values))
            if v is not None
        ]
        + [1e-9]
    )
    hi = vmax * 1.15
    n = len(values)
    slot = out_w / n
    bw = slot * 0.56
    frag = [_frame(l, r, t, b), _ylabel(24, (t + b) / 2, ylabel)]
    frag += _ticks(None, 0, hi, out_w, out_h, b, l, fmt_y)
    frag.append(
        f'<text x="{(l + r) / 2}" y="{b + 34}" font-size="12" text-anchor="middle">{_esc(xlabel)}</text>'
    )
    for i, (v, lab) in enumerate(zip(values, labels)):
        cx = l + slot * (i + 0.5)
        color = PALETTE[i % len(PALETTE)] if color_by_label else PALETTE[0]
        if v is not None and v > 0:
            h = v / hi * out_h
            frag.append(
                f'<rect x="{cx - bw / 2:.1f}" y="{b - h:.1f}" width="{bw:.1f}" '
                f'height="{h:.1f}" fill="{color}" opacity="0.85"/>'
            )
        elif v == 0:
            frag.append(
                f'<line x1="{cx - bw / 2:.1f}" y1="{b}" x2="{cx + bw / 2:.1f}" y2="{b}" '
                f'stroke="{color}" stroke-width="3"/>'
            )
        if errors and errors[i] is not None:
            e = errors[i]
            yv = b - (v / hi * out_h) if v else b
            ye = (v + e) / hi * out_h if v else e / hi * out_h
            frag.append(
                f'<line x1="{cx:.1f}" y1="{yv - ye:.1f}" x2="{cx:.1f}" y2="{yv:.1f}" stroke="#111"/>'
            )
            for yy in (yv - ye, yv):
                frag.append(
                    f'<line x1="{cx - 5:.1f}" y1="{yy:.1f}" x2="{cx + 5:.1f}" y2="{yy:.1f}" stroke="#111"/>'
                )
        frag.append(
            f'<text x="{cx:.1f}" y="{b + 16}" font-size="10" text-anchor="middle" '
            f'transform="rotate(-18 {cx:.1f} {b + 16})">{_esc(lab)}</text>'
        )
        if note_fmt and v is not None:
            frag.append(
                f'<text x="{cx:.1f}" y="{b - (v / hi * out_h) - 6:.1f}" font-size="10" '
                f'text-anchor="middle">{_esc(note_fmt(v))}</text>'
            )
    if legend:
        lx = l + 8
        for j, (lab, color) in enumerate(legend):
            yy = t + 6 + j * 16
            frag.append(
                f'<rect x="{lx}" y="{yy - 8}" width="10" height="10" fill="{color}"/>'
            )
            frag.append(
                f'<text x="{lx + 14}" y="{yy + 1}" font-size="10">{_esc(lab)}</text>'
            )
    return "\n".join(frag)


def dot_plot(
    points,
    labels,
    *,
    width=860,
    height=440,
    xlabel="",
    ylabel="",
    ref_line=None,
    ref_label="",
    fmt_y="{:.1f}",
    color_by_label=False,
):
    """One dot per labeled observation; optional horizontal reference line.

    points: floats (same length as labels).
    """
    l, r, t, b = 90, width - 30, 46, height - 96
    out_w, out_h = r - l, b - t
    lo = min(min(points), ref_line if ref_line is not None else min(points))
    hi = max(max(points), ref_line if ref_line is not None else max(points))
    pad = (hi - lo) * 0.18 or 1.0
    lo, hi = lo - pad, hi + pad
    n = len(points)
    slot = out_w / n
    frag = [_frame(l, r, t, b), _ylabel(24, (t + b) / 2, ylabel)]
    frag += _ticks(None, lo, hi, out_w, out_h, b, l, fmt_y)
    frag.append(
        f'<text x="{(l + r) / 2}" y="{b + 34}" font-size="12" text-anchor="middle">{_esc(xlabel)}</text>'
    )

    def ymap(v):
        return b - (v - lo) / (hi - lo) * out_h

    for i, (v, lab) in enumerate(zip(points, labels)):
        cx = l + slot * (i + 0.5)
        color = PALETTE[i % len(PALETTE)] if color_by_label else PALETTE[0]
        frag.append(
            f'<circle cx="{cx:.1f}" cy="{ymap(v):.1f}" r="5" fill="{color}" opacity="0.85"/>'
        )
        frag.append(
            f'<text x="{cx:.1f}" y="{ymap(v) - 9:.1f}" font-size="9" text-anchor="middle">{v:.3g}</text>'
        )
        frag.append(
            f'<text x="{cx:.1f}" y="{b + 16}" font-size="10" text-anchor="middle" '
            f'transform="rotate(-18 {cx:.1f} {b + 16})">{_esc(lab)}</text>'
        )
    if ref_line is not None:
        y = ymap(ref_line)
        frag.append(
            f'<line x1="{l}" y1="{y:.1f}" x2="{r}" y2="{y:.1f}" stroke="#D55E00" '
            f'stroke-width="2" stroke-dasharray="6 4"/>'
        )
        frag.append(
            f'<text x="{r - 4}" y="{y - 6:.1f}" font-size="10" text-anchor="end" '
            f'fill="#D55E00">{_esc(ref_label)}</text>'
        )
    return "\n".join(frag)


def histogram_panel(
    bins,
    counts,
    *,
    lo,
    hi,
    width=420,
    height=300,
    xlabel="",
    ylabel="count",
    color=PALETTE[0],
    fmt_x="{:.1f}",
):
    """Single histogram panel (bins: bin edges; counts: per-bin counts)."""
    l, r, t, b = 56, width - 14, 30, height - 64
    out_w, out_h = r - l, b - t
    cmax = max(counts + [1])
    frag = [_frame(l, r, t, b)]
    for i, c in enumerate(counts):
        x0 = l + (bins[i] - lo) / (hi - lo) * out_w
        x1 = l + (bins[i + 1] - lo) / (hi - lo) * out_w
        h = c / cmax * out_h
        frag.append(
            f'<rect x="{x0:.1f}" y="{b - h:.1f}" width="{max(x1 - x0 - 1, 0.5):.1f}" '
            f'height="{h:.1f}" fill="{color}" opacity="0.8"/>'
        )
    for i in range(5):
        v = lo + (hi - lo) * i / 4
        x = l + (v - lo) / (hi - lo) * out_w
        frag.append(
            f'<text x="{x:.1f}" y="{b + 14}" font-size="9" text-anchor="middle">{fmt_x.format(v)}</text>'
        )
    for i in range(3):
        v = cmax * i / 2
        y = b - v / cmax * out_h
        frag.append(
            f'<text x="{l - 6}" y="{y + 3:.1f}" font-size="9" text-anchor="end">{v:.0f}</text>'
        )
    frag.append(
        f'<text x="{(l + r) / 2}" y="{b + 32}" font-size="11" text-anchor="middle">{_esc(xlabel)}</text>'
    )
    frag.append(_ylabel(16, (t + b) / 2, ylabel))
    return "\n".join(frag)


def panel_title(x: int, y: int, text: str) -> str:
    return (
        f'<text x="{x}" y="{y}" font-size="12" font-weight="bold">{_esc(text)}</text>'
    )


def grouped_bars(
    groups,
    series_names,
    *,
    width=560,
    height=340,
    xlabel="",
    ylabel="",
    fmt_y="{:.2f}",
    log_hint=None,
):
    """groups: list of (group_label, [values per series]); series_names parallel.

    Handles None values (skipped bar). Values may be negative (zero baseline).
    """
    l, r, t, b = 70, width - 16, 40, height - 84
    out_w, out_h = r - l, b - t
    allv = [v for _, vals in groups for v in vals if v is not None]
    vmax = max(allv + [1e-9])
    vmin = min(allv + [0.0])
    pad = (vmax - vmin) * 0.15 or 1.0
    lo, hi = vmin - pad, vmax + pad
    zero_y = b - (0 - lo) / (hi - lo) * out_h if lo < 0 < hi else b
    n = len(groups)
    slot = out_w / n
    ns = len(series_names)
    bw = slot * 0.72 / ns
    frag = [_frame(l, r, t, b), _ylabel(20, (t + b) / 2, ylabel)]
    for i in range(5):
        v = lo + (hi - lo) * i / 4
        y = b - (v - lo) / (hi - lo) * out_h
        frag.append(
            f'<text x="{l - 6}" y="{y + 3:.1f}" font-size="9" text-anchor="end">{fmt_y.format(v)}</text>'
        )
    if lo < 0 < hi:
        frag.append(
            f'<line x1="{l}" y1="{zero_y:.1f}" x2="{r}" y2="{zero_y:.1f}" stroke="#999" stroke-dasharray="3 3"/>'
        )
    for gi, (glab, vals) in enumerate(groups):
        cx0 = l + slot * gi + slot * 0.14
        for si, v in enumerate(vals):
            if v is None:
                continue
            x = cx0 + si * bw
            yv = b - (v - lo) / (hi - lo) * out_h
            y0 = zero_y
            frag.append(
                f'<rect x="{x:.1f}" y="{min(yv, y0):.1f}" width="{bw * 0.9:.1f}" '
                f'height="{abs(yv - y0):.1f}" fill="{PALETTE[si % len(PALETTE)]}" opacity="0.85"/>'
            )
            frag.append(
                f'<text x="{x + bw * 0.45:.1f}" y="{min(yv, y0) - 4:.1f}" font-size="8" '
                f'text-anchor="middle">{v:.3g}</text>'
            )
        frag.append(
            f'<text x="{l + slot * (gi + 0.5):.1f}" y="{b + 16}" font-size="10" '
            f'text-anchor="middle">{_esc(glab)}</text>'
        )
    frag.append(
        f'<text x="{(l + r) / 2}" y="{b + 34}" font-size="11" text-anchor="middle">{_esc(xlabel)}</text>'
    )
    lx = l + 6
    for si, sn in enumerate(series_names):
        yy = t + 2 + si * 15
        frag.append(
            f'<rect x="{lx}" y="{yy}" width="9" height="9" fill="{PALETTE[si % len(PALETTE)]}"/>'
        )
        frag.append(f'<text x="{lx + 13}" y="{yy + 8}" font-size="9">{_esc(sn)}</text>')
    return "\n".join(frag)


def matrix_grid(
    rows,
    cols,
    row_labels,
    col_labels,
    cell_text,
    *,
    width=760,
    height=300,
    cell_color=None,
):
    """rows x cols grid of text cells (cell_color: fn(i,j)->fill or None)."""
    l, t = 190, 60
    cw = min((width - l - 20) / max(len(col_labels), 1), 130)
    ch = 34
    frag = []
    for j, cl in enumerate(col_labels):
        frag.append(
            f'<text x="{l + cw * (j + 0.5):.0f}" y="{t - 8}" font-size="10" '
            f'text-anchor="middle">{_esc(cl)}</text>'
        )
    for i, rl in enumerate(row_labels):
        frag.append(
            f'<text x="{l - 8}" y="{t + ch * (i + 0.62):.0f}" font-size="10" '
            f'text-anchor="end">{_esc(rl)}</text>'
        )
        for j in range(len(col_labels)):
            x, y = l + cw * j, t + ch * i
            fill = cell_color(i, j) if cell_color else "#E8F0FE"
            frag.append(
                f'<rect x="{x:.0f}" y="{y}" width="{cw - 2:.0f}" height="{ch - 2}" '
                f'fill="{fill}" stroke="#bbb"/>'
            )
            frag.append(
                f'<text x="{x + cw / 2:.0f}" y="{y + ch * 0.62:.0f}" font-size="9" '
                f'text-anchor="middle">{_esc(cell_text(i, j))}</text>'
            )
    return "\n".join(frag)
