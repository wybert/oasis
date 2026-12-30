import { esc, fmtNum } from './api.js';

const SVG_NS = 'http://www.w3.org/2000/svg';

function el(tag, attrs = {}, text = null) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== null) node.textContent = text;
  return node;
}

export function renderLineChart(container, data, seriesDefs, opts = {}) {
  container.innerHTML = '';
  if (!data || data.length === 0) {
    container.innerHTML = '<div class="empty-state">暂无时间序列数据</div>';
    return;
  }
  const width = Math.max(320, container.clientWidth || 700);
  const height = opts.height || 260;
  const pad = { top: 18, right: 20, bottom: 36, left: 52 };
  const iw = width - pad.left - pad.right;
  const ih = height - pad.top - pad.bottom;

  const xVals = data.map((d, i) => {
    const n = Number(d.t);
    return Number.isFinite(n) ? n : i;
  });
  const xMin = Math.min(...xVals);
  const xMax = Math.max(...xVals);
  const xSpan = (xMax - xMin) || 1;

  let yMax = 0;
  for (const d of data) {
    for (const s of seriesDefs) yMax = Math.max(yMax, Number(d[s.key] || 0));
  }
  if (opts.yMax) {
    yMax = opts.yMax;
  } else {
    yMax = yMax > 0 ? Math.ceil(yMax * 1.12) : 5;
  }

  const sx = (x) => pad.left + ((x - xMin) / xSpan) * iw;
  const sy = (y) => pad.top + ih - (y / yMax) * ih;

  const svg = el('svg', {
    viewBox: `0 0 ${width} ${height}`,
    width: '100%',
    height,
    style: 'display:block;overflow:visible;',
  });

  // Horizontal gridlines + y labels
  const ticks = 4;
  for (let i = 0; i <= ticks; i++) {
    const val = (yMax / ticks) * i;
    const y = sy(val);
    svg.appendChild(el('line', {
      x1: pad.left, x2: width - pad.right, y1: y, y2: y,
      stroke: '#eef1f7', 'stroke-width': 1,
    }));
    const tickLabel = opts.yPercent
      ? Math.round(val * 100) + '%'
      : (yMax <= 10 ? Number(val.toFixed(1)) : fmtNum(Math.round(val)));
    svg.appendChild(el('text', {
      x: pad.left - 8, y: y + 4, 'text-anchor': 'end',
      fill: '#94a3b8', 'font-size': 11,
    }, tickLabel));
  }

  // X labels
  const xTicks = Math.min(8, data.length);
  for (let i = 0; i < xTicks; i++) {
    const idx = Math.round((data.length - 1) * (i / Math.max(1, xTicks - 1)));
    const d = data[idx];
    svg.appendChild(el('text', {
      x: sx(xVals[idx]), y: height - 10, 'text-anchor': 'middle',
      fill: '#94a3b8', 'font-size': 11,
    }, String(d.t).slice(0, 10)));
  }

  // Lines
  for (const s of seriesDefs) {
    const pts = data.map((d, i) => `${sx(xVals[i]).toFixed(1)},${sy(Number(d[s.key] || 0)).toFixed(1)}`);
    svg.appendChild(el('polyline', {
      points: pts.join(' '),
      fill: 'none', stroke: s.color, 'stroke-width': 2.2,
      'stroke-linejoin': 'round', 'stroke-linecap': 'round',
    }));
    if (data.length <= 60) {
      for (let i = 0; i < data.length; i++) {
        svg.appendChild(el('circle', {
          cx: sx(xVals[i]), cy: sy(Number(data[i][s.key] || 0)), r: 2.6,
          fill: s.color, 'data-idx': i,
        }));
      }
    }
  }

  // Hover overlay + crosshair + tooltip
  const crosshair = el('line', {
    x1: 0, x2: 0, y1: pad.top, y2: pad.top + ih,
    stroke: '#cbd5e1', 'stroke-width': 1, 'stroke-dasharray': '4 3', visibility: 'hidden',
  });
  svg.appendChild(crosshair);
  const hoverCircles = seriesDefs.map((s) => {
    const c = el('circle', { r: 4.5, fill: s.color, stroke: '#fff', 'stroke-width': 2, visibility: 'hidden' });
    svg.appendChild(c);
    return c;
  });

  const tip = document.createElement('div');
  tip.className = 'chart-tooltip';
  tip.style.cssText = 'position:absolute;pointer-events:none;background:rgba(15,23,42,0.92);color:#fff;font-size:12px;padding:8px 11px;border-radius:8px;display:none;z-index:5;line-height:1.6;min-width:130px;box-shadow:0 4px 12px rgba(0,0,0,0.18);';
  container.style.position = 'relative';
  container.appendChild(tip);

  const overlay = el('rect', {
    x: pad.left, y: pad.top, width: iw, height: ih,
    fill: 'transparent',
  });
  overlay.addEventListener('mousemove', (ev) => {
    const rect = svg.getBoundingClientRect();
    const relX = (ev.clientX - rect.left) * (width / rect.width);
    let nearest = 0;
    let bestDist = Infinity;
    for (let i = 0; i < xVals.length; i++) {
      const dist = Math.abs(sx(xVals[i]) - relX);
      if (dist < bestDist) { bestDist = dist; nearest = i; }
    }
    const d = data[nearest];
    const cx = sx(xVals[nearest]);
    crosshair.setAttribute('x1', cx);
    crosshair.setAttribute('x2', cx);
    crosshair.setAttribute('visibility', 'visible');
    hoverCircles.forEach((c, j) => {
      c.setAttribute('cx', cx);
      c.setAttribute('cy', sy(Number(d[seriesDefs[j].key] || 0)));
      c.setAttribute('visibility', 'visible');
    });
    tip.innerHTML = `<div style="font-weight:600;margin-bottom:3px;">时间: ${esc(d.t)}</div>` +
      seriesDefs.map((s) => `<div><span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:${s.color};margin-right:6px;"></span>${esc(s.label)}: <b>${fmtNum(d[s.key] || 0)}</b></div>`).join('');
    tip.style.display = 'block';
    const pxX = (cx / width) * rect.width;
    tip.style.left = Math.min(Math.max(0, pxX + 14), rect.width - 165) + 'px';
    tip.style.top = '12px';
  });
  overlay.addEventListener('mouseleave', () => {
    crosshair.setAttribute('visibility', 'hidden');
    hoverCircles.forEach((c) => c.setAttribute('visibility', 'hidden'));
    tip.style.display = 'none';
  });
  svg.appendChild(overlay);
  container.appendChild(svg);

  const legend = document.createElement('div');
  legend.className = 'legend';
  legend.innerHTML = seriesDefs.map((s) =>
    `<span><span class="legend-dot" style="background:${s.color}"></span>${esc(s.label)}</span>`
  ).join('');
  container.appendChild(legend);
}

export function renderBarChart(container, items, labelKey = 'label', valueKey = 'value', color = '#4f46e5') {
  container.innerHTML = '';
  if (!items || !items.length) {
    container.innerHTML = '<div class="empty-state">暂无统计数据</div>';
    return;
  }
  const maxVal = Math.max(1, ...items.map((d) => Number(d[valueKey] || 0)));
  const wrap = document.createElement('div');
  for (const item of items) {
    const val = Number(item[valueKey] || 0);
    const pct = Math.max(1, (val / maxVal) * 100);
    const row = document.createElement('div');
    row.style.cssText = 'display:grid;grid-template-columns:108px 1fr 54px;align-items:center;gap:10px;margin:8px 0;font-size:12px;';
    row.innerHTML = `
      <div class="text-ellipsis" title="${esc(item[labelKey])}" style="color:#475569;">${esc(item[labelKey])}</div>
      <div style="background:#f1f5f9;border-radius:5px;height:16px;overflow:hidden;">
        <div style="width:${pct}%;background:${item.color || color};height:100%;border-radius:5px;"></div>
      </div>
      <div class="mono" style="text-align:right;color:#334155;font-weight:600;">${fmtNum(val)}</div>
    `;
    wrap.appendChild(row);
  }
  container.appendChild(wrap);
}
