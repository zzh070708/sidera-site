(function (root, factory) {
  'use strict';
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.RESEARCH = api;
})(typeof window !== 'undefined' ? window : globalThis, function () {
  'use strict';

  var SCHEMA_VERSION = 'sidera.research.v1';
  var PROTOCOL_VERSION = 'M1-star-v1';
  var BORTLE_LIMITS = [null, 7.6, 7.1, 6.6, 6.1, 5.6, 5.1, 4.6, 4.1, 3.5];
  var K = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2
  ];

  function fail(message) { throw new Error(message); }
  function isObj(v) { return !!v && typeof v === 'object' && !Array.isArray(v); }
  function text(v, name) {
    if (typeof v !== 'string' || !v.trim()) fail(name + ' 不能为空');
    return v.trim();
  }
  function oneOf(v, values, name) {
    if (values.indexOf(v) < 0) fail(name + ' 取值无效');
    return v;
  }
  function finite(v, name) {
    if (typeof v !== 'number' || !isFinite(v)) fail(name + ' 必须是有限数值');
    return v;
  }
  function clone(v) { return JSON.parse(JSON.stringify(v)); }
  function deepFreeze(v) {
    if (v && typeof v === 'object' && !Object.isFrozen(v)) {
      Object.freeze(v);
      Object.keys(v).forEach(function (key) { deepFreeze(v[key]); });
    }
    return v;
  }
  function canonical(v) {
    if (v === null || typeof v !== 'object') {
      if (typeof v === 'number' && !isFinite(v)) fail('JSON 中含非有限数值');
      return JSON.stringify(v);
    }
    if (Array.isArray(v)) return '[' + v.map(canonical).join(',') + ']';
    return '{' + Object.keys(v).sort().map(function (key) {
      return JSON.stringify(key) + ':' + canonical(v[key]);
    }).join(',') + '}';
  }
  function stableStringify(v) { return canonical(v); }
  function rotr(x, n) { return (x >>> n) | (x << (32 - n)); }

  function sha256Fallback(value) {
    var bytes = new TextEncoder().encode(value);
    var bitLen = bytes.length * 8;
    var total = Math.ceil((bytes.length + 9) / 64) * 64;
    var data = new Uint8Array(total);
    data.set(bytes);
    data[bytes.length] = 0x80;
    var view = new DataView(data.buffer);
    view.setUint32(total - 8, Math.floor(bitLen / 4294967296));
    view.setUint32(total - 4, bitLen >>> 0);
    var h = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    var w = new Uint32Array(64);
    for (var off = 0; off < total; off += 64) {
      for (var i = 0; i < 16; i++) w[i] = view.getUint32(off + i * 4);
      for (i = 16; i < 64; i++) {
        var s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
        var s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
        w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
      }
      var a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
      for (i = 0; i < 64; i++) {
        var S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
        var ch = (e & f) ^ (~e & g);
        var t1 = (hh + S1 + ch + K[i] + w[i]) >>> 0;
        var S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
        var maj = (a & b) ^ (a & c) ^ (b & c);
        var t2 = (S0 + maj) >>> 0;
        hh = g; g = f; f = e; e = (d + t1) >>> 0;
        d = c; c = b; b = a; a = (t1 + t2) >>> 0;
      }
      h[0] = (h[0] + a) >>> 0; h[1] = (h[1] + b) >>> 0; h[2] = (h[2] + c) >>> 0; h[3] = (h[3] + d) >>> 0;
      h[4] = (h[4] + e) >>> 0; h[5] = (h[5] + f) >>> 0; h[6] = (h[6] + g) >>> 0; h[7] = (h[7] + hh) >>> 0;
    }
    return h.map(function (x) { return x.toString(16).padStart(8, '0'); }).join('');
  }

  async function sha256(value) {
    if (globalThis.crypto && globalThis.crypto.subtle) {
      var digest = await globalThis.crypto.subtle.digest('SHA-256', new TextEncoder().encode(value));
      return Array.from(new Uint8Array(digest)).map(function (b) { return b.toString(16).padStart(2, '0'); }).join('');
    }
    return sha256Fallback(value);
  }

  function offsetMinutes(timezone) {
    text(timezone, 'timezone');
    if (timezone === 'Z') return 0;
    var m = /^([+-])(\d{2}):(\d{2})$/.exec(timezone);
    if (!m || +m[2] > 14 || +m[3] > 59) fail('timezone 必须为 Z 或 ±HH:mm');
    return (m[1] === '-' ? -1 : 1) * (+m[2] * 60 + +m[3]);
  }

  function localToUtc(date, time, timezone) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date || '')) fail('日期必须为 YYYY-MM-DD');
    if (!/^(\d{2}):(\d{2})(?::(\d{2}))?$/.test(time || '')) fail('时间必须为 HH:mm 或 HH:mm:ss');
    var dm = /^(\d{4})-(\d{2})-(\d{2})$/.exec(date);
    var tm = /^(\d{2}):(\d{2})(?::(\d{2}))?$/.exec(time);
    var y = +dm[1], mo = +dm[2], da = +dm[3], ho = +tm[1], mi = +tm[2], se = +(tm[3] || 0);
    if (ho > 23 || mi > 59 || se > 59) fail('时间分量越界');
    var ms = Date.UTC(y, mo - 1, da, ho, mi, se) - offsetMinutes(timezone) * 60000;
    var check = new Date(ms + offsetMinutes(timezone) * 60000);
    if (check.getUTCFullYear() !== y || check.getUTCMonth() !== mo - 1 || check.getUTCDate() !== da ||
        check.getUTCHours() !== ho || check.getUTCMinutes() !== mi || check.getUTCSeconds() !== se) fail('日期不存在');
    return new Date(ms).toISOString();
  }

  function utcDate(iso, timezone) {
    var ms = Date.parse(iso);
    if (!isFinite(ms)) fail('时间戳无效');
    return new Date(ms + offsetMinutes(timezone) * 60000).toISOString().slice(0, 10);
  }

  function timeGapMinutes(predictionAt, observedAt) {
    var a = Date.parse(predictionAt), b = Date.parse(observedAt);
    if (!isFinite(a) || !isFinite(b)) fail('时间戳无效');
    return Math.abs(b - a) / 60000;
  }

  function stableStarId(hygId, catalogVersion) {
    if ((typeof hygId !== 'string' && typeof hygId !== 'number') || hygId === '') fail('hyg_id 无效');
    return text(catalogVersion || 'HYG v4.0', 'catalogVersion') + ':' + hygId;
  }

  function createBatch(input) {
    if (!isObj(input)) fail('batch 必须是对象');
    var targetStarIds = input.target_star_ids;
    if (!Array.isArray(targetStarIds) || !targetStarIds.length) fail('target_star_ids 不能为空');
    targetStarIds.forEach(function (id) { text(id, 'star_id'); });
    if (new Set(targetStarIds).size !== targetStarIds.length) fail('target_star_ids 存在重复');
    if (!Array.isArray(input.sites) || input.sites.length < 2) fail('至少需要两个观测点位');
    var siteIds = input.sites.map(function (s) { return text(s.site_id, 'site_id'); });
    if (new Set(siteIds).size !== siteIds.length) fail('site_id 存在重复');
    if (!/^\d{4}-\d{2}-\d{2}$/.test(input.observation_date || '')) fail('observation_date 无效');
    localToUtc(input.observation_date, '12:00', 'Z');
    offsetMinutes(input.timezone);
    if (!isFinite(Date.parse(input.created_at))) fail('created_at 必须是有效 ISO 时间戳');
    return deepFreeze({
      schema_version: SCHEMA_VERSION,
      protocol_version: text(input.protocol_version || PROTOCOL_VERSION, 'protocol_version'),
      batch_id: text(input.batch_id, 'batch_id'),
      created_at: text(input.created_at, 'created_at'),
      observation_date: input.observation_date,
      timezone: input.timezone,
      catalog_version: text(input.catalog_version, 'catalog_version'),
      catalog_hash: text(input.catalog_hash, 'catalog_hash'),
      model_version: text(input.model_version, 'model_version'),
      model_parameters: deepFreeze(clone(input.model_parameters || {})),
      target_star_ids: Object.freeze(targetStarIds.slice()),
      selection_rule: text(input.selection_rule, 'selection_rule'),
      preregistered_metrics: Object.freeze((input.preregistered_metrics || []).slice()),
      sites: deepFreeze(clone(input.sites)),
      status: oneOf(input.status || 'preregistered', ['preregistered', 'observing', 'closed'], 'status'),
      data_origin: oneOf(input.data_origin || 'real_protocol', ['real_protocol', 'simulated_demo'], 'data_origin')
    });
  }

  function validatePrediction(p) {
    if (!isObj(p)) fail('target prediction 必须是对象');
    finite(p.ra, 'ra'); finite(p.dec, 'dec'); finite(p.altitude, 'altitude'); finite(p.azimuth, 'azimuth');
    finite(p.magnitude, 'magnitude'); finite(p.effective_magnitude, 'effective_magnitude');
    if (typeof p.predicted_visible !== 'boolean') fail('predicted_visible 必须是布尔值');
    return p;
  }

  async function freezeCard(input) {
    if (!isObj(input) || !isObj(input.batch)) fail('冻结卡缺少 batch');
    if (!Array.isArray(input.target_predictions)) fail('target_predictions 必须是数组');
    var batch = input.batch;
    var site = batch.sites.filter(function (s) { return s.site_id === input.site_id; })[0];
    if (!site) fail('site_id 不属于批次');
    var ids = input.target_predictions.map(function (p) { return text(p.star_id, 'star_id'); });
    if (ids.slice().sort().join('|') !== batch.target_star_ids.slice().sort().join('|')) fail('目标星集合与预注册批次不一致');
    input.target_predictions.forEach(validatePrediction);
    if (Math.abs(site.latitude) > 90 || Math.abs(site.longitude) > 180) fail('站点经纬度越界');
    if (!isFinite(Date.parse(input.prediction_at)) || !isFinite(Date.parse(input.generated_at))) fail('时间戳无效');
    if (utcDate(input.prediction_at, batch.timezone) !== batch.observation_date) fail('预测日期与批次观测日期不一致');
    var body = {
      schema_version: SCHEMA_VERSION,
      protocol_version: batch.protocol_version,
      card_id: text(input.card_id, 'card_id'),
      batch_id: batch.batch_id,
      site_id: input.site_id,
      generated_at: text(input.generated_at, 'generated_at'),
      prediction_at: input.prediction_at,
      observation_date: batch.observation_date,
      timezone: batch.timezone,
      latitude: finite(site.latitude, 'latitude'),
      longitude: finite(site.longitude, 'longitude'),
      coordinate_source: oneOf(site.coordinate_source, ['GPS', 'map', 'site'], 'coordinate_source'),
      catalog_version: batch.catalog_version,
      catalog_hash: batch.catalog_hash,
      model_version: batch.model_version,
      model_parameters: clone(batch.model_parameters),
      bortle: site.bortle,
      limiting_magnitude: site.limiting_magnitude,
      target_predictions: clone(input.target_predictions),
      data_origin: batch.data_origin,
      complete_window: input.complete_window === true
    };
    if (!Number.isInteger(body.bortle) || body.bortle < 1 || body.bortle > 9) fail('bortle 无效');
    finite(body.limiting_magnitude, 'limiting_magnitude');
    var hash = await sha256(stableStringify(body));
    return deepFreeze(Object.assign({}, body, { card_hash: hash }));
  }

  async function verifyCard(card) {
    var copy = clone(card);
    var expected = text(copy.card_hash, 'card_hash');
    delete copy.card_hash;
    var actual = await sha256(stableStringify(copy));
    return { valid: actual === expected, expected: expected, actual: actual };
  }

  function makeBlindCard(card) {
    var blind = {
      schema_version: SCHEMA_VERSION,
      card_id: card.card_id,
      batch_id: card.batch_id,
      site_id: card.site_id,
      observation_date: card.observation_date,
      timezone: card.timezone,
      latitude: card.latitude,
      longitude: card.longitude,
      coordinate_source: card.coordinate_source,
      data_origin: card.data_origin,
      targets: card.target_predictions.map(function (p, i) {
        return {
          blind_label: 'S' + String(i + 1).padStart(2, '0'),
          star_id: p.star_id,
          ra: p.ra,
          dec: p.dec,
          altitude: p.altitude,
          azimuth: p.azimuth,
          magnitude: p.magnitude
        };
      })
    };
    assertBlindSafe(blind);
    return deepFreeze(blind);
  }

  function assertBlindSafe(value, path) {
    path = path || '$';
    if (Array.isArray(value)) return value.forEach(function (v, i) { assertBlindSafe(v, path + '[' + i + ']'); });
    if (!isObj(value)) return;
    Object.keys(value).forEach(function (key) {
      if (/predict|visible|limiting|effective|bortle|model_parameter/i.test(key)) fail('盲测文件包含预测字段: ' + path + '.' + key);
      assertBlindSafe(value[key], path + '.' + key);
    });
  }

  function localMinutes(iso, timezone) {
    var shifted = new Date(Date.parse(iso) + offsetMinutes(timezone) * 60000);
    return shifted.getUTCHours() * 60 + shifted.getUTCMinutes();
  }

  function evaluateConditions(card, observation) {
    var reasons = [];
    if (observation.cloud !== 'clear') reasons.push('cloud_not_clear');
    if (observation.moon !== 'none') reasons.push('moon_not_none');
    var dark = observation.dark_adaptation_min;
    if (typeof dark !== 'number' || !isFinite(dark) || dark < 20 || dark > 1440) reasons.push('dark_adaptation_invalid');
    if (['point', 'photo'].indexOf(observation.method) < 0) reasons.push('method_invalid');
    if (!(observation.window === 'fist' || observation.window_confirmed === true)) reasons.push('window_not_confirmed');
    if (!(observation.obstruction === 'none' || observation.obstruction === false)) reasons.push('obstruction_present');
    var gap = NaN, obsDate = null;
    try {
      gap = timeGapMinutes(card.prediction_at, observation.observed_at);
      obsDate = utcDate(observation.observed_at, card.timezone);
    } catch (e) { gap = NaN; }
    if (!isFinite(gap)) reasons.push('observed_at_invalid');
    else {
      if (gap > 30) reasons.push('time_gap_over_30');
      var nextDate = new Date(Date.UTC(+card.observation_date.slice(0, 4), +card.observation_date.slice(5, 7) - 1,
        +card.observation_date.slice(8, 10) + 1)).toISOString().slice(0, 10);
      var dateMismatch = obsDate !== card.observation_date && !(obsDate === nextDate && gap <= 30 &&
        localMinutes(card.prediction_at, card.timezone) >= 1380 && localMinutes(observation.observed_at, card.timezone) <= 30);
      if (dateMismatch) reasons.push('observation_date_mismatch');
    }
    var auditGaps = [];
    var nelm = observation.nelm;
    if (typeof nelm !== 'number' || !isFinite(nelm) || nelm < -2 || nelm > 8) auditGaps.push('nelm_missing_or_invalid');
    if (typeof observation.observer_id !== 'string' || !observation.observer_id.trim()) auditGaps.push('observer_id_missing');
    return {
      conditionValid: reasons.length === 0,
      auditComplete: auditGaps.length === 0,
      validity: reasons.length ? 'invalid_condition' : (auditGaps.length ? 'audit_incomplete' : 'valid'),
      invalid_reasons: reasons,
      audit_gaps: auditGaps,
      time_gap_min: gap
    };
  }

  function validateObservation(card, observation) {
    if (!isObj(observation)) fail('observation 必须是对象');
    text(observation.observation_id, 'observation_id');
    if (observation.card_id !== card.card_id) fail('card_id 不匹配');
    oneOf(observation.state, ['seen', 'not_seen', 'unknown', 'not_looked'], 'state');
    if (!card.target_predictions.some(function (p) { return p.star_id === observation.star_id; })) fail('star_id 不属于预测卡');
    if (typeof observation.observed_at !== 'string' || !isFinite(Date.parse(observation.observed_at))) fail('observed_at 必须是有效 ISO 时间戳');
    var dark = observation.dark_adaptation_min;
    if (typeof dark !== 'number' || !isFinite(dark) || dark < 0 || dark > 1440) fail('dark_adaptation_min 必须是 0–1440 的有限数值');
    if (observation.nelm != null && (typeof observation.nelm !== 'number' || !isFinite(observation.nelm) || observation.nelm < -2 || observation.nelm > 8)) {
      fail('nelm 必须是 -2–8 的有限数值');
    }
    if (observation.observer_id != null && typeof observation.observer_id !== 'string') fail('observer_id 必须是字符串');
    var result = evaluateConditions(card, observation);
    var normalized = Object.assign({}, clone(observation), result);
    delete normalized.validity;
    return normalized;
  }

  function importObservations(existing, incoming) {
    var rows = (existing || []).map(clone);
    var byId = new Map(rows.map(function (r) { return [r.observation_id, r]; }));
    var stats = { imported: 0, duplicates: 0, corrections: 0 };
    (incoming || []).forEach(function (raw) {
      text(raw.observation_id, 'observation_id');
      var old = byId.get(raw.observation_id);
      if (old) {
        if (stableStringify(old) === stableStringify(raw)) { stats.duplicates++; return; }
        fail('observation_id 冲突: ' + raw.observation_id);
      }
      if (raw.correction_of) {
        var parent = byId.get(raw.correction_of);
        if (!parent) fail('更正的原始记录不存在: ' + raw.correction_of);
        if (parent.card_id !== raw.card_id || parent.star_id !== raw.star_id || parent.observer_id !== raw.observer_id) {
          fail('更正记录必须与原记录同 card_id、star_id、observer_id');
        }
        text(raw.correction_reason, 'correction_reason');
        stats.corrections++;
      }
      var row = clone(raw);
      byId.set(row.observation_id, row);
      rows.push(row);
      stats.imported++;
    });
    return { observations: deepFreeze(rows), stats: stats };
  }

  function latestRecords(observations) {
    var byId = new Map(observations.map(function (row) { return [row.observation_id, row]; }));
    function depth(row, seen) {
      seen = seen || new Set();
      if (!row.correction_of) return 0;
      if (seen.has(row.observation_id)) fail('更正链存在循环');
      seen.add(row.observation_id);
      var parent = byId.get(row.correction_of);
      if (!parent) fail('更正链缺少原始记录: ' + row.correction_of);
      return 1 + depth(parent, seen);
    }
    var map = new Map();
    observations.forEach(function (row) {
      var key = row.card_id + '|' + row.observer_id + '|' + row.star_id;
      var old = map.get(key);
      if (!old) { map.set(key, row); return; }
      var d = depth(row), od = depth(old);
      if (d > od || (d === od && Date.parse(row.observed_at) > Date.parse(old.observed_at))) map.set(key, row);
    });
    return Array.from(map.values());
  }

  function ratio(a, b) { return b ? a / b : null; }

  function analyzeCard(card, observations) {
    var rows = latestRecords((observations || []).filter(function (o) { return o.card_id === card.card_id; }));
    var counts = { TP: 0, FP: 0, FN: 0, TN: 0, unknown: 0, not_looked: 0, invalid_condition: 0, audit_incomplete: 0 };
    var details = [];
    card.target_predictions.forEach(function (p) {
      var candidates = rows.filter(function (o) { return o.star_id === p.star_id; });
      candidates.forEach(function (o) {
        var check = evaluateConditions(card, o);
        var cls = 'unknown';
        if (!check.conditionValid) cls = 'invalid_condition';
        else if (!check.auditComplete) cls = 'audit_incomplete';
        else if (o.state === 'unknown') cls = 'unknown';
        else if (o.state === 'not_looked') cls = 'not_looked';
        else if (p.predicted_visible && o.state === 'seen') cls = 'TP';
        else if (p.predicted_visible && o.state === 'not_seen') cls = 'FN';
        else if (!p.predicted_visible && o.state === 'seen') cls = 'FP';
        else cls = 'TN';
        counts[cls]++;
        details.push({
          observation_id: o.observation_id,
          observer_id: o.observer_id,
          star_id: p.star_id,
          predicted_visible: p.predicted_visible,
          observed_state: o.state,
          classification: cls,
          validity: check.validity,
          invalid_reasons: check.invalid_reasons,
          audit_gaps: check.audit_gaps,
          time_gap_min: check.time_gap_min
        });
      });
    });
    var classified = counts.TP + counts.FP + counts.FN + counts.TN;
    var predictedPositive = counts.TP + counts.FP;
    var actualPositive = counts.TP + counts.FN;
    var seenStars = new Set(rows.filter(function (o) {
      var check = evaluateConditions(card, o);
      return check.conditionValid && check.auditComplete && o.state === 'seen';
    }).map(function (o) { return o.star_id; }));
    var seen = seenStars.size;
    var predicted = card.target_predictions.filter(function (p) { return p.predicted_visible; }).length;
    var coverageComplete = card.target_predictions.every(function (p) {
      return rows.some(function (o) {
        var check = evaluateConditions(card, o);
        return o.star_id === p.star_id && check.conditionValid && check.auditComplete &&
               o.state !== 'unknown' && o.state !== 'not_looked';
      });
    });
    var m1 = card.complete_window === true ? {
      protocol: 'M1-window-v1',
      predicted_total: predicted,
      observed_total: seen,
      difference: coverageComplete ? seen - predicted : null,
      coverage_complete: coverageComplete,
      verdict: !coverageComplete ? 'insufficient_data' : (Math.abs(seen - predicted) <= 2 ? 'match' : 'reject')
    } : null;
    return {
      card_id: card.card_id,
      batch_id: card.batch_id,
      site_id: card.site_id,
      observation_date: card.observation_date,
      counts: counts,
      n_classified: classified,
      n_records: details.length,
      accuracy: ratio(counts.TP + counts.TN, classified),
      precision: ratio(counts.TP, predictedPositive),
      recall: ratio(counts.TP, actualPositive),
      target_list_total: { predicted: predicted, observed: seen, note: '目标清单计数，不代表完整10°窗口总数' },
      m1: m1,
      details: details
    };
  }

  function analyzeBatch(cards, observations) {
    var cardResults = (cards || []).map(function (card) { return analyzeCard(card, observations); });
    var totals = { TP: 0, FP: 0, FN: 0, TN: 0, unknown: 0, not_looked: 0, invalid_condition: 0, audit_incomplete: 0 };
    cardResults.forEach(function (r) { Object.keys(totals).forEach(function (k) { totals[k] += r.counts[k]; }); });
    var n = totals.TP + totals.FP + totals.FN + totals.TN;
    return {
      schema_version: SCHEMA_VERSION,
      cards: cardResults,
      totals: totals,
      n_classified: n,
      accuracy: ratio(totals.TP + totals.TN, n),
      precision: ratio(totals.TP, totals.TP + totals.FP),
      recall: ratio(totals.TP, totals.TP + totals.FN),
      sample_boundary: '按观测记录统计；同夜多星/多人不等同于多个独立夜晚'
    };
  }

  function createRetestDraft(card, observations, options) {
    options = options || {};
    var analysis = analyzeCard(card, observations);
    var rows = latestRecords(observations.filter(function (o) { return o.card_id === card.card_id; }));
    var differences = analysis.details.filter(function (d) { return d.classification === 'FP' || d.classification === 'FN'; });
    var invalid = analysis.details.filter(function (d) { return d.classification === 'invalid_condition'; });
    var focus = differences.concat(invalid);
    var evidence = focus.slice(0, 20).map(function (d) {
      var row = rows.filter(function (o) { return o.observation_id === d.observation_id; })[0];
      return { record_id: d.observation_id, star_id: d.star_id, predicted_visible: d.predicted_visible, fields: {
        state: d.observed_state,
        validity: d.validity,
        invalid_reasons: d.invalid_reasons
      } };
    });
    var hypotheses = [];
    if (differences.length) hypotheses.push({
      claim: '目标星预测与观测存在差异，需在有效条件下复测以区分模型误差与观测条件影响。',
      status: '待验证',
      evidence_ids: differences.slice(0, 20).map(function (d) { return d.observation_id; })
    });
    if (invalid.length) hypotheses.push({
      claim: '部分记录未满足预注册条件，应先补齐条件，不将其解释为模型错误。',
      status: '待验证',
      evidence_ids: invalid.slice(0, 20).map(function (d) { return d.observation_id; })
    });
    return {
      schema_version: SCHEMA_VERSION,
      case_id: text(options.case_id || ('RETEST-' + card.card_id), 'case_id'),
      summary: differences.length || invalid.length
        ? '发现 ' + differences.length + ' 条逐星差异和 ' + invalid.length + ' 条条件不足记录。'
        : '当前记录未发现可复核的逐星差异。',
      evidence: evidence,
      validity: invalid.length && !differences.length ? 'invalid_condition' : (analysis.counts.audit_incomplete ? 'audit_incomplete' : 'valid'),
      hypotheses: hypotheses,
      retest_plan: {
        target_star_ids: Array.from(new Set(focus.map(function (d) { return d.star_id; }))),
        site_id: card.site_id,
        time_window: text(options.time_window || '待组织者依据目标星仰角预先确认', 'time_window'),
        change_conditions: invalid.length ? ['补齐暗适应、天气、月亮、定位和计数条件'] : ['保持预注册条件，由独立观察者复测'],
        question_to_test: differences.length ? '相同目标星在有效条件下的预测状态是否与观测一致？' : '补齐条件后原记录能否转为可判定？'
      },
      uncertainties: ['当前建议只基于已有记录，不构成新的模型结论。'],
      requires_human_approval: true,
      generator: 'deterministic_rule_baseline'
    };
  }

  function validateSuggestion(suggestion, context) {
    var errors = [];
    if (!isObj(suggestion)) return { valid: false, errors: ['建议必须是对象'] };
    if (!isObj(context) || !isObj(context.card)) return { valid: false, errors: ['建议上下文缺失'] };
    function requiredString(value, key) {
      if (typeof value !== 'string' || !value.trim()) errors.push(key + ' 缺失');
    }
    function rejectLockedFields(value, path) {
      if (!value || typeof value !== 'object') return;
      Object.keys(value).forEach(function (key) {
        if (key === 'model_parameters' || key === 'm1_threshold') errors.push('AI 不得修改模型参数或 M1 判据: ' + path + '.' + key);
        rejectLockedFields(value[key], path + '.' + key);
      });
    }
    if (suggestion.schema_version !== SCHEMA_VERSION) errors.push('schema_version 无效');
    requiredString(suggestion.case_id, 'case_id');
    requiredString(suggestion.summary, 'summary');
    if (suggestion.requires_human_approval !== true) errors.push('必须要求人工批准');
    if (['valid', 'invalid_condition', 'audit_incomplete'].indexOf(suggestion.validity) < 0) errors.push('validity 无效');
    if (!Array.isArray(suggestion.evidence)) errors.push('evidence 必须是数组');
    if (!Array.isArray(suggestion.hypotheses)) errors.push('hypotheses 必须是数组');
    if (!Array.isArray(suggestion.uncertainties) || !suggestion.uncertainties.length ||
        suggestion.uncertainties.some(function (v) { return typeof v !== 'string' || !v.trim(); })) errors.push('uncertainties 缺失或无效');
    rejectLockedFields(suggestion, '$');
    var records = new Map((context.observations || []).map(function (o) { return [o.observation_id, o]; }));
    var evidenceIds = new Set();
    (suggestion.evidence || []).forEach(function (e, index) {
      if (!isObj(e)) { errors.push('evidence[' + index + '] 必须是对象'); return; }
      requiredString(e.record_id, 'evidence.record_id');
      if (evidenceIds.has(e.record_id)) errors.push('evidence 记录重复: ' + e.record_id);
      evidenceIds.add(e.record_id);
      if (!isObj(e.fields)) errors.push('evidence.fields 必须是对象: ' + e.record_id);
      var row = records.get(e.record_id);
      if (!row) { errors.push('引用记录不存在: ' + e.record_id); return; }
      if (row.card_id !== context.card.card_id) errors.push('引用记录不属于当前卡: ' + e.record_id);
      if (e.star_id !== row.star_id) errors.push('引用 star_id 不匹配: ' + e.record_id);
      if (typeof e.predicted_visible !== 'boolean') errors.push('引用预测状态缺失: ' + e.record_id);
      else {
        var prediction = context.card.target_predictions.filter(function (p) { return p.star_id === row.star_id; })[0];
        if (!prediction || prediction.predicted_visible !== e.predicted_visible) errors.push('引用预测状态不匹配: ' + e.record_id);
      }
      Object.keys(e.fields || {}).forEach(function (field) {
        var actual;
        if (field === 'validity' || field === 'invalid_reasons') {
          var check = evaluateConditions(context.card, row);
          actual = check[field];
        } else actual = row[field];
        if (actual === undefined) errors.push('引用字段不存在: ' + field);
        else if (stableStringify(e.fields[field]) !== stableStringify(actual)) errors.push('引用字段值不匹配: ' + e.record_id + '.' + field);
      });
    });
    (suggestion.hypotheses || []).forEach(function (h, index) {
      if (!isObj(h)) { errors.push('hypotheses[' + index + '] 必须是对象'); return; }
      requiredString(h.claim, 'hypotheses.claim');
      requiredString(h.status, 'hypotheses.status');
      if (!Array.isArray(h.evidence_ids) || !h.evidence_ids.length) errors.push('假设必须引用非空证据: hypotheses[' + index + ']');
      else h.evidence_ids.forEach(function (id) { if (!evidenceIds.has(id)) errors.push('假设引用了不存在的证据: ' + id); });
    });
    if (!isObj(suggestion.retest_plan)) errors.push('retest_plan 缺失');
    else {
      var plan = suggestion.retest_plan;
      if (!Array.isArray(plan.target_star_ids)) errors.push('复测目标星格式无效');
      else {
        if (new Set(plan.target_star_ids).size !== plan.target_star_ids.length) errors.push('复测目标星存在重复');
        if (!plan.target_star_ids.length && (!Array.isArray(suggestion.hypotheses) || suggestion.hypotheses.length)) errors.push('复测目标星为空');
        plan.target_star_ids.forEach(function (id) {
          if (!context.card.target_predictions.some(function (p) { return p.star_id === id })) errors.push('复测 star_id 不存在: ' + id);
        });
      }
      if (plan.site_id !== context.card.site_id) errors.push('复测 site_id 与原卡不一致');
      ['time_window', 'question_to_test'].forEach(function (key) { requiredString(plan[key], key); });
      if (!Array.isArray(plan.change_conditions) || !plan.change_conditions.length ||
          plan.change_conditions.some(function (v) { return typeof v !== 'string' || !v.trim(); })) errors.push('change_conditions 缺失或无效');
    }
    return { valid: errors.length === 0, errors: errors };
  }

  async function runRetestSkill(input) {
    var baseline = createRetestDraft(input.card, input.observations, input.options);
    var context = { card: input.card, observations: input.observations };
    if (typeof input.generate !== 'function') {
      return { status: 'rule_baseline', suggestion: baseline, validation: validateSuggestion(baseline, context), ai_raw_output: null };
    }
    var raw = await input.generate({
      case_id: baseline.case_id,
      card_id: input.card.card_id,
      batch_id: input.card.batch_id,
      site_id: input.card.site_id,
      analysis: analyzeCard(input.card, input.observations),
      baseline: baseline,
      constraints: ['只能引用给定记录和字段', '不得修改模型参数或M1判据', '必须区分事实、假设和待验证内容', 'requires_human_approval 必须为 true']
    });
    var suggestion;
    try { suggestion = typeof raw === 'string' ? JSON.parse(raw) : raw; }
    catch (e) { return { status: 'rejected', suggestion: baseline, validation: { valid: false, errors: ['AI 输出不是合法 JSON'] }, ai_raw_output: String(raw) }; }
    var validation = validateSuggestion(suggestion, context);
    if (validation.valid && suggestion.case_id !== baseline.case_id) {
      validation = { valid: false, errors: ['case_id 与当前基线不一致'] };
    }
    return { status: validation.valid ? 'awaiting_approval' : 'rejected', suggestion: suggestion, validation: validation, ai_raw_output: raw };
  }

  function recordDecision(proposal, decision, existingDecisions) {
    if (!isObj(proposal) || !isObj(proposal.context) || !isObj(proposal.context.card)) fail('审批上下文缺失');
    oneOf(decision.decision, ['accept', 'modify', 'reject'], 'decision');
    text(decision.reviewer_id, 'reviewer_id');
    text(decision.decided_at, 'decided_at');
    if (!isFinite(Date.parse(decision.decided_at))) fail('decided_at 必须是有效 ISO 时间戳');
    if (decision.decision !== 'accept') text(decision.reason, 'reason');
    var originalCheck = validateSuggestion(proposal.suggestion, proposal.context);
    if (!originalCheck.valid) fail('原建议未通过校验: ' + originalCheck.errors.join('; '));
    if (proposal.case_id !== proposal.suggestion.case_id) fail('审批 case_id 与建议不一致');
    if ((existingDecisions || []).some(function (d) { return d.case_id === proposal.case_id; })) fail('该 case_id 已审批，不能重复提交');
    var modified = null, modifiedHash = null;
    if (decision.decision === 'modify') {
      modified = decision.modified_suggestion;
      var check = validateSuggestion(modified, proposal.context);
      if (!check.valid) fail('修改后的建议未通过校验: ' + check.errors.join('; '));
      if (modified.case_id !== proposal.case_id) fail('修改后的建议 case_id 不一致');
      modifiedHash = sha256Fallback(stableStringify(modified));
    } else if (decision.modified_suggestion != null) fail('只有 modify 决策可携带 modified_suggestion');
    var saved = {
      schema_version: SCHEMA_VERSION,
      case_id: proposal.case_id,
      card_id: proposal.context.card.card_id,
      card_hash: proposal.context.card.card_hash,
      suggestion_hash: sha256Fallback(stableStringify(proposal.suggestion)),
      modified_suggestion_hash: modifiedHash,
      decision: decision.decision,
      reviewer_id: decision.reviewer_id.trim(),
      decided_at: decision.decided_at,
      reason: (decision.reason || '').trim(),
      modified_suggestion: modified ? clone(modified) : null
    };
    return deepFreeze(saved);
  }

  function csvCell(value) {
    if (value == null) return '';
    var s = typeof value === 'object' ? stableStringify(value) : String(value);
    if (/^[=+\-@]/.test(s)) s = "'" + s;
    return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }

  function toCsv(rows, columns) {
    if (!Array.isArray(rows)) fail('rows 必须是数组');
    if (!Array.isArray(columns) || !columns.length) fail('columns 不能为空');
    var lines = [columns.map(csvCell).join(',')];
    rows.forEach(function (row) { lines.push(columns.map(function (key) { return csvCell(row[key]); }).join(',')); });
    return lines.join('\r\n');
  }

  function fromCsv(source) {
    var rows = [], row = [], cell = '', quoted = false;
    for (var i = 0; i < source.length; i++) {
      var ch = source[i];
      if (ch === '"') {
        if (quoted && source[i + 1] === '"') { cell += '"'; i++; }
        else quoted = !quoted;
      } else if (ch === ',' && !quoted) { row.push(cell); cell = ''; }
      else if ((ch === '\n' || ch === '\r') && !quoted) {
        if (ch === '\r' && source[i + 1] === '\n') i++;
        row.push(cell); rows.push(row); row = []; cell = '';
      } else cell += ch;
    }
    if (quoted) fail('CSV 引号未闭合');
    if (cell || row.length) { row.push(cell); rows.push(row); }
    if (!rows.length) return [];
    var headers = rows.shift();
    return rows.filter(function (r) { return r.some(function (v) { return v !== ''; }); }).map(function (r) {
      var out = {};
      headers.forEach(function (h, idx) { out[h] = r[idx] == null ? '' : r[idx]; });
      return out;
    });
  }

  return {
    SCHEMA_VERSION: SCHEMA_VERSION,
    PROTOCOL_VERSION: PROTOCOL_VERSION,
    BORTLE_LIMITS: BORTLE_LIMITS,
    stableStringify: stableStringify,
    sha256: sha256,
    sha256Fallback: sha256Fallback,
    localToUtc: localToUtc,
    utcDate: utcDate,
    timeGapMinutes: timeGapMinutes,
    stableStarId: stableStarId,
    createBatch: createBatch,
    freezeCard: freezeCard,
    verifyCard: verifyCard,
    makeBlindCard: makeBlindCard,
    assertBlindSafe: assertBlindSafe,
    evaluateConditions: evaluateConditions,
    validateObservation: validateObservation,
    importObservations: importObservations,
    analyzeCard: analyzeCard,
    analyzeBatch: analyzeBatch,
    createRetestDraft: createRetestDraft,
    validateSuggestion: validateSuggestion,
    runRetestSkill: runRetestSkill,
    recordDecision: recordDecision,
    toCsv: toCsv,
    fromCsv: fromCsv
  };
});
