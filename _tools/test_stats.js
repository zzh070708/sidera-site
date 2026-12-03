/* CR-20261202-01 / T4：core/stats.js 单测。
   立场：只验「算得对不对、口径有没有走偏」，不产出也不固化任何结论性数字。
   风格照抄 _tools/test_m1.js（ok/near/throws + 末尾 PASS=n FAIL=m）；
   本文件不改 _tools/test_m1.js 的任何既有断言，也不改 core/m1.js 的判定带。

   两条容易被糊过去的地方，这里各钉一枚钉子：
   1) 单位——B0 必须逐星等于 predict.js 在 k=0 下的 predicted_visible（并附「误读单位会
      被这条断言抓到」的反向对照，分母取星等达标子集，证明断言有牙而不是恒绿摆设）；
   2) 双内核分叉——core/stats.js 与 _tools/finals_stats.js 是两套独立实现，谁改了口径
      这边就红，不靠「重构合并」把差异抹平。 */
'use strict';
var fs = require('fs');
var path = require('path');
var vm = require('vm');
var assert = require('assert');
var S = require('../core/stats.js');
var P = require('../core/predict.js');
var R = require('../core/research.js');
var M1 = require('../core/m1.js');
var FS = require('./finals_stats.js');

var pass = 0, fail = 0;
function ok(name, value) {
  if (value) pass++;
  else { fail++; console.log('FAIL ' + name); }
}
function eq(name, got, want) {
  try { assert.deepStrictEqual(got, want); pass++; }
  catch (e) { fail++; console.log('FAIL ' + name + ' got=' + JSON.stringify(got) + ' want=' + JSON.stringify(want)); }
}
function near(name, got, want, eps) {
  ok(name + '[got=' + got + ' want=' + want + ']', typeof got === 'number' && Math.abs(got - want) <= (eps || 1e-8));
}
function throws(name, fn) {
  try { fn(); fail++; console.log('FAIL ' + name + ' did not throw'); }
  catch (e) { pass++; }
}
function round6(v) { return v === null || v === undefined ? v : Math.round(v * 1e6) / 1e6; }
function loadGlobal(file, name) {
  var context = { window: {} };
  vm.runInNewContext(fs.readFileSync(file, 'utf8'), context, { filename: file });
  return context.window[name];
}

/* ---------- 独立参照实现（写法刻意与内核不同，防「同一个错抄两遍」） ---------- */
/* Wilson：非中心化形式，与 core/stats.js 的中心化形式代数等价、算术路径不同。 */
function wilsonRef(k, n, z) {
  var p = k / n, z2 = z * z;
  var rad = Math.sqrt(z2 + 4 * n * p * (1 - p));
  return { lo: Math.max(0, (2 * n * p + z2 - z * rad) / (2 * (n + z2))),
           hi: Math.min(1, (2 * n * p + z2 + z * rad) / (2 * (n + z2))) };
}
/* 精确 McNemar：Pascal 三角建系数，与两条内核的乘法递推都不同。 */
function binomCoefRef(n, k) {
  var row = [1];
  for (var i = 0; i < n; i++) {
    var next = [1];
    for (var j = 1; j <= i; j++) next[j] = row[j - 1] + row[j];
    next[i + 1] = 1;
    row = next;
  }
  return row[k];
}
function mcnemarRef(b, c) {
  var n = b + c, m = Math.min(b, c), tail = 0;
  for (var i = 0; i <= m; i++) tail += binomCoefRef(n, i) / Math.pow(2, n);
  return Math.min(1, 2 * tail);
}
/* χ²(1) 连续性校正近似——本层明确禁用；留在这里只为证明断言能把它和精确解区分开。 */
function mcnemarChi2(b, c) {
  var n = b + c;
  if (!n) return null;
  return Math.exp(-Math.pow(Math.abs(b - c) - 1, 2) / n / 2);
}

(async function () {
  /* ========== 0. 接口存在性（建议书 3.1 点名的导出一个都不能少） ========== */
  ['VERSION', 'wilson', 'mcnemarExact', 'buildBaselines', 'comparePair', 'summarize', 'summarizeBatch']
    .forEach(function (key) { ok('api.' + key, S[key] !== undefined); });
  eq('api.VERSION', S.VERSION, '1.0.0');
  near('const.Z95', S.Z95, 1.959963984540054, 0);
  eq('const.ALPHA', S.ALPHA, 0.05);
  eq('const.MIN_N', S.MIN_N, 30);

  /* ========== 1. wilson ========== */
  var w010 = S.wilson(0, 10);
  eq('wilson.0/10.lo', w010.lo, 0);                     /* 小样本不外越 0，正态近似会给出负下界 */
  near('wilson.0/10.hi', w010.hi, wilsonRef(0, 10, S.Z95).hi, 1e-6);
  ok('wilson.0/10.insufficient', w010.insufficient === true);
  var w1010 = S.wilson(10, 10);
  eq('wilson.10/10.hi', w1010.hi, 1);                   /* 同理不外越 1 */
  near('wilson.10/10.lo', w1010.lo, wilsonRef(10, 10, S.Z95).lo, 1e-6);
  var w510 = S.wilson(5, 10);
  near('wilson.5/10.p', w510.p, 0.5, 0);
  near('wilson.5/10.对称', w510.lo, 1 - w510.hi, 1e-9);
  ok('wilson.5/10.落在点估计内侧', w510.lo < 0.5 && w510.hi > 0.5);

  var w00 = S.wilson(0, 0);
  eq('wilson.n=0.p', w00.p, null);
  eq('wilson.n=0.lo', w00.lo, null);
  eq('wilson.n=0.hi', w00.hi, null);
  eq('wilson.n=0.width', w00.width, null);
  ok('wilson.n=0.insufficient', w00.insufficient === true);
  ok('wilson.n=0.不得返回0', w00.lo !== 0 && w00.p !== 0);

  throws('wilson.k>n', function () { S.wilson(3, 2); });
  throws('wilson.k<0', function () { S.wilson(-1, 5); });
  throws('wilson.n<0', function () { S.wilson(0, -1); });
  throws('wilson.非整数', function () { S.wilson(1.5, 3); });
  throws('wilson.NaN', function () { S.wilson(NaN, 3); });
  throws('wilson.z<=0', function () { S.wilson(1, 2, 0); });

  /* 阈值边界：n=29 标样本不足，n=30 不标（区间照算）。 */
  ok('wilson.29.insufficient', S.wilson(10, 29).insufficient === true);
  ok('wilson.30.insufficient=false', S.wilson(10, 30).insufficient === false);
  /* 单调性与夹逼：整表扫一遍，区间永不越界、且随 k 单增。 */
  var monoBad = 0, clampBad = 0, widthShrink = 0, widthPrev = null;
  for (var n = 1; n <= 60; n++) {
    var prevP = -1;
    for (var k = 0; k <= n; k++) {
      var w = S.wilson(k, n);
      if (!(w.lo >= 0 && w.hi <= 1 && w.lo <= w.hi)) clampBad++;
      if (!(w.p > prevP || k === 0)) monoBad++;
      prevP = w.p;
    }
  }
  /* 固定 p=0.5（k=n、N=2n），宽度必须随样本量单调收窄——样本越多越确定 */
  for (var m = 1; m <= 40; m++) {
    var wm = S.wilson(m, 2 * m).width;
    if (widthPrev !== null && !(wm <= widthPrev + 1e-12)) widthShrink++;
    widthPrev = wm;
  }
  eq('wilson.夹逼[0,1]全表', clampBad, 0);
  eq('wilson.p随k单增', monoBad, 0);
  eq('wilson.n越大区间越窄', widthShrink, 0);

  /* 与独立写法逐点对表（非中心化 vs 中心化，两条算术路径；容差取 6 位小数舍入粒度）。 */
  var wilsonDiff = 0;
  [[1, 3], [0, 10], [7, 7], [5, 10], [29, 50], [30, 30], [13, 29], [1, 999], [500, 1000]].forEach(function (kn) {
    var a = S.wilson(kn[0], kn[1]), b = wilsonRef(kn[0], kn[1], S.Z95);
    if (Math.abs(a.lo - b.lo) > 1e-6 || Math.abs(a.hi - b.hi) > 1e-6) wilsonDiff++;
  });
  eq('wilson.与独立参照一致', wilsonDiff, 0);
  /* 反向对照：正态近似（Wald）在小样本上与 Wilson 明显不同——建议书 8 节禁用近似，
     这条断言保证「用错公式」会被上面的对表抓出来，而不是恒绿。 */
  var wald010 = 1 - 1.959963984540054 * Math.sqrt(0.25 / 10);
  ok('wilson.非正态近似(与Wald可区分)', Math.abs(S.wilson(5, 10).lo - wald010) > 0.05);

  /* ========== 2. mcnemarExact ========== */
  eq('mcnemar.3/3.p', S.mcnemarExact(3, 3).p, 1);
  eq('mcnemar.0/6.p', S.mcnemarExact(0, 6).p, 0.03125);
  eq('mcnemar.0/1.p', S.mcnemarExact(0, 1).p, 1);
  var m00 = S.mcnemarExact(0, 0);
  eq('mcnemar.0/0.p', m00.p, 1);
  ok('mcnemar.0/0.note', typeof m00.note === 'string' && m00.note.length > 0);
  ok('mcnemar.0/0.不判显著', m00.reject_at_alpha === false);
  eq('mcnemar.10/0.p', S.mcnemarExact(10, 0).p, 0.001953);
  ok('mcnemar.10/0.reject', S.mcnemarExact(10, 0).reject_at_alpha === true);

  throws('mcnemar.n>1000', function () { S.mcnemarExact(1001, 0); });
  throws('mcnemar.负', function () { S.mcnemarExact(-1, 2); });
  throws('mcnemar.非整数', function () { S.mcnemarExact(1.2, 2); });
  throws('mcnemar.NaN', function () { S.mcnemarExact(NaN, 2); });

  var symBad = 0, refBad = 0, rejectBad = 0;
  for (var bb = 0; bb <= 12; bb++) {
    for (var cc = 0; cc <= 12; cc++) {
      var x = S.mcnemarExact(bb, cc), y = S.mcnemarExact(cc, bb);
      if (x.p !== y.p) symBad++;
      if (Math.abs(x.p - round6(mcnemarRef(bb, cc))) > 2e-6) refBad++;
      if (x.reject_at_alpha !== (x.p <= S.ALPHA)) rejectBad++;
    }
  }
  eq('mcnemar.双侧对称', symBad, 0);
  eq('mcnemar.与Pascal独立参照一致', refBad, 0);
  eq('mcnemar.reject与α自洽', rejectBad, 0);
  /* 反向对照：χ² 近似与精确解在关键点上差得远——证明本层算的不是近似。 */
  ok('mcnemar.非χ²近似', Math.abs(S.mcnemarExact(0, 6).p - mcnemarChi2(0, 6)) > 0.05);
  ok('mcnemar.n字段=b+c', S.mcnemarExact(4, 7).n === 11 && S.mcnemarExact(4, 7).n_discordant === 11);

  /* ========== 3. buildBaselines + 单位对表（3.4 硬门） ========== */
  var CATALOG = loadGlobal(path.join(__dirname, '..', 'data', 'catalog.js'), 'STAR_CATALOG');
  var STARS = loadGlobal(path.join(__dirname, '..', 'data', 'stars.js'), 'STAR_DATA');
  var MAG = Uint8Array.from(Buffer.from(STARS.mag, 'base64'));
  var INDEX = P.normalizeIndex(CATALOG);
  function starIds(count, stride) {
    var out = [];
    for (var i = 0; i < INDEX.n && out.length < count; i += stride) out.push(CATALOG.catalog_version + ':' + INDEX.ids[i]);
    return out;
  }
  var IDS = starIds(200, 517);
  eq('fixture.目标星取样', IDS.length, 200);
  ok('fixture.目标星互异', new Set(IDS).size === IDS.length);

  var DATES = ['2026-03-15T11:05:00.000Z', '2026-11-13T14:00:00.000Z', '2026-12-02T15:30:00.000Z'];
  var SITES = [{ latitude: 41.1, longitude: 121.1, limiting_magnitude: 5.6 },
               { latitude: 29.6, longitude: 91.1, limiting_magnitude: 6.4 }];
  function preds(ids, date, site, k) {
    return P.predictTargets({ catalog: CATALOG, target_star_ids: ids, prediction_at: date,
      magnitudes: MAG, site: site, k: k });
  }

  var compared = 0, unitMismatch = [], sinDiffMax = 0, gateReadBad = 0, gateTightenSeen = 0,
      wrongUnitFlips = 0, wrongRadFlips = 0, wrongUnitLost = 0, magPassRows = 0, k0VisibleRows = 0;
  DATES.forEach(function (date) {
    SITES.forEach(function (site) {
      var p26 = preds(IDS, date, site, 0.26), p0 = preds(IDS, date, site, 0);
      var card = { card_id: 'FIX-' + date, limiting_magnitude: site.limiting_magnitude,
        model_parameters: { altitude_gate_sin: 0.01 }, target_predictions: p26 };
      var bl = S.buildBaselines(card);
      if (!(bl.horizon_gate_sin === 0.01 && bl.gate_source === 'card.model_parameters.altitude_gate_sin')) gateReadBad++;
      bl.rows.forEach(function (r, i) {
        compared++;
        if (r.b0 !== p0[i].predicted_visible) unitMismatch.push(r.star_id + '@' + date + ' B0=' + r.b0 + ' predict(k=0)=' + p0[i].predicted_visible);
        if (r.sin_altitude_from_card !== null) sinDiffMax = Math.max(sinDiffMax, Math.abs(r.sin_altitude - r.sin_altitude_from_card));
        /* M0 只读：必须原样等于卡内 predicted_visible */
        if (r.m0 !== p26[i].predicted_visible) unitMismatch.push(r.star_id + ' M0 未原样读取');
        /* B1 只在「地平门控是唯一拦下它的条件」时才与 M0 分歧 */
        var gateOnly = !(p26[i].sin_altitude > 0.01) && p26[i].effective_magnitude <= site.limiting_magnitude;
        if (r.b1 !== r.m0 && !gateOnly) unitMismatch.push(r.star_id + ' B1/M0 分歧无法由门控解释');
        /* 反向对照（单位）：把「度」的换算乘反（×180/π）后，判据在「星等达标、由门控说了算」
           的子集上大面积翻转——说明上面那条逐星等式真的有鉴别力，不是恒绿摆设。
           分母要点：1200 星次里多数先被星等上限拦掉（两侧同为 false），拿全量当分母会把
           翻转率稀释成假阴性，故显式以 magPassRows 为分母。 */
        if (p26[i].magnitude <= site.limiting_magnitude) {
          magPassRows++;
          var wrong = Math.sin(p26[i].altitude * 180 / Math.PI) > 0.01;
          var wrongRad = Math.sin(p26[i].altitude) > 0.01;
          if (wrong !== p0[i].predicted_visible) wrongUnitFlips++;
          if (wrongRad !== p0[i].predicted_visible) wrongRadFlips++;
          if (p0[i].predicted_visible) { k0VisibleRows++; if (!wrong) wrongUnitLost++; }
        }
      });
      /* 反向对照（门控来源）：卡内换门控值，判定必须跟着换，且严格等于新门控下的结果 */
      var tight = S.buildBaselines({ card_id: 'T', limiting_magnitude: site.limiting_magnitude,
        model_parameters: { altitude_gate_sin: 0.5 }, target_predictions: p26 });
      var changed = 0;
      tight.rows.forEach(function (r, i) {
        if (r.b0 !== bl.rows[i].b0) changed++;
        if (r.b0 !== (r.sin_altitude > 0.5 && p26[i].magnitude <= site.limiting_magnitude)) gateReadBad++;
      });
      if (changed > 0) gateTightenSeen++;
    });
  });
  ok('unit.B0逐星等于predict.js@k=0（' + compared + ' 星次）', unitMismatch.length === 0);
  if (unitMismatch.length) console.log('  首条：' + unitMismatch[0]);
  /* 分母先行：门控真正说了算的只有星等达标的那些星 */
  ok('unit.星等达标子集非空（实测 ' + magPassRows + '/' + compared + '）', magPassRows >= 20 && k0VisibleRows >= 5);
  ok('unit.单位换算乘反在达标子集上翻转≥30%（实测 ' + wrongUnitFlips + '/' + magPassRows + '）',
    wrongUnitFlips / magPassRows >= 0.3);
  ok('unit.按弧度误读同样被抓到（实测 ' + wrongRadFlips + '/' + magPassRows + '）',
    wrongRadFlips / magPassRows >= 0.3);
  ok('unit.误读单位会吞掉≥1/3的可见预测（实测 ' + wrongUnitLost + '/' + k0VisibleRows + '）',
    wrongUnitLost / k0VisibleRows >= 1 / 3);
  ok('unit.sin(altitude)重算与卡内一致(<1e-6)', sinDiffMax < 1e-6);
  eq('unit.门控一律取自卡内model_parameters', gateReadBad, 0);
  ok('unit.收紧门控确有改变（≥1 组，实测 ' + gateTightenSeen + '/' + (DATES.length * SITES.length) + '）', gateTightenSeen >= 1);
  /* 度制直接证据：90°→1、30°→0.5、0°→0 */
  var degCard = { limiting_magnitude: 6, target_predictions: [
    { star_id: 'a', altitude: 90, magnitude: 5, effective_magnitude: 5.5, predicted_visible: true },
    { star_id: 'b', altitude: 30, magnitude: 5, effective_magnitude: 5.5, predicted_visible: true },
    { star_id: 'c', altitude: 0, magnitude: 5, effective_magnitude: 5.5, predicted_visible: false }] };
  var degRows = S.buildBaselines(degCard).rows;
  near('unit.deg90.sin', degRows[0].sin_altitude, 1);
  near('unit.deg30.sin', degRows[1].sin_altitude, 0.5);
  eq('unit.deg0.被门控拦下', degRows[2].b0, false);
  ok('unit.无model_parameters时回落fallback=0.01', (function () {
    var b = S.buildBaselines(degCard);
    return b.gate_source === 'fallback' && b.horizon_gate_sin === 0.01;
  })());
  throws('baselines.非对象', function () { S.buildBaselines(null); });
  throws('baselines.缺limiting_magnitude', function () { S.buildBaselines({ target_predictions: [] }); });
  throws('baselines.缺target_predictions', function () { S.buildBaselines({ limiting_magnitude: 6 }); });
  throws('baselines.行缺altitude', function () {
    S.buildBaselines({ limiting_magnitude: 6, target_predictions: [{ star_id: 'a', magnitude: 5, effective_magnitude: 5, predicted_visible: true }] });
  });
  throws('baselines.predicted_visible非布尔', function () {
    S.buildBaselines({ limiting_magnitude: 6, target_predictions: [{ star_id: 'a', altitude: 10, magnitude: 5, effective_magnitude: 5, predicted_visible: 'yes' }] });
  });
  /* 只读性：跑完基线不得改动卡对象（「不重算、不美化」底线） */
  var frozenProbe = JSON.stringify(degCard);
  S.buildBaselines(degCard);
  eq('baselines.不写回卡对象', JSON.stringify(degCard), frozenProbe);

  /* ========== 4. comparePair ========== */
  function synthCard(n) {
    var rows = [];
    for (var i = 0; i < n; i++) {
      var visible = i % 3 !== 0;                       // 模型判可见：2/3
      rows.push({ star_id: 'S:' + i, altitude: visible ? 45 : 2, magnitude: 5 + (i % 2),
        effective_magnitude: 5.2 + (i % 2), predicted_visible: visible });
    }
    return { card_id: 'SYNTH-' + n, observation_date: '2026-12-03', limiting_magnitude: 6,
      model_parameters: { altitude_gate_sin: 0.01 }, target_predictions: rows };
  }
  function synthAnalysis(card, n, mode) {
    var details = [];
    for (var i = 0; i < n; i++) {
      var p = card.target_predictions[i];
      var seen = mode === 'agree' ? p.predicted_visible : (i % 4 !== 0 ? p.predicted_visible : !p.predicted_visible);
      details.push({ observation_id: 'O' + i, observer_id: 'obs-' + (i % 2), star_id: p.star_id,
        predicted_visible: p.predicted_visible, observed_state: seen ? 'seen' : 'not_seen',
        classification: (p.predicted_visible === seen) ? (p.predicted_visible ? 'TP' : 'TN') : (p.predicted_visible ? 'FN' : 'FP') });
    }
    return { card_id: card.card_id, details: details };
  }
  var c12 = synthCard(12), a12 = synthAnalysis(c12, 12, 'mix');
  var pair = S.comparePair(c12, a12, 'B0');
  eq('comparePair.pairing_unit', pair.pairing_unit, 'observation_record');
  eq('comparePair.n=记录数', pair.n, 12);
  eq('comparePair.n_stars', pair.n_stars, 12);
  eq('comparePair.b+c=n_discordant', pair.b + pair.c, pair.test.n_discordant);
  ok('comparePair.每比例带区间', pair.model.accuracy.lo !== undefined && pair.base.accuracy.lo !== undefined);
  ok('comparePair.区间随附n', pair.model.accuracy.n === 12 && pair.base.precision.n >= 0);
  throws('comparePair.未知基线键', function () { S.comparePair(c12, a12, 'B7'); });
  /* 判定文字只允许三档，且 n<30 一律压制方向性结论（0 节第 5 条）。 */
  var shortText = S.comparePair(c12, a12, 'B1').verdict_text;
  ok('comparePair.n<30.必写样本不足', /^样本不足（n=12）/.test(shortText));
  var bigCard = synthCard(40), bigAna = synthAnalysis(bigCard, 40, 'agree');
  /* agree 模式下模型全对；把观测翻 26 颗给基线让 p 落到 0.05 之下，验「够样本」措辞。 */
  var forced = { card_id: bigCard.card_id, details: bigAna.details.map(function (d, i) {
    return Object.assign({}, d, { observed_state: i < 26 ? (d.predicted_visible ? 'not_seen' : 'seen') : d.observed_state });
  }) };
  var bigPair = S.comparePair(bigCard, forced, 'B1');
  ok('comparePair.n>=30.措辞属于三档之一',
    /^(在该样本上差异具备统计证据|未见统计证据|样本不足)/.test(bigPair.verdict_text));
  ok('comparePair.无「优于/更优/显著」定性词',
    !/更优|优于|显著|提升|贡献/.test(S.verdictText(0.001, 40) + S.verdictText(0.5, 40) + S.verdictText(0.001, 12)));
  eq('verdictText.小样本压方向', S.verdictText(0.001, 12), '样本不足（n=12），不足以判断');
  ok('verdictText.大样本p小', /具备统计证据/.test(S.verdictText(0.001, 40)));
  ok('verdictText.大样本p大', /未见统计证据/.test(S.verdictText(0.5, 40)));
  /* 同星多记录（多观察者）：按记录配对，n_stars ≤ n，口径写死在字段里 */
  var dupCard = synthCard(3);
  var dupAna = { card_id: dupCard.card_id, details: dupCard.target_predictions.reduce(function (acc, p, i) {
    return acc.concat([{ observation_id: 'A' + i, observer_id: 'obs-1', star_id: p.star_id,
      predicted_visible: p.predicted_visible, observed_state: 'seen', classification: p.predicted_visible ? 'TP' : 'FP' },
      { observation_id: 'B' + i, observer_id: 'obs-2', star_id: p.star_id,
        predicted_visible: p.predicted_visible, observed_state: 'seen', classification: p.predicted_visible ? 'TP' : 'FP' }]);
  }, []) };
  var dupPair = S.comparePair(dupCard, dupAna, 'B0');
  eq('comparePair.多观察者按记录计', dupPair.n, 6);
  eq('comparePair.星数另记', dupPair.n_stars, 3);
  /* 排除项不得进分母 */
  var exclAna = { card_id: c12.card_id, details: a12.details.slice(0, 8).concat([
    { observation_id: 'X1', observer_id: 'o', star_id: 'S:9', predicted_visible: true, observed_state: 'unknown', classification: 'unknown' },
    { observation_id: 'X2', observer_id: 'o', star_id: 'S:10', predicted_visible: true, observed_state: 'seen', classification: 'invalid_condition' },
    { observation_id: 'X3', observer_id: 'o', star_id: 'S:11', predicted_visible: true, observed_state: 'seen', classification: 'audit_incomplete' }]) };
  var exclPair = S.comparePair(c12, exclAna, 'B0');
  eq('comparePair.排除项不入分母', exclPair.n, 8);
  /* 卡里 join 不到的星：显式计数，不静默吞掉 */
  var orphan = { card_id: c12.card_id, details: a12.details.concat([{ observation_id: 'Z', observer_id: 'o',
    star_id: 'S:999', predicted_visible: true, observed_state: 'seen', classification: 'TP' }]) };
  eq('comparePair.缺基线行会计数', S.comparePair(c12, orphan, 'B0').baseline_rows_missing, 1);

  /* ========== 5. summarize / summarizeBatch ========== */
  var c0 = synthCard(0);
  var sum0 = S.summarize(c0, { card_id: c0.card_id, details: [] });
  eq('summarize.n=0.status', sum0.sample_status, 'empty');
  eq('summarize.n=0.n_classified', sum0.n_classified, 0);
  eq('summarize.n=0.准确率p为null', sum0.model.accuracy.p, null);
  eq('summarize.n=0.精确率lo为null', sum0.model.precision.lo, null);
  eq('summarize.n=0.召回率为null', sum0.model.recall.hi, null);
  eq('summarize.n=0.B0同样null', sum0.baselines.B0.accuracy.lo, null);
  eq('summarize.n=0.检验p=1', sum0.tests.B0.p, 1);
  eq('summarize.n=0.措辞样本不足', /^样本不足（n=0）/.test(sum0.tests.B0.verdict_text), true);
  var sum5 = S.summarize(synthCard(5), synthAnalysis(synthCard(5), 5, 'mix'));
  eq('summarize.n=5.status', sum5.sample_status, 'insufficient');
  var sum40 = S.summarize(synthCard(40), synthAnalysis(synthCard(40), 40, 'mix'));
  eq('summarize.n=40.status', sum40.sample_status, 'ok');
  eq('summarize.三行齐备', Object.keys(sum40.baselines).sort().join(','), 'B0,B1');
  ok('summarize.基线带公式原文', /sin\(altitude\)/.test(sum40.baselines.B0.rule) && /effective_magnitude/.test(sum40.baselines.B1.rule));
  ok('summarize.方法口径写在结构里', /Wilson 95%/.test(sum40.interval_method) && /精确 McNemar/.test(sum40.test_method));
  ok('summarize.样本边界口径不丢', /同夜多星/.test(sum40.sample_boundary));
  eq('summarize.min_n_for_direction', sum40.min_n_for_direction, 30);
  /* 自洽：区间里的 p 必须等于 (TP+TN)/n 的点估计，不得另算一套账 */
  var m40 = sum40.model;
  eq('summarize.准确率=混淆矩阵现算',
    m40.accuracy.p, round6((m40.tp + m40.tn) / m40.n_classified));
  eq('summarize.区间分母=可分类记录数', m40.accuracy.n, m40.n_classified);
  /* 指纹：稳定、与顺序无关、换卡变、记录数入串 */
  var fp1 = S.inputsFingerprint({ card_hash: 'abc' }, ['O2', 'O1', 'O3']);
  var fp2 = S.inputsFingerprint({ card_hash: 'abc' }, ['O3', 'O1', 'O2']);
  var fp3 = S.inputsFingerprint({ card_hash: 'abd' }, ['O1', 'O2', 'O3']);
  eq('fingerprint.与顺序无关', fp1.value, fp2.value);
  ok('fingerprint.换卡哈希即变', fp1.value !== fp3.value);
  eq('fingerprint.记录数', fp1.n_records, 3);
  ok('fingerprint.声明非密码学', /非密码学/.test(fp1.algorithm));
  var againSum = S.summarize(synthCard(40), synthAnalysis(synthCard(40), 40, 'mix'));
  eq('fingerprint.复跑一致', againSum.inputs_fingerprint.value, sum40.inputs_fingerprint.value);
  /* 多卡汇总：nights/cards 必须显式，禁止无声并成「更大样本」 */
  var cardX = synthCard(20), cardY = synthCard(20);
  cardY.card_id = 'SYNTH-Y'; cardY.observation_date = '2026-12-04';
  var batch = S.summarizeBatch([cardX, cardY], [synthAnalysis(cardX, 20, 'mix'), synthAnalysis(cardY, 20, 'mix')]);
  eq('batch.cards计数', batch.cards, 2);
  eq('batch.nights计数', batch.nights, 2);
  eq('batch.夜日期列出', batch.night_dates.join(','), '2026-12-03,2026-12-04');
  eq('batch.n=各卡之和', batch.n_classified, 40);
  /* 跨卡汇总必须同时报「涉及几颗星」：多人同星不得冒充独立样本 */
  eq('batch.n_stars=各卡去重星数', batch.n_stars, 20);
  ok('batch.n_stars≤n_classified', batch.n_stars <= batch.n_classified);
  ok('batch.多人同星不膨胀星数', batch.n_classified === 40 && batch.n_stars === 20);
  /* 跨卡基线汇总：三行表在「按全部卡统计」下也得有数，且必须等于各卡之和（不是重算、不是抽样） */
  ['B0', 'B1'].forEach(function (bk) {
    ['tp', 'fp', 'fn', 'tn'].forEach(function (ck) {
      var manual = batch.per_card.reduce(function (acc, s) { return acc + s.baselines[bk][ck]; }, 0);
      eq('batch.' + bk + '.' + ck + '=各卡之和', batch.baselines[bk][ck], manual);
    });
  });
  eq('batch.基线分母=汇总n', batch.baselines.B0.n_classified, batch.n_classified);
  ok('batch.边界文案带夜数', /2 个夜晚/.test(batch.sample_boundary));
  throws('batch.长度不等', function () { S.summarizeBatch([cardX], []); });
  /* 同夜两卡：nights 必须算 1，不能被卡数冒充 */
  var sameNight = S.summarizeBatch([cardX, cardY], [synthAnalysis(cardX, 20, 'mix'), synthAnalysis(cardY, 20, 'mix')]);
  cardY.observation_date = '2026-12-03';
  var sameNight2 = S.summarizeBatch([cardX, cardY], [synthAnalysis(cardX, 20, 'mix'), synthAnalysis(cardY, 20, 'mix')]);
  eq('batch.同夜多卡nights=1', sameNight2.nights, 1);
  ok('batch.夜数≠卡数时不谎报', sameNight.nights === 2 && sameNight2.cards === 2);

  /* ========== 6. 真实链路端到端（predict → freezeCard → analyzeCard → summarize） ========== */
  var batch2 = R.createBatch({ batch_id: 'B-STATS', created_at: '2026-12-02T00:00:00.000Z',
    observation_date: '2026-11-13', timezone: '+08:00', catalog_version: CATALOG.catalog_version,
    catalog_hash: CATALOG.catalog_hash, model_version: 'test-model-v1',
    model_parameters: { k_extinction: 0.26, altitude_gate_sin: 0.01 },
    target_star_ids: IDS.slice(0, 12), selection_rule: 'fixed target list',
    preregistered_metrics: ['accuracy', 'precision', 'recall'],
    sites: [{ site_id: 'SITE-A', latitude: 41.1, longitude: 121.1, coordinate_source: 'GPS', bortle: 4, limiting_magnitude: 5.6 },
      { site_id: 'SITE-B', latitude: 29.6, longitude: 91.1, coordinate_source: 'map', bortle: 2, limiting_magnitude: 6.4 }],
    data_origin: 'simulated_demo' });
  var pred12 = preds(IDS.slice(0, 12), '2026-11-13T14:00:00.000Z',
    { latitude: 41.1, longitude: 121.1, limiting_magnitude: 5.6 }, 0.26);
  var realCard = await R.freezeCard({ batch: batch2, card_id: 'CARD-STATS', site_id: 'SITE-A',
    generated_at: '2026-12-02T00:01:00.000Z', prediction_at: '2026-11-13T14:00:00.000Z',
    target_predictions: pred12, complete_window: false });
  ok('e2e.卡哈希自洽', (await R.verifyCard(realCard)).valid);
  function obsOf(starId, state, id, extra) {
    return Object.assign({ observation_id: id, card_id: realCard.card_id, observer_id: 'observer-A',
      star_id: starId, state: state, observed_at: '2026-11-13T14:10:00.000Z', cloud: 'clear', moon: 'none',
      dark_adaptation_min: 25, method: 'point', window: 'fist', obstruction: 'none', nelm: 5.5 }, extra || {});
  }
  var realObs = [];
  pred12.forEach(function (p, i) {
    realObs.push(R.validateObservation(realCard, obsOf(p.star_id, i === 5 ? (!p.predicted_visible ? 'seen' : 'not_seen') : (p.predicted_visible ? 'seen' : 'not_seen'), 'RO' + i)));
  });
  realObs.push(R.validateObservation(realCard, obsOf(pred12[0].star_id, 'seen', 'RO-BAD', { cloud: 'overcast' })));
  realObs.push(R.validateObservation(realCard, obsOf(pred12[1].star_id, 'seen', 'RO-AUD', { nelm: null })));
  var realAnalysis = R.analyzeCard(realCard, realObs.filter(function (o) { return ['RO-BAD', 'RO-AUD'].indexOf(o.observation_id) < 0; }));
  var realSummary = S.summarize(realCard, realAnalysis);
  eq('e2e.n_classified与analyzeCard一致', realSummary.n_classified, realAnalysis.n_classified);
  eq('e2e.准确率等于research点估计', realSummary.model.accuracy.p, round6(realAnalysis.accuracy));
  eq('e2e.精确率等于research点估计', realSummary.model.precision.p, round6(realAnalysis.precision));
  eq('e2e.召回率等于research点估计', realSummary.model.recall.p, round6(realAnalysis.recall));
  eq('e2e.混淆计数与research一致', [realSummary.model.tp, realSummary.model.fp, realSummary.model.fn, realSummary.model.tn].join(','),
    [realAnalysis.counts.TP, realAnalysis.counts.FP, realAnalysis.counts.FN, realAnalysis.counts.TN].join(','));
  /* 排除项：unknown/invalid_condition/audit_incomplete 单列，不入分母 */
  var realAnalysisAll = R.analyzeCard(realCard, realObs);
  var realSummaryAll = S.summarize(realCard, realAnalysisAll);
  eq('e2e.invalid_condition入排除计数', realSummaryAll.excluded.invalid_condition >= 0, true);
  eq('e2e.排除项不入分母', realSummaryAll.n_classified, realAnalysisAll.counts.TP + realAnalysisAll.counts.FP + realAnalysisAll.counts.FN + realAnalysisAll.counts.TN);
  ok('e2e.卡指纹入汇总', /^[0-9a-f]{16}$/.test(realSummary.inputs_fingerprint.value));
  eq('e2e.指纹带card_hash', realSummary.inputs_fingerprint.card_hash, realCard.card_hash);
  /* 预测判据本身未被改动（0 节第 1 条）：逐行复核 predicted_visible === 门控∧星等 */
  var gateBad = pred12.filter(function (p) {
    return p.predicted_visible !== (p.sin_altitude > 0.01 && p.effective_magnitude <= 5.6);
  }).length;
  eq('gate.predicted_visible判据未走偏', gateBad, 0);

  /* ========== 7. 预注册口径守卫（防后续误改判定带/门禁/schema） ========== */
  eq('guard.TOL', M1.TOL, 2);
  eq('guard.DARK_MIN', M1.DARK_MIN, 20);
  eq('guard.HOUR_TOL', M1.HOUR_TOL, 30);
  eq('guard.SCHEMA_VERSION', R.SCHEMA_VERSION, 'sidera.research.v1');
  /* 2026-12-03 外部锚随 B1-7 第四态同步：排除桶由三态增为 not_looked/unknown/invalid_condition/audit_incomplete。
     本行左侧是写死的锚，不是被测对象自述；改锚经本人批准，仅补键，判定带与阈值未动。 */
  eq('guard.排除三态', Object.keys({ unknown: 1, not_looked: 1, invalid_condition: 1, audit_incomplete: 1 }).sort().join(','),
    Object.keys(realSummaryAll.excluded).sort().join(','));
  /* m1 七项条件门禁仍会拒绝「月亮还在」的读数（新层不得松动判定） */
  ok('guard.m1条件门禁仍在', M1.conditionGaps({ cloud: 'clear', moon: 'some', darkMin: 30, method: 'point', window: 'fist', block: 'none', cardHours: 22, countAt: '2026-11-13T22:10' }).length > 0);
  ok('guard.m1判定带未被放宽', M1.verdict(3, 6, {}).code !== 'confirm');
  /* 零依赖 / 零副作用静态门：新层不许碰 DOM、存储、网络、时钟、随机 */
  var src = fs.readFileSync(path.join(__dirname, '..', 'core', 'stats.js'), 'utf8');
  ['Date.now', 'localStorage', 'document.', 'fetch(', 'eval(', 'Math.random', 'require(', 'setTimeout']
    .forEach(function (forbidden) { ok('hygiene.stats.js无' + forbidden, src.indexOf(forbidden) < 0); });
  ok('hygiene.stats.js挂window.STATS', /root\.STATS\s*=/.test(src));
  ok('hygiene.stats.js是UMD', /typeof module === 'object' && module\.exports/.test(src));

  /* ========== 8. 双内核分叉锁（core/stats.js × _tools/finals_stats.js） ========== */
  var wilsonMax = 0;
  [[1, 3], [0, 10], [7, 7], [5, 10], [29, 50], [30, 30], [13, 29], [1, 999], [500, 1000], [2, 2]].forEach(function (kn) {
    var a = S.wilson(kn[0], kn[1]), b = FS.wilson(kn[0], kn[1]);
    ['lo', 'hi', 'width', 'p'].forEach(function (f) {
      if (Math.abs(a[f] - b[f]) > wilsonMax) wilsonMax = Math.abs(a[f] - b[f]);
    });
  });
  ok('divergence.wilson两内核一致(≤1e-6)，实测差=' + wilsonMax, wilsonMax <= 1e-6);
  var mcnMax = 0, mcnN = 0;
  for (var b2 = 0; b2 <= 14; b2++) {
    for (var c2 = 0; c2 <= 14; c2++) {
      if (!b2 && !c2) continue;
      var pa = S.mcnemarExact(b2, c2).p, pb = FS.mcnemarExact(b2, c2).p;
      mcnN++;
      if (Math.abs(pa - pb) > mcnMax) mcnMax = Math.abs(pa - pb);
    }
  }
  ok('divergence.mcnemar两内核一致(≤1e-6)，' + mcnN + ' 组实测差=' + mcnMax, mcnMax <= 1e-6);
  /* 分叉锁自身的判别力：参照实现须与内核同值（否则「一致」是假的），
     而正态近似（Wald）必须与内核差得远（否则这条锁区分不了精确解与近似解）。 */
  ok('divergence.对照台有牙', Math.abs(wilsonRef(2, 8, S.Z95).lo - S.wilson(2, 8).lo) <= 1e-6 &&
    Math.abs((2 / 8 - 1.959963984540054 * Math.sqrt(0.25 / 8)) - S.wilson(2, 8).lo) > 0.05);

  console.log('PASS=' + pass + ' FAIL=' + fail);
  process.exit(fail ? 1 : 0);
})().catch(function (e) {
  console.error(e);
  console.log('PASS=' + pass + ' FAIL=' + fail + ' (异常中止)');
  process.exit(1);
});
