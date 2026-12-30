export async function apiGet(path, params = {}) {
  const url = new URL(path, window.location.origin);
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, v);
  }
  const resp = await fetch(url.toString(), { cache: 'no-store' });
  let data = null;
  try { data = await resp.json(); } catch (_) { data = {}; }
  if (!resp.ok) {
    throw new Error(data.error || `HTTP ${resp.status}`);
  }
  return data;
}

export async function apiPost(path, body = {}) {
  const resp = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {}),
  });
  let data = null;
  try { data = await resp.json(); } catch (_) { data = {}; }
  if (!resp.ok) {
    throw new Error(data.error || `HTTP ${resp.status}`);
  }
  return data;
}

export function esc(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function fmtNum(n) {
  if (n === null || n === undefined) return '0';
  const num = Number(n);
  if (Number.isNaN(num)) return String(n);
  if (num >= 10000) return (num / 10000).toFixed(1) + 'w';
  return num.toLocaleString('zh-CN');
}

export function fmtBytes(bytes) {
  if (!bytes) return '0 KB';
  if (bytes >= 1024 * 1024 * 1024) return (bytes / (1024 ** 3)).toFixed(2) + ' GB';
  if (bytes >= 1024 * 1024) return (bytes / (1024 ** 2)).toFixed(1) + ' MB';
  return (bytes / 1024).toFixed(0) + ' KB';
}

export function fmtDateTime(tsSec) {
  if (!tsSec) return '-';
  const d = new Date(tsSec * 1000);
  return d.toLocaleString('zh-CN', { hour12: false });
}

export function formatTimeLabel(t) {
  const s = String(t ?? '');
  if (/^\d+(\.\d+)?$/.test(s)) return `t = ${s}`;
  if (s.length >= 16) return s.slice(5, 16);
  return s;
}

const AVATAR_COLORS = [
  '#4f46e5', '#0d9488', '#d97706', '#db2777', '#2563eb', '#7c3aed',
  '#059669', '#dc2626', '#0891b2', '#9333ea', '#65a30d', '#ea580c',
];

export function avatarColor(seed) {
  const s = String(seed ?? '');
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return AVATAR_COLORS[h % AVATAR_COLORS.length];
}

export function avatarHtml(nameOrId, text, cls = '') {
  const ch = String(text || nameOrId || '?').trim().slice(0, 1) || '?';
  return `<span class="avatar ${cls}" style="background:${avatarColor(nameOrId)}">${esc(ch)}</span>`;
}

export const ACTION_LABELS = {
  refresh: '刷新信息流',
  create_post: '发布帖子',
  create_comment: '发表评论',
  like_post: '点赞帖子',
  unlike_post: '取消点赞',
  dislike_post: '点踩帖子',
  repost: '转发',
  quote_post: '引用转发',
  follow: '关注用户',
  unfollow: '取消关注',
  like_comment: '点赞评论',
  dislike_comment: '点踩评论',
  do_nothing: '无操作',
  sign_up: '注册账号',
  search_posts: '搜索帖子',
  search_user: '搜索用户',
  trend: '查看热搜',
  report_post: '举报帖子',
  mute: '屏蔽用户',
};

export function actionLabel(a) {
  return ACTION_LABELS[a] || a;
}
