/* CR-20261202-01 / T3 二阶门禁：证明 verify_citation_ui.js 真的会红（判别力体检）。
   立场：绿灯本身不是证据——恒绿的门禁比没有门禁更坏。因此这里往 research-ui.js 里
   逐条注入「页面说谎」的最小变体，要求对应的断言必须报红，注入后立刻按字节还原。
   五个用例（每个只绑一条断言，红了要能说出是哪条）：
     P1 阈值从 6 字松成 5 字      → negctl.仅 5 字前缀不算合规引用
     P2 无缺项也照抄「标记 invalid_citation」判词 → negctl.无缺项时不判 invalid_citation
     P3 无缺项时提示词仍要求「至少引用一条」      → negctl.无缺项时提示词不再要求「至少引用一条」
     P4 台账偷偷放行不合规建议（判词与台账分叉）  → export.台账决策与引用事实同源
     P5 台账写进 state（落 localStorage）        → storage.localStorage 不含建议台账
   另有对照： pristine 原文件必须整支绿（否则是夹具/环境坏，不是注入有效）。
   安全：每次注入前断言锚点唯一命中；无论成败都在 finally 里按原字节还原并复核；
        注入跑的留痕写到临时 OUT，绝不覆盖基准留痕；体检日志另存为带时刻的新文件（append-only）。
        常驻链（_tools/js_suite_gate.py）会传 OUT=临时目录，此时对照留痕也不落 01_留痕，
        免得每次重跑把「回执点名的那份基准证据」盖成新内容。
   退出码：任一用例 BLIND（该红没红）或原文件对照不绿 → 1。 */
'use strict';
var cp = require('child_process');
var fs = require('fs');
var os = require('os');
var path = require('path');

var ROOT = path.dirname(__dirname);
var TARGET = path.join(ROOT, 'research-ui.js');
var GATE = path.join(ROOT, '_tools', 'verify_citation_ui.js');
var BASE_OUT = process.env.OUT || path.join(ROOT, '..', '2_全部材料_可编辑原件', '01_留痕', '环节5_结果验证');
var TAG = process.env.TAG || '20261202';
var NODE = process.execPath;

var CASES = [
  { id: 'P1', name: '引用阈值 6 字松成 5 字', expect: 'negctl.仅 5 字前缀不算合规引用',
    from: 'var CITED_MIN_CHARS = 6;', to: 'var CITED_MIN_CHARS = 5;' },
  { id: 'P2', name: '无缺项仍打 invalid_citation 判词', expect: 'negctl.无缺项时不判 invalid_citation',
    from: "        : gaps.length ? '未命中任何原因原文（建议文本中找不到 ≥ '",
    to: "        : true ? '未命中任何原因原文（建议文本中找不到 ≥ '" },
  { id: 'P3', name: '无缺项时提示词仍硬性要求引用', expect: 'negctl.无缺项时提示词不再要求「至少引用一条」',
    from: "    lines.push('', gaps.length\n      ? '硬性要求：建议文本中必须原样引用",
    to: "    lines.push('', true\n      ? '硬性要求：建议文本中必须原样引用" },
  { id: 'P4', name: '判词标红但台账偷偷放行', expect: 'export.台账决策与引用事实同源',
    from: "rec = recordSuggestion(gaps, cited, 'invalid_citation', 'citation_gap_absent');",
    to: "rec = recordSuggestion(gaps, cited, 'pending', 'citation_gap_absent');" },
  { id: 'P5', name: '建议台账落进 localStorage', expect: 'storage.localStorage 不含建议台账',
    from: "  function persist() { localStorage.setItem(STORAGE_KEY, JSON.stringify(state)); }",
    to: "  function persist() { state.suggestion_audit = auditLog; localStorage.setItem(STORAGE_KEY, JSON.stringify(state)); }" }
];

var orig = fs.readFileSync(TARGET);
var lines = [];
var blind = 0;

function log(s) { lines.push(s); console.log(s); }

function runGate(outDir) {
  var r = cp.spawnSync(NODE, [GATE], {
    cwd: ROOT, encoding: 'utf8', maxBuffer: 32 * 1024 * 1024,
    env: Object.assign({}, process.env, { ELECTRON_RUN_AS_NODE: '1', OUT: outDir })
  });
  /* 逐条断言只写进探针日志（stdout 仅有 PASS=n FAIL=m 汇总），要按名字定位必须读日志。 */
  var log = '';
  try { log = fs.readFileSync(path.join(outDir, TAG + '_板块5引用校验_探针日志.txt'), 'utf8'); }
  catch (e) { log = ''; }
  return { code: r.status, out: String(r.stdout || '') + String(r.stderr || ''), detail: log };
}
function failedNames(res) {
  /* 断言名里本身带空格（如「negctl.仅 5 字前缀不算合规引用」），只能整行剥掉前缀后比对，
     按空格切词会把名字截断成「negctl.仅」，从而把有判别力的门禁误报成 BLIND。 */
  return res.detail.split('\n').filter(function (l) { return l.indexOf('FAIL ') === 0; })
    .map(function (l) { return l.slice(5); });
}

/* 只在「未还原」的窗口内执行；任何异常都必须走到还原。 */
function withInjection(c, fn) {
  var src = orig.toString('utf8');
  var n = src.split(c.from).length - 1;
  if (n !== 1) throw new Error(c.id + ' 锚点命中 ' + n + ' 次（须唯一），拒绝注入');
  fs.writeFileSync(TARGET, src.replace(c.from, c.to));
  try { return fn(); }
  finally {
    fs.writeFileSync(TARGET, orig);
    if (!fs.readFileSync(TARGET).equals(orig)) throw new Error(c.id + ' 还原后字节不一致，立即人工介入');
  }
}

function main() {
  /* 对照：原文件必须先跑绿，否则「注入报红」证明的是环境，不是判据。 */
  var ctrl = runGate(BASE_OUT);
  var ctrlPass = /FAIL=0/.test(ctrl.out) && ctrl.code === 0;
  log('CTRL 原文件对照 exit=' + ctrl.code + ' ' + (ctrl.out.match(/PASS=\d+ FAIL=\d+/) || ['(无统计行)'])[0]);
  if (!ctrlPass) {
    log('CTRL BLIND-ENV 原文件未跑绿，体检结论不可用（先修基线再体检）；红在：' + (failedNames(ctrl).join(' / ') || '(没抓到 FAIL 行)'));
    blind = CASES.length;
  } else {
    log('CTRL OK 基线绿，下面的红才算注入造成');
    var tmpOut = fs.mkdtempSync(path.join(os.tmpdir(), 'qciteui-out-'));
    CASES.forEach(function (c) {
      var res;
      try { res = withInjection(c, function () { return runGate(tmpOut); }); }
      catch (e) { log(c.id + ' ERROR ' + e.message); blind++; return; }
      var names = failedNames(res);
      var hit = names.some(function (n) { return n.indexOf(c.expect) === 0; });
      var red = res.code !== 0;
      var stat = (String(res.out).match(/PASS=\d+ FAIL=\d+/) || ['(无统计行)'])[0];
      if (hit && red) log(c.id + ' DISCRIMINATIVE 注入「' + c.name + '」→ 红在 ' + c.expect + '（' + stat + '）');
      else {
        blind++;
        log(c.id + ' BLIND 注入「' + c.name + '」exit=' + res.code + ' ' + stat +
          ' 目标断言' + (hit ? '已红' : '未红') + '——实际红在：' +
          (names.map(function (n) { return n.slice(0, 60); }).join(' / ') || '(日志里没抓到 FAIL 行)'));
      }
    });
    fs.rmSync(tmpOut, { recursive: true, force: true });
  }

  /* 基准留痕只允许基线那一跑写；体检日志另存带时刻的新文件，不覆盖历史。 */
  var now = new Date();
  function p2(v) { return ('0' + v).slice(-2); }
  var stamp = p2(now.getHours()) + p2(now.getMinutes());
  fs.mkdirSync(BASE_OUT, { recursive: true });
  var f = path.join(BASE_OUT, TAG + '_板块5引用校验_判别力体检_' + stamp + '.txt');
  fs.writeFileSync(f, ['判别力体检：verify_citation_ui.js 是否真的会红',
    '时间：' + now.toISOString() + '；对象：research-ui.js（注入后按原字节还原，已复核）',
    '数据性质：注入的是故意写坏的页面变体，只用于证明门禁有抓得住，不进入任何交付结论。', ''].
    concat(lines).join('\n') + '\n');
  log('LOG ' + f);
  log(blind ? (blind === CASES.length && !ctrlPass ? 'TEETH_ABORTED' : 'TEETH_FAIL ' + blind + ' 项未红') : 'TEETH_PASS');
  if (blind) process.exitCode = 1;
}
main();
