import { apiGet, esc, fmtBytes } from './api.js';
import { state } from './store.js';
import { toast, openPostDrawer, closeDrawer, closeModal } from './ui.js';
import { renderDashboard, renderFeed, renderGraph } from './views_main.js';
import { renderPropagation, renderAgents, renderRunner } from './views_extra.js';
import { renderCrisis } from './views_crisis.js';

const VIEWS = {
  dashboard: renderDashboard,
  feed: renderFeed,
  graph: renderGraph,
  propagation: renderPropagation,
  agents: renderAgents,
  crisis: renderCrisis,
  runner: renderRunner,
};

let lastRoute = null;
let refreshingDbs = false;

function currentRoute() {
  const h = (window.location.hash || '#dashboard').slice(1).split('?')[0];
  return VIEWS[h] ? h : 'dashboard';
}

function updateNav(route) {
  document.querySelectorAll('#nav .nav-item').forEach((a) => {
    a.classList.toggle('active', a.getAttribute('data-route') === route);
  });
}

function updateDbUi() {
  const sel = document.getElementById('db-select');
  if (sel && [...sel.options].some((o) => o.value === state.db)) {
    sel.value = state.db;
  }
  const label = document.getElementById('sidebar-db-label');
  if (label) {
    if (!state.db) { label.textContent = '未选择数据库'; return; }
    const short = state.db.split('/').slice(-2).join('/');
    label.textContent = '当前库: ' + short;
    label.title = state.db;
  }
}

function buildDbOptions() {
  const sel = document.getElementById('db-select');
  const items = state.dbList;
  let html = items.map((d) => {
    const short = d.relpath && d.root.endsWith('/data') ? 'data/' + d.relpath : d.name;
    const active = d.active ? ' · 运行中' : '';
    return `<option value="${esc(d.path)}">${esc(short)} (${fmtBytes(d.size)}${active})</option>`;
  }).join('');
  if (state.db && !items.some((d) => d.path === state.db)) {
    const name = state.db.split('/').pop();
    html = `<option value="${esc(state.db)}">${esc(name)} (自定义/新库)</option>` + html;
  }
  sel.innerHTML = html || '<option value="">未找到 .db 数据库</option>';
  updateDbUi();
}

async function loadDatabases() {
  if (refreshingDbs) return;
  refreshingDbs = true;
  try {
    const d = await apiGet('/api/databases');
    state.dbList = d.items || [];
    buildDbOptions();
  } catch (err) {
    toast('扫描数据库失败：' + err.message);
  } finally {
    refreshingDbs = false;
  }
}

function setAutoRefresh(on) {
  state.autoRefresh = Boolean(on);
  const cb = document.getElementById('auto-refresh-toggle');
  if (cb) cb.checked = state.autoRefresh;
}

async function renderRoute(passive = false) {
  const route = currentRoute();
  state.route = route;
  const routeChanged = route !== lastRoute;
  lastRoute = route;

  if (!passive || routeChanged) {
    if (state.graphInstance) {
      state.graphInstance.destroy();
      state.graphInstance = null;
    }
    if (routeChanged) closeDrawer();
    updateNav(route);
  }
  updateDbUi();

  try {
    await VIEWS[route](ctx, passive);
  } catch (err) {
    const view = document.getElementById('view');
    view.innerHTML = `<div class="error-banner">页面渲染出错：${esc(err.message)}</div>`;
  }
}

const ctx = {
  loadDatabases,
  setAutoRefresh,
  refreshDbLabel: async () => updateDbUi(),
  rerender: () => renderRoute(false),
};

// Global events
document.getElementById('db-select').addEventListener('change', (e) => {
  state.db = e.target.value;
  if (state.db) {
    localStorage.setItem('oasis_web_db', state.db);
    state.prop.postId = null;
    state.agents.userId = null;
    updateDbUi();
    renderRoute(false);
  }
});

document.getElementById('btn-reload-dbs').onclick = async () => {
  await loadDatabases();
  toast('数据库列表已刷新');
};

document.getElementById('btn-custom-db').onclick = () => {
  const input = prompt('输入要加载的 OASIS SQLite 数据库路径（.db）：', state.db || '');
  if (input && input.trim()) {
    state.db = input.trim();
    localStorage.setItem('oasis_web_db', state.db);
    loadDatabases();
    renderRoute(false);
  }
};

document.getElementById('auto-refresh-toggle').onchange = (e) => setAutoRefresh(e.target.checked);

window.addEventListener('hashchange', () => renderRoute(false));

document.getElementById('drawer-backdrop').onclick = () => closeDrawer();
document.getElementById('modal-backdrop').addEventListener('click', (e) => {
  if (e.target.id === 'modal-backdrop') closeModal();
});

document.addEventListener('click', (e) => {
  const t = e.target;
  if (!(t instanceof Element)) return;

  if (t.closest('[data-close-drawer]')) { closeDrawer(); return; }
  if (t.closest('[data-close-modal]')) { closeModal(); return; }

  const jumpUser = t.closest('[data-jump-user]');
  if (jumpUser) {
    e.preventDefault();
    e.stopPropagation();
    const uid = Number(jumpUser.getAttribute('data-jump-user'));
    closeDrawer();
    closeModal();
    if (state.route !== 'agents') {
      state.agents.userId = uid;
      state.agents.tab = 'trace';
      window.location.hash = '#agents';
    } else {
      state.agents.userId = uid;
      state.agents.tab = 'trace';
      renderAgents(ctx, false);
    }
    return;
  }

  const openPost = t.closest('[data-open-post]');
  if (openPost) {
    e.preventDefault();
    e.stopPropagation();
    openPostDrawer(Number(openPost.getAttribute('data-open-post')));
    return;
  }

  const card = t.closest('.post-card[data-post-id]');
  if (card) {
    openPostDrawer(Number(card.getAttribute('data-post-id')));
  }
});

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    closeDrawer();
    closeModal();
  }
});

// Poll timers
setInterval(async () => {
  if (state.autoRefresh) {
    await renderRoute(true);
  }
}, 2500);

let tickCount = 0;
setInterval(async () => {
  tickCount += 1;
  if (tickCount % 2 === 0) {
    try {
      const r = await apiGet('/api/runs');
      const running = (r.items || []).filter((x) => x.status === 'running').length;
      const el = document.getElementById('global-status');
      if (el) el.innerHTML = running ? `<span class="badge badge-green"><span class="dot-pulse"></span>${running} 个模拟运行中</span>` : '';
    } catch (_) { /* ignore transient errors */ }
  }
  if (tickCount % 5 === 0 && state.autoRefresh) {
    loadDatabases();
  }
}, 5000);

async function init() {
  await loadDatabases();
  if (!state.db && state.dbList.length) {
    const topLevelData = state.dbList.find((d) => d.relpath && !d.relpath.includes('/'));
    state.db = (topLevelData || state.dbList[0]).path;
  } else if (state.db && state.dbList.length && !state.dbList.some((d) => d.path === state.db)) {
    // Saved DB was deleted or moved; fall back to a fresh one
    state.db = state.dbList[0].path;
  }
  buildDbOptions();
  updateDbUi();
  await renderRoute(false);
}

init();
