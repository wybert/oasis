// Zero-dependency Canvas force-directed network graph.

const PALETTE = [
  '#4f46e5', '#0d9488', '#f59e0b', '#ec4899', '#3b82f6', '#8b5cf6',
  '#10b981', '#ef4444', '#06b6d4', '#a855f7', '#84cc16', '#f97316',
  '#6366f1', '#14b8a6', '#eab308', '#d946ef',
];

export class ForceGraph {
  constructor(canvas, opts = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.opts = opts;
    this.nodes = [];
    this.edges = [];
    this.nodeById = new Map();
    this.adj = new Map();
    this.scale = 1;
    this.tx = 0;
    this.ty = 0;
    this.dragNode = null;
    this.panning = false;
    this.lastPointer = null;
    this.hoverNode = null;
    this.alpha = 1;
    this.paused = false;
    this._raf = null;
    this._destroyed = false;

    this._bindEvents();
    this._resize();
    this._tick = this._tick.bind(this);
    this._raf = requestAnimationFrame(this._tick);
  }

  _bindEvents() {
    this._onResize = () => this._resize();
    window.addEventListener('resize', this._onResize);

    this.canvas.addEventListener('wheel', (e) => {
      e.preventDefault();
      const rect = this.canvas.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const my = e.clientY - rect.top;
      const factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
      const nextScale = Math.min(5, Math.max(0.2, this.scale * factor));
      // Keep world point under cursor stable
      this.tx = mx - ((mx - this.tx) * nextScale) / this.scale;
      this.ty = my - ((my - this.ty) * nextScale) / this.scale;
      this.scale = nextScale;
    }, { passive: false });

    this.canvas.addEventListener('pointerdown', (e) => {
      const pos = this._eventPos(e);
      const hit = this._hitNode(pos.x, pos.y);
      this.canvas.setPointerCapture(e.pointerId);
      if (hit) {
        this.dragNode = hit;
        this.alpha = Math.max(this.alpha, 0.3);
      } else {
        this.panning = true;
      }
      this.lastPointer = pos;
      this._downPos = pos;
      this._moved = false;
    });

    this.canvas.addEventListener('pointermove', (e) => {
      const pos = this._eventPos(e);
      if (this.lastPointer && Math.hypot(pos.x - this.lastPointer.x, pos.y - this.lastPointer.y) > 3) {
        this._moved = true;
      }
      if (this.dragNode) {
        const world = this._toWorld(pos.x, pos.y);
        this.dragNode.x = world.x;
        this.dragNode.y = world.y;
        this.dragNode.vx = 0;
        this.dragNode.vy = 0;
        this.alpha = Math.max(this.alpha, 0.15);
      } else if (this.panning && this.lastPointer) {
        this.tx += pos.x - this.lastPointer.x;
        this.ty += pos.y - this.lastPointer.y;
      } else {
        const h = this._hitNode(pos.x, pos.y);
        if ((h && h.id) !== (this.hoverNode && this.hoverNode.id)) {
          this.hoverNode = h;
          if (this.opts.onHover) this.opts.onHover(h || null);
        }
      }
      this.lastPointer = pos;
    });

    const endPointer = (e) => {
      if (this.dragNode && !this._moved && this.opts.onNodeClick) {
        this.opts.onNodeClick(this.dragNode);
      } else if (!this.dragNode && !this._moved && this.opts.onBackgroundClick) {
        this.opts.onBackgroundClick();
      }
      this.dragNode = null;
      this.panning = false;
      this.lastPointer = null;
    };
    this.canvas.addEventListener('pointerup', endPointer);
    this.canvas.addEventListener('pointercancel', endPointer);
  }

  _eventPos(e) {
    const rect = this.canvas.getBoundingClientRect();
    return { x: e.clientX - rect.left, y: e.clientY - rect.top };
  }

  _toWorld(sx, sy) {
    return {
      x: (sx - this.tx) / this.scale - this.w / 2,
      y: (sy - this.ty) / this.scale - this.h / 2,
    };
  }

  _toScreen(wx, wy) {
    return {
      x: (wx + this.w / 2) * this.scale + this.tx,
      y: (wy + this.h / 2) * this.scale + this.ty,
    };
  }

  _hitNode(sx, sy) {
    const world = this._toWorld(sx, sy);
    for (let i = this.nodes.length - 1; i >= 0; i--) {
      const n = this.nodes[i];
      const r = n.r + 4;
      if ((n.x - world.x) ** 2 + (n.y - world.y) ** 2 <= r * r) return n;
    }
    return null;
  }

  _resize() {
    const dpr = window.devicePixelRatio || 1;
    const rect = this.canvas.getBoundingClientRect();
    this.w = Math.max(100, rect.width);
    this.h = Math.max(100, rect.height);
    this.canvas.width = Math.round(this.w * dpr);
    this.canvas.height = Math.round(this.h * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  resetView() {
    this.scale = 1;
    this.tx = 0;
    this.ty = 0;
    this.alpha = 0.6;
  }

  setData(nodes, edges) {
    const old = this.nodeById;
    this.nodes = nodes.map((n, i) => {
      const prev = old.get(n.id);
      const angle = (i / Math.max(1, nodes.length)) * Math.PI * 2;
      return {
        ...n,
        x: prev ? prev.x : Math.cos(angle) * (120 + Math.random() * 80),
        y: prev ? prev.y : Math.sin(angle) * (120 + Math.random() * 80),
        vx: 0, vy: 0,
        r: Math.min(22, 6 + Math.sqrt(Math.max(1, n.value || 1)) * 1.35),
        color: PALETTE[(n.community || 0) % PALETTE.length],
      };
    });
    this.nodeById = new Map(this.nodes.map((n) => [n.id, n]));
    this.edges = edges
      .filter((e) => this.nodeById.has(e.source) && this.nodeById.has(e.target))
      .map((e) => ({
        source: this.nodeById.get(e.source),
        target: this.nodeById.get(e.target),
        weight: e.weight || 1,
      }));
    this.adj = new Map(this.nodes.map((n) => [n.id, new Set()]));
    for (const e of this.edges) {
      this.adj.get(e.source.id).add(e.target.id);
      this.adj.get(e.target.id).add(e.source.id);
    }
    this.alpha = 1;
    if (this.opts.onHover) this.opts.onHover(null);
  }

  _stepPhysics() {
    if (this.paused || this.alpha < 0.004) return;
    const nodes = this.nodes;
    const nCount = nodes.length;
    const repulsion = 1600;
    for (let i = 0; i < nCount; i++) {
      const a = nodes[i];
      let fx = -a.x * 0.012;
      let fy = -a.y * 0.012;
      for (let j = 0; j < nCount; j++) {
        if (i === j) continue;
        const b = nodes[j];
        let dx = a.x - b.x;
        let dy = a.y - b.y;
        let d2 = dx * dx + dy * dy;
        if (d2 < 1) { dx = Math.random() - 0.5; dy = Math.random() - 0.5; d2 = 1; }
        if (d2 > 160000) continue;
        const f = repulsion / d2;
        const d = Math.sqrt(d2);
        fx += (dx / d) * f;
        fy += (dy / d) * f;
      }
      a.vx = (a.vx + fx * this.alpha) * 0.82;
      a.vy = (a.vy + fy * this.alpha) * 0.82;
    }
    for (const e of this.edges) {
      const dx = e.target.x - e.source.x;
      const dy = e.target.y - e.source.y;
      const dist = Math.sqrt(dx * dx + dy * dy) || 1;
      const ideal = 62 + Math.min(40, e.weight * 4);
      const force = (dist - ideal) * 0.035 * Math.min(3, Math.sqrt(e.weight));
      const fx = (dx / dist) * force * this.alpha;
      const fy = (dy / dist) * force * this.alpha;
      e.source.vx += fx;
      e.source.vy += fy;
      e.target.vx -= fx;
      e.target.vy -= fy;
    }
    for (const n of nodes) {
      if (n === this.dragNode) continue;
      n.x += Math.max(-40, Math.min(40, n.vx));
      n.y += Math.max(-40, Math.min(40, n.vy));
    }
    this.alpha *= 0.985;
  }

  _draw() {
    const ctx = this.ctx;
    ctx.clearRect(0, 0, this.w, this.h);
    ctx.save();
    ctx.translate(this.tx, this.ty);
    ctx.scale(this.scale, this.scale);
    ctx.translate(this.w / 2, this.h / 2);

    const active = this.hoverNode || this.dragNode;
    const activeNeigh = active ? this.adj.get(active.id) : null;

    // Edges
    for (const e of this.edges) {
      const highlight = active && (e.source === active || e.target === active);
      ctx.strokeStyle = highlight ? 'rgba(79,70,229,0.75)' : (active ? 'rgba(203,213,225,0.22)' : 'rgba(148,163,184,0.34)');
      ctx.lineWidth = highlight ? 1.6 : Math.min(2, 0.6 + Math.log1p(e.weight) * 0.35);
      ctx.beginPath();
      ctx.moveTo(e.source.x, e.source.y);
      ctx.lineTo(e.target.x, e.target.y);
      ctx.stroke();

      if (highlight || e.weight >= 4) {
        const dx = e.target.x - e.source.x;
        const dy = e.target.y - e.source.y;
        const len = Math.hypot(dx, dy) || 1;
        const endX = e.target.x - (dx / len) * (e.target.r + 2);
        const endY = e.target.y - (dy / len) * (e.target.r + 2);
        const angle = Math.atan2(dy, dx);
        ctx.beginPath();
        ctx.moveTo(endX, endY);
        ctx.lineTo(endX - 6 * Math.cos(angle - 0.4), endY - 6 * Math.sin(angle - 0.4));
        ctx.lineTo(endX - 6 * Math.cos(angle + 0.4), endY - 6 * Math.sin(angle + 0.4));
        ctx.closePath();
        ctx.fillStyle = ctx.strokeStyle;
        ctx.fill();
      }
    }

    // Nodes
    for (const n of this.nodes) {
      const dim = active && n !== active && !(activeNeigh && activeNeigh.has(n.id));
      ctx.globalAlpha = dim ? 0.25 : 1;
      ctx.beginPath();
      ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2);
      ctx.fillStyle = n.color;
      ctx.fill();
      ctx.lineWidth = n === active ? 3 : 1.5;
      ctx.strokeStyle = n === active ? '#111827' : '#ffffff';
      ctx.stroke();

      if (n === active || (n.value > 35 && this.scale > 0.7) || this.scale > 1.8) {
        ctx.font = '11px -apple-system, "PingFang SC", sans-serif';
        ctx.fillStyle = dim ? 'rgba(71,85,105,0.25)' : '#1e293b';
        ctx.textAlign = 'center';
        const label = n.user_name.length > 14 ? n.user_name.slice(0, 13) + '…' : n.user_name;
        ctx.fillText(label, n.x, n.y + n.r + 13);
      }
    }
    ctx.globalAlpha = 1;
    ctx.restore();
  }

  _tick() {
    if (this._destroyed) return;
    if (!this.canvas.isConnected) { this.destroy(); return; }
    this._stepPhysics();
    this._draw();
    this._raf = requestAnimationFrame(this._tick);
  }

  destroy() {
    this._destroyed = true;
    if (this._raf) cancelAnimationFrame(this._raf);
    window.removeEventListener('resize', this._onResize);
  }
}
