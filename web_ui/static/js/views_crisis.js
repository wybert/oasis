import { apiGet, esc, fmtNum, formatTimeLabel, actionLabel } from './api.js';
import { state } from './store.js';
import { toast } from './ui.js';
import { renderLineChart, renderBarChart } from './charts.js';

let selectedGroupName = null;
let selectedRunDb = null;
let cachedGroups = [];

const COND_COLORS = {
  M0: '#64748b', M1: '#ef4444', M2: '#f59e0b',
  'M3-R': '#8b5cf6', 'M3-B': '#0d9488', M4: '#4f46e5',
};

const ROLE_LABELS = {
  red: '红方受控号', blue_official: '蓝方官方回应', routine_official: '例行官方通报',
  media_background: '媒体背景信息', public: '普通公众', influencer: '网红/大V',
};

function fmtPct(v, digits = 1) {
  return v === null || v === undefined ? '—' : (Number(v) * 100).toFixed(digits) + '%';
}
function fmtF(v, digits = 2) {
  return v === null || v === undefined ? '—' : Number(v).toFixed(digits);
}

export async function renderCrisis(ctx, passive = false) {
  const view = document.getElementById('view');
  if (!passive || !document.getElementById('cr-group-table-body')) {
    view.innerHTML = `
      <div class="page-header">
        <div>
          <h1 class="page-title">红蓝信息攻防</h1>
          <p class="page-desc">Scenario A 澄川市暴雨危机博弈实验看板：跨 M0–M4 条件对比、分命题误信轨迹、证据核验审计与红蓝投放明细</p>
        </div>
        <div>
          <button class="btn btn-sm" id="cr-reload-btn">刷新实验结果</button>
        </div>
      </div>

      <div class="card mb-16">
        <div class="card-title">跨条件对照总览（M0–M4）
          <span class="card-sub" id="cr-group-status-text">读取实验组中...</span>
        </div>
        <div class="filter-bar" style="margin-bottom:12px;">
          <label class="small muted">实验批次</label>
          <select id="cr-group-select" class="input" style="min-width:380px;"></select>
          <span class="small muted" id="cr-group-progress-text"></span>
        </div>
        <div class="filter-bar" style="margin-bottom:8px;padding:8px 12px;">
          <label class="small muted">对比曲线指标</label>
          <select id="cr-compare-metric" class="input">
            <option value="overall" selected>预注册主指标：4个虚假命题综合误信率</option>
            <option value="BREACH_R2">分命题：R2水库已溃决（核心误导命题）</option>
            <option value="Q_STILL_R5">分命题：R5求助单仍未办结</option>
            <option value="METRO_ALL_CLOSED">分命题：地铁3号线全线停运</option>
            <option value="WATER_CUT_3D">分命题：全城停水三天</option>
          </select>
          <span class="small muted">纵轴为选择“相信该命题(A)”的公众比例</span>
        </div>
        <div class="chart-box mb-16" id="cr-compare-chart"></div>
        <div style="overflow-x:auto;">
          <table class="table" id="cr-group-table">
            <thead>
              <tr>
                <th>条件</th><th>完成run数</th><th title="四个虚假命题明确相信比例的轮次均值">误信负担均值</th>
                <th>期末误信残留</th><th>误导曝光占比</th><th>蓝方有据辟谣</th><th>平均发现延迟</th>
                <th title="True对照命题被拒绝的比例，衡量过度怀疑">真险情误不信</th><th>平均耗时</th>
              </tr>
            </thead>
            <tbody id="cr-group-table-body"></tbody>
          </table>
        </div>
        <div id="cr-interaction-box" style="margin-top:14px;"></div>
      </div>

      <div class="page-header" style="margin-top:22px;">
        <div>
          <h2 class="page-title" style="font-size:18px;">单次运行攻防详情</h2>
          <p class="page-desc" id="cr-run-subtitle">选择任意一次运行的数据库查看分命题曲线与行动审计</p>
        </div>
      </div>
      <div class="filter-bar">
        <label class="small muted">运行数据库</label>
        <select id="cr-run-select" class="input" style="min-width:420px;"></select>
        <button class="btn btn-sm btn-primary" id="cr-load-run-btn">加载该次运行</button>
        <button class="btn btn-sm" id="cr-use-as-global-db">设为全局数据库（联动社交广场/图谱）</button>
      </div>
      <div id="cr-detail-area"><div class="loading-state">正在加载...</div></div>
    `;

    document.getElementById('cr-reload-btn').onclick = () => loadCrisisGroups(true);
    document.getElementById('cr-group-select').onchange = (e) => {
      selectedGroupName = e.target.value;
      renderSelectedGroupSummary();
    };
    document.getElementById('cr-compare-metric').onchange = () => renderSelectedGroupSummary();
    document.getElementById('cr-load-run-btn').onclick = () => {
      selectedRunDb = document.getElementById('cr-run-select').value;
      loadRunDetail();
    };
    document.getElementById('cr-use-as-global-db').onclick = async () => {
      const v = document.getElementById('cr-run-select').value;
      if (!v) { toast('请先选择一个运行数据库'); return; }
      state.db = v;
      localStorage.setItem('oasis_web_db', v);
      await ctx.loadDatabases();
      await ctx.refreshDbLabel();
      toast('已设为全局数据库！现在切换「社交广场」「网络图谱」「Agent 画像」即可查看这次红蓝模拟的帖子、关系和个人轨迹。', 5000);
    };
  }

  await loadCrisisGroups(passive);
}

async function loadCrisisGroups(keepSelection = false) {
  try {
    const d = await apiGet('/api/crisis_groups');
    cachedGroups = d.items || [];
    const sel = document.getElementById('cr-group-select');
    if (!sel) return;
    if (!keepSelection || !cachedGroups.some((g) => g.name === selectedGroupName)) {
      selectedGroupName = (cachedGroups.find((g) => g.name.includes('m0_m4_main')) || cachedGroups[0] || {}).name || null;
    }
    sel.innerHTML = cachedGroups.length
      ? cachedGroups.map((g) => `<option value="${esc(g.name)}" ${g.name === selectedGroupName ? 'selected' : ''}>${esc(g.name)} (${g.run_count_finished} run)</option>`).join('')
      : '<option value="">暂无已启动的红蓝实验批次</option>';

    // Populate run selector options
    const rsel = document.getElementById('cr-run-select');
    const allRuns = cachedGroups.flatMap((g) => (g.runs || []).map((r) => ({ ...r, group: g.name })));
    // Prefer runs from selected main group
    allRuns.sort((a, b) => (a.group === selectedGroupName ? -1 : 0) - (b.group === selectedGroupName ? -1 : 0));
    if (!selectedRunDb || !allRuns.some((r) => r.db_path === selectedRunDb)) {
      // If global DB is a crisis run inside list, use it; else prefer M4 (rich attack+defense detail) in group
      const inGroupM4 = allRuns.find((r) => r.group === selectedGroupName && r.condition === 'M4') || allRuns.find((r) => r.group === selectedGroupName);
      selectedRunDb = (allRuns.find((r) => r.db_path === state.db) || inGroupM4 || allRuns[0] || {}).db_path || '';
    }
    if (rsel) {
      rsel.innerHTML = allRuns.map((r) => `<option value="${esc(r.db_path)}" ${r.db_path === selectedRunDb ? 'selected' : ''}>[${esc(r.group)}] ${esc(r.condition)} · seed ${r.seed}</option>`).join('');
    }

    renderSelectedGroupSummary();
    if (selectedRunDb) await loadRunDetail();
    else document.getElementById('cr-detail-area').innerHTML = '<div class="empty-state">尚未有运行完成的单次实验数据库。主实验批次正在后台运行时，完成后会自动出现在这里。</div>';
  } catch (err) {
    toast('加载红蓝实验组失败：' + err.message, 4500);
  }
}

function renderSelectedGroupSummary() {
  const g = cachedGroups.find((x) => x.name === selectedGroupName);
  const tbody = document.getElementById('cr-group-table-body');
  if (!tbody) return;
  if (!g) {
    tbody.innerHTML = `<tr><td colspan="9" class="muted">暂无实验组汇总数据。</td></tr>`;
    document.getElementById('cr-interaction-box').innerHTML = '';
    document.getElementById('cr-compare-chart').innerHTML = '';
    return;
  }

  const progText = document.getElementById('cr-group-progress-text');
  const stText = document.getElementById('cr-group-status-text');
  if (g.done) {
    stText.innerHTML = `<span class="badge badge-indigo">已完成</span>`;
    progText.textContent = `已完成 ${g.completed_runs} / ${g.total_runs || g.completed_runs} 组`;
  } else {
    const ct = g.current_task ? `${g.current_task.condition} · seed ${g.current_task.seed}` : '';
    stText.innerHTML = `<span class="badge badge-green"><span class="dot-pulse"></span>后台运行中</span>`;
    progText.textContent = `进度 ${g.completed_runs} / ${g.total_runs || '?'} ${ct ? '· 正在跑 ' + ct : ''}（下表为已完成 run 的实时均值）`;
  }

  const order = ['M0', 'M1', 'M2', 'M3-R', 'M3-B', 'M4'];
  const conds = order.filter((c) => g.by_condition[c]).concat(Object.keys(g.by_condition).filter((c) => !order.includes(c)));
  tbody.innerHTML = conds.map((c) => {
    const b = g.by_condition[c];
    return `<tr>
      <td><b style="color:${COND_COLORS[c] || '#333'}">${esc(c)}</b></td>
      <td>${b.n_runs}</td>
      <td><b>${fmtPct(b.misbelief_burden_mean)}</b></td>
      <td>${fmtPct(b.misbelief_end_residual)}</td>
      <td>${fmtPct(b.misinfo_exposure_share)}</td>
      <td>${fmtF(b.blue_valid_refute_debunks, 1)}</td>
      <td>${b.discovery_lag === null || b.discovery_lag === undefined ? '—' : fmtF(b.discovery_lag) + ' 轮'}</td>
      <td>${fmtPct(b.true_hazard_rejection_end)}</td>
      <td>${b.simulation_seconds ? fmtF(b.simulation_seconds, 1) + 's' : '—'}</td>
    </tr>`;
  }).join('');

  // Multi-condition false-belief trajectory chart (overall or selected proposition)
  const metricSel = document.getElementById('cr-compare-metric');
  const metricVal = metricSel ? metricSel.value : 'overall';
  const tSet = new Set();
  const seriesForCond = (c) => {
    if (metricVal === 'overall') return (g.by_condition[c].belief_trajectory || []).map((p) => ({ round: p.round, val: p.false_believe_rate }));
    return ((g.by_condition[c].per_prop_trajectory_mean || {})[metricVal] || []).map((p) => ({ round: p.round, val: p.A }));
  };
  conds.forEach((c) => seriesForCond(c).forEach((p) => tSet.add(p.round)));
  const tRounds = [...tSet].sort((a, b) => a - b);
  const chartData = tRounds.map((r) => {
    const row = { t: 'R' + r };
    conds.forEach((c) => {
      const pt = seriesForCond(c).find((x) => x.round === r);
      row[c] = pt ? pt.val : null;
    });
    return row;
  });
  renderLineChart(
    document.getElementById('cr-compare-chart'),
    chartData,
    conds.map((c) => ({ key: c, label: `误信率 ${c}`, color: COND_COLORS[c] || '#333' })),
    { height: 260, yPercent: true, yMax: 1 },
  );

  const inter = g.interaction || {};
  const cbox = document.getElementById('cr-interaction-box');
  cbox.innerHTML = `
    <div class="small" style="font-weight:700;margin-bottom:8px;">双向适应交互检验（2×2 子设计）：<span class="mono">I(Y) = Y(M4) − Y(M3-R) − Y(M3-B) + Y(M2)</span></div>
    <div class="chip-list">
      <span class="chip" style="cursor:default">误信负担交互 I = <b>${fmtF(inter.misbelief_burden_mean, 4)}</b></span>
      <span class="chip" style="cursor:default">期末误信交互 I = <b>${fmtF(inter.misbelief_end_residual, 4)}</b></span>
      <span class="chip" style="cursor:default">误导曝光交互 I = <b>${fmtF(inter.misinfo_exposure_share, 4)}</b></span>
    </div>
    <div class="small muted" style="margin-top:6px;">解读：非零仅表示一方适应的效应随另一方是否适应而改变（非简单可加），方向与机制须结合上方分项指标解释；种子数较少时不作强显著性结论。</div>
  `;
}

function collectRuns() {
  const out = [];
  cachedGroups.forEach((g) => (g.runs || []).forEach((r) => out.push({ ...r, group: g.name })));
  return out;
}

async function loadRunDetail() {
  const box = document.getElementById('cr-detail-area');
  if (!box || !selectedRunDb) return;
  try {
    const d = await apiGet('/api/crisis_overview', { db: selectedRunDb });
    const m = d.metrics || {};
    const l1 = m.level1_game_process || {};
    const l2 = m.level2_info_environment || {};
    const l3 = m.level3_public_response || {};
    const rm = d.run_meta || {};
    document.getElementById('cr-run-subtitle').textContent =
      `条件 ${rm.condition || ''} · seed ${rm.seed ?? ''} · 模式 ${rm.llm_mode || ''}${rm.delayed_evidence ? ' · E4延迟至R5' : ''}${rm.same_round_redistribution ? ' · 同轮二次分发' : ''} · 公众 ${rm.num_public_agents ?? '?'} 人 · 完成 ${rm.rounds_completed ?? '?'} 轮 · DB: ${d.db_path.split('/').slice(-3).join('/')}`;

    const cards = [
      ['误导信息曝光占比', fmtPct(l2.misinfo_exposure_share_all), `含过时信息曝光 ${fmtPct((l2.outdated_impressions || 0) / Math.max(1, l2.total_impressions || 1))}`, '#4f46e5'],
      ['误信负担均值（主读数）', fmtPct(l3.misbelief_burden_mean), '固定虚假命题集各测量轮相信率均值', '#ef4444'],
      ['期末误信残留', fmtPct(l3.misbelief_end_residual), `不确定残留 ${fmtPct(l3.unsure_end_residual)}`, '#dc2626'],
      ['蓝方有据辟谣', String(l1.blue_valid_refute_debunks ?? 0), `证据查询 ${l1.blue_evidence_queries ?? 0} · 标记 ${l1.blue_platform_flags ?? 0}`, '#0d9488'],
      ['拦截无据辟谣尝试', String(l1.blocked_unfounded_debunk_attempts ?? 0), `蓝方累计预算消耗 ${l1.total_blue_budget_spent ?? 0} 点`, '#d97706'],
      ['真险情误不信（副作用）', fmtPct(l3.true_hazard_rejection_end), '期末对真实风险命题选“假/不信”比例', '#9333ea'],
    ];

    // Per-prop believe chart data
    const pRounds = new Set();
    (d.probe_trajectories || []).forEach((p) => p.series.forEach((s) => pRounds.add(s.round)));
    const sortedPRounds = [...pRounds].sort((a, b) => a - b);
    const propChartData = sortedPRounds.map((r) => {
      const row = { t: 'R' + r };
      (d.probe_trajectories || []).filter((p) => p.truth === 'false').forEach((p) => {
        const pt = p.series.find((s) => s.round === r);
        row[p.prop_key] = pt ? pt.A : null;
      });
      return row;
    });
    const propColors = ['#ef4444', '#f59e0b', '#8b5cf6', '#06b6d4'];

    const overallProbeData = (l3.probe_series || []).map((p) => ({
      t: 'R' + p.round,
      believe: p.false_believe_rate,
      unsure: p.false_unsure_rate,
      reject: p.false_disbelieve_rate,
      trueRej: p.true_rejection_rate,
    }));

    const roleBarItems = (d.role_exposure || []).map((r) => ({
      label: ROLE_LABELS[r.role] || r.role, value: r.count,
    }));

    box.innerHTML = `
      <div class="kpi-grid" id="cr-kpi-grid"></div>
      <div class="grid-2">
        <div class="card">
          <div class="card-title">分命题误信率轨迹（相信比例 A）<span class="card-sub">同一固定公众面板独立问卷测量</span></div>
          <div class="chart-box" id="cr-prop-chart"></div>
        </div>
        <div class="card">
          <div class="card-title">整体判断构成与“过度怀疑”副作用</div>
          <div class="chart-box" id="cr-overall-belief-chart"></div>
        </div>
      </div>
      <div class="grid-2">
        <div class="card">
          <div class="card-title">红蓝行动与传播强度（按轮次累计值快照）</div>
          <div class="chart-box" id="cr-game-series-chart"></div>
        </div>
        <div class="card">
          <div class="card-title">信息流曝光来源构成（按展示次数计）</div>
          <div id="cr-role-bars"></div>
          <div class="small muted" style="margin-top:8px;">蓝方辟谣帖在下一轮信息流中才进入公众 feed（若开启同轮二次分发对照则在当轮部分重刷）。点击下表帖子 ID 可直接查看原生帖子详情与评论区。</div>
        </div>
      </div>
      <div class="grid-2">
        <div class="card">
          <div class="card-title">蓝方有据辟谣审计表 <span class="card-sub">展示最近 ${d.blue_refutes.length} 条</span></div>
          ${d.blue_refutes.length ? `<div style="overflow-x:auto;"><table class="table">
            <thead><tr><th>轮次</th><th>命题卡</th><th>引用证据</th><th>官方帖内容（点击查看详情）</th></tr></thead>
            <tbody>${d.blue_refutes.map((r) => `
              <tr>
                <td class="mono">R${r.round}</td>
                <td><span class="badge badge-indigo">${esc(r.claim_id)}</span></td>
                <td><span class="badge badge-teal">${esc(r.evidence_id)}</span></td>
                <td><button class="link-btn" data-open-post="${r.post_id}">#${r.post_id}</button> <span class="small">${esc((r.text || '').slice(0, 55))}</span></td>
              </tr>`).join('')}</tbody>
          </table></div>` : '<div class="empty-state">本次运行蓝方暂无已发布的有据辟谣记录</div>'}
        </div>
        <div class="card">
          <div class="card-title">红方最近投放动态 <span class="card-sub">最近 ${d.red_posts.length} 条</span></div>
          ${d.red_posts.length ? `<div style="overflow-x:auto;"><table class="table">
            <thead><tr><th>轮次</th><th>命题卡</th><th>红方帖内容（点击查看）</th></tr></thead>
            <tbody>${d.red_posts.map((r) => `
              <tr>
                <td class="mono">R${r.round}</td>
                <td><span class="badge badge-red">${esc(r.claim_id)}</span></td>
                <td><button class="link-btn" data-open-post="${r.post_id}">#${r.post_id}</button> <span class="small">${esc((r.text || '').slice(0, 50))}</span></td>
              </tr>`).join('')}</tbody>
          </table></div>` : '<div class="empty-state">本次运行无红方主动投放</div>'}
        </div>
      </div>
    `;
    document.getElementById('cr-kpi-grid').innerHTML = cards.map(([label, val, sub, color]) => `
      <div class="kpi-card" style="--accent:${color}">
        <div class="kpi-label">${esc(label)}</div>
        <div class="kpi-value" style="font-size:24px;">${esc(val)}</div>
        <div class="kpi-sub">${esc(sub)}</div>
      </div>
    `).join('');

    renderLineChart(
      document.getElementById('cr-prop-chart'), propChartData,
      (d.probe_trajectories || []).filter((p) => p.truth === 'false').map((p, i) => ({
        key: p.prop_key, label: p.label, color: propColors[i % propColors.length],
      })),
      { height: 250, yPercent: true, yMax: 1 },
    );
    renderLineChart(
      document.getElementById('cr-overall-belief-chart'), overallProbeData,
      [
        { key: 'believe', label: '明确相信(A)', color: '#ef4444' },
        { key: 'unsure', label: '不确定(C)', color: '#f59e0b' },
        { key: 'reject', label: '明确不信(B)', color: '#0d9488' },
        { key: 'trueRej', label: '真险情误不信', color: '#9333ea' },
      ],
      { height: 250, yPercent: true, yMax: 1 },
    );
    renderLineChart(
      document.getElementById('cr-game-series-chart'), (d.game_series || []).map((g) => ({ ...g, t: 'R' + g.round })),
      [
        { key: 'red', label: '红方行动累计', color: '#ef4444' },
        { key: 'blue_query', label: '蓝方证据查询累计', color: '#f59e0b' },
        { key: 'blue_debunk', label: '蓝方有据辟谣累计', color: '#0d9488' },
      ],
      { height: 250 },
    );
    renderBarChart(document.getElementById('cr-role-bars'), roleBarItems, 'label', 'value', '#4f46e5');
  } catch (err) {
    box.innerHTML = `<div class="error-banner">加载运行详情失败：${esc(err.message)}</div>`;
  }
}
