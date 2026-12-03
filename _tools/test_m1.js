/* M1 判定内核单测：纯函数、确定性、无 DOM。node test_m1.js
   v2：闸门只管「可比性」（云/月/暗适应/方法/窗口/遮挡/计数时刻），
   地点与经纬度属复核字段（auditGaps）——缺了要标出来，但不改判定。
   判定带 TOL 属赛前预注册，此处只断言它没被人顺手改动。 */
'use strict';
globalThis.self = globalThis;
var M1 = require('../core/m1.js');
var assert = require('assert');
var pass = 0, fail = 0;
function eq(name, got, want) {
  var ok = false;
  try { assert.deepStrictEqual(got, want); ok = true; } catch (e) {}
  if (ok) { pass++; }
  else { fail++; console.log('FAIL ' + name + ' got=' + JSON.stringify(got) + ' want=' + JSON.stringify(want)); }
}
function has(name, gaps, sub) {
  var arr = gaps || [];
  for (var i = 0; i < arr.length; i++) if (arr[i].indexOf(sub) >= 0) { pass++; return; }
  fail++; console.log('FAIL ' + name + ' 缺一条含「' + sub + '」的缺口，实得=' + JSON.stringify(arr));
}
function lacks(name, gaps, sub) {
  var arr = gaps || [];
  for (var i = 0; i < arr.length; i++) if (arr[i].indexOf(sub) >= 0) {
    fail++; console.log('FAIL ' + name + ' 多出「' + sub + '」，实得=' + JSON.stringify(arr)); return;
  }
  pass++;
}

/* ---------- 预注册常量：改一个数字就等于改协议，这里钉死 ---------- */
eq('TOL', M1.TOL, 2);
eq('DARK_MIN', M1.DARK_MIN, 20);
eq('HOUR_TOL', M1.HOUR_TOL, 30);

/* ---------- 时钟串解析（本地墙上钟点，不做时区换算） ---------- */
eq('minutesOfDay.ok', M1.minutesOfDay('2026-11-13T22:05'), 22 * 60 + 5);
eq('minutesOfDay.mid', M1.minutesOfDay('2026-11-14T00:00'), 0);
eq('minutesOfDay.badHour', M1.minutesOfDay('2026-11-13T24:00'), NaN);
eq('minutesOfDay.noMin', M1.minutesOfDay('2026-11-13T22'), NaN);
eq('minutesOfDay.empty', M1.minutesOfDay(''), NaN);
eq('minutesOfDay.null', M1.minutesOfDay(null), NaN);

/* ---------- 计数时刻与卡面钟点的差 ---------- */
eq('hourGap.same', M1.hourGapMin(22, '2026-11-13T22:00'), 0);
eq('hourGap.20', M1.hourGapMin(22, '2026-11-13T22:20'), 20);
eq('hourGap.40', M1.hourGapMin(22, '2026-11-13T21:20'), 40);
eq('hourGap.night', M1.hourGapMin(23.75, '2026-11-14T00:10'), 25);   /* 跨 0 点取短弧 */
eq('hourGap.dec', M1.hourGapMin(22.5, '2026-11-13T22:35'), 5);
eq('hourGap.noCountAt', M1.hourGapMin(22, ''), NaN);
eq('hourGap.noCard', M1.hourGapMin(null, '2026-11-13T22:00'), NaN);
eq('hourGap.crossMidnightDate', M1.hourGapMin(23.75, '2026-11-14T00:10', '2026-11-13'), 25);

/* ---------- 合格条件：一条缺口都不该有 ---------- */
var OK = {
  cloud: 'clear', moon: 'none', darkMin: 25, method: 'point', window: 'fist', block: 'none',
  cardHours: 22, countAt: '2026-11-13T22:10', observation_date: '2026-11-13',
  place: '北京市朝阳区××小区楼下', lat: '39.9042', lon: '116.4074', coordSrc: 'gps', nelm: '5.5'
};
eq('OK.gaps', M1.conditionGaps(OK), []);
eq('hourGap.invalidCalendar', M1.hourGapMin(22, '2026-02-31T22:00'), NaN);
eq('hourGap.invalidLeapDay', M1.hourGapMin(22, '2026-02-29T22:00'), NaN);
eq('hourGap.validLeapDay', M1.hourGapMin(22, '2028-02-29T22:00'), 0);
eq('hourGap.invalidObservationDate', M1.hourGapMin(22, '2026-11-13T22:00', '2026-02-31'), NaN);
eq('hourGap.trailingJunk', M1.hourGapMin(22, '2026-11-13T22:00junk'), NaN);
has('gate.invalidCalendar', M1.conditionGaps(mut({ countAt: '2026-02-31T22:00' })), '计数日期');
has('gate.invalidCalendarNoDate', M1.conditionGaps(mut({ countAt: '2026-02-31T22:00', observation_date: '' })), '实际计数时刻');
has('gate.invalidObservationDate', M1.conditionGaps(mut({ observation_date: '2026-02-31' })), '计数日期');

eq('OK.valid', M1.conditionsValid(OK), true);
eq('OK.audit', M1.auditGaps(OK), []);
/* 字符串形态的 datetime-local 值也认（真实表单给的就是串） */
var OK2 = JSON.parse(JSON.stringify(OK)); OK2.darkMin = '25'; OK2.cardHours = '22';
eq('OK2.valid', M1.conditionsValid(OK2), true);

/* ---------- 可比性闸门：每条都得单独抓到 ---------- */
function mut(ch) { var c = JSON.parse(JSON.stringify(OK)); for (var k in ch) c[k] = ch[k]; return c; }
eq('hourGap.nextDaySameClock', M1.hourGapMin(22, '2026-11-14T22:00', '2026-11-13'), NaN);
has('gate.nextDaySameClock', M1.conditionGaps(mut({ observation_date: '2026-11-13', countAt: '2026-11-14T22:00' })), '计数日期');
has('gate.cloud', M1.conditionGaps(mut({ cloud: 'few' })), '云量');
has('gate.moon', M1.conditionGaps(mut({ moon: 'some' })), '月亮');
has('gate.darkLow', M1.conditionGaps(mut({ darkMin: 8 })), '暗适应只有 8 分钟');
has('gate.darkEmpty', M1.conditionGaps(mut({ darkMin: '' })), '没填暗适应');
has('gate.methodSweep', M1.conditionGaps(mut({ method: 'sweep' })), '计数方法');
has('gate.methodEmpty', M1.conditionGaps(mut({ method: '' })), '计数方法');
has('gate.windowWide', M1.conditionGaps(mut({ window: 'wide' })), '一拳宽');
has('gate.blockBuilt', M1.conditionGaps(mut({ block: 'built' })), '遮挡');
has('gate.hourMissing', M1.conditionGaps(mut({ countAt: '' })), '没填实际计数时刻');
has('gate.hourFar', M1.conditionGaps(mut({ countAt: '2026-11-13T23:10' })), '相差 70 分钟');
lacks('gate.hourOk', M1.conditionGaps(mut({ countAt: '2026-11-13T22:25' })), '计数时刻');
/* 边界：恰好 30 分钟算达标，31 分钟不达标 */
lacks('gate.hourEdge30', M1.conditionGaps(mut({ countAt: '2026-11-13T22:30' })), '计数时刻');
has('gate.hourEdge31', M1.conditionGaps(mut({ countAt: '2026-11-13T22:31' })), '相差 31 分钟');
/* 观测日期留空 → 日期核对被短路，次夜同一钟点能蒙过闸门。缺日期即判不可比。 */
has('gate.noObsDate', M1.conditionGaps(mut({ observation_date: '' })), '没填观测日期');
eq('api.noObsDateVerdict', M1.verdict(3, 3, mut({ observation_date: '' })).code, 'invalid_cond');
/* 边界：暗适应恰好 20 分钟算达标 */
lacks('gate.darkEdge20', M1.conditionGaps(mut({ darkMin: 20 })), '暗适应');
/* 复核字段不得混进闸门 */
['place', 'lat', 'lon', 'coordSrc', 'nelm'].forEach(function (k) {
  lacks('gate.notAudit.' + k, M1.conditionGaps(mut((function () { var o = {}; o[k] = ''; return o; })())), k);
});
eq('valid.cloudOnlyBad', M1.conditionsValid(mut({ cloud: 'overcast' })), false);
eq('valid.auditEmptyStillOk', M1.conditionsValid(mut({ place: '', lat: '', lon: '', coordSrc: '', nelm: '' })), true);
eq('gaps.null', M1.conditionGaps(null).length, 7);
eq('valid.null', M1.conditionsValid(null), false);

/* ---------- 复核字段：缺了要标出来，但不改判定 ---------- */
has('audit.place', M1.auditGaps(mut({ place: '   ' })), '具体地点未填');
has('audit.lat', M1.auditGaps(mut({ lat: '' })), '经纬度');
has('audit.latOut', M1.auditGaps(mut({ lat: '91' })), '经纬度未填或不合法');
has('audit.lonOut', M1.auditGaps(mut({ lon: '181' })), '经纬度未填或不合法');
has('audit.srcSite', M1.auditGaps(mut({ coordSrc: 'site' })), '不是观测点');
has('audit.srcEmpty', M1.auditGaps(mut({ coordSrc: '' })), '坐标来源未注明');
has('audit.nelmCopy', M1.auditGaps(mut({ nelm: '' })), 'NELM');
has('audit.nelmOut', M1.auditGaps(mut({ nelm: '9' })), 'NELM');
lacks('audit.photoMethod', M1.auditGaps(mut({ method: 'photo' })), '计数方法');

/* ---------- 判定：confirm / falsify / invalid_cond / invalid ---------- */
function codeOf(name, p, a, cond, wantCode, wantDiff) {
  var v = M1.verdict(p, a, cond);
  eq(name + '.code', v.code, wantCode);
  eq(name + '.diff', v.diff, wantDiff);
  return v;
}
/* 吻合（含边界 ±2）——必须是达标条件 */
codeOf('confirm.exact', 6, 6, OK, 'confirm', 0);
codeOf('confirm.upper', 6, 8, OK, 'confirm', 2);
codeOf('confirm.lower', 6, 4, OK, 'confirm', -2);
/* 推翻（条件达标，差 > 2） */
codeOf('falsify.more', 6, 9, OK, 'falsify', 3);
codeOf('falsify.less', 6, 2, OK, 'falsify', -4);
/* 数值吻合但条件不达标 → 只作参考，既不佐证也不推翻（这是 v2 的核心断言） */
var vMoon = codeOf('cond.moon.match', 6, 6, mut({ moon: 'some' }), 'invalid_cond', 0);
has('cond.moon.reason', vMoon.gaps, '月亮');
var vSweep = codeOf('cond.sweep', 6, 6, mut({ method: 'sweep' }), 'invalid_cond', 0);
lacks('cond.sweep.stillConfirm', vSweep.gaps, '吻合');
var vFew = codeOf('cond.fewcloud', 6, 9, mut({ cloud: 'few' }), 'invalid_cond', 3);
eq('cond.fewcloud.gaps1', vFew.gaps.length, 1);
var vNoCond = codeOf('cond.null', 6, 6, null, 'invalid_cond', 0);
eq('cond.null.gapsAll', vNoCond.gaps.length, 7);   /* 云/月/暗适应/方法/窗口/遮挡/计数时刻，共 7 道闸门 */
/* 复核字段缺 → 判定不受影响 */
codeOf('cond.auditOnly', 6, 6, mut({ place: '', lat: '', lon: '', coordSrc: '', nelm: '' }), 'confirm', 0);
/* 非法输入 */
var vNan = codeOf('invalid.nan', 6, NaN, OK, 'invalid', null);
eq('invalid.nan.gaps', vNan.gaps, []);
codeOf('invalid.neg', 6, -1, OK, 'invalid', null);
codeOf('invalid.frac', 6, 6.5, OK, 'invalid', null);
codeOf('invalid.nopred', null, 6, OK, 'invalid', null);
codeOf('invalid.string', 6, '6', OK, 'invalid', null);
/* invalid 文案里不许出现「吻合」，否则读的人会以为判过了 */
(function () {
  var v = M1.verdict(6, 6, OK);
  eq('confirm.text.hasBand', v.text.indexOf('相差 0 颗（≤2）') >= 0, true);
  var b = M1.verdict(6, NaN, OK);
  eq('invalid.text.clean', b.text.indexOf('吻合') < 0, true);
})();

/* ---------- 谓词与取值域 ---------- */
eq('isCount.zero', M1.isCount(0), true);
eq('isCount.int', M1.isCount(6), true);
eq('isCount.neg', M1.isCount(-1), false);
eq('isCount.frac', M1.isCount(6.5), false);
eq('isCount.nan', M1.isCount(NaN), false);
eq('isCount.str', M1.isCount('6'), false);
eq('isCount.inf', M1.isCount(Infinity), false);

/* ---------- 第一次实地读数的回放：口头约数 + 有月 + 无暗适应记录 → 必须作废 ---------- */
(function () {
  var first = { cloud: 'clear', moon: 'some' };   /* 旧表单只填得出这两项 */
  var v = M1.verdict(3, 5, first);
  eq('first.code', v.code, 'invalid_cond');
  eq('first.diff', v.diff, 2);
  has('first.moon', v.gaps, '月亮');
  has('first.dark', v.gaps, '暗适应');
  has('first.method', v.gaps, '计数方法');
  has('first.window', v.gaps, '一拳宽');
  has('first.hour', v.gaps, '实际计数时刻');
})();

/* ---------- parsePlace：把观测者手打的经纬度收进内核（v20261114a） ---------- */
(function () {
  var GOOD = ['41.10, 121.10', '41.1042, 121.1069', '41.10N 121.10E', 'N 41.10 E 121.10',
              '41.10°N，121.10°E', '北纬41.10 东经121.10', '锦州 41.1 121.1', '121.10E, 41.10N'];
  GOOD.forEach(function (raw) {
    var r = M1.parsePlace(raw);
    eq('parsePlace.ok.' + raw, r.ok, true);
    if (raw.indexOf('1042') < 0 && raw.indexOf('1069') < 0 && raw.indexOf('41.1 ') < 0) {
      eq('parsePlace.lat.' + raw, Math.round(r.lat * 1000) / 1000, 41.1);
      eq('parsePlace.lon.' + raw, Math.round(r.lon * 1000) / 1000, 121.1);
    }
  });
  /* 抄自地图的高德坐标：纬度在前、经度在后，小数位给足 */
  var jj = M1.parsePlace('41.1042, 121.1069');
  eq('parsePlace.锦州.lat', jj.lat, 41.1042);
  eq('parsePlace.锦州.lon', jj.lon, 121.1069);
  eq('parsePlace.label', jj.label, '41.10°N 121.11°E');
  /* 只给了纬度标记、经度靠默认位序 */
  var half = M1.parsePlace('北纬 41.10, 121.10');
  eq('parsePlace.半标记.ok', half.ok, true);
  eq('parsePlace.半标记.lat', half.lat, 41.1);
  eq('parsePlace.半标记.lon', half.lon, 121.1);

  var BAD = ['', '41.10', '41.10, 121.10, 300', '41.10.5, 121', 'abc', '纬度, 经度',
             '91, 121', '41.10, 181', '0, 0', '-5, 121', '54.1, 121', '41.1, 136.1'];
  BAD.forEach(function (raw) { eq('parsePlace.reject.' + raw, M1.parsePlace(raw).ok, false); });

  /* 中国陆域边界取闭区间：内核按北京时间算，边界内的点要能用 */
  eq('parsePlace.边界.北', M1.parsePlace('54, 121').ok, true);
  eq('parsePlace.边界.西', M1.parsePlace('41, 73').ok, true);
  eq('parsePlace.边界.东', M1.parsePlace('41, 136').ok, true);

  /* 南纬/西经标记会把数翻成负号，随即被中国范围拒收——拒收理由必须是「范围」而不是「没认出来」 */
  var sh = M1.parsePlace('41.10S 121.10E');
  eq('parsePlace.南纬.reject', sh.ok, false);
  has('parsePlace.南纬.msg', [sh.msg], '中国范围');
})();

console.log('PASS=' + pass + ' FAIL=' + fail);
process.exit(fail ? 1 : 0);
