/* CR-20261202-01 / T3 验收：AI 建议必须原样回指 M1 判定原因，且台账只走 JSON 导出不落 localStorage。
   立场：内核 core/research.js、core/m1.js 一字未改，本支只验页面侧新加的适配器与引用校验。
   判别力对照（四处，缺一即等于门禁是摆设）：
     ① 未引用任何原因原文的建议 → 必须标 invalid_citation 且「接受」按钮打不动（不进审批流）；
     ② 只抄 5 字（不足 6 字）→ 同样必须红；抄满 6 字精确原文 → 必须绿，否则阈值是假的；
     ③ 把内核原因数组换成空（无缺项）→ 建议按「不参与引用比值」处理，合规率分母不得被它污染；
     ④ 伪造引用（塞一段与原因无关的中文）→ 仍必须红，证明校验真的在比对文本。
   「原文」锚点：不拿页面自己的输出当标准，而是先从 core/m1.js 源码里抽出 g.push 的字面量，
   要求注入的每条原因必须以某个源码字面量开头；内核有两类原因条目——整段字面量与带变量插值的模板
   （如「暗适应只有 N 分钟…」在源码里只以片段形式存在），故另加「至少半数全等」下限，
   防止这条判据退化成只认前缀；锚点本身另跑一次「同义改写必须锚不住」的反证。
   时序：validateAi 的处理器是 async（内部 await runRetestSkill），点完立刻读文本会读到上一轮，
   造成「恒绿摆设」。因此每次校验都等到「建议记录 suggestion_id」这一行换成新 ID 才读。
   指标不硬编码：导出后由本脚本按记录**独立重算**一遍再与页面值比对（两条代码路径互证）。
   数据性质：批次 data_origin=simulated_demo，记录为协议演示夹具，不是真实观测。
   退出码：有未捕获异常或任一断言失败 → 1。 */
'use strict';
var cp = require('child_process');
var fs = require('fs');
var os = require('os');
var path = require('path');

var ROOT = path.dirname(__dirname);
var EDGE = process.env.EDGE || 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
var PAGE = 'file:///' + path.join(ROOT, 'research.html').replace(/\\/g, '/');
var OUT = process.env.OUT || path.join(ROOT, '..', '2_全部材料_可编辑原件', '01_留痕', '环节5_结果验证');
var TAG = process.env.TAG || '20261202';
var PORT = 9300 + (process.pid % 120);
var profile = fs.mkdtempSync(path.join(os.tmpdir(), 'qciteui-'));
var M1_SRC = fs.readFileSync(path.join(ROOT, 'core', 'm1.js'), 'utf8');
/* 「内核原因原文」的独立锚点：取 core/m1.js 里 conditionGaps + auditGaps 两个函数的源码段，
   抽出其中全部中文字面量。不拿页面渲染结果当标准（那是自证），也不要求全等——内核有两类条目：
   整段字面量，与带变量插值的模板（'暗适应只有 ' + dk + ' 分钟…'），后者在源码里只以片段形式存在。 */
var M1_LITERALS = (function () {
  var a = M1_SRC.indexOf('function conditionGaps'), b = M1_SRC.indexOf('function conditionsValid');
  if (a < 0 || b <= a) throw new Error('core/m1.js 里找不到 conditionGaps/conditionsValid，锚点失效');
  var region = M1_SRC.slice(a, b), out = new Set(), re = /'([^'\n]*[\u4e00-\u9fff][^'\n]*)'/g, m;
  while ((m = re.exec(region))) out.add(m[1]);
  return Array.from(out);
})();
function anchored(gap) {
  return M1_LITERALS.some(function (L) { return gap.indexOf(L) === 0; });
}
function verbatim(gap) {
  return M1_LITERALS.indexOf(gap) >= 0;
}

var pass = 0, fail = 0, lines = [];
function ok(name, value, extra) {
  if (value) { pass++; lines.push('PASS ' + name + (extra ? ' ' + extra : '')); }
  else { fail++; lines.push('FAIL ' + name + (extra ? ' ' + extra : '')); }
}
function say(t) { lines.push(t); console.log(t); }
function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

var drv = cp.spawn(EDGE, ['--headless=new', '--no-first-run', '--disable-gpu-sandbox',
  '--user-data-dir=' + profile, '--remote-debugging-port=' + PORT, '--allow-file-access-from-files',
  '--disable-features=BackForwardCache', '--window-size=1280,1600', PAGE], { stdio: 'ignore' });
var ws, nextId = 1, pending = new Map(), pageErrors = [];

function send(method, params) {
  return new Promise(function (resolve, reject) {
    var id = nextId++;
    pending.set(id, { resolve: resolve, reject: reject });
    ws.send(JSON.stringify({ id: id, method: method, params: params || {} }));
  });
}
function evalJS(expression, awaitPromise) {
  return send('Runtime.evaluate', { expression: expression, returnByValue: true, awaitPromise: !!awaitPromise })
    .then(function (r) {
      if (r.exceptionDetails) throw new Error('EVAL: ' + ((r.exceptionDetails.exception && r.exceptionDetails.exception.description) || r.exceptionDetails.text));
      return r.result ? r.result.value : null;
    });
}
async function waitFor(expression, limitMs) {
  var deadline = Date.now() + (limitMs || 30000);
  for (;;) {
    try { if (await evalJS(expression)) return true; } catch (e) { /* 页面尚未就绪 */ }
    if (Date.now() > deadline) return false;
    await sleep(250);
  }
}
async function shot(name) {
  await evalJS('(function(){var e=document.getElementById("retestView");if(e)e.scrollIntoView({block:"start"});return 1;})()');
  await sleep(400);
  var img = await send('Page.captureScreenshot', { format: 'png' });
  fs.mkdirSync(OUT, { recursive: true });
  var file = path.join(OUT, TAG + '_板块5引用校验_' + name + '.png');
  fs.writeFileSync(file, Buffer.from(img.data, 'base64'));
  lines.push('SHOT ' + file);
  return file;
}
function setText(id, v) {
  return evalJS('document.getElementById(' + JSON.stringify(id) + ').value = ' + JSON.stringify(String(v)) + ';1');
}
async function click(id) { await evalJS('document.getElementById(' + JSON.stringify(id) + ').click();1'); }
async function retestText() { return evalJS('document.getElementById("retestView").textContent'); }
/* 只取「【引用校验】」那一行。提示词正文里本来就写着「引用不合规一律标记 invalid_citation」这句通用文案，
   拿整页文本判红会把它误读成本轮判定结果——断言必须绑到真正的判定行上。 */
function checkLine(text) {
  var m = /【引用校验】([^\n]*)/.exec(String(text || ''));
  return m ? m[1] : '';
}
/* validateAi 的处理器内部有 await，点完立刻读会读到上一轮渲染（恒绿的摆设）。
   每轮校验都会写出一枚新的 suggestion_id，用它当「本轮已完成」的信号。 */
var ID_PROBE = 'var m=/建议记录 suggestion_id：([^\\n]*)/.exec(document.getElementById("retestView").textContent);return m?m[1]:"";';
function currentAuditId() { return evalJS('(function(){' + ID_PROBE + '})()'); }
async function validateOnce() {
  var before = await currentAuditId();
  await click('validateAi');
  if (!await waitFor('(function(){' + ID_PROBE.replace(/return /, 'var r=') + 'return r!==' + JSON.stringify(before) + ';})()', 20000)) {
    throw new Error('validateAi 未刷新 #retestView（suggestion_id 仍为 ' + before + '）');
  }
  return retestText();
}
/* 从页面渲染出的提示词里取「原因条目原文」（行首 "数字. "），不从内核重新拼字符串。 */
function gapsFromPrompt(text) {
  var head = text.indexOf('原因条目原文'), tail = text.indexOf('硬性要求');
  if (head < 0 || tail < 0) return [];
  return text.slice(head, tail).split('\n').map(function (l) {
    var m = /^\s*\d+\.\s([\s\S]+)$/.exec(l);
    return m ? m[1].trim() : null;
  }).filter(Boolean);
}
/* 独立重算（与页面 processMetrics 无共享代码）：用于反证页面那套数字不是硬编码。 */
function expectedMetrics(audit) {
  function n(dec) { return audit.filter(function (r) { return r.decision === dec; }).length; }
  var citable = audit.filter(function (r) { return r.gaps.length; });
  var compliant = citable.filter(function (r) { return r.cited_gaps.length; });
  var decided = n('accept') + n('modify') + n('reject');
  return { suggestion_total: audit.length, suggestions_with_gaps: citable.length,
    suggestions_without_gaps: audit.length - citable.length, cited_compliant: compliant.length,
    citation_compliance_rate: citable.length ? +(compliant.length / citable.length).toFixed(4) : null,
    decided_total: decided, accept: n('accept'), modify: n('modify'), reject: n('reject'),
    invalid_citation: n('invalid_citation'), pending: n('pending'),
    adoption_rate: decided ? +(n('accept') / decided).toFixed(4) : null };
}

(async function main() {
  var target = null;
  for (var i = 0; i < 200 && !target; i++) {
    await sleep(250);
    try {
      var res = await fetch('http://127.0.0.1:' + PORT + '/json/list');
      var list = await res.json();
      target = list.filter(function (t) { return t.type === 'page' && t.url.indexOf('research.html') >= 0; })[0];
    } catch (e) { /* 浏览器还没起 */ }
  }
  if (!target) throw new Error('未找到 research.html 目标页');
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise(function (resolve, reject) {
    ws.onopen = resolve; ws.onerror = function (e) { reject(new Error('WS 连接失败: ' + e.message)); };
  });
  ws.onmessage = function (ev) {
    var msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) {
      var p = pending.get(msg.id); pending.delete(msg.id);
      if (msg.error) p.reject(new Error(msg.error.message)); else p.resolve(msg.result);
      return;
    }
    if (msg.method === 'Runtime.exceptionThrown') {
      var d = msg.params.exceptionDetails;
      pageErrors.push((d.exception && d.exception.description) || d.text);
    }
    if (msg.method === 'Log.entryAdded' && msg.params.entry.level === 'error') pageErrors.push(msg.params.entry.text);
  };
  await send('Runtime.enable'); await send('Log.enable'); await send('Page.enable');

  if (!await waitFor('window.RESEARCH && window.M1 && document.getElementById("retestView")', 40000)) {
    throw new Error('页面脚本或 #retestView 未就绪');
  }
  ok('page.板块 5 未新增 DOM 节点（复用既有 pre/textarea）', await evalJS(
    'document.querySelectorAll("#retestView,#aiSuggestion,#baseline,#validateAi").length===4'));
  ok('page.新增块无内联脚本属性', await evalJS('!document.querySelector("[onclick],[onload],script:not([src])")'));

  /* ---------- 夹具：一张卡两条记录，一条故意把条件写坏，制造真实缺项 ---------- */
  await evalJS('(function(){var a=document.getElementById("bortleA"),b=document.getElementById("limitA");' +
    'a.value="3";b.value="6.5";a.dispatchEvent(new Event("change"));b.dispatchEvent(new Event("change"));})()');
  await click('demoTargets'); await click('createBatch');
  if (!await waitFor('document.querySelectorAll("#cardSelect option").length >= 2', 60000)) throw new Error('预测卡未冻结');

  var seeded = await evalJS('(function(){' +
    'var cards=document.getElementById("obsCard");cards.value=cards.options[0].value;cards.dispatchEvent(new Event("change"));' +
    'var stars=document.getElementById("obsStar");var out=[];' +
    'function put(k,v){document.getElementById(k).value=v;}' +
    'function save(tag){document.getElementById("saveObservation").click();' +
    '  out.push(document.getElementById("recordStatus").textContent.slice(0,40));}' +
    'put("observerId","GATE-CITE-A");put("state","seen");put("observedAt","2026-11-13T14:10");' +
    'put("cloud","clear");put("moon","none");put("dark","25");put("method","point");put("window","fist");' +
    'put("obstruction","none");put("nelm","5.5");stars.value=stars.options[0].value;save("clean");' +
    'stars.value=stars.options[1].value;' +
    'put("cloud","overcast");put("moon","some");put("dark","5");put("method","sweep");put("window","wide");' +
    'put("obstruction","built");save("gapped");' +
    'return {out:out,total:JSON.parse(localStorage.getItem("sidera_research_archive_v1")).observations.length};})()');
  ok('fixture.两条记录均被卡片校验接受', seeded.total === 2 && seeded.out.every(function (s) { return s.indexOf('已保存') === 0; }),
    '记录数=' + seeded.total);

  /* ---------- 锚点自检：这条判据本身必须有牙，否则下面全是摆设 ---------- */
  ok('anchor.源码里确实抽到了中文字面量', M1_LITERALS.length >= 8, M1_LITERALS.length + ' 条');
  ok('anchor.同义改写锚不住（改词即红）',
    !anchored('云量过高不满足要求') && !anchored('月亮没落下') && anchored('云量不是「晴」'),
    M1_LITERALS.slice(0, 3).join(' / '));
  ok('anchor.带插值的模板按前缀锚（内核自己拼的数字）',
    anchored('暗适应只有 5 分钟（协议要求≥20）') && !verbatim('暗适应只有 5 分钟（协议要求≥20）'));

  /* ---------- 断言一：提示词里逐字出现内核原因原文 ---------- */
  await click('baseline');
  if (!await waitFor('document.getElementById("retestView").textContent.indexOf("复测建议提示词")>=0', 15000)) {
    throw new Error('基线提示词未渲染：' + String(await retestText()).slice(0, 160));
  }
  var prompt = await retestText();
  var gaps = gapsFromPrompt(prompt);
  ok('prompt.注入的原因条目非空', gaps.length >= 2, gaps.length + ' 条：' + gaps.join(' / '));
  ok('prompt.每条都以 core/m1.js 源码字面量开头（未改写）', gaps.every(anchored),
    gaps.filter(function (g) { return !anchored(g); }).join(' / ') || '全部命中');
  ok('prompt.至少半数是全等字面量（防判据退化成只认前缀）',
    gaps.filter(verbatim).length * 2 >= gaps.length,
    gaps.filter(verbatim).length + '/' + gaps.length + ' 全等');
  ok('prompt.要求原样引用且写明阈值 6 字', /原样引用上面至少一条原因/.test(prompt) && /≥ 6 字精确子串/.test(prompt));
  ok('prompt.沿用禁改清单（模型参数/目标集合/协议常量）',
    ['altitude_gate_sin', 'target_star_ids', 'TOL = 2', 'DARK_MIN = 20', 'HOUR_TOL = 30'].every(function (k) { return prompt.indexOf(k) >= 0; }));
  ok('prompt.声明不合规后果', /标记 invalid_citation，不进入审批流/.test(prompt));

  var baseJson = await evalJS('document.getElementById("aiSuggestion").value');
  var base = JSON.parse(baseJson);
  function withQuote(quote) {
    var s = JSON.parse(baseJson);
    s.summary = s.summary + '（判定原因：' + quote + '）';
    return JSON.stringify(s, null, 2);
  }

  /* ---------- 判别力①：完全不引用 → invalid_citation 且打不开审批流 ---------- */
  await setText('aiSuggestion', baseJson);
  var t1 = await validateOnce();
  ok('negctl.未引用的建议被标 invalid_citation',
    /标记 invalid_citation，不进入审批流/.test(checkLine(t1)) && checkLine(t1).indexOf('命中原因') < 0, checkLine(t1).slice(0, 70));
  await setText('reviewerId', 'GATE-REV-1');
  await click('accept');
  var blocked = await retestText();
  ok('negctl.invalid_citation 打不动审批', /请先生成或校验建议/.test(blocked), blocked.slice(-40));
  ok('negctl.此刻 state.decisions 仍为空',
    (JSON.parse(await evalJS('localStorage.getItem("sidera_research_archive_v1")')).decisions || []).length === 0);

  /* ---------- 判别力②：只抄 5 字必须红，抄满 6 字必须绿 ---------- */
  var sixChar = Array.from(gaps[0]);
  ok('fixture.被用于阈值对照的原因条目长度≥7（能切出 5 与 6 字两种前缀）', sixChar.length >= 7, gaps[0]);
  await setText('aiSuggestion', withQuote(sixChar.slice(0, 5).join('')));
  var t2 = await validateOnce();
  ok('negctl.仅 5 字前缀不算合规引用',
    /标记 invalid_citation/.test(checkLine(t2)) && checkLine(t2).indexOf('命中原因') < 0, checkLine(t2).slice(0, 70));
  await setText('aiSuggestion', withQuote(sixChar.slice(0, 6).join('')));
  var t3 = await validateOnce();
  ok('citation.精确 6 字原文即判合规', /命中原因 \d+ 条：/.test(checkLine(t3)), checkLine(t3).slice(0, 90));
  await setText('reviewerId', 'GATE-REV-1'); await setText('decisionReason', '');
  await click('accept');
  if (!await waitFor('(JSON.parse(localStorage.getItem("sidera_research_archive_v1")).decisions||[]).length===1', 15000)) {
    throw new Error('接受后 decisions 未落盘');
  }
  var t4 = await retestText();
  ok('flow.合规建议进入审批并接受后落 decisions', /"decision": "accept"/.test(t4), t4.slice(0, 60));

  /* ---------- 判别力③：无缺项（内核原因数组为空）不参与引用比值 ---------- */
  await evalJS('(function(){window.__GOODM1=window.M1;window.M1=Object.assign({},window.M1,{conditionGaps:function(){return [];},auditGaps:function(){return [];}});})()');
  await setText('aiSuggestion', withQuote(sixChar.slice(0, 6).join('')));
  var t5 = await validateOnce();
  ok('negctl.无缺项时不判 invalid_citation', checkLine(t5).indexOf('标记 invalid_citation') < 0, checkLine(t5).slice(0, 70));
  ok('negctl.无缺项时明说「不计入引用合规比值的分母」', /不计入引用合规比值的分母/.test(checkLine(t5)));
  ok('negctl.无缺项时页面不谎称命中原因', checkLine(t5).indexOf('命中原因') < 0);
  ok('negctl.无缺项时提示词不再要求「至少引用一条」',
    t5.indexOf('必须原样引用上面至少一条原因条目') < 0 && /没有原文可引/.test(t5));
  await evalJS('(function(){window.M1=window.__GOODM1;delete window.__GOODM1;})()');

  /* ---------- 导出：台账与两项过程指标随档案走，且不落 localStorage ---------- */
  await evalJS('(function(){window.__CAP=[];var o=URL.createObjectURL.bind(URL);URL.createObjectURL=function(b){window.__CAP.push(b);return o(b);};return 1;})()');
  await click('exportArchive');
  if (!await waitFor('window.__CAP.length>=1', 10000)) throw new Error('导出未生成 Blob');
  var payload = JSON.parse(await evalJS('(async function(){return await window.__CAP[window.__CAP.length-1].text();})()', true));
  var audit = payload.suggestion_audit || [];
  /* 到此刻页面应恰好产生 4 条建议记录：未引用 / 仅 5 字 / 精确 6 字（随后被接受）/ 内核无缺项。 */
  var byDec = ['invalid_citation', 'pending', 'accept'].map(function (d) {
    return d + '×' + audit.filter(function (r) { return r.decision === d; }).length;
  }).join(' ');
  ok('export.档案含 suggestion_audit 且共 4 条（' + byDec + '）', audit.length === 4, byDec);
  ok('export.记录字段恰为 CR §5.2 七项', audit.every(function (r) {
    return Object.keys(r).sort().join(',') === 'cited_gaps,created_at,decision,gaps,operator,reason_code,suggestion_id';
  }), Object.keys(audit[0] || {}).join(','));
  ok('export.gaps 为内核原文数组（逐条锚回 m1.js 源码）',
    audit.every(function (r) { return r.gaps.every(anchored); }),
    audit.map(function (r) { return r.gaps.length; }).join(','));
  ok('export.invalid_citation 未获决策', audit.filter(function (r) { return r.decision === 'invalid_citation'; }).length === 2);
  ok('export.无缺项那条 gaps 为空', audit.filter(function (r) { return r.gaps.length === 0; }).length === 1);
  /* 判词与台账必须同源：在 Node 侧只按 (gaps, cited_gaps) 重算决策类别，不看页面怎么写。
     页面嘴上标了 invalid_citation 而台账偷偷放行（或反过来给无缺项扣帽子）都会红。 */
  function decConsistent(r) {
    if (r.gaps.length > 0 && r.cited_gaps.length === 0) return r.decision === 'invalid_citation';
    return r.decision !== 'invalid_citation';
  }
  ok('export.台账决策与引用事实同源（Node 侧独立重算）', audit.every(decConsistent),
    audit.map(function (r) { return r.gaps.length + '/' + r.cited_gaps.length + '→' + r.decision; }).join(' '));
  var accepted = audit.filter(function (r) { return r.decision === 'accept'; });
  ok('export.accepted 记录带操作人与 reason_code',
    accepted.length === 1 && accepted[0].operator === 'GATE-REV-1' &&
    accepted[0].reason_code === 'operator_accept' && accepted[0].cited_gaps.length >= 1,
    JSON.stringify((accepted[0] || {}).reason_code) + '/' + ((accepted[0] || {}).cited_gaps || []).length);
  ok('export.未获决策的记录 operator 为 null',
    audit.filter(function (r) { return r.decision !== 'accept'; }).every(function (r) { return r.operator === null; }));
  var expect = expectedMetrics(audit);
  var got = payload.process_metrics || {};
  ok('metrics.与独立重算逐项相等（非硬编码）', Object.keys(expect).every(function (k) { return got[k] === expect[k]; }),
    Object.keys(expect).map(function (k) { return k + '=' + got[k]; }).join(' '));
  ok('metrics.引用合规率 = 1/3（无缺项那条不入分母）',
    got.citation_compliance_rate === Number((1 / 3).toFixed(4)) &&
    got.suggestions_with_gaps === 3 && got.suggestions_without_gaps === 1 && got.cited_compliant === 1,
    'cited ' + got.cited_compliant + '/' + got.suggestions_with_gaps + '，无缺项 ' + got.suggestions_without_gaps);
  ok('metrics.人工采纳率 = accept/(accept+modify+reject) = 1', got.adoption_rate === 1 && got.decided_total === 1);
  ok('metrics.invalid_citation 计入总数但不计已决策', got.invalid_citation === 2 && got.pending === 1);
  ok('metrics.自我标注为过程指标', /过程指标/.test(String(got.nature)));
  ok('metrics.禁止效果表述',
    !/贡献度|显著优于|模型更准|AI 提升/.test(JSON.stringify(got) + t5));
  var stored = await evalJS('localStorage.getItem("sidera_research_archive_v1")');
  ok('storage.localStorage 不含建议台账',
    stored.indexOf('suggestion_audit') < 0 && stored.indexOf('process_metrics') < 0 &&
    stored.indexOf('invalid_citation') < 0 && stored.indexOf('cited_gaps') < 0);
  ok('storage.localStorage 键名与版本未变',
    await evalJS('Object.keys(JSON.parse(localStorage.getItem("sidera_research_archive_v1"))).sort().join(",")') ===
    'batch,cards,decisions,observations,schema_version');

  /* ---------- 判别力④：伪造一段与原因无关的中文，重新校验必须红（证明真的在比对文本） ---------- */
  await setText('aiSuggestion', withQuote('完全无关的一段中文'));
  var t6 = await validateOnce();
  ok('negctl.伪造引用（无关文本）仍判 invalid_citation',
    /标记 invalid_citation/.test(checkLine(t6)) && checkLine(t6).indexOf('命中原因') < 0, checkLine(t6).slice(0, 80));

  ok('runtime.页面无未捕获错误', pageErrors.length === 0, pageErrors.slice(0, 3).join(' / '));

  fs.mkdirSync(OUT, { recursive: true });
  fs.writeFileSync(path.join(OUT, TAG + '_板块5引用校验_留痕.txt'),
    ['提示词与引用校验的页面可见文本（#retestView 末态回读，非内核对象）：', '', String(await retestText()), '',
      '内核原因条目原文（本次注入 ' + gaps.length + ' 条）：'].concat(gaps.map(function (g, i) { return (i + 1) + '. ' + g; }))
      .concat(['', '建议台账（随档案 JSON 导出，不写 localStorage）：',
        JSON.stringify(audit, null, 2), '', '过程指标（现算）：', JSON.stringify(got, null, 2), '',
        '数据性质：协议演示夹具（data_origin=simulated_demo），两条记录中一条故意把云量/月亮/暗适应/方法/窗口/遮挡写为不达标，' +
        '用于制造真实缺项；不是真实观测，不构成任何模型优劣或 AI 效果结论。']).join('\n') + '\n');
  await shot('末态');

  say('');
  say('PASS=' + pass + ' FAIL=' + fail);
  fs.writeFileSync(path.join(OUT, TAG + '_板块5引用校验_探针日志.txt'), lines.join('\n') + '\n');
  if (fail || pageErrors.length) process.exitCode = 1;
})().catch(async function (e) {
  lines.push('ERROR ' + e.message);
  console.log('ERROR ' + e.message);
  try {
    fs.mkdirSync(OUT, { recursive: true });
    fs.writeFileSync(path.join(OUT, TAG + '_板块5引用校验_探针日志.txt'),
      lines.join('\n') + '\n\n最后画面文本：\n' + String(await retestText()).slice(-1500) + '\n');
  } catch (x) { /* 落盘失败不掩盖原错 */ }
  process.exitCode = 1;
}).finally(function () {
  try { if (ws) ws.close(); } catch (e) { /* 忽略 */ }
  drv.kill('SIGTERM');
  try { var trash = profile + '-gone'; fs.renameSync(profile, trash); fs.rmSync(trash, { recursive: true, force: true, maxRetries: 3 }); } catch (e) { /* 留给系统清理 */ }
});
