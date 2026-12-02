(function (root, factory) {
  'use strict';
  var api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.FINALS_STATS = api;
})(typeof window !== 'undefined' ? window : globalThis, function () {
  'use strict';

  var Z95 = 1.959963984540054;

  function fail(message) { throw new Error(message); }
  function num(v, name) {
    if (typeof v !== 'number' || !isFinite(v)) fail(name + ' 必须是有限数值，收到 ' + String(v));
    return v;
  }
  function int(v, name, min) {
    num(v, name);
    if (Math.floor(v) !== v) fail(name + ' 必须是整数，收到 ' + String(v));
    if (min !== undefined && v < min) fail(name + ' 不得小于 ' + min);
    return v;
  }
  function round(v, digits) {
    var f = Math.pow(10, digits === undefined ? 6 : digits);
    return Math.round(v * f) / f;
  }

  /** 比例的 Wilson 得分区间：小样本下不像正态近似那样能越出 [0,1]。 */
  function wilson(successes, n, z) {
    int(successes, 'successes', 0);
    int(n, 'n', 0);
    z = z === undefined ? Z95 : num(z, 'z');
    if (n === 0) return { n: 0, p: null, lo: null, hi: null, width: null, note: '分母为 0，不给区间' };
    if (successes > n) fail('successes 不得大于 n');
    var p = successes / n;
    var z2 = z * z;
    var denom = 1 + z2 / n;
    var center = (p + z2 / (2 * n)) / denom;
    var half = z * Math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denom;
    var lo = Math.max(0, center - half);
    var hi = Math.min(1, center + half);
    return { n: n, successes: successes, p: round(p), lo: round(lo), hi: round(hi), width: round(hi - lo) };
  }

  /** 让区间宽度不超过 targetWidth 所需的最小样本量（按最保守的 p=0.5 估）。 */
  function minNForWidth(targetWidth, z) {
    num(targetWidth, 'targetWidth');
    if (targetWidth <= 0 || targetWidth > 1) fail('targetWidth 必须在 (0,1]');
    z = z === undefined ? Z95 : num(z, 'z');
    for (var n = 1; n <= 100000; n++) {
      if (wilson(Math.round(n * 0.5), n, z).width <= targetWidth) return n;
    }
    return null;
  }

  function binomCoef(n, k) {
    var r = 1;
    var kk = k < n - k ? k : n - k;
    for (var i = 1; i <= kk; i++) r = r * (n - kk + i) / i;
    return r;
  }

  /** 二项分布两点概率比，用累乘避免大 n 下阶乘溢出。 */
  function binomPmf(n, k, p) {
    int(n, 'n', 0);
    int(k, 'k', 0);
    num(p, 'p');
    if (k > n) fail('k 不得大于 n');
    if (p <= 0) return k === 0 ? 1 : 0;
    if (p >= 1) return k === n ? 1 : 0;
    var coef = binomCoef(n, k);
    return coef * Math.pow(p, k) * Math.pow(1 - p, n - k);
  }

  /**
   * McNemar 精确检验：配对二分类（同一批目标星、两种条件/两个夜晚）的唯一正确口径。
   * 只用不一致对 b、c；H0 下 b 与 c 各半，故为 binom(b+c, 0.5) 的双侧精确检验。
   */
  function mcnemarExact(b, c) {
    int(b, 'b', 0);
    int(c, 'c', 0);
    var n = b + c;
    if (n === 0) return { b: b, c: c, n_discordant: 0, p: 1, reject_05: false, note: '无不一致对，检验无从谈起' };
    var pk = binomPmf(n, Math.min(b, c), 0.5);
    var sum = 0;
    for (var k = 0; k <= n; k++) {
      var pk2 = binomPmf(n, k, 0.5);
      if (pk2 <= pk * (1 + 1e-9)) sum += pk2;
    }
    var p = Math.min(1, 2 * Math.min(sum, binomTailLE(n, Math.min(b, c))));
    return { b: b, c: c, n_discordant: n, p: round(p), reject_05: p <= 0.05 };
  }

  function binomTailLE(n, k) {
    var sum = 0;
    for (var i = 0; i <= k; i++) sum += binomPmf(n, i, 0.5);
    return sum;
  }

  function meanStd(values) {
    if (!Array.isArray(values) || values.length === 0) fail('values 必须是非空数组');
    var n = values.length, s = 0;
    values.forEach(function (v) { s += num(v, 'values[]'); });
    var mean = s / n;
    if (n < 2) return { n: n, mean: round(mean), sd: null };
    var ss = 0;
    values.forEach(function (v) { var d = v - mean; ss += d * d; });
    return { n: n, mean: round(mean), sd: round(Math.sqrt(ss / (n - 1))) };
  }

  /** 均值的正态近似区间；n<30 时在 note 里明说不宜当作严格置信区间用。 */
  function meanCi(values, z) {
    var ms = meanStd(values);
    z = z === undefined ? Z95 : num(z, 'z');
    if (ms.n < 2) return { n: ms.n, mean: ms.mean, lo: null, hi: null, note: 'n<2 不给区间' };
    var se = ms.sd / Math.sqrt(ms.n);
    return { n: ms.n, mean: ms.mean, sd: ms.sd, se: round(se), lo: round(ms.mean - z * se), hi: round(ms.mean + z * se),
             small_sample: ms.n < 30, note: ms.n < 30 ? 'n<30，正态近似偏乐观，只作量级参考' : '' };
  }

  function quantile(values, q) {
    if (!Array.isArray(values) || values.length === 0) fail('values 必须是非空数组');
    num(q, 'q');
    if (q < 0 || q > 1) fail('q 必须在 [0,1]');
    var a = values.slice().sort(function (x, y) { return x - y; });
    var pos = (a.length - 1) * q;
    var lo = Math.floor(pos), hi = Math.ceil(pos);
    var v = lo === hi ? a[lo] : a[lo] + (a[hi] - a[lo]) * (pos - lo);
    return { q: q, value: round(v), min: round(a[0]), max: round(a[a.length - 1]) };
  }

  /**
   * 稳健性分级：|limit − m_eff| 是这颗星判定离翻转还有多少星等余量。
   * 余量小于给定误差预算的星，判读会随 NELM 测量误差翻转，必须单独列出而不是混进准确率。
   */
  function classifyMargins(rows, errorBudget) {
    int(errorBudget * 100, 'errorBudget×100', 0);
    if (!Array.isArray(rows)) fail('rows 必须是数组');
    var out = { robust: 0, fragile: 0, total: 0, fragile_star_ids: [] };
    rows.forEach(function (r) {
      var m = Math.abs(num(r.margin, 'margin'));
      out.total++;
      if (m < errorBudget) { out.fragile++; out.fragile_star_ids.push(r.star_id); }
      else out.robust++;
    });
    return out;
  }

  /** 把 research.js analyzeCard/analyzeBatch 的计数字段直接换成带区间的指标。 */
  function metricsWithCi(counts, z) {
    var tp = int(counts.TP, 'TP', 0), fp = int(counts.FP, 'FP', 0);
    var fn = int(counts.FN, 'FN', 0), tn = int(counts.TN, 'TN', 0);
    var n = tp + fp + fn + tn;
    return {
      n_classified: n,
      excluded: { unknown: int(counts.unknown, 'unknown', 0),
                  invalid_condition: int(counts.invalid_condition, 'invalid_condition', 0),
                  audit_incomplete: int(counts.audit_incomplete, 'audit_incomplete', 0) },
      accuracy: wilson(tp + tn, n, z),
      precision: wilson(tp, tp + fp, z),
      recall: wilson(tp, tp + fn, z),
      note: '区间分母只含 TP/FP/FN/TN；unknown、条件不足、复核缺项单列，不混进分母'
    };
  }

  return {
    Z95: Z95,
    wilson: wilson,
    minNForWidth: minNForWidth,
    binomPmf: binomPmf,
    mcnemarExact: mcnemarExact,
    meanStd: meanStd,
    meanCi: meanCi,
    quantile: quantile,
    classifyMargins: classifyMargins,
    metricsWithCi: metricsWithCi
  };
});
