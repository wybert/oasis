import { apiGet, apiPost, esc, fmtNum, fmtDateTime, formatTimeLabel, avatarHtml, actionLabel } from './api.js';
import { state } from './store.js';
import { toast } from './ui.js';
import { renderLineChart } from './charts.js';

function needDb(view) {
  if (!state.db) {
    view.innerHTML = `<div class="empty-state">尚未选择模拟数据库。请在右上角选择数据库，或前往「运行控制」启动演示模拟。</div>`;
    return false;
  }
  return true;
}

// ---------------- Propagation ----------------

const PROP_SERIES = [
  { key: 'repost', label: '新增转发', color: '#8b5cf6' },
  { key: 'comment', label: '新增评论', color: '#0d9488' },
  { key: 'like', label: '新增点赞', color: '#f59e0b' },
];

export async function renderPropagation(ctx, passive = false) {
  const view = document.getElementById('view');
  if (!needDb(view)) return;
  if (!passive || !document.getElementById('prop-top-list')) {
    view.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">传播分析</h1>
          <p class="page-desc">追踪单个原帖的扩散级联、真实转发链（来自 trace.repost 的 reposted_id）与话题标签热度</p>
        </div>
        <button class="btn btn-sm" id="prop-refresh">刷新数据</button>
      </div>
      <div class="error-banner hidden" id="prop-error"></div>
      <div class="grid-3-2">
        <div class="card">
          <div class="card-title">高热原帖排行 <span class="card-sub">点击切换要分析的级联</span></div>
          <ul class="list-clean" id="prop-top-list" style="max-height:420px;overflow-y:auto;"></ul>
        </div>
        <div class="card">
          <div class="card-title">热门话题标签 Top 20</div>
          <div class="tag-cloud" id="prop-tag-cloud"></div>
          <div class="small muted" style="margin-top:14px;">统计帖子正文中的 #话题# / #hashtag 标记出现次数（去重到每帖每标签一次）。</div>
        </div>
      </div>
      <div id="cascade-box"></div>
    `;
    document.getElementById('prop-refresh').onclick = () => loadPropagation();
    document.getElementById('prop-top-list').addEventListener('click', (e) => {
      const row = e.target.closest('[data-cascade-id]');
      if (!row) return;
      state.prop.postId = Number(row.getAttribute('data-cascade-id'));
      loadPropagation();
    });
  }
  await loadPropagation(passive);
}

function treeNodeHtml(node, isRoot = false) {
  const hasKids = node.children && node.children.length > 0;
  const summary = `
    <div class="tree-node ${isRoot ? 'tree-root-node' : ''}">
      <div class="small" style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
        ${hasKids ? '<span class="caret">▶</span>' : '<span style="display:inline-block;width:14px;"></span>'}
        <b>@${esc(node.user_name)}</b>
        <span class="muted">#${node.post_id} · ${esc(formatTimeLabel(node.created_at))}</span>
        ${node.depth > 0 ? `<span class="badge badge-indigo">第 ${node.depth} 层</span>` : '<span class="badge badge-teal">原帖</span>'}
        ${hasKids ? `<span class="muted">（${node.children.length} 个直接分支）</span>` : ''}
      </div>
      ${node.content ? `<div class="small muted" style="margin-top:4px;">${esc(node.content)}</div>` : ''}
      <div style="margin-top:4px;"><button class="link-btn" data-open-post="${node.post_id}">查看帖子详情</button></div>
    </div>`;
  const kidsHtml = hasKids ? `<ul class="tree">${node.children.map((c) => treeNodeHtml(c, false)).join('')}</ul>` : '';
  if (!hasKids) return `<li>${summary}</li>`;
  return `
    <li>
      <details class="cascade-details" ${node.depth < 4 ? 'open' : ''}>
        <summary>${summary}</summary>
        ${kidsHtml}
      </details>
    </li>`;
}

async function loadPropagation(passive = false) {
  const errEl = document.getElementById('prop-error');
  try {
    const params = { db: state.db };
    if (state.prop.postId) params.post_id = state.prop.postId;
    const d = await apiGet('/api/propagation', params);
    if (d.cascade && !state.prop.postId) state.prop.postId = d.cascade.root.post_id;

    document.getElementById('prop-top-list').innerHTML = d.top_posts.length ? d.top_posts.map((p, i) => `
      <li class="rank-row ${d.cascade && d.cascade.root.post_id === p.post_id ? 'active' : ''}" data-cascade-id="${p.post_id}">
        <span class="rank-num ${i < 3 ? 'top' : ''}">${i + 1}</span>
        <div style="flex:1;min-width:0;">
          <div class="small"><b>${esc(p.name || p.user_name)}</b> <span class="muted">t=${esc(p.created_at)}</span></div>
          <div class="small muted text-ellipsis" title="${esc(p.content)}">${esc((p.content || '').slice(0, 70))}</div>
        </div>
        <div class="small" style="white-space:nowrap;color:#4f46e5;font-weight:600;">转发 ${fmtNum(p.repost_cnt)}</div>
      </li>
    `).join('') : '<div class="empty-state">暂无原创帖</div>';

    document.getElementById('prop-tag-cloud').innerHTML = d.top_tags.length
      ? d.top_tags.map((t) => `<span class="tag-item" style="font-size:${Math.min(18, 12 + Math.log2(t.count + 1))}px;" title="出现 ${t.count} 帖">#${esc(t.tag)}# <b>${t.count}</b></span>`).join('')
      : '<div class="muted small">暂未识别到 #话题标签#</div>';

    const box = document.getElementById('cascade-box');
    if (!d.cascade) {
      box.innerHTML = `<div class="card empty-state">暂无传播级联数据（数据库中还没有原创帖）。</div>`;
    } else {
      const c = d.cascade;
      const s = c.stats;
      const r = c.root;
      box.innerHTML = `
        <div class="card mb-16">
          <div class="card-title">级联详情：原帖 #${r.post_id} <span class="card-sub">@${esc(r.user_name)} · ${esc(formatTimeLabel(r.created_at))}</span></div>
          <div class="root-quote" style="font-size:13.5px;color:#1e293b;">${esc((r.content || '').length > 600 ? (r.content || '').slice(0, 600) + '…' : (r.content || ''))}</div>
          <div class="stat-strip" style="margin-top:14px;">
            <div class="stat-pill"><div class="stat-pill-label">累计转发</div><div class="stat-pill-value">${fmtNum(s.reposts)}</div></div>
            <div class="stat-pill"><div class="stat-pill-label">独立转发人数</div><div class="stat-pill-value">${fmtNum(s.unique_reposters)}</div></div>
            <div class="stat-pill"><div class="stat-pill-label">最大扩散深度</div><div class="stat-pill-value">${s.max_depth}</div></div>
            <div class="stat-pill"><div class="stat-pill-label">评论数</div><div class="stat-pill-value">${fmtNum(s.comments)}</div></div>
            <div class="stat-pill"><div class="stat-pill-label">点赞数</div><div class="stat-pill-value">${fmtNum(s.likes)}</div></div>
          </div>
          <div class="chart-box" id="cascade-chart"></div>
        </div>
        <div class="card">
          <div class="card-title">转发级联树 <span class="card-sub">点击节点左侧三角折叠/展开分支</span></div>
          ${s.reposts > 0 ? `<ul class="tree tree-root">${treeNodeHtml(c.tree, true)}</ul>` : '<div class="empty-state">该原帖暂无转发记录，可在上方列表选择其他热帖查看。</div>'}
        </div>
      `;
      renderLineChart(document.getElementById('cascade-chart'), c.series, PROP_SERIES, { height: 220 });
    }
    if (errEl) errEl.classList.add('hidden');
  } catch (err) {
    if (errEl) { errEl.textContent = '传播数据加载失败：' + err.message; errEl.classList.remove('hidden'); }
  }
}

// ---------------- Agents ----------------

const ACTION_BADGE = {
  refresh: 'badge',
  create_comment: 'badge-teal',
  create_post: 'badge-indigo',
  like_post: 'badge-amber',
  repost: 'badge-indigo',
  follow: 'badge-green',
  dislike_post: 'badge-red',
  do_nothing: 'badge',
};

let agentOffset = 0;
const AG_PAGE = 60;

function refPostBox(p) {
  if (!p) return '';
  return `
    <div class="root-quote" data-open-post="${p.post_id}" style="cursor:pointer;margin-top:6px;">
      <div class="root-quote-header">相关帖子 #${p.post_id} · @${esc(p.user_name || '')}</div>
      <div class="small">${esc(p.content || '')}</div>
    </div>`;
}

function traceBodyHtml(t) {
  const info = t.info || {};
  if (t.action === 'refresh') {
    const prev = info.previews || [];
    return `<div>刷新了信息流，本次看到 <b>${info.posts_count ?? 0}</b> 条推荐/关注帖子</div>` +
      (prev.length ? `<details class="cascade-details" style="margin-top:6px;">
        <summary class="small link-btn"><span class="caret">▶</span>查看当时看到的帖子预览</summary>
        <div style="margin-top:6px;">${prev.map((p) => `
          <div class="small" style="padding:4px 0;border-top:1px solid #eef2f7;">
            <button class="link-btn" data-open-post="${p.post_id}">#${p.post_id}</button> ${esc(p.content)}
          </div>`).join('')}</div>
      </details>` : '');
  }
  if (t.action === 'create_comment') {
    return `<div>评论内容：“${esc(info.content || '')}”</div>${refPostBox(t.target_post)}`;
  }
  if (t.action === 'create_post') {
    return `<div>发布了原创帖：${esc(info.content || '')}</div><button class="link-btn" data-open-post="${info.post_id || ''}">查看帖子 #${esc(info.post_id || '')}</button>`;
  }
  if (t.action === 'repost') {
    return `<div>转发了帖子 #${esc(info.reposted_id ?? '')}，生成新帖 <button class="link-btn" data-open-post="${info.new_post_id ?? ''}">#${esc(info.new_post_id ?? '')}</button></div>${refPostBox(t.source_post)}`;
  }
  if (t.action === 'like_post' || t.action === 'dislike_post' || t.action === 'unlike_post') {
    return `${refPostBox(t.target_post) || `<div>目标帖子 #${esc(info.post_id ?? '')}</div>`}`;
  }
  if (t.action === 'follow' || t.action === 'unfollow') {
    const ft = t.follow_target;
    if (ft) {
      return `<div>关注了用户 <b>@${esc(ft.user_name || ft.followee_id)}</b>（${esc(ft.name || '')}）
        <button class="link-btn" data-jump-user="${ft.followee_id}">查看 TA 的画像</button></div>`;
    }
    return `<div>执行了关注操作（记录 #${esc(info.follow_id ?? '')}）</div>`;
  }
  if (t.action === 'like_comment' || t.action === 'dislike_comment') {
    const tc = t.target_comment;
    return tc ? `<div>点赞了评论 #${tc.comment_id}：${esc(String(tc.content || '').slice(0, 140))}</div>` : `<div>评论互动（#${esc(info.comment_id ?? '')}）</div>`;
  }
  if (t.action === 'do_nothing') {
    return `<div class="muted">本轮选择不执行任何操作（do_nothing）</div>`;
  }
  const entries = Object.entries(info).filter(([k]) => k !== 'posts');
  return entries.length ? `<div class="mono small">${esc(entries.map(([k, v]) => `${k}=${typeof v === 'object' ? JSON.stringify(v).slice(0, 120) : v}`).join('  '))}</div>` : '<div class="muted small">无附加信息</div>';
}

export async function renderAgents(ctx, passive = false) {
  const view = document.getElementById('view');
  if (!needDb(view)) return;
  if (passive) {
    await loadAgentList(true);
    return;
  }

  view.innerHTML = `
    <div class="page-header">
      <div>
        <h1 class="page-title">Agent 画像</h1>
        <p class="page-desc">查看每个模拟个体的基本资料、发布内容，以及 trace 表中记录的逐步行为与浏览轨迹</p>
      </div>
    </div>
    <div class="agents-layout">
      <div class="card agent-list-card">
        <input id="ag-q" class="input" placeholder="搜索昵称 / @用户名 / 简介 / ID" value="${esc(state.agents.q)}" />
        <select id="ag-sort" class="input" style="margin-top:8px;">
          <option value="followers" ${state.agents.sort === 'followers' ? 'selected' : ''}>按粉丝数排序</option>
          <option value="active" ${state.agents.sort === 'active' ? 'selected' : ''}>按行为活跃度排序</option>
          <option value="posts" ${state.agents.sort === 'posts' ? 'selected' : ''}>按发帖数排序</option>
          <option value="id" ${state.agents.sort === 'id' ? 'selected' : ''}>按 user_id 排序</option>
        </select>
        <div class="small muted" id="ag-list-count" style="margin-top:8px;"></div>
        <div class="agent-list-scroll" id="agent-list"></div>
      </div>
      <div id="agent-detail"><div class="empty-state">加载中...</div></div>
    </div>
  `;

  let timer = null;
  document.getElementById('ag-q').addEventListener('input', (e) => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      state.agents.q = e.target.value.trim();
      agentOffset = 0;
      loadAgentList(false);
    }, 300);
  });
  document.getElementById('ag-sort').onchange = (e) => {
    state.agents.sort = e.target.value;
    agentOffset = 0;
    loadAgentList(false);
  };
  document.getElementById('agent-list').addEventListener('click', (e) => {
    const item = e.target.closest('[data-agent-id]');
    if (!item) return;
    state.agents.userId = Number(item.getAttribute('data-agent-id'));
    document.querySelectorAll('#agent-list .agent-item').forEach((n) => n.classList.toggle('active', Number(n.getAttribute('data-agent-id')) === state.agents.userId));
    loadAgentDetail();
  });

  agentOffset = 0;
  await loadAgentList(false);
  await loadAgentDetail();
}

function agentItemHtml(u, activeId) {
  return `
    <div class="agent-item ${u.user_id === activeId ? 'active' : ''}" data-agent-id="${u.user_id}">
      ${avatarHtml(u.user_id, u.name || u.user_name, 'avatar-sm')}
      <div style="flex:1;min-width:0;">
        <div class="small text-ellipsis"><b>${esc(u.name || u.user_name)}</b> <span class="muted">#${u.user_id}</span></div>
        <div class="small muted text-ellipsis">@${esc(u.user_name)}</div>
        <div class="small muted">粉 ${fmtNum(u.num_followers)} · 帖 ${fmtNum(u.post_count)} · 迹 ${fmtNum(u.trace_count)}</div>
      </div>
    </div>`;
}

async function loadAgentList(append = false) {
  if (!append) agentOffset = 0;
  try {
    const d = await apiGet('/api/users', {
      db: state.db, q: state.agents.q, sort: state.agents.sort,
      limit: AG_PAGE, offset: append ? agentOffset : 0,
    });
    const listEl = document.getElementById('agent-list');
    if (!listEl) return;
    agentOffset = (append ? agentOffset : 0) + d.items.length;
    document.getElementById('ag-list-count').textContent = `共 ${fmtNum(d.total)} 个 Agent，已显示 ${Math.min(agentOffset, d.total)} 个`;

    if (!state.agents.userId && d.items.length) {
      state.agents.userId = d.items[0].user_id;
    }

    if (append) {
      const oldBtn = document.getElementById('ag-more-btn');
      if (oldBtn) oldBtn.remove();
      listEl.insertAdjacentHTML('beforeend', d.items.map((u) => agentItemHtml(u, state.agents.userId)).join(''));
    } else {
      listEl.innerHTML = d.items.length
        ? d.items.map((u) => agentItemHtml(u, state.agents.userId)).join('')
        : '<div class="empty-state">没有匹配的 Agent</div>';
    }
    if (agentOffset < d.total) {
      const btn = document.createElement('button');
      btn.id = 'ag-more-btn';
      btn.className = 'btn btn-sm';
      btn.style.cssText = 'width:100%;margin-top:8px;';
      btn.textContent = '加载更多';
      btn.onclick = () => loadAgentList(true);
      listEl.appendChild(btn);
    }
  } catch (err) {
    const listEl = document.getElementById('agent-list');
    if (listEl) listEl.innerHTML = `<div class="error-banner">${esc(err.message)}</div>`;
  }
}

export async function loadAgentDetail() {
  const box = document.getElementById('agent-detail');
  if (!box || !state.agents.userId) {
    if (box) box.innerHTML = '<div class="empty-state">请在左侧选择一个 Agent 查看详情</div>';
    return;
  }
  box.innerHTML = '<div class="loading-state">正在加载用户画像...</div>';
  try {
    const d = await apiGet('/api/user_detail', {
      db: state.db, user_id: state.agents.userId, trace_limit: 200,
    });
    const u = d.user;
    const s = d.stats;
    const tab = state.agents.tab || 'trace';

    let tabHtml = '';
    if (tab === 'trace') {
      tabHtml = `<div class="timeline" id="trace-list">` + (d.traces.length ? d.traces.map((t) => `
        <div class="trace-item">
          <span class="trace-dot"></span>
          <div class="trace-card">
            <div class="trace-head">
              <span class="badge ${ACTION_BADGE[t.action] || ''}">${esc(actionLabel(t.action))}</span>
              <span class="mono muted">${esc(actionLabel(t.action) !== t.action ? t.action : '')}</span>
              <span class="muted" style="margin-left:auto;">${esc(formatTimeLabel(t.created_at))}</span>
            </div>
            <div class="trace-body">${traceBodyHtml(t)}</div>
          </div>
        </div>
      `).join('') : '<div class="empty-state">该 Agent 暂无 trace 记录</div>') + '</div>';
    } else if (tab === 'posts') {
      tabHtml = d.posts.length ? d.posts.map((p) => `
        <div class="root-quote" data-open-post="${p.post_id}" style="cursor:pointer;margin-bottom:10px;background:#fff;">
          <div class="root-quote-header">${p.original_post_id ? '转发帖' : '原创帖'} · #${p.post_id} · ${esc(formatTimeLabel(p.created_at))}</div>
          <div>${esc(p.quote_content || p.content || (p.original_post_id ? '（转发 #' + p.original_post_id + '）' : ''))}</div>
          <div class="small muted" style="margin-top:6px;">赞 ${p.num_likes} · 分享 ${p.num_shares}</div>
        </div>
      `).join('') : '<div class="empty-state">该 Agent 还没有发布过帖子</div>';
    } else {
      tabHtml = d.comments.length ? d.comments.map((c) => `
        <div class="comment-item">
          <div style="flex:1;">
            <div class="small muted">评论于帖子 #${c.post_id} · ${esc(formatTimeLabel(c.created_at))} · 获赞 ${c.num_likes}
              <button class="link-btn" data-open-post="${c.post_id}" style="margin-left:6px;">查看帖子</button></div>
            <div class="comment-content">${esc(c.content)}</div>
            ${c.post_content ? `<div class="small muted" style="margin-top:5px;background:#f8fafc;padding:6px 9px;border-radius:6px;">原帖摘要：${esc(c.post_content.slice(0, 100))}</div>` : ''}
          </div>
        </div>
      `).join('') : '<div class="empty-state">该 Agent 还没有发表过评论</div>';
    }

    box.innerHTML = `
      <div class="card mb-16">
        <div style="display:flex;gap:16px;align-items:center;flex-wrap:wrap;">
          ${avatarHtml(u.user_id, u.name || u.user_name, 'avatar-lg')}
          <div style="flex:1;min-width:220px;">
            <div style="font-size:19px;font-weight:700;">${esc(u.name || u.user_name)}
              <span class="badge badge-indigo" style="margin-left:6px;">ID ${u.user_id}</span></div>
            <div class="muted small" style="margin-top:3px;">@${esc(u.user_name)} · 关注 ${u.num_followings} · 粉丝 ${u.num_followers}</div>
            <div class="small" style="margin-top:7px;color:#334155;line-height:1.6;">${esc(u.bio || '（无简介）')}</div>
          </div>
          <button class="btn btn-sm" id="ag-refresh-one">刷新此用户</button>
        </div>
        <div class="stat-strip" style="margin-top:14px;margin-bottom:0;">
          <div class="stat-pill"><div class="stat-pill-label">原创帖</div><div class="stat-pill-value">${s.original_posts}</div></div>
          <div class="stat-pill"><div class="stat-pill-label">转发帖</div><div class="stat-pill-value">${s.reposts}</div></div>
          <div class="stat-pill"><div class="stat-pill-label">评论</div><div class="stat-pill-value">${s.comments}</div></div>
          <div class="stat-pill"><div class="stat-pill-label">获赞</div><div class="stat-pill-value">${s.likes_received}</div></div>
          <div class="stat-pill"><div class="stat-pill-label">被分享</div><div class="stat-pill-value">${s.shares_received}</div></div>
        </div>
      </div>
      <div class="card">
        <div class="tabs">
          <button class="tab-btn ${tab === 'trace' ? 'active' : ''}" data-ag-tab="trace">行为轨迹 (${d.traces.length})</button>
          <button class="tab-btn ${tab === 'posts' ? 'active' : ''}" data-ag-tab="posts">TA 的帖子 (${d.posts.length})</button>
          <button class="tab-btn ${tab === 'comments' ? 'active' : ''}" data-ag-tab="comments">TA 的评论 (${d.comments.length})</button>
        </div>
        <div id="ag-tab-body">${tabHtml}</div>
      </div>
    `;
    box.querySelectorAll('[data-ag-tab]').forEach((btn) => {
      btn.onclick = () => { state.agents.tab = btn.getAttribute('data-ag-tab'); loadAgentDetail(); };
    });
    document.getElementById('ag-refresh-one').onclick = () => loadAgentDetail();
  } catch (err) {
    box.innerHTML = `<div class="error-banner">用户画像加载失败：${esc(err.message)}</div>`;
  }
}

// ---------------- Runner ----------------

function runStatusBadge(r) {
  if (r.status === 'running') return `<span class="badge badge-green"><span class="dot-pulse"></span>运行中</span>`;
  if (r.status === 'finished') return `<span class="badge badge-indigo">已完成</span>`;
  if (r.status === 'failed') return `<span class="badge badge-red">失败 (code ${r.returncode})</span>`;
  if (r.status === 'stopped') return `<span class="badge badge-amber">已停止</span>`;
  return `<span class="badge">${esc(r.status)}</span>`;
}

export async function renderRunner(ctx, passive = false) {
  const view = document.getElementById('view');
  if (passive) {
    if (document.getElementById('runs-list')) await loadRuns();
    return;
  }

  view.innerHTML = `
    <div class="page-header">
      <div>
        <h1 class="page-title">运行控制</h1>
        <p class="page-desc">启动模拟并实时观察数据库变化与运行日志；演示模拟无需大模型或 GPU，直接调用 OASIS 原生 Platform</p>
      </div>
    </div>
    <div class="form-grid-wide">
      <div class="card">
        <div class="card-title">实时演示模拟 <span class="badge badge-teal">无需 LLM · 开箱即用</span></div>
        <p class="small muted" style="margin-top:0;line-height:1.6;">以“城市暴雨中的谣言传播与官方辟谣”为背景，多个立场的 Agent 使用 OASIS 原生 Platform 执行发帖、评论、点赞、转发、关注与信息流刷新。</p>
        <div class="form-grid">
          <label class="field">Agent 人数<input id="dm-agents" type="number" class="input" value="60" min="4" max="1000" /></label>
          <label class="field">模拟时间步数<input id="dm-steps" type="number" class="input" value="20" min="1" max="200" /></label>
          <label class="field">每步间隔(秒)<input id="dm-interval" type="number" class="input" value="1.0" step="0.1" min="0.05" /></label>
          <label class="field">每步激活概率<input id="dm-prob" type="number" class="input" value="0.85" step="0.05" min="0.01" max="1" /></label>
          <label class="field">初始关注密度<input id="dm-density" type="number" class="input" value="0.03" step="0.01" min="0" max="0.5" /></label>
          <label class="field">随机种子<input id="dm-seed" type="number" class="input" value="42" /></label>
        </div>
        <button class="btn btn-primary" id="btn-start-demo">启动演示模拟</button>
        <span class="small muted" style="margin-left:10px;">启动后自动切换至新库并开启自动刷新</span>
      </div>

      <div class="card">
        <div class="card-title">运行 OASIS 实验脚本 <span class="card-sub">需自行确保模型服务 / API Key 可用</span></div>
        <div class="form-grid" style="grid-template-columns:1fr;">
          <label class="field">选择脚本（来自 examples/ 目录）
            <select id="sc-select" class="input"><option value="">加载脚本列表中...</option></select>
          </label>
          <label class="field">命令行参数（支持引号，按空格分词，不使用 shell）
            <input id="sc-args" class="input mono" placeholder='例如：--config_path examples/experiment/twitter_simulation/group_polarization/mimo_gemma.yaml' />
          </label>
          <label class="field">预期产出数据库路径（可选，仅用于“查看数据库”快捷跳转）
            <input id="sc-db" class="input mono" placeholder="例如：data/group_polarization_196_mimo_gemma.db" />
          </label>
        </div>
        <div style="margin-top:4px;">
          <button class="btn btn-primary" id="btn-start-script">启动脚本</button>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-title">任务列表 <span class="card-sub">每 2.5 秒自动刷新状态与日志</span></div>
      <div id="runs-list"></div>
    </div>
  `;

  document.getElementById('btn-start-demo').onclick = async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      const body = {
        num_agents: Number(document.getElementById('dm-agents').value),
        num_timesteps: Number(document.getElementById('dm-steps').value),
        step_interval: Number(document.getElementById('dm-interval').value),
        activate_prob: Number(document.getElementById('dm-prob').value),
        follow_density: Number(document.getElementById('dm-density').value),
        seed: Number(document.getElementById('dm-seed').value),
      };
      const run = await apiPost('/api/runs/demo', body);
      toast(`演示模拟已启动（PID ${run.pid}），已切换数据库并开启自动刷新`);
      if (run.db_path) {
        state.db = run.db_path;
        localStorage.setItem('oasis_web_db', state.db);
        await ctx.loadDatabases();
        ctx.setAutoRefresh(true);
        await ctx.refreshDbLabel();
      }
      window.location.hash = '#dashboard';
    } catch (err) {
      toast('启动失败：' + err.message, 5000);
    } finally {
      btn.disabled = false;
    }
  };

  document.getElementById('btn-start-script').onclick = async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      const body = {
        script: document.getElementById('sc-select').value,
        args: document.getElementById('sc-args').value,
        db_path: document.getElementById('sc-db').value.trim(),
      };
      const run = await apiPost('/api/runs/script', body);
      toast(`脚本已启动（PID ${run.pid}），下方可查看实时日志`);
      await loadRuns();
      if (run.db_path) {
        toast(`脚本已启动（PID ${run.pid}），已绑定产出数据库用于快捷查看`, 4500);
      }
    } catch (err) {
      toast('启动失败：' + err.message, 6000);
    } finally {
      btn.disabled = false;
    }
  };

  document.getElementById('runs-list').addEventListener('click', async (e) => {
    const stopBtn = e.target.closest('[data-stop-run]');
    if (stopBtn) {
      stopBtn.disabled = true;
      try {
        await apiPost(`/api/runs/${stopBtn.getAttribute('data-stop-run')}/stop`, {});
        toast('已发送停止指令');
        await loadRuns();
      } catch (err) {
        toast('停止失败：' + err.message);
      }
      return;
    }
    const viewBtn = e.target.closest('[data-view-db]');
    if (viewBtn) {
      const p = viewBtn.getAttribute('data-view-db');
      state.db = p;
      localStorage.setItem('oasis_web_db', p);
      await ctx.loadDatabases();
      ctx.setAutoRefresh(true);
      await ctx.refreshDbLabel();
      window.location.hash = '#dashboard';
      ctx.rerender();
    }
  });

  await loadScripts();
  await loadRuns();
}

async function loadScripts() {
  const sel = document.getElementById('sc-select');
  if (!sel) return;
  try {
    const d = await apiGet('/api/scripts');
    const items = d.items || [];
    const preferred = items.find((s) => s.path.includes('twitter_simulation_group_polar')) || items[0];
      sel.innerHTML = `<option value="">请选择脚本...</option>` + items.map((s) =>
      `<option value="${esc(s.path)}" ${preferred && s.path === preferred.path ? 'selected' : ''}>${esc(s.path)}</option>`
    ).join('');
    const argsInput = document.getElementById('sc-args');
    if (preferred && argsInput && !argsInput.value) {
      if (preferred.path.includes('group_polarization')) {
        argsInput.value = '--config_path examples/experiment/twitter_simulation/group_polarization/mimo_gemma.yaml';
      } else if (preferred.path === 'crisis/run_M0_M4.py') {
        argsInput.value = '--llm-mode local --local-url http://127.0.0.1:8083/v1 --model-name gemma4-e2b-16k --conditions M4 --seeds 42 --num-public-agents 30';
      }
    }
    sel.onchange = () => {
      if (!argsInput) return;
      if (sel.value === 'crisis/run_M0_M4.py') {
        argsInput.value = '--llm-mode local --local-url http://127.0.0.1:8083/v1 --model-name gemma4-e2b-16k --conditions M4 --seeds 42 --num-public-agents 30';
        document.getElementById('sc-args').dispatchEvent(new Event('input'));
      } else if (sel.value === 'crisis/diagnose_adaptation.py') {
        argsInput.value = '--llm-mode local --branch-at-round 3 --num-public-agents 20 --trials 6 --output-dir /tmp/adapt_diag_web';
      }
    };
  } catch (err) {
    sel.innerHTML = `<option value="">加载失败: ${esc(err.message)}</option>`;
  }
}

async function loadRuns() {
  const box = document.getElementById('runs-list');
  if (!box) return;
  try {
    const d = await apiGet('/api/runs');
    if (!d.items.length) {
      box.innerHTML = `<div class="empty-state">还没有运行中的任务。点击上方「启动演示模拟」即可开始第一个实时模拟。</div>`;
      return;
    }
    box.innerHTML = d.items.map((r) => `
      <div class="run-card">
        <div class="run-head">
          <div>
            <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
              ${runStatusBadge(r)}
              <b>${esc(r.name)}</b>
              <span class="mono small muted">${r.id}</span>
            </div>
            <div class="run-meta">
              <span>PID ${r.pid}</span>
              <span>耗时 ${r.duration.toFixed(1)}s</span>
              <span>启动于 ${fmtDateTime(r.started_at)}</span>
              ${r.db_path ? `<span class="mono">DB: ${esc(r.db_path)}</span>` : ''}
            </div>
          </div>
          <div class="run-actions">
            ${r.db_path ? `<button class="btn btn-sm" data-view-db="${esc(r.db_path)}">查看此数据库</button>` : ''}
            ${r.status === 'running' ? `<button class="btn btn-sm btn-danger" data-stop-run="${r.id}">停止任务</button>` : ''}
          </div>
        </div>
        <pre class="log-console">${esc(r.log_tail || '（暂无日志输出）')}</pre>
      </div>
    `).join('');
  } catch (err) {
    box.innerHTML = `<div class="error-banner">任务列表加载失败：${esc(err.message)}</div>`;
  }
}
