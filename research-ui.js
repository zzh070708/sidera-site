(function () {
  'use strict';
  var R = window.RESEARCH, P = window.PREDICT;
  var STORAGE_KEY = 'sidera_research_archive_v1';
  var state = load();
  var proposal = null;
  var importMode = '';
  function $(id) { return document.getElementById(id); }
  function load() {
    try {
      var saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null');
      if (sched(saved)) return saved;
    } catch (e) { console.warn(e); }
    return { schema_version: R.SCHEMA_VERSION, batch: null, cards: [], observations: [], decisions: [] };
  }
  function sched(value) { return value && value.schema_version === R.SCHEMA_VERSION && Array.isArray(value.cards) && Array.isArray(value.observations) && Array.isArray(value.decisions); }
  function contextHash(card, observations) {
    return R.sha256Fallback ? R.sha256Fallback(R.stableStringify({ card_id: card.card_id, card_hash: card.card_hash, observations: observations })) : null;
  }
  async function validateArchive(archive) {
    if (!sched(archive)) throw new Error('档案结构或 schema_version 无效');
    var cardIds = new Set();
    for (var i = 0; i < archive.cards.length; i++) {
      var card = archive.cards[i];
      if (cardIds.has(card.card_id)) throw new Error('档案中预测卡 ID 重复: ' + card.card_id);
      cardIds.add(card.card_id);
      if (!(await R.verifyCard(card)).valid) throw new Error('预测卡哈希校验失败: ' + card.card_id);
    }
    var obsIds = new Set(), cases = new Set();
    archive.observations.forEach(function (row) {
      if (obsIds.has(row.observation_id)) throw new Error('观测 ID 重复: ' + row.observation_id);
      obsIds.add(row.observation_id);
      var card = archive.cards.filter(function (c) { return c.card_id === row.card_id; })[0];
      if (!card) throw new Error('观测引用了不存在的预测卡: ' + row.card_id);
      R.validateObservation(card, row);
    });
    R.importObservations([], archive.observations);
    for (var di = 0; di < archive.decisions.length; di++) {
      var d = archive.decisions[di];
      if (!d || typeof d.case_id !== 'string' || !d.case_id.trim() || cases.has(d.case_id)) throw new Error('审批 case_id 缺失或重复: ' + (d && d.case_id));
      cases.add(d.case_id);
      var decisionCard = archive.cards.filter(function (c) { return c.card_id === d.card_id; })[0];
      if (!decisionCard || d.card_hash !== decisionCard.card_hash) throw new Error('审批上下文与预测卡不一致: ' + d.case_id);
      if (d.schema_version !== R.SCHEMA_VERSION || ['accept', 'modify', 'reject'].indexOf(d.decision) < 0 ||
          typeof d.reviewer_id !== 'string' || !d.reviewer_id.trim() || typeof d.decided_at !== 'string' ||
          !isFinite(Date.parse(d.decided_at)) || (d.reason != null && typeof d.reason !== 'string') ||
          (d.decision !== 'accept' && (typeof d.reason !== 'string' || !d.reason.trim())) ||
          !/^[0-9a-f]{64}$/.test(d.suggestion_hash || '')) {
        throw new Error('审批字段不完整或无效: ' + d.case_id);
      }
      if (d.decision === 'modify') {
        var decisionObservations = archive.observations.filter(function (row) { return row.card_id === d.card_id; });
        var modifiedCheck = R.validateSuggestion(d.modified_suggestion, { card: decisionCard, observations: decisionObservations });
        if (!modifiedCheck.valid || d.modified_suggestion.case_id !== d.case_id ||
            !/^[0-9a-f]{64}$/.test(d.modified_suggestion_hash || '') ||
            d.modified_suggestion_hash !== R.sha256Fallback(R.stableStringify(d.modified_suggestion))) {
          throw new Error('修改建议未通过导入校验: ' + d.case_id + ' ' + modifiedCheck.errors.join('; '));
        }
      } else if (d.modified_suggestion != null || d.modified_suggestion_hash != null) {
        throw new Error('非 modify 审批不得携带修改建议: ' + d.case_id);
      }
    }
    return archive;
  }
  function clearProposalViews() {
    proposal = null;
    $('retestView').textContent = '尚未生成建议。';
    $('analysisView').textContent = '';
    $('metrics').innerHTML = '';
    $('statsBlock').textContent = ''; $('statsView').textContent = '';
    $('aiSuggestion').value = '';
  }
  function csvObservation(row) {
    var copy = Object.assign({}, row);
    ['dark_adaptation_min', 'nelm'].forEach(function (key) {
      if (typeof copy[key] === 'string' && copy[key].trim() !== '') copy[key] = Number(copy[key]);
    });
    if (copy.window_confirmed === 'true') copy.window_confirmed = true;
    if (copy.window_confirmed === 'false') copy.window_confirmed = false;
    if (copy.obstruction === 'false') copy.obstruction = false;
    return copy;
  }
  function persist() { localStorage.setItem(STORAGE_KEY, JSON.stringify(state)); }
  function status(id, message, bad) { $(id).textContent = message; $(id).style.color = bad ? '#ff9f9f' : ''; }
  function currentCard() { return state.cards.filter(function (c) { return c.card_id === $('cardSelect').value; })[0] || state.cards[0] || null; }
  function observationCard() { return state.cards.filter(function (c) { return c.card_id === $('obsCard').value; })[0] || currentCard(); }
  function uid(prefix) { return prefix + '-' + (window.crypto && crypto.randomUUID ? crypto.randomUUID() : Date.now() + '-' + Math.random().toString(16).slice(2)); }
  function download(name, text, type) {
    var url = URL.createObjectURL(new Blob([text], { type: type || 'application/json;charset=utf-8' }));
    var a = document.createElement('a'); a.href = url; a.download = name; a.click();
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }
  function renderCards() {
    var cardValue = $('cardSelect').value, obsValue = $('obsCard').value;
    $('cardSelect').innerHTML = ''; $('obsCard').innerHTML = '';
    state.cards.forEach(function (card) {
      $('cardSelect').add(new Option(card.card_id + ' · ' + card.site_id, card.card_id));
      $('obsCard').add(new Option(card.card_id + ' · ' + card.site_id, card.card_id));
    });
    if (state.cards.some(function (c) { return c.card_id === cardValue; })) $('cardSelect').value = cardValue;
    if (state.cards.some(function (c) { return c.card_id === obsValue; })) $('obsCard').value = obsValue;
    renderTargets();
  }
  function renderTargets() {
    var card = observationCard(), selected = $('obsStar').value;
    $('obsStar').innerHTML = '';
    if (!card) return;
    card.target_predictions.forEach(function (p) {
      $('obsStar').add(new Option(p.star_id + ' · ' + p.ra.toFixed(3) + '° / ' + p.dec.toFixed(3) + '°', p.star_id));
    });
    if (card.target_predictions.some(function (p) { return p.star_id === selected; })) $('obsStar').value = selected;
  }
  function metricsHtml(result) {
    var values = [['TP', result.counts.TP], ['FP', result.counts.FP], ['FN', result.counts.FN], ['TN', result.counts.TN],
      ['unknown', result.counts.unknown], ['未扫视', result.counts.not_looked],
      ['条件不足', result.counts.invalid_condition], ['复核缺项', result.counts.audit_incomplete],
      ['准确率', result.accuracy == null ? '—' : (result.accuracy * 100).toFixed(1) + '%']];
    return values.map(function (v) { return '<div class="metric"><b>' + v[1] + '</b><span>' + v[0] + '</span></div>'; }).join('');
  }
  /* ---------- 板块 4 扩展：M0 / B0 / B1 点估计 + Wilson 95% 区间 + 两次配对检验 ----------
     口径来自已预注册的统计层（core/stats.js），此处只做只读渲染：
     全程 createElement + textContent，不用颜色表示好坏，异常只写 window.__STATS_ERR。 */
  function statsNode(tag, css) { var el = document.createElement(tag); if (css) el.style.cssText = css; return el; }
  function statsPct(v) { return v == null ? '—' : (v * 100).toFixed(1) + '%'; }
  function statsRate(block, key) {
    var b = block[key];
    if (!b || b.p == null) return '—';
    return statsPct(b.p) + ' [' + (b.lo * 100).toFixed(1) + '%, ' + (b.hi * 100).toFixed(1) + '%]';
  }
  var STATS_HEAD = ['判定来源', 'TP', 'FP', 'FN', 'TN', '准确率（95% 区间）', '精确率（95% 区间）', '召回率（95% 区间）'];
  function renderStats(summary, scopeLabel) {
    var box = $('statsBlock');
    box.textContent = '';
    var title = statsNode('p', 'margin:14px 0 6px;font-weight:600');
    title.textContent = scopeLabel + ' · 模型与消融基线（同一批观测记录，配对单元＝观测记录）';
    box.appendChild(title);
    var table = statsNode('table', 'width:100%;border-collapse:collapse;font-size:14px');
    var head = statsNode('tr');
    STATS_HEAD.forEach(function (h) {
      var th = statsNode('th', 'padding:6px;border-bottom:1px solid #3a4258;text-align:left;font-weight:600');
      th.textContent = h; head.appendChild(th);
    });
    table.appendChild(statsNode('thead')).appendChild(head);
    var body = statsNode('tbody');
    [['M0 模型本体（卡内 predicted_visible）', summary.model],
      ['B0 去消光基线', summary.baselines.B0], ['B1 去地平门控基线', summary.baselines.B1]].forEach(function (row) {
      var block = row[1], tr = statsNode('tr');
      [row[0], block.tp, block.fp, block.fn, block.tn,
        statsRate(block, 'accuracy'), statsRate(block, 'precision'), statsRate(block, 'recall')].forEach(function (v, i) {
        var td = statsNode('td', 'padding:6px;border-bottom:1px solid #262c3c;text-align:' + (i ? 'right' : 'left'));
        td.textContent = String(v); tr.appendChild(td);
      });
      body.appendChild(tr);
    });
    table.appendChild(body);
    box.appendChild(table);
    var n = summary.n_classified;
    var info = statsNode('p', 'margin:10px 0 2px;font-size:13px');
    info.textContent = '可分类记录 n=' + n +
      (summary.n_stars == null ? '' : '（涉及 ' + summary.n_stars + ' 颗星）') +
      ' · 排除：unknown ' + summary.excluded.unknown + '／条件不足 ' + summary.excluded.invalid_condition +
      '／复核缺项 ' + summary.excluded.audit_incomplete +
      (summary.sample_status === 'ok' ? '' : ' · 样本不足（n=' + n + '，最小阈值 ' + window.STATS.MIN_N + '）');
    box.appendChild(info);
    [['B0', 'M0 vs B0（主对照，去消光）'], ['B1', 'M0 vs B1（次级对照，去地平门控）']].forEach(function (pair) {
      var t = summary.tests[pair[0]];
      if (!t) return;
      var line = statsNode('p', 'margin:4px 0;font-size:13px');
      line.textContent = pair[1] + '：b=' + t.b + '，c=' + t.c + '，n=' + t.n + '，p=' +
        (t.p == null ? '—' : t.p) + ' → ' + t.verdict_text;
      box.appendChild(line);
    });
    if (summary.nights !== undefined) {
      var nightsLine = statsNode('p', 'margin:4px 0;font-size:13px');
      nightsLine.textContent = '本次汇总覆盖 ' + summary.nights + ' 个夜晚、' + summary.cards + ' 张预测卡。';
      box.appendChild(nightsLine);
    }
    if (summary.inputs_fingerprint) {
      var fp = statsNode('p', 'margin:4px 0;font-size:12px;color:#9aa6c0');
      fp.textContent = '输入指纹 ' + summary.inputs_fingerprint.value + '（' + summary.inputs_fingerprint.n_records +
        ' 条记录；用途为复跑一致性对照，非密码学哈希）';
      box.appendChild(fp);
    }
    var boundary = statsNode('p', 'margin:4px 0;font-size:12px;color:#9aa6c0');
    boundary.textContent = summary.sample_boundary;
    box.appendChild(boundary);
    $('statsView').textContent = JSON.stringify(summary, null, 2);
  }
  function renderStatsSafe(buildSummary, scopeLabel) {
    try {
      var S = window.STATS;
      if (!S) throw new Error('core/stats.js 未加载');
      renderStats(buildSummary(S), scopeLabel);
      window.__STATS_ERR = null;
    } catch (e) {
      window.__STATS_ERR = e && e.message ? e.message : String(e);
      $('statsBlock').textContent = '统计层降级显示：' + window.__STATS_ERR;
      $('statsView').textContent = '';
    }
  }
  /* ---------- 板块 5 扩展：AI 建议必须原样回指判定原因（CR-20261202-01 §5） ----------
     内核 core/research.js 与 core/m1.js 一字未改：这里只做 observation → M1 cond 的只读适配，
     把 conditionGaps / auditGaps 的原文数组注入提示词，并对粘贴回来的建议做引用校验。
     引用不合规 → 标 invalid_citation，既不进入审批流（proposal 置空），也不计入采纳统计分母。 */
  var CITED_MIN_CHARS = 6;
  /* 刻意放在 state 之外：persist() 只序列化 state，因此这份日志不落 localStorage，只随档案导出。 */
  var auditLog = [];
  var LOCKED_FOR_AI = [
    '模型参数（k_extinction、altitude_gate_sin、coordinate_frame 等 model_parameters 全表）',
    '目标星集合 target_star_ids',
    '协议常量 TOL = 2、DARK_MIN = 20、HOUR_TOL = 30',
    'M1 判据与 predicted_visible 口径、card_hash 计算方式、SCHEMA_VERSION'
  ];
  function localWall(iso, timezone) {
    var m = /^(Z|([+-])(\d{2}):(\d{2}))$/.exec(String(timezone || '').trim());
    if (!m || typeof iso !== 'string') return null;
    var ms = Date.parse(iso);
    if (!isFinite(ms)) return null;
    var off = m[1] === 'Z' ? 0 : (m[2] === '-' ? -1 : 1) * (+m[3] * 60 + +m[4]);
    var d = new Date(ms + off * 60000);
    function pad(n) { return (n < 10 ? '0' : '') + n; }
    return { date: d.getUTCFullYear() + '-' + pad(d.getUTCMonth() + 1) + '-' + pad(d.getUTCDate()),
      time: pad(d.getUTCHours()) + ':' + pad(d.getUTCMinutes()),
      hours: d.getUTCHours() + d.getUTCMinutes() / 60 };
  }
  /* 观测记录 → M1 的 cond 形状。research.js 的七项门禁与 M1 的判据同源同义，此处只做字段改名：
     window 取「一拳宽已确认」、block 取「无遮挡」、cardHours/countAt 取卡面与当地墙上的同一时刻体系。 */
  function condFromRecord(card, row) {
    var pred = localWall(card.prediction_at, card.timezone);
    var obs = localWall(row.observed_at, card.timezone);
    var clear = row.obstruction === 'none' || row.obstruction === false;
    return {
      cloud: row.cloud, moon: row.moon, darkMin: row.dark_adaptation_min,
      method: row.method,
      window: (row.window === 'fist' || row.window_confirmed === true) ? 'fist' : row.window,
      block: clear ? 'none' : 'blocked',
      cardHours: pred ? pred.hours : NaN,
      countAt: obs ? obs.date + 'T' + obs.time : '',
      observation_date: card.observation_date,
      place: card.site_id, lat: card.latitude, lon: card.longitude,
      coordSrc: String(card.coordinate_source || '').toLowerCase(), nelm: row.nelm
    };
  }
  function gapsForCard(card, observations) {
    var M1 = window.M1;
    if (!M1) throw new Error('core/m1.js 未加载，无法取判定原因');
    var seen = new Set(), out = [];
    (observations || []).forEach(function (row) {
      if (row.card_id !== card.card_id) return;
      var cond = condFromRecord(card, row);
      M1.conditionGaps(cond).concat(M1.auditGaps(cond)).forEach(function (g) {
        if (!seen.has(g)) { seen.add(g); out.push(g); }
      });
    });
    return out;
  }
  function citedGaps(text, gaps) {
    var hay = String(text || '');
    return (gaps || []).filter(function (gap) {
      var chars = Array.from(gap), need = Math.min(CITED_MIN_CHARS, chars.length);
      for (var i = 0; i + need <= chars.length; i++) {
        if (hay.indexOf(chars.slice(i, i + need).join('')) >= 0) return true;
      }
      return false;
    });
  }
  function parseJsonObject(text) {
    try {
      var v = JSON.parse(text);
      return v && typeof v === 'object' && !Array.isArray(v) ? v : null;
    } catch (e) { return null; }
  }
  function gapPromptText(card, gaps) {
    var lines = ['【复测建议提示词 · 可整段粘贴给模型】',
      '预测卡 ' + card.card_id + '（站点 ' + card.site_id + '，批次 ' + card.batch_id + '，观测日 ' + card.observation_date + '）。',
      '', '本次判定给出的原因条目原文（来自 core/m1.js 的 conditionGaps / auditGaps，逐字给出，不得改写）：'];
    lines.push(gaps.length
      ? gaps.map(function (g, i) { return (i + 1) + '. ' + g; }).join('\n')
      : '（内核未报任何缺项：该卡记录的七项观测条件与复核字段全部达标。）');
    lines.push('', gaps.length
      ? '硬性要求：建议文本中必须原样引用上面至少一条原因条目（≥ ' + CITED_MIN_CHARS +
        ' 字精确子串），不得改写、不得同义替换。本站会对返回结果做引用校验，' +
        '引用不合规一律标记 invalid_citation，不进入审批流，也不计入采纳统计。'
      : '本轮内核未报缺项，没有原文可引：引用校验对本条建议不适用，它不计入引用合规比值的分母。' +
        '其余硬性约束（不得改动下列清单、必须区分事实与假设、requires_human_approval 必须为 true）照常生效。',
      '', 'AI 不得修改：');
    LOCKED_FOR_AI.forEach(function (v) { lines.push('- ' + v); });
    lines.push('', '必须区分事实、假设与待验证内容，requires_human_approval 必须为 true，' +
      '只能引用给定观测记录的记录 ID 与字段值。', '—— 以下为内核返回 ——');
    return lines.join('\n');
  }
  function recordSuggestion(gaps, cited, stateValue, reasonCode) {
    var rec = { suggestion_id: uid('SUG'), created_at: new Date().toISOString(), gaps: gaps,
      cited_gaps: cited, decision: stateValue, reason_code: reasonCode, operator: null };
    auditLog.push(rec);
    return rec;
  }
  function processMetrics() {
    var citable = auditLog.filter(function (r) { return (r.gaps || []).length; });
    var compliant = citable.filter(function (r) { return (r.cited_gaps || []).length; });
    function count(dec) { return auditLog.filter(function (r) { return r.decision === dec; }).length; }
    var accepts = count('accept'), modifies = count('modify'), rejects = count('reject');
    var decided = accepts + modifies + rejects;
    return {
      nature: '过程指标（流程执行情况），不是模型效果指标；T09「规则 vs AI」对照完成前，不得据本表作任何「AI 更准 / 更快」表述。',
      suggestion_total: auditLog.length,
      suggestions_with_gaps: citable.length,
      suggestions_without_gaps: auditLog.length - citable.length,
      cited_compliant: compliant.length,
      citation_compliance_rate: citable.length ? +(compliant.length / citable.length).toFixed(4) : null,
      citation_rate_note: citable.length ? null : '当前无「有缺项可引用」的建议，比值不成立（显示为 —，不填 0）。',
      decided_total: decided, accept: accepts, modify: modifies, reject: rejects,
      invalid_citation: count('invalid_citation'), pending: count('pending'),
      adoption_rate: decided ? +(accepts / decided).toFixed(4) : null,
      adoption_rate_note: decided ? null : '尚无人工决策，比值分母为 0（显示为 —，不填 0）。',
      computed_at: new Date().toISOString()
    };
  }
  function metricsText(m) {
    function pct(v) { return v == null ? '—' : (v * 100).toFixed(1) + '%'; }
    return ['引用合规率（过程指标）= ' + pct(m.citation_compliance_rate) +
      '（' + m.cited_compliant + ' / ' + m.suggestions_with_gaps + '；无缺项可引用 ' + m.suggestions_without_gaps + ' 条不计入分母）',
      '人工采纳率（过程指标）= ' + pct(m.adoption_rate) +
      '（accept ' + m.accept + ' / 已决策 ' + m.decided_total + '；invalid_citation ' + m.invalid_citation + ' 条已排除在分母外）',
      m.nature].join('\n');
  }
  function utcInputToIso(value) {
    if (!value) throw new Error('请填写实际观测时间');
    var ms = Date.parse(value.length === 16 ? value + ':00Z' : value + 'Z');
    if (!isFinite(ms)) throw new Error('实际观测时间无效');
    return new Date(ms).toISOString();
  }

  $('demoTargets').addEventListener('click', function () {
    var mag = Uint8Array.from(atob(window.STAR_DATA.mag), function (ch) { return ch.charCodeAt(0); });
    $('targetIds').value = P.selectDemoTargets(window.STAR_CATALOG, mag).join('\n');
  });
  $('createBatch').addEventListener('click', async function () {
    try {
      var ids = $('targetIds').value.split(/\r?\n/).map(function (s) { return s.trim(); }).filter(Boolean);
      var predictionAt = R.localToUtc($('observationDate').value, $('predictionTime').value, $('timezone').value);
      var sites = [
        { site_id: 'SITE-A', latitude: +$('latA').value, longitude: +$('lonA').value, coordinate_source: 'map', bortle: +$('bortleA').value, limiting_magnitude: +$('limitA').value },
        { site_id: 'SITE-B', latitude: +$('latB').value, longitude: +$('lonB').value, coordinate_source: 'map', bortle: +$('bortleB').value, limiting_magnitude: +$('limitB').value }
      ];
      var batch = R.createBatch({ batch_id: $('batchId').value.trim(), created_at: new Date().toISOString(),
        observation_date: $('observationDate').value, timezone: $('timezone').value,
        catalog_version: window.STAR_CATALOG.catalog_version, catalog_hash: window.STAR_CATALOG.catalog_hash,
        model_version: 'sidera-horizontal-v2', model_parameters: { k_extinction: 0.26, altitude_gate_sin: 0.01, coordinate_frame: 'J2000_to_mean_of_date', precession: 'IAU-1976', proper_motion: 'HYG-linear', nutation: 'not_modeled', aberration: 'not_modeled' },
        target_star_ids: ids, selection_rule: $('dataOrigin').value === 'simulated_demo' ? 'deterministic_demo_targets' : 'manually_preregistered_fixed_targets',
        preregistered_metrics: ['TP', 'FP', 'FN', 'TN', 'accuracy', 'precision', 'recall'], sites: sites, data_origin: $('dataOrigin').value });
      var mag = Uint8Array.from(atob(window.STAR_DATA.mag), function (ch) { return ch.charCodeAt(0); });
      var cards = [];
      for (var i = 0; i < sites.length; i++) {
        var predictions = P.predictTargets({ catalog: window.STAR_CATALOG, target_star_ids: ids, prediction_at: predictionAt,
          magnitudes: mag, site: sites[i], k: 0.26 });
        cards.push(await R.freezeCard({ batch: batch, card_id: batch.batch_id + '-' + sites[i].site_id, site_id: sites[i].site_id,
          generated_at: new Date().toISOString(), prediction_at: predictionAt, target_predictions: predictions, complete_window: false }));
      }
      if ((state.batch || state.cards.length || state.observations.length || state.decisions.length) &&
          !confirm('冻结新批次将替换当前研究档案。请先导出需要保留的档案。继续？')) return;
      state.batch = batch; state.cards = cards; state.observations = []; state.decisions = [];
      auditLog = [];
      clearProposalViews(); persist(); renderCards(); $('cardSelect').value = cards[0].card_id;
      status('batchStatus', '已冻结 ' + cards.length + ' 张预测卡。批次目标 ' + ids.length + ' 颗；卡哈希 ' + cards[0].card_hash.slice(0, 16) + '…', false);
    } catch (e) { status('batchStatus', e.message, true); }
  });
  $('cardSelect').addEventListener('change', function () { $('cardView').textContent = '已选择预测卡，可查看完整卡或盲测版。'; });
  $('showCard').addEventListener('click', function () {
    var card = currentCard(); if (!card) return;
    $('cardView').textContent = JSON.stringify(card, null, 2);
  });
  $('showBlind').addEventListener('click', function () {
    var card = currentCard(); if (!card) return;
    $('cardView').textContent = JSON.stringify(R.makeBlindCard(card), null, 2);
  });
  $('downloadCard').addEventListener('click', function () {
    var card = currentCard(); if (!card) return;
    var blind = $('cardView').textContent.indexOf('"blind_label"') >= 0;
    download(card.card_id + (blind ? '_blind' : '') + '.json', JSON.stringify(blind ? R.makeBlindCard(card) : card, null, 2));
  });
  $('obsCard').addEventListener('change', renderTargets);
  $('saveObservation').addEventListener('click', function () {
    try {
      var card = observationCard(); if (!card) throw new Error('请先生成预测卡');
      var row = { observation_id: uid('OBS'), card_id: card.card_id, observer_id: $('observerId').value.trim(),
        star_id: $('obsStar').value, state: $('state').value, observed_at: utcInputToIso($('observedAt').value),
        cloud: $('cloud').value, moon: $('moon').value, dark_adaptation_min: +$('dark').value,
        method: $('method').value, window: $('window').value, obstruction: $('obstruction').value, nelm: +$('nelm').value };
      if (!row.observer_id) throw new Error('请填写观察者 ID');
      if ($('correctionOf').value.trim()) {
        row.correction_of = $('correctionOf').value.trim(); row.correction_reason = $('correctionReason').value.trim();
      }
      R.validateObservation(card, row);
      var result = R.importObservations(state.observations, [row]);
      state.observations = result.observations; persist();
      status('recordStatus', '已保存 ' + row.observation_id + '；记录数 ' + state.observations.length, false);
    } catch (e) { status('recordStatus', e.message, true); }
  });
  $('importJson').addEventListener('click', function () { importMode = 'observations'; $('fileInput').value = ''; $('fileInput').click(); });
  $('importCsv').addEventListener('click', function () { importMode = 'csv'; $('fileInput').value = ''; $('fileInput').click(); });
  $('importArchive').addEventListener('click', function () { importMode = 'archive'; $('fileInput').value = ''; $('fileInput').click(); });
  $('fileInput').addEventListener('change', async function () {
    var file = this.files && this.files[0]; if (!file) return;
    try {
      var text = await file.text();
      if (importMode === 'archive') {
        var archive = JSON.parse(text);
        await validateArchive(archive);
        if (!confirm('导入将替换当前浏览器中的研究档案。已导出的旧档案不会删除。继续？')) return;
        state = Object.assign({}, archive);
        /* 台账与指标从档案里摘出来单独放：state 会被 persist() 写进 localStorage，这两项不许落盘。 */
        delete state.suggestion_audit; delete state.process_metrics;
        auditLog = (Array.isArray(archive.suggestion_audit) ? archive.suggestion_audit : []).filter(function (r) {
          return r && typeof r.suggestion_id === 'string' && Array.isArray(r.gaps) && Array.isArray(r.cited_gaps) &&
            typeof r.decision === 'string';
        }).map(function (r) { return Object.assign({}, r); });
        clearProposalViews(); persist(); renderCards(); status('recordStatus', '档案已导入，预测卡哈希与记录引用已复核；建议台账 ' + auditLog.length + ' 条', false); return;
      }
      var incoming = (importMode === 'csv' ? R.fromCsv(text) : JSON.parse(text));
      if (importMode === 'csv') incoming = incoming.map(csvObservation);
      if (!Array.isArray(incoming) && incoming && Array.isArray(incoming.observations)) incoming = incoming.observations;
      if (!Array.isArray(incoming)) throw new Error('观测文件必须是数组或包含 observations 数组');
      var card = observationCard(); if (!card) throw new Error('请先选择预测卡');
      incoming.forEach(function (row) { if (card) R.validateObservation(card, row); });
      var imported = R.importObservations(state.observations, incoming);
      state.observations = imported.observations; persist();
      status('recordStatus', '导入 ' + imported.stats.imported + ' 条，忽略完全重复 ' + imported.stats.duplicates + ' 条，追加更正 ' + imported.stats.corrections + ' 条', false);
    } catch (e) { status('recordStatus', e.message, true); }
  });
  $('exportObservations').addEventListener('click', function () {
    if (!state.observations.length) return status('recordStatus', '暂无可导出的观测记录', true);
    var columns = Object.keys(state.observations[0]);
    state.observations.forEach(function (row) { Object.keys(row).forEach(function (k) { if (columns.indexOf(k) < 0) columns.push(k); }); });
    download('sidera_observations.csv', R.toCsv(state.observations, columns), 'text/csv;charset=utf-8');
  });
  $('analyze').addEventListener('click', function () {
    var card = currentCard(); if (!card) return;
    var result = R.analyzeCard(card, state.observations);
    $('metrics').innerHTML = metricsHtml(result); $('analysisView').textContent = JSON.stringify(result, null, 2);
    renderStatsSafe(function (S) { return S.summarize(card, result); }, '当前卡 ' + card.card_id);
  });
  $('analyzeAll').addEventListener('click', function () {
    if (!state.cards.length) return;
    var result = R.analyzeBatch(state.cards, state.observations);
    $('metrics').innerHTML = '<div class="metric"><b>' + result.n_classified + '</b><span>可分类记录</span></div>' +
      '<div class="metric"><b>' + (result.accuracy == null ? '—' : (result.accuracy * 100).toFixed(1) + '%') + '</b><span>汇总准确率</span></div>';
    $('analysisView').textContent = JSON.stringify(result, null, 2);
    renderStatsSafe(function (S) {
      return S.summarizeBatch(state.cards, state.cards.map(function (c) { return R.analyzeCard(c, state.observations); }));
    }, '全部 ' + state.cards.length + ' 张卡汇总');
  });
  $('baseline').addEventListener('click', async function () {
    try {
      var card = currentCard(); if (!card) throw new Error('请先选择预测卡');
      var gaps = gapsForCard(card, state.observations);
      var result = await R.runRetestSkill({ card: card, observations: state.observations });
      if (!result.validation.valid) throw new Error(result.validation.errors.join('；'));
      proposal = { case_id: result.suggestion.case_id, suggestion: result.suggestion, context: { card: card, observations: state.observations }, context_hash: contextHash(card, state.observations) };
      /* 规则基线不是 AI 产出，不进引用台账（否则「引用合规率」的分母会被非 AI 条目污染）。 */
      $('retestView').textContent = gapPromptText(card, gaps) + '\n' + JSON.stringify(result, null, 2);
      $('aiSuggestion').value = JSON.stringify(result.suggestion, null, 2);
    } catch (e) { $('retestView').textContent = e.message; }
  });
  $('validateAi').addEventListener('click', async function () {
    try {
      var card = currentCard(); if (!card) throw new Error('请先选择预测卡');
      var raw = $('aiSuggestion').value;
      var parsed = parseJsonObject(raw);
      var gaps = gapsForCard(card, state.observations);
      var result = await R.runRetestSkill({ card: card, observations: state.observations, generate: function () { return raw; } });
      var cited = parsed ? citedGaps(raw, gaps) : [];
      var rec = null;
      if (parsed) {
        if (gaps.length && !cited.length) {
          rec = recordSuggestion(gaps, cited, 'invalid_citation', 'citation_gap_absent');
        } else if (result.validation.valid) {
          rec = recordSuggestion(gaps, cited, 'pending', 'citation_ok_awaiting_approval');
        } else {
          rec = recordSuggestion(gaps, cited, 'pending', 'citation_ok_kernel_rejected');
        }
      }
      var checkLine = !parsed ? '粘贴内容不是合法 JSON 对象，本次不记入建议台账。'
        : cited.length ? '命中原因 ' + cited.length + ' 条：' + cited.join(' / ')
        : gaps.length ? '未命中任何原因原文（建议文本中找不到 ≥ ' + CITED_MIN_CHARS + ' 字的精确子串）→ 标记 invalid_citation，不进入审批流'
        : '内核本轮未报缺项，无原文可引；本条建议照常进入审批，但不计入引用合规比值的分母。';
      $('retestView').textContent = gapPromptText(card, gaps) + '\n' + JSON.stringify(result, null, 2) +
        '\n\n【引用校验】' + checkLine +
        '\n建议记录 suggestion_id：' + (rec ? rec.suggestion_id : '（未记录）') +
        '\n' + (auditLog.length ? '【过程指标（现算）】\n' + metricsText(processMetrics()) : '暂无建议记录。');
      if (result.status === 'awaiting_approval' && (!gaps.length || cited.length)) {
        proposal = { case_id: result.suggestion.case_id, suggestion: result.suggestion, context: { card: card, observations: state.observations }, context_hash: contextHash(card, state.observations), audit_id: rec ? rec.suggestion_id : null };
      } else proposal = null;
    } catch (e) { $('retestView').textContent = e.message; }
  });
  async function decide(decision) {
    try {
      if (!proposal) throw new Error('请先生成或校验建议');
      if (proposal.context_hash !== contextHash(proposal.context.card, state.observations) ||
          !state.cards.some(function (c) { return c.card_id === proposal.context.card.card_id && c.card_hash === proposal.context.card.card_hash; })) {
        throw new Error('建议上下文已变化，请重新生成或校验建议');
      }
      var modified = null;
      if (decision === 'modify') modified = JSON.parse($('aiSuggestion').value);
      var record = R.recordDecision(proposal, { decision: decision, reviewer_id: $('reviewerId').value.trim(),
        decided_at: new Date().toISOString(), reason: $('decisionReason').value.trim(), modified_suggestion: modified }, state.decisions);
      state.decisions.push(record);
      var operator = record.reviewer_id;
      var linked = auditLog.filter(function (r) { return r.suggestion_id === proposal.audit_id; })[0];
      if (linked) { linked.decision = decision; linked.reason_code = 'operator_' + decision; linked.operator = operator; }
      persist(); clearProposalViews();
      $('retestView').textContent = JSON.stringify(record, null, 2) +
        '\n\n【过程指标（现算）】\n' + metricsText(processMetrics());
    } catch (e) { $('retestView').textContent = e.message; }
  }
  $('accept').addEventListener('click', function () { decide('accept'); });
  $('reject').addEventListener('click', function () { decide('reject'); });
  $('modify').addEventListener('click', function () { decide('modify'); });
  $('exportDecision').addEventListener('click', function () {
    if (!state.decisions.length) return $('retestView').textContent = '暂无审批记录。';
    download('sidera_retest_decisions.json', JSON.stringify(state.decisions, null, 2));
  });
  $('exportArchive').addEventListener('click', function () {
    /* 建议台账与两项过程指标只走这里（JSON 导出），不进 localStorage。 */
    download('sidera_research_archive.json', JSON.stringify(Object.assign({}, state, {
      suggestion_audit: auditLog, process_metrics: processMetrics()
    }), null, 2));
  });
  /* A1：数据性质切换时同步顶部警示语。simulated_demo 必须明确「非真实观测」，
     real_protocol 则说明目标与参数在观测前按星表确定、观测由观察者现场逐颗记录，
     模型判定为观测结束后的同参数复算——与方案书第十四节（八）同口径，
     不得写成「预注册冻结预测」，那次采集没有冻结批次，属事后复算。 */
  var NOTICE_TEXT = {
    simulated_demo: '本页当前为协议演示：目标由确定性规则从星表挑选，预测由模型计算，不代表真实观测结果。第 3 节之后记录的是你亲自填写的内容，与演示目标无关。',
    real_protocol: '本页当前为真实观测记录：目标与参数在观测前按星表确定，观测结果由观察者在现场逐颗记录；模型判定为观测结束后以同一组参数复算得出，观测与复算之间未调整参数。更正以追加新记录的方式留痕。'
  };
  (function () {
    var originSel = $('dataOrigin');
    var noticeEl = $('notice');
    if (!originSel || !noticeEl) return;
    function syncNotice() {
      noticeEl.textContent = NOTICE_TEXT[originSel.value] || NOTICE_TEXT.simulated_demo;
    }
    originSel.addEventListener('change', syncNotice);
    syncNotice();
  })();
  renderCards();
})();
