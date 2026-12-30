import { apiGet, esc, fmtNum, formatTimeLabel, avatarHtml } from './api.js';
import { state } from './store.js';

let toastTimer = null;

export function toast(msg, ms = 3200) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add('hidden'), ms);
}

export function postCardHtml(p, opts = {}) {
  const name = p.name || p.user_name || `用户 #${p.user_id}`;
  const uname = p.user_name ? `@${p.user_name}` : `ID ${p.user_id}`;
  const uid = p.user_id;
  const isRepost = p.original_post_id !== null && p.original_post_id !== undefined;
  let bodyHtml = '';
  if (isRepost) {
    const rootUser = p.root_post ? (p.root_post.user_name || p.root_post.name) : p.original_post_id;
    bodyHtml += `<div class="repost-banner">↻ 转发了 ${esc(p.root_post ? '@' + (p.root_post.user_name || rootUser) : '原帖 #' + p.original_post_id)}</div>`;
    if (p.quote_content) {
      bodyHtml += `<div class="post-body">${esc(p.quote_content)}</div>`;
    } else if (p.content && !p.root_post) {
      bodyHtml += `<div class="post-body">${esc(p.content)}</div>`;
    }
    if (p.root_post) {
      const rc = p.root_post.content || '';
      bodyHtml += `
        <div class="root-quote" ${opts.clickable !== false ? `data-open-post="${p.root_post.post_id}"` : ''}>
          <div class="root-quote-header">@${esc(rootUser)} 的原帖</div>
          <div>${esc(opts.full ? rc : (rc.length > 400 ? rc.slice(0, 400) + '…' : rc))}</div>
        </div>`;
    } else {
      bodyHtml += `<div style="margin-top:8px;"><button class="link-btn" data-open-post="${p.original_post_id}">查看原帖 #${p.original_post_id} →</button></div>`;
    }
  } else {
    bodyHtml += `<div class="post-body">${esc(opts.full ? p.content : (p.content || '').slice(0, 500))}</div>`;
  }

  return `
    <article class="post-card" ${opts.clickable !== false ? `data-post-id="${p.post_id}"` : ''} style="${opts.clickable === false ? 'cursor:default;' : ''}">
      <div class="post-head">
        ${avatarHtml(uid, name)}
        <div class="post-meta">
          <div class="post-author-line">
            <span class="post-author">${esc(name)}</span>
            <span class="post-uname">${esc(uname)}</span>
            ${uid !== undefined ? `<button class="link-btn" data-jump-user="${uid}" title="查看该用户画像">画像</button>` : ''}
            <span class="post-time">${esc(formatTimeLabel(p.created_at))} · #${p.post_id}</span>
          </div>
          ${bodyHtml}
        </div>
      </div>
      <div class="post-stats">
        <span class="stat-item">评论 ${fmtNum(p.comment_count ?? 0)}</span>
        <span class="stat-item">点赞 ${fmtNum(p.num_likes)}</span>
        <span class="stat-item">点踩 ${fmtNum(p.num_dislikes || 0)}</span>
        <span class="stat-item">分享/转发 ${fmtNum(p.num_shares)}</span>
        ${p.num_reports ? `<span class="stat-item">举报 ${fmtNum(p.num_reports)}</span>` : ''}
      </div>
    </article>`;
}

export function closeDrawer() {
  document.getElementById('drawer').classList.add('hidden');
  document.getElementById('drawer-backdrop').classList.add('hidden');
  state.drawerToken += 1;
}

export async function openPostDrawer(postId) {
  if (!state.db) { toast('请先选择数据库'); return; }
  const token = ++state.drawerToken;
  const drawer = document.getElementById('drawer');
  document.getElementById('drawer-backdrop').classList.remove('hidden');
  drawer.classList.remove('hidden');
  drawer.innerHTML = `<div class="drawer-head"><strong>帖子详情</strong><button class="drawer-close" data-close-drawer>×</button></div><div class="loading-state">正在加载...</div>`;
  try {
    const d = await apiGet('/api/post_detail', { db: state.db, post_id: postId });
    if (token !== state.drawerToken) return;
    const p = d.post;
    drawer.innerHTML = `
      <div class="drawer-head">
        <strong>帖子详情 · #${p.post_id}</strong>
        <button class="drawer-close" data-close-drawer>×</button>
      </div>
      ${d.root_post ? `<div class="small muted" style="margin-bottom:8px;">当前为转发帖，原帖 #${d.root_post.post_id}（可点击上方原帖卡片或此处查看：<button class="link-btn" data-open-post="${d.root_post.post_id}">打开原帖</button>）</div>` : ''}
      ${postCardHtml({ ...p, root_post: d.root_post }, { clickable: false, full: true })}
      <div class="section-title">评论 (${d.comments.length})</div>
      ${d.comments.length ? d.comments.map((c) => `
        <div class="comment-item">
          ${avatarHtml(c.user_id, c.name || c.user_name, 'avatar-sm')}
          <div style="flex:1;min-width:0;">
            <div class="small" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
              <b>${esc(c.name || c.user_name)}</b>
              <span class="muted">@${esc(c.user_name || c.user_id)}</span>
              <button class="link-btn" data-jump-user="${c.user_id}">画像</button>
              <span class="muted" style="margin-left:auto;">${esc(formatTimeLabel(c.created_at))} · 赞 ${c.num_likes || 0}</span>
            </div>
            <div class="comment-content">${esc(c.content)}</div>
          </div>
        </div>
      `).join('') : '<div class="muted small">暂无评论</div>'}
      <div class="section-title">点赞用户 (${d.likers.length})</div>
      ${d.likers.length ? `<div class="chip-list">${d.likers.map((l) =>
        `<span class="chip" data-jump-user="${l.user_id}" title="${esc(l.created_at)}">@${esc(l.user_name || l.user_id)}</span>`
      ).join('')}</div>` : '<div class="muted small">暂无点赞用户</div>'}
      <div class="section-title">相关转发 (${d.reposts.length})</div>
      ${d.reposts.length ? d.reposts.map((r) => `
        <div class="rank-row" data-open-post="${r.post_id}">
          ${avatarHtml(r.user_id, r.name || r.user_name, 'avatar-sm')}
          <div style="flex:1;min-width:0;">
            <div class="small"><b>${esc(r.name || r.user_name)}</b> <span class="muted">@${esc(r.user_name)} · ${esc(formatTimeLabel(r.created_at))}</span></div>
            ${r.quote_content ? `<div class="small muted text-ellipsis">${esc(r.quote_content)}</div>` : ''}
          </div>
        </div>
      `).join('') : '<div class="muted small">暂无其他用户转发记录</div>'}
    `;
  } catch (err) {
    if (token !== state.drawerToken) return;
    drawer.innerHTML = `<div class="drawer-head"><strong>帖子详情</strong><button class="drawer-close" data-close-drawer>×</button></div><div class="error-banner">${esc(err.message)}</div>`;
  }
}

export function openModal(html) {
  const modal = document.getElementById('modal');
  modal.innerHTML = html;
  document.getElementById('modal-backdrop').classList.remove('hidden');
}

export function closeModal() {
  document.getElementById('modal-backdrop').classList.add('hidden');
}

export async function openUserQuickCard(userId) {
  if (!state.db) return;
  openModal(`<div class="loading-state">正在加载用户...</div>`);
  try {
    const d = await apiGet('/api/user_detail', { db: state.db, user_id: userId, trace_limit: 10 });
    const u = d.user;
    openModal(`
      <div style="display:flex;justify-content:space-between;align-items:flex-start;">
        <div style="display:flex;gap:14px;align-items:center;">
          ${avatarHtml(u.user_id, u.name || u.user_name, 'avatar-lg')}
          <div>
            <div style="font-size:18px;font-weight:700;">${esc(u.name || u.user_name)}</div>
            <div class="muted small">@${esc(u.user_name)} · ID ${u.user_id}</div>
          </div>
        </div>
        <button class="drawer-close" data-close-modal>×</button>
      </div>
      <div class="small" style="margin:14px 0;line-height:1.6;color:#334155;">${esc(u.bio || '（无简介）')}</div>
      <div class="small muted">关注 ${u.num_followings} · 粉丝 ${u.num_followers} · 帖子 ${d.stats.posts} · 评论 ${d.stats.comments} · 获赞 ${d.stats.likes_received}</div>
      <div style="margin-top:18px;display:flex;justify-content:flex-end;">
        <button class="btn btn-primary btn-sm" data-jump-user="${u.user_id}">查看完整画像与行为轨迹 →</button>
      </div>
    `);
  } catch (err) {
    openModal(`<div class="error-banner">${esc(err.message)}</div><button class="btn btn-sm" data-close-modal>关闭</button>`);
  }
}
