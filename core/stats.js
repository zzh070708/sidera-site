/* 结果验证统计层：区间 + 对照基线 + 配对检验（纯函数，无 DOM、无网络、无存储、不取当前时间）。
   统计口径已预注册：2_全部材料_可编辑原件/01_留痕/环节5_结果验证/20261202_统计口径预注册.md（先于任何真实数据分析落盘）。
   立场：本层只输出区间、计数与 p 值，绝不输出「模型更优」这类定性判断；样本不足必须显式说出来。
   M0 一律只读卡内 predicted_visible，不重跑引擎、不改任何判定与数字。
   UMD：node 下 module.exports 供单测；浏览器下 window.STATS。 */
(function (root, factory) {
  'use strict';
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.STATS = api;
})(typeof window !== 'undefined' ? window : globalThis, function () {
  'use strict';

  var VERSION = '1.0.0';
  var Z95 = 1.959963984540054;
  var ALPHA = 0.05;
  var MIN_N = 30;                    // 预注册：n < 30 不许作方向性表述
  var HORIZON_GATE_FALLBACK = 0.01;  // 卡内无 model_parameters.altitude_gate_sin 时的兜底值
  var SAMPLE_BOUNDARY = '按观测记录统计；同夜多星/多人不等同于多个独立夜晚';

  function fail(message) { throw new Error(message); }
  function isObj(v) { return v !== null && typeof v === 'object' && !Array.isArray(v); }
  function isNum(v) { return typeof v === 'number' && isFinite(v); }
  function round6(v) { var f = 1e6; return Math.round(v * f) / f; }

  function nonNegInt(v, name) {
    if (!isNum(v)) fail(name + ' 必须是有限数值，收到 ' + String(v));
    if (Math.floor(v) !== v) fail(name + ' 必须是整数，收到 ' + String(v));
    if (v < 0) fail(name + ' 不得为负，收到 ' + String(v));
    return v;
  }

  function zOr(z) {
    if (z === undefined) return Z95;
    if (!isNum(z) || z <= 0) fail('z 必须是正有限数值，收到 ' + String(z));
    return z;
  }

  /* ---------- 1. Wilson 得分区间（小样本不外越 [0,1]，不用正态近似） ---------- */
  function wilson(k, n, z) {
    nonNegInt(k, 'k');
    nonNegInt(n, 'n');
    z = zOr(z);
    if (k > n) fail('k 不得大于 n（k=' + k + ', n=' + n + '）');
    if (n === 0) {
      return { k: 0, n: 0, p: null, lo: null, hi: null, width: null, insufficient: true, note: '分母为 0，不给区间' };
    }
    var p = k / n, z2 = z * z, den = 1 + z2 / n;
    var center = (p + z2 / (2 * n)) / den;
    var half = z * Math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / den;
    var lo = Math.max(0, center - half), hi = Math.min(1, center + half);
    return { k: k, n: n, p: round6(p), lo: round6(lo), hi: round6(hi), width: round6(hi - lo), insufficient: n < MIN_N };
  }

  /* ---------- 2. 配对精确 McNemar（双侧，按概率序，不用卡方近似） ---------- */
  function mcnemarExact(b, c) {
    nonNegInt(b, 'b');
    nonNegInt(c, 'c');
    var n = b + c;
    if (n > 1000) fail('b+c 超过精确计算范围（' + n + ' > 1000）');
    if (n === 0) {
      return { b: 0, c: 0, n: 0, n_discordant: 0, alpha: ALPHA, p: 1, reject_at_alpha: false,
        note: '无差异对，不构成任何方向的证据' };
    }
    var terms = [], term = Math.pow(0.5, n), i;
    for (i = 0; i <= n; i++) { terms.push(term); term = term * (n - i) / (i + 1); }
    var m = Math.min(b, c), pk = terms[m], sum = 0, tail = 0;
    for (i = 0; i <= n; i++) if (terms[i] <= pk * (1 + 1e-9)) sum += terms[i];
    for (i = 0; i <= m; i++) tail += terms[i];
    var p = Math.min(1, 2 * Math.min(sum, tail));
    return { b: b, c: c, n: n, n_discordant: n, alpha: ALPHA, p: round6(p), reject_at_alpha: p <= ALPHA };
  }

  /* ---------- 3. 消融基线：从卡内字段现算，不重跑引擎 ---------- */
  var BASELINE_DEFS = {
    B0: { label: '基线 B0（去消光）', key: 'b0', rule: 'sin(altitude) > 门控 且 magnitude <= limiting_magnitude' },
    B1: { label: '基线 B1（去地平门控）', key: 'b1', rule: 'effective_magnitude <= limiting_magnitude' }
  };

  function buildBaselines(card) {
    if (!isObj(card)) fail('card 必须是对象');
    if (!isNum(card.limiting_magnitude)) fail('card.limiting_magnitude 必须是有限数值');
    if (!Array.isArray(card.target_predictions)) fail('card.target_predictions 必须是数组');
    var gate = isObj(card.model_parameters) && isNum(card.model_parameters.altitude_gate_sin)
      ? card.model_parameters.altitude_gate_sin : HORIZON_GATE_FALLBACK;
    var limit = card.limiting_magnitude;
    var rows = card.target_predictions.map(function (p, i) {
      var tag = 'target_predictions[' + i + ']';
      if (!isObj(p)) fail(tag + ' 必须是对象');
      if (!isNum(p.altitude)) fail(tag + '.altitude 必须是有限数值（单位：度）');
      if (!isNum(p.magnitude)) fail(tag + '.magnitude 必须是有限数值');
      if (!isNum(p.effective_magnitude)) fail(tag + '.effective_magnitude 必须是有限数值');
      if (typeof p.predicted_visible !== 'boolean') fail(tag + '.predicted_visible 必须是布尔');
      var sinAlt = Math.sin(p.altitude * Math.PI / 180);
      return {
        star_id: String(p.star_id),
        altitude: p.altitude,
        sin_altitude: round6(sinAlt),
        sin_altitude_from_card: isNum(p.sin_altitude) ? round6(p.sin_altitude) : null,
        magnitude: p.magnitude,
        effective_magnitude: p.effective_magnitude,
        m0: p.predicted_visible,
        b0: sinAlt > gate && p.magnitude <= limit,
        b1: p.effective_magnitude <= limit
      };
    });
    return {
      card_id: card.card_id == null ? null : String(card.card_id),
      limiting_magnitude: limit,
      horizon_gate_sin: gate,
      gate_source: isObj(card.model_parameters) && isNum(card.model_parameters.altitude_gate_sin)
        ? 'card.model_parameters.altitude_gate_sin' : 'fallback',
      rows: rows
    };
  }

  /* ---------- 4. 逐星判定对错 + 混淆计数 ---------- */
  function observedVisible(state) {
    if (state === 'seen') return true;
    if (state === 'not_seen') return false;
    return null;
  }

  function scoreBlock(rows, key) {
    var tp = 0, fp = 0, fn = 0, tn = 0;
    rows.forEach(function (r) {
      if (r[key] === true && r.observed_visible === true) tp++;
      else if (r[key] === true && r.observed_visible === false) fn++;
      else if (r[key] === false && r.observed_visible === true) fp++;
      else tn++;
    });
    var n = tp + fp + fn + tn;
    return { tp: tp, fp: fp, fn: fn, tn: tn, n_classified: n,
      accuracy: wilson(tp + tn, n), precision: wilson(tp, tp + fp), recall: wilson(tp, tp + fn) };
  }

  /* 判定文字只允许三档，且 n<30 一律压制方向性结论。 */
  function verdictText(p, n) {
    if (n < MIN_N) return '样本不足（n=' + n + '），不足以判断';
    if (p < ALPHA) return '在该样本上差异具备统计证据（p=' + p + '，n=' + n + '）';
    return '未见统计证据（p=' + p + '）';
  }

  function sampleStatus(n) { return n === 0 ? 'empty' : (n < MIN_N ? 'insufficient' : 'ok'); }

  /* 只取 TP/FP/FN/TN：unknown / not_looked / invalid_condition / audit_incomplete 按预注册排除在分母外。 */
  function classifiedRows(analysis, baselines) {
    if (!isObj(analysis) || !Array.isArray(analysis.details)) fail('analysis.details 必须是数组');
    var byStar = new Map(baselines.rows.map(function (r) { return [r.star_id, r]; }));
    var rows = [], missing = 0;
    analysis.details.forEach(function (d) {
      if (['TP', 'FP', 'FN', 'TN'].indexOf(d.classification) < 0) return;
      var obs = observedVisible(d.observed_state);
      if (obs === null) return;
      var base = byStar.get(String(d.star_id));
      if (!base) { missing++; return; }
      rows.push({ observation_id: d.observation_id, star_id: base.star_id,
        predicted_visible: d.predicted_visible === true, observed_visible: obs,
        m0: base.m0, b0: base.b0, b1: base.b1, classification: d.classification });
    });
    return { rows: rows, baseline_rows_missing: missing };
  }

  /* ---------- 5. 模型 vs 基线：同一批记录上的 2×2 配对 ---------- */
  function comparePair(card, analysis, baselineKey) {
    var def = BASELINE_DEFS[String(baselineKey).toUpperCase()];
    if (!def) fail('baselineKey 只支持 B0 / B1，收到 ' + String(baselineKey));
    var key = def.key;
    var joined = classifiedRows(analysis, buildBaselines(card));
    var rows = joined.rows;
    var model = scoreBlock(rows, 'm0');
    var base = scoreBlock(rows, key);
    var b = 0, c = 0;
    rows.forEach(function (r) {
      var mOk = r.m0 === r.observed_visible, kOk = r[key] === r.observed_visible;
      if (mOk && !kOk) b++;
      else if (!mOk && kOk) c++;
    });
    var test = mcnemarExact(b, c);
    var accModel = model.n_classified ? (model.tp + model.tn) / model.n_classified : null;
    var accBase = base.n_classified ? (base.tp + base.tn) / base.n_classified : null;
    return {
      baseline_key: baselineKey.toUpperCase(),
      baseline_label: def.label,
      baseline_rule: def.rule,
      pairing_unit: 'observation_record',
      n: rows.length,
      n_stars: new Set(rows.map(function (r) { return r.star_id; })).size,
      model_ok: model.tp + model.tn,
      base_ok: base.tp + base.tn,
      b: b, c: c,
      p: test.p,
      delta_accuracy: accModel === null || accBase === null ? null : round6(accModel - accBase),
      test: test,
      verdict_text: verdictText(test.p, rows.length),
      model: model,
      base: base,
      baseline_rows_missing: joined.baseline_rows_missing
    };
  }

  /* ---------- 6. 输入指纹：复跑一致性对照（非密码学哈希，用途写清） ---------- */
  function hex8(v) { return ('00000000' + (v >>> 0).toString(16)).slice(-8); }

  function fnv1a(seed, text) {
    var h = seed >>> 0;
    for (var i = 0; i < text.length; i++) {
      h = Math.imul(h ^ text.charCodeAt(i), 0x01000193) >>> 0;
    }
    return h;
  }

  function inputsFingerprint(card, ids) {
    var sorted = (ids || []).map(String).slice().sort();
    var payload = String(card.card_hash || '(no card_hash)') + '|' + sorted.join(',');
    return {
      algorithm: 'FNV-1a ×2（复跑一致性对照，非密码学哈希）',
      value: hex8(fnv1a(0x811c9dc5, payload)) + hex8(fnv1a(0x2b992ddf, payload)),
      card_hash: card.card_hash || null,
      n_records: sorted.length
    };
  }

  /* ---------- 7. 单卡汇总 ---------- */
  function summarize(card, analysis, opts) {
    opts = opts || {};
    var joined = classifiedRows(analysis, buildBaselines(card));
    var rows = joined.rows;
    var n = rows.length;
    var ids = (opts.observation_ids || rows.map(function (r) { return r.observation_id; })).filter(Boolean);
    return {
      version: VERSION,
      card_id: card.card_id == null ? null : String(card.card_id),
      observation_date: card.observation_date == null ? null : String(card.observation_date),
      limiting_magnitude: card.limiting_magnitude,
      n_classified: n,
      n_stars: new Set(rows.map(function (r) { return r.star_id; })).size,
      sample_status: sampleStatus(n),
      min_n_for_direction: MIN_N,
      model: scoreBlock(rows, 'm0'),
      baselines: {
        B0: Object.assign({ label: BASELINE_DEFS.B0.label, rule: BASELINE_DEFS.B0.rule }, scoreBlock(rows, 'b0')),
        B1: Object.assign({ label: BASELINE_DEFS.B1.label, rule: BASELINE_DEFS.B1.rule }, scoreBlock(rows, 'b1'))
      },
      tests: { B0: comparePair(card, analysis, 'B0'), B1: comparePair(card, analysis, 'B1') },
      excluded: excludedCounts(analysis),
      inputs_fingerprint: inputsFingerprint(card, ids),
      sample_boundary: SAMPLE_BOUNDARY,
      baseline_rows_missing: joined.baseline_rows_missing,
      interval_method: 'Wilson 95%（z=' + Z95 + '）',
      test_method: '配对精确 McNemar（双侧，α=' + ALPHA + '）'
    };
  }

  function excludedCounts(analysis) {
    var out = { unknown: 0, not_looked: 0, invalid_condition: 0, audit_incomplete: 0 };
    (analysis.details || []).forEach(function (d) { if (out[d.classification] !== undefined) out[d.classification]++; });
    return out;
  }

  /* ---------- 8. 多卡汇总：夜数必须显式输出，不当成更大独立样本 ---------- */
  function summarizeBatch(cards, analyses, opts) {
    opts = opts || {};
    if (!Array.isArray(cards) || !Array.isArray(analyses) || cards.length !== analyses.length) {
      fail('cards 与 analyses 必须是等长数组');
    }
    var perCard = analyses.map(function (a, i) { return summarize(cards[i], a, opts); });
    var allRows = [];
    var rowsByCard = analyses.map(function (a, i) {
      var j = classifiedRows(a, buildBaselines(cards[i]));
      j.rows.forEach(function (r) { r.card_id = String(cards[i].card_id); });
      allRows = allRows.concat(j.rows);
      return j.rows;
    });
    var nights = new Set(cards.map(function (c) { return c.observation_date; }).filter(Boolean));
    function paired(key) {
      var b = 0, c2 = 0;
      rowsByCard.forEach(function (rows) {
        rows.forEach(function (r) {
          var mOk = r.m0 === r.observed_visible, kOk = r[key] === r.observed_visible;
          if (mOk && !kOk) b++;
          else if (!mOk && kOk) c2++;
        });
      });
      var t = mcnemarExact(b, c2);
      return { b: b, c: c2, n: allRows.length, p: t.p, reject_at_alpha: t.reject_at_alpha,
        verdict_text: verdictText(t.p, allRows.length) };
    }
    var totals = scoreBlock(allRows, 'm0');
    return {
      version: VERSION,
      cards: cards.length,
      nights: nights.size,
      night_dates: Array.from(nights).sort(),
      n_classified: allRows.length,
      n_stars: new Set(allRows.map(function (r) { return r.star_id; })).size,
      sample_status: sampleStatus(allRows.length),
      model: totals,
      baselines: {
        B0: Object.assign({ label: BASELINE_DEFS.B0.label, rule: BASELINE_DEFS.B0.rule }, scoreBlock(allRows, 'b0')),
        B1: Object.assign({ label: BASELINE_DEFS.B1.label, rule: BASELINE_DEFS.B1.rule }, scoreBlock(allRows, 'b1'))
      },
      per_card: perCard,
      tests: { B0: paired('b0'), B1: paired('b1') },
      excluded: perCard.reduce(function (acc, s) {
        Object.keys(acc).forEach(function (k) { acc[k] += s.excluded[k]; });
        return acc;
      }, { unknown: 0, invalid_condition: 0, audit_incomplete: 0 }),
      sample_boundary: SAMPLE_BOUNDARY + '（本汇总跨 ' + nights.size + ' 个夜晚、' + cards.length + ' 张卡）'
    };
  }

  return {
    VERSION: VERSION, Z95: Z95, ALPHA: ALPHA, MIN_N: MIN_N,
    BASELINE_DEFS: BASELINE_DEFS, SAMPLE_BOUNDARY: SAMPLE_BOUNDARY,
    wilson: wilson, mcnemarExact: mcnemarExact, buildBaselines: buildBaselines,
    comparePair: comparePair, summarize: summarize, summarizeBatch: summarizeBatch,
    scoreBlock: scoreBlock, sampleStatus: sampleStatus, verdictText: verdictText,
    inputsFingerprint: inputsFingerprint, hex8: hex8
  };
});
