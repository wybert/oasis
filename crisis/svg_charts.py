"""Zero-dependency SVG helpers for publication-style framework and result charts."""

from __future__ import annotations

import html
import math
from pathlib import Path

FONT = "PingFang SC, Microsoft YaHei, Noto Sans CJK SC, DejaVu Sans, sans-serif"


def esc(s) -> str:
    return html.escape(str(s))


def text_width_est(s: str, size: int = 13) -> float:
    w = 0.0
    for ch in s:
        w += size * (0.98 if ord(ch) > 0x2E80 else 0.56)
    return w


def wrap_text(s: str, max_w: float, size: int = 13) -> list[str]:
    out = []
    cur = ""
    for ch in str(s):
        if text_width_est(cur + ch, size) > max_w and cur:
            out.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out


class SVG:
    def __init__(self, w: int, h: int, title: str = ""):
        self.w, self.h = w, h
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" font-family="{FONT}">',
            '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            '<path d="M 0 0 L 10 5 L 0 10 z" fill="#475569"/></marker>'
            '<filter id="sh" x="-5%" y="-5%" width="110%" height="115%">'
            '<feDropShadow dx="0" dy="1.5" stdDeviation="2.5" flood-color="#0f172a" flood-opacity="0.08"/></filter>'
            '</defs>',
            f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
        ]
        if title:
            self.parts.append(f'<text x="{w/2}" y="32" text-anchor="middle" font-size="20" font-weight="700" fill="#0f172a">{esc(title)}</text>')

    def box(self, x, y, w, h, title="", lines=None, fill="#f8fafc", stroke="#cbd5e1", title_color="#0f172a", rx=10, title_size=14, text_size=12):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="1.4" filter="url(#sh)"/>')
        ty = y + 22
        if title:
            for ln in wrap_text(title, w - 18, title_size):
                self.parts.append(f'<text x="{x + w/2}" y="{ty}" text-anchor="middle" font-size="{title_size}" font-weight="700" fill="{title_color}">{esc(ln)}</text>')
                ty += title_size + 4
            ty += 2
        for line in (lines or []):
            for ln in wrap_text(line, w - 20, text_size):
                if ty > y + h - 6:
                    break
                self.parts.append(f'<text x="{x + w/2}" y="{ty}" text-anchor="middle" font-size="{text_size}" fill="#334155">{esc(ln)}</text>')
                ty += text_size + 4

    def arrow(self, x1, y1, x2, y2, color="#475569", width=1.8, dash=None, label="", label_offset=(0, -8)):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{width}" marker-end="url(#arrow)"{d}/>' if color == "#475569" else
                          f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{width}"{d}/><polygon points="{x2},{y2} {x2-8*math.cos(math.atan2(y2-y1,x2-x1)-0.4):.1f},{y2-8*math.sin(math.atan2(y2-y1,x2-x1)-0.4):.1f} {x2-8*math.cos(math.atan2(y2-y1,x2-x1)+0.4):.1f},{y2-8*math.sin(math.atan2(y2-y1,x2-x1)+0.4):.1f}" fill="{color}"/>')
        if label:
            mx, my = (x1 + x2) / 2 + label_offset[0], (y1 + y2) / 2 + label_offset[1]
            self.parts.append(f'<text x="{mx}" y="{my}" text-anchor="middle" font-size="11.5" fill="#334155">{esc(label)}</text>')

    def text(self, x, y, s, size=12, color="#334155", anchor="middle", weight="400"):
        self.parts.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" font-weight="{weight}" fill="{color}">{esc(s)}</text>')

    def save(self, path: str | Path):
        self.parts.append("</svg>")
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text("\n".join(self.parts), encoding="utf-8")


def line_chart_svg(path, title: str, x_labels: list, series: list[dict], y_label: str = "比例",
                   percent: bool = True, w: int = 980, h: int = 520, y_max: float | None = None):
    """series: list of {label, color, values: [float|None,...]} matching x_labels."""
    s = SVG(w, h, title)
    px, py, pw, ph = 80, 86, w - 120, h - 190
    all_vals = [v for ser in series for v in ser["values"] if v is not None]
    top = y_max if y_max is not None else ((max(all_vals) * 1.15) if all_vals else 1.0)
    top = max(top, 1e-6)
    sx = lambda i: px + (pw * i / max(1, len(x_labels) - 1))
    sy = lambda v: py + ph - (v / top) * ph

    for k in range(6):
        val = top * k / 5
        yy = sy(val)
        s.parts.append(f'<line x1="{px}" y1="{yy:.1f}" x2="{px+pw}" y2="{yy:.1f}" stroke="#e2e8f0" stroke-width="1"/>')
        lbl = f"{val*100:.0f}%" if percent else f"{val:.2f}"
        s.text(px - 10, yy + 4, lbl, 12, "#64748b", "end")
    for i, xl in enumerate(x_labels):
        s.text(sx(i), py + ph + 22, str(xl), 12, "#475569")
    s.text(px + pw / 2, py + ph + 42, "轮次 / Round", 13, "#475569", weight="600")
    s.text(px, py - 12, y_label, 12.5, "#475569", "start", weight="600")

    for ser in series:
        pts = []
        for i, v in enumerate(ser["values"]):
            if v is not None:
                pts.append((sx(i), sy(v)))
        if len(pts) > 1:
            pstr = " ".join(f"{a:.1f},{b:.1f}" for a, b in pts)
            s.parts.append(f'<polyline points="{pstr}" fill="none" stroke="{ser["color"]}" stroke-width="2.6" stroke-linejoin="round"/>')
        for a, b in pts:
            s.parts.append(f'<circle cx="{a:.1f}" cy="{b:.1f}" r="4.2" fill="{ser["color"]}" stroke="#fff" stroke-width="1.6"/>')

    # Legend wrap
    lx, ly = px, h - 32
    for ser in series:
        item_w = text_width_est(ser["label"], 12) + 28
        if lx + item_w > w - 40:
            lx = px
            ly += 22
        s.parts.append(f'<rect x="{lx}" y="{ly-11}" width="13" height="13" rx="3" fill="{ser["color"]}"/>')
        s.text(lx + 19, ly, ser["label"], 12, "#334155", "start")
        lx += item_w
    s.save(path)


def grouped_bar_svg(path, title: str, groups: list[str], series: list[dict], y_label: str = "", percent: bool = False, w: int = 1000, h: int = 520):
    s = SVG(w, h, title)
    px, py, pw, ph = 80, 86, w - 120, h - 190
    all_vals = [v for ser in series for v in ser["values"] if v is not None]
    top = max(all_vals) * 1.15 if all_vals else 1.0
    top = max(top, 1e-6)
    sy = lambda v: py + ph - (v / top) * ph
    for k in range(6):
        val = top * k / 5
        yy = sy(val)
        s.parts.append(f'<line x1="{px}" y1="{yy:.1f}" x2="{px+pw}" y2="{yy:.1f}" stroke="#e2e8f0"/>')
        s.text(px - 10, yy + 4, f"{val*100:.0f}%" if percent else f"{val:.2f}", 12, "#64748b", "end")

    n_g, n_s = max(1, len(groups)), max(1, len(series))
    slot = pw / n_g
    bar_w = min(42, (slot * 0.78) / n_s)
    for gi, g in enumerate(groups):
        gx = px + gi * slot + (slot - n_s * bar_w) / 2
        s.text(px + gi * slot + slot / 2, py + ph + 22, g, 12.5, "#334155", weight="600")
        for si, ser in enumerate(series):
            v = ser["values"][gi]
            if v is None:
                continue
            bh = max(0.0, (v / top) * ph)
            bx = gx + si * bar_w
            by = py + ph - bh
            s.parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w-3:.1f}" height="{bh:.1f}" rx="3" fill="{ser["color"]}"/>')
            lbl = f"{v*100:.1f}%" if percent else f"{v:.2f}"
            if bh > 16:
                s.text(bx + (bar_w - 3) / 2, by - 5, lbl, 10, "#475569")

    lx, ly = px, h - 32
    for ser in series:
        item_w = text_width_est(ser["label"], 12) + 28
        if lx + item_w > w - 40:
            lx = px
            ly += 22
        s.parts.append(f'<rect x="{lx}" y="{ly-11}" width="13" height="13" rx="3" fill="{ser["color"]}"/>')
        s.text(lx + 19, ly, ser["label"], 12, "#334155", "start")
        lx += item_w
    s.save(path)
