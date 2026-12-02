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
      ['unknown', result.counts.unknown], ['条件不足', result.counts.invalid_condition], ['复核缺项', result.counts.audit_incomplete],
      ['准确率', result.accuracy == null ? '—' : (result.accuracy * 100).toFixed(1) + '%']];
    return values.map(function (v) { return '<div class="metric"><b>' + v[1] + '</b><span>' + v[0] + '</span></div>'; }).join('');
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
        state = archive; clearProposalViews(); persist(); renderCards(); status('recordStatus', '档案已导入，预测卡哈希与记录引用已复核', false); return;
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
  });
  $('analyzeAll').addEventListener('click', function () {
    if (!state.cards.length) return;
    var result = R.analyzeBatch(state.cards, state.observations);
    $('metrics').innerHTML = '<div class="metric"><b>' + result.n_classified + '</b><span>可分类记录</span></div>' +
      '<div class="metric"><b>' + (result.accuracy == null ? '—' : (result.accuracy * 100).toFixed(1) + '%') + '</b><span>汇总准确率</span></div>';
    $('analysisView').textContent = JSON.stringify(result, null, 2);
  });
  $('baseline').addEventListener('click', async function () {
    try {
      var card = currentCard(); if (!card) throw new Error('请先选择预测卡');
      var result = await R.runRetestSkill({ card: card, observations: state.observations });
      if (!result.validation.valid) throw new Error(result.validation.errors.join('；'));
      proposal = { case_id: result.suggestion.case_id, suggestion: result.suggestion, context: { card: card, observations: state.observations }, context_hash: contextHash(card, state.observations) };
      $('retestView').textContent = JSON.stringify(result, null, 2); $('aiSuggestion').value = JSON.stringify(result.suggestion, null, 2);
    } catch (e) { $('retestView').textContent = e.message; }
  });
  $('validateAi').addEventListener('click', async function () {
    try {
      var card = currentCard(); if (!card) throw new Error('请先选择预测卡');
      var result = await R.runRetestSkill({ card: card, observations: state.observations, generate: function () { return $('aiSuggestion').value; } });
      $('retestView').textContent = JSON.stringify(result, null, 2);
      if (result.status === 'awaiting_approval') proposal = { case_id: result.suggestion.case_id, suggestion: result.suggestion, context: { card: card, observations: state.observations }, context_hash: contextHash(card, state.observations) };
      else proposal = null;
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
      state.decisions.push(record); persist(); clearProposalViews();
      $('retestView').textContent = JSON.stringify(record, null, 2);
    } catch (e) { $('retestView').textContent = e.message; }
  }
  $('accept').addEventListener('click', function () { decide('accept'); });
  $('reject').addEventListener('click', function () { decide('reject'); });
  $('modify').addEventListener('click', function () { decide('modify'); });
  $('exportDecision').addEventListener('click', function () {
    if (!state.decisions.length) return $('retestView').textContent = '暂无审批记录。';
    download('sidera_retest_decisions.json', JSON.stringify(state.decisions, null, 2));
  });
  $('exportArchive').addEventListener('click', function () { download('sidera_research_archive.json', JSON.stringify(state, null, 2)); });
  renderCards();
})();
