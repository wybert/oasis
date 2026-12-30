import { apiGet, esc, fmtNum, formatTimeLabel, avatarHtml, actionLabel } from './api.js';
import { state } from './store.js';
import { postCardHtml, openUserQuickCard } from './ui.js';
import { renderLineChart, renderBarChart } from './charts.js';
import { ForceGraph } from './graph.js';

const TS_SERIES = [
  { key: 'post_original', label: '原创帖', color: '#4f46e5' },
  { key: 'repost', label: '转发', color: '#8b5cf6' },
  { key: 'comment', label: '评论', color: '#0d9488' },
  { key: 'like', label: '点赞', color: '#f59e0b' },
  { key: 'follow', label: '关注', color: '#ec4899' },
];

function needDb(view) {
  if (!state.db) {
    view.innerHTML = `<div class="empty-state">尚未选择模拟数据库。请在右上角选择一个 <code>.db</code> 文件，或前往「运行控制」启动一个演示模拟。</div>`;
    return false;
  }
  return true;
}

export async function renderDashboard(ctx, passive = false) {
  const view = document.getElementById('view');
  if (!needDb(view)) return;
  if (!passive || !document.getElementById('kpi-grid')) {
    view.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">总览看板</h1>
          <p class="page-desc" id="dash-db-info">数据源：${esc(state.db)}</p>
        </div>
        <button class="btn btn-sm" id="btn-dash-refresh">立即刷新</button>
      </div>
      <div id="dash-error"></div>
      <div class="kpi-grid" id="kpi-grid"></div>
      <div class="card mb-16">
        <div class="card-title">互动趋势 <span class="card-sub">按时间步聚合新增行为（鼠标悬停查看数值）</span></div>
        <div class="chart-box" id="chart-ts"></div>
      </div>
      <div class="grid-2">
        <div class="card">
          <div class="card-title">Agent 行为类型分布</div>
          <div id="chart-actions"></div>
        </div>
        <div class="card">
          <div class="card-title">活跃 Agent Top 8 <span class="card-sub">点击查看画像</span></div>
          <ul class="list-clean" id="top-users"></ul>
        </div>
      </div>
      <div class="card">
        <div class="card-title">热门帖子 Top 8 <span class="card-sub">按互动量排序，点击打开详情</span></div>
        <ul class="list-clean" id="top-posts"></ul>
      </div>
    `;
    document.getElementById('btn-dash-refresh').onclick = () => loadDashboard();
  }
  await loadDashboard();
}

async function loadDashboard() {
  try {
    const d = await apiGet('/api/overview', { db: state.db });
    const k = d.kpis;
    const info = document.getElementById('dash-db-info');
    if (info) {
      info.textContent = `数据源：${d.db_path}${d.min_time !== null ? ` · 时间步范围 ${d.min_time} ~ ${d.max_time}` : ''}`;
    }
    const cards = [
      ['Agent 数', k.users, `活跃行为 Agent ${fmtNum(k.active_users)}`, '#4f46e5'],
      ['原创帖子', k.posts_original, `转发帖 ${fmtNum(k.reposts)}`, '#6366f1'],
      ['评论数', k.comments, '帖子下的全部评论', '#0d9488'],
      ['点赞 / 点踩', `${fmtNum(k.likes)} / ${fmtNum(k.dislikes)}`, '包含点赞评论等行为另计', '#f59e0b'],
      ['关注关系', k.follows, '社交网络有向边', '#ec4899'],
      ['行为轨迹记录', k.trace_count, 'trace 表总记录数', '#8b5cf6'],
    ];
    document.getElementById('kpi-grid').innerHTML = cards.map(([label, val, sub, color]) => `
      <div class="kpi-card" style="--accent:${color}">
        <div class="kpi-label">${esc(label)}</div>
        <div class="kpi-value">${fmtNum(val)}</div>
        <div class="kpi-sub">${esc(sub)}</div>
      </div>
    `).join('');

    renderLineChart(document.getElementById('chart-ts'), d.timeseries, TS_SERIES, { height: 270 });
    renderBarChart(
      document.getElementById('chart-actions'),
      d.actions.slice(0, 10).map((a) => ({ label: actionLabel(a.action), value: a.count })),
      'label', 'value', '#4f46e5',
    );

    document.getElementById('top-users').innerHTML = d.top_users.length ? d.top_users.map((u, i) => `
      <li class="rank-row" data-jump-user="${u.user_id}">
        <span class="rank-num ${i < 3 ? 'top' : ''}">${i + 1}</span>
        ${avatarHtml(u.user_id, u.name || u.user_name, 'avatar-sm')}
        <div style="flex:1;min-width:0;">
          <div class="small"><b>${esc(u.name || u.user_name)}</b> <span class="muted">@${esc(u.user_name)}</span></div>
          <div class="small muted text-ellipsis">${esc(u.bio || '')}</div>
        </div>
        <div class="small muted">粉丝 ${fmtNum(u.num_followers)} · 帖 ${fmtNum(u.post_count)}</div>
      </li>
    `).join('') : '<div class="empty-state">暂无用户数据</div>';

    document.getElementById('top-posts').innerHTML = d.top_posts.length ? d.top_posts.map((p, i) => `
      <li class="rank-row" data-open-post="${p.post_id}">
        <span class="rank-num ${i < 3 ? 'top' : ''}">${i + 1}</span>
        <div style="flex:1;min-width:0;">
          <div class="small"><b>${esc(p.name || p.user_name || '用户#' + p.user_id)}</b> <span class="muted">${esc(formatTimeLabel(p.created_at))}${p.original_post_id ? ' · 转发帖' : ''}</span></div>
          <div class="small" style="color:#334155;margin-top:3px;overflow:hidden;text-overflow:ellipsis;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;">${esc(p.quote_content || p.content || '')}</div>
        </div>
        <div class="small muted" style="white-space:nowrap;">赞 ${fmtNum(p.num_likes)} · 评 ${fmtNum(p.comment_count)}</div>
      </li>
    `).join('') : '<div class="empty-state">暂无帖子数据</div>';
    const errBox = document.getElementById('dash-error');
    if (errBox) errBox.innerHTML = '';
  } catch (err) {
    const box = document.getElementById('dash-error');
    if (box) box.innerHTML = `<div class="error-banner">加载失败：${esc(err.message)}</div>`;
  }
}

export async function renderFeed(ctx, passive = false) {
  const view = document.getElementById('view');
  if (!needDb(view)) return;
  if (!passive || !document.getElementById('feed-results')) {
    const f = state.feed;
    view.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">社交广场</h1>
          <p class="page-desc">像浏览社交平台一样查看模拟中的帖子与评论，点击卡片打开详情</p>
        </div>
      </div>
      <div class="filter-bar">
        <div class="grow"><input id="feed-q" class="input" placeholder="搜索帖子正文、引用文字或关键词..." value="${esc(f.q)}" /></div>
        <select id="feed-type" class="input w-100">
          <option value="all" ${f.type === 'all' ? 'selected' : ''}>全部帖子</option>
          <option value="original" ${f.type === 'original' ? 'selected' : ''}>仅原创</option>
          <option value="repost" ${f.type === 'repost' ? 'selected' : ''}>仅转发</option>
        </select>
        <select id="feed-sort" class="input w-130">
          <option value="latest" ${f.sort === 'latest' ? 'selected' : ''}>最新时间步</option>
          <option value="oldest" ${f.sort === 'oldest' ? 'selected' : ''}>最早时间步</option>
          <option value="likes" ${f.sort === 'likes' ? 'selected' : ''}>最多点赞</option>
          <option value="comments" ${f.sort === 'comments' ? 'selected' : ''}>最多评论</option>
          <option value="shares" ${f.sort === 'shares' ? 'selected' : ''}>最多转发</option>
        </select>
        <input id="feed-min-t" class="input w-80" placeholder="最小t" title="最小时间步（数字）" value="${esc(f.min_t)}" />
        <input id="feed-max-t" class="input w-80" placeholder="最大t" title="最大时间步（数字）" value="${esc(f.max_t)}" />
        <input id="feed-uid" class="input w-80" placeholder="用户ID" title="按作者 user_id 筛选" value="${esc(f.user_id)}" />
        <button class="btn btn-sm" id="feed-reset">重置</button>
      </div>
      <div id="feed-results"></div>
    `;
    bindFeedFilters();
  }
  await loadFeedResults();
}

function bindFeedFilters() {
  const f = state.feed;
  let debounce = null;
  document.getElementById('feed-q').addEventListener('input', (e) => {
    clearTimeout(debounce);
    debounce = setTimeout(() => { f.q = e.target.value.trim(); f.page = 1; loadFeedResults(); }, 350);
  });
  document.getElementById('feed-type').onchange = (e) => { f.type = e.target.value; f.page = 1; loadFeedResults(); };
  document.getElementById('feed-sort').onchange = (e) => { f.sort = e.target.value; f.page = 1; loadFeedResults(); };
  for (const [id, key] of [['feed-min-t', 'min_t'], ['feed-max-t', 'max_t'], ['feed-uid', 'user_id']]) {
    document.getElementById(id).addEventListener('change', (e) => {
      f[key] = e.target.value.trim();
      f.page = 1;
      loadFeedResults();
    });
  }
  document.getElementById('feed-reset').onclick = () => {
    state.feed = { page: 1, page_size: 20, q: '', type: 'all', sort: 'latest', min_t: '', max_t: '', user_id: '' };
    renderFeed();
  };
}

async function loadFeedResults() {
  const box = document.getElementById('feed-results');
  if (!box) return;
  const f = state.feed;
  try {
    const d = await apiGet('/api/posts', { db: state.db, ...f });
    const pages = Math.max(1, Math.ceil(d.total / f.page_size));
    if (!d.items.length) {
      box.innerHTML = `<div class="empty-state">没有符合条件的帖子（共匹配 0 条）。</div>`;
      return;
    }
    box.innerHTML = `
      <div class="small muted mb-16" style="margin-bottom:10px;">共 ${fmtNum(d.total)} 条帖子 · 当前第 ${d.page} / ${pages} 页</div>
      <div id="feed-cards">${d.items.map((p) => postCardHtml(p)).join('')}</div>
      <div class="pagination">
        <button class="btn btn-sm" id="page-prev" ${d.page <= 1 ? 'disabled' : ''}>上一页</button>
        <span>第 ${d.page} / ${pages} 页</span>
        <button class="btn btn-sm" id="page-next" ${d.page >= pages ? 'disabled' : ''}>下一页</button>
      </div>
    `;
    const prev = document.getElementById('page-prev');
    const next = document.getElementById('page-next');
    if (prev) prev.onclick = () => { if (state.feed.page > 1) { state.feed.page -= 1; loadFeedResults(); } };
    if (next) next.onclick = () => { if (state.feed.page < pages) { state.feed.page += 1; loadFeedResults(); } };
  } catch (err) {
    box.innerHTML = `<div class="error-banner">加载信息流失败：${esc(err.message)}</div>`;
  }
}

export async function renderGraph(ctx, passive = false) {
  const view = document.getElementById('view');
  if (!needDb(view)) return;
  if (passive) return; // Never rebuild physics layout on passive auto-refresh

  if (state.graphInstance) {
    state.graphInstance.destroy();
    state.graphInstance = null;
  }

  view.innerHTML = `
    <div class="page-header">
      <div>
        <h1 class="page-title">网络图谱</h1>
        <p class="page-desc">力导向有向网络：可拖拽节点、滚轮缩放、拖动空白平移；点击节点查看用户简卡</p>
      </div>
    </div>
    <div class="filter-bar">
      <label class="small muted">关系类型</label>
      <select id="net-type" class="input">
        <option value="follow" ${state.net.type === 'follow' ? 'selected' : ''}>关注网络（follower → followee）</option>
        <option value="interaction" ${state.net.type === 'interaction' ? 'selected' : ''}>互动网络（转发 / 评论 → 原作者）</option>
      </select>
      <label class="small muted">最大节点数</label>
      <select id="net-max" class="input">
        ${[100, 200, 250, 400, 600].map((n) => `<option value="${n}" ${state.net.maxNodes === n ? 'selected' : ''}>${n}</option>`).join('')}
      </select>
      <button class="btn btn-sm btn-primary" id="net-load">加载网络</button>
      <button class="btn btn-sm" id="net-reset">复位视角与布局</button>
      <span class="small muted" id="net-stats" style="margin-left:auto;"></span>
    </div>
    <div class="error-banner hidden" id="net-error"></div>
    <div class="graph-wrap">
      <canvas id="net-canvas" class="graph-canvas"></canvas>
      <div class="graph-overlay">
        <div class="graph-pill" id="net-hover-info">悬停节点可高亮其邻居</div>
        <div class="graph-pill">节点大小 = 连接强度 · 颜色 = 社区 / 影响力分层 · 箭头 = 关系方向</div>
      </div>
    </div>
  `;

  const canvas = document.getElementById('net-canvas');
  const graph = new ForceGraph(canvas, {
    onNodeClick: (node) => openUserQuickCard(node.id),
    onHover: (node) => {
      const el = document.getElementById('net-hover-info');
      if (!el) return;
      el.textContent = node
        ? `@${node.user_name} · ${node.name}（连接度 ${node.value}，粉丝 ${node.followers}）`
        : '悬停节点可高亮其邻居';
    },
  });
  state.graphInstance = graph;

  async function loadNet() {
    const errEl = document.getElementById('net-error');
    errEl.classList.add('hidden');
    try {
      const d = await apiGet('/api/network', {
        db: state.db, type: state.net.type, max_nodes: state.net.maxNodes,
      });
      graph.setData(d.nodes, d.edges);
      graph.resetView();
      document.getElementById('net-stats').textContent =
        `显示节点 ${d.stats.shown_nodes} · 显示边 ${d.stats.shown_edges} / 总关系边 ${d.stats.total_edges}`;
    } catch (err) {
      errEl.textContent = '网络加载失败：' + err.message;
      errEl.classList.remove('hidden');
    }
  }

  document.getElementById('net-load').onclick = () => {
    state.net.type = document.getElementById('net-type').value;
    state.net.maxNodes = Number(document.getElementById('net-max').value);
    loadNet();
  };
  document.getElementById('net-reset').onclick = () => { loadNet(); };

  await loadNet();
}
