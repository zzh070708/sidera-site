/* CR-20261202-01 / T2 验收：板块 4 的 M0/B0/B1 区间表与配对检验，必须在真实浏览器里跑通。
   立场：单元测试证明「算得对」，这一支证明「页面上真看得见、坏卡真会降级、颜色真不表好坏」。
   三种状态各出一张图：无数据（n=0）、演示夹具 n=16、演示夹具 n=64（跨过 MIN_N=30 的判定分档）。
   判别力对照：故意把 window.STATS 换成残缺对象，断言页面走降级分支且写出 window.__STATS_ERR——
   不注入故障就永远不知道 try/catch 是不是摆设。
   数据性质：批次 data_origin 全程为 simulated_demo，记录为协议演示夹具，不是真实观测。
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
var PORT = 9700 + (process.pid % 120);
var profile = fs.mkdtempSync(path.join(os.tmpdir(), 'qstatsui-'));

var pass = 0, fail = 0, lines = [];
function ok(name, value, extra) {
  if (value) { pass++; lines.push('PASS ' + name + (extra ? ' ' + extra : '')); }
  else { fail++; lines.push('FAIL ' + name + (extra ? ' ' + extra : '')); }
}
function say(t) { lines.push(t); console.log(t); }
function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

var drv = cp.spawn(EDGE, ['--headless=new', '--no-first-run', '--disable-gpu-sandbox',
  '--user-data-dir=' + profile, '--remote-debugging-port=' + PORT, '--allow-file-access-from-files',
  '--disable-features=BackForwardCache', '--window-size=1280,1400', PAGE], { stdio: 'ignore' });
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
  var deadline = Date.now() + (limitMs || 40000);
  for (;;) {
    try { if (await evalJS(expression)) return true; } catch (e) { /* 页面尚未就绪 */ }
    if (Date.now() > deadline) return false;
    await sleep(300);
  }
}
async function shot(name, selector) {
  await evalJS('(function(){var e=document.querySelector(' + JSON.stringify(selector) + ');if(e)e.scrollIntoView({block:"start"});return 1;})()');
  await sleep(400);
  var img = await send('Page.captureScreenshot', { format: 'png' });
  fs.mkdirSync(OUT, { recursive: true });
  var file = path.join(OUT, TAG + '_板块4统计_' + name + '.png');
  fs.writeFileSync(file, Buffer.from(img.data, 'base64'));
  lines.push('SHOT ' + file);
  return file;
}

/* 冻结一个演示批次：走页面上真实存在的两个按钮，不绕过任何校验。
   点位 A 的极限星等不手工填数，现场取内核档表 `RESEARCH.BORTLE_LIMITS[3]`，这样留痕里写的
   「Bortle 档 ↔ 极限星等」配对与内核永远同源，不会长出材料一档、内核另一档的口径分叉
   （本轮首跑时这里写死过 6.5，被材料口径门禁判红，改为取内核值就是这个原因）。
   演示目标里恰有若干颗落在该档极限附近，消光把它们压到极限以下——M0 与「去消光」基线 B0
   才会真的分歧，b/c 才有差异对可数。若沿用页面默认的 Bortle 4，八个目标星要么极亮要么远暗于
   极限，三行数字全等，等于没做对照。这是夹具配置选择，不是对结果的修饰。 */
var DEMO_BORTLE_A = 3;
async function createDemoBatch() {
  var limA = await evalJS('(function(){var g=window.RESEARCH.BORTLE_LIMITS[' + DEMO_BORTLE_A + '];' +
    'var a=document.getElementById("bortleA"),b=document.getElementById("limitA");' +
    'a.value="' + DEMO_BORTLE_A + '";b.value=String(g);' +
    'a.dispatchEvent(new Event("change"));b.dispatchEvent(new Event("change"));return b.value;})()');
  await evalJS('document.getElementById("demoTargets").click();1');
  await evalJS('document.getElementById("createBatch").click();1');
  if (!await waitFor('document.querySelectorAll("#cardSelect option").length >= 2', 60000)) throw new Error('预测卡未冻结');
  if (!await waitFor('/^已冻结 \\d+ 张预测卡。批次目标 \\d+ 颗；卡哈希 [0-9a-f]{16}…$/.test(document.getElementById("batchStatus").textContent)', 20000)) {
    throw new Error('批次状态异常：' + await evalJS('document.getElementById("batchStatus").textContent'));
  }
  return limA;
}

/* 夹具自证：卡内必须真有 M0≠B0 的星，否则「两次配对检验」是空跑的摆设。 */
async function divergenceCount(cardIndex) {
  return evalJS('(function(){' +
    'var a=JSON.parse(localStorage.getItem("sidera_research_archive_v1")),c=a.cards[' + cardIndex + '];' +
    'var g=(c.model_parameters&&c.model_parameters.altitude_gate_sin)||0.01,L=c.limiting_magnitude;' +
    'return c.target_predictions.filter(function(p){' +
    '  var b0=Math.sin(p.altitude*Math.PI/180)>g && p.magnitude<=L;return b0!==p.predicted_visible;}).length;})()');
}


/* 用页面自己的观测表单录记录（真控件、真校验）。state 由卡内 predicted_visible 决定，
   flipObserver 名下的一半记录故意反过来，制造 M0 与基线之间的差异对。 */
async function recordFor(observerId, flip) {
  var expr = '(function(){' +
    'var cards=document.getElementById("obsCard"), made=0, errs=[];' +
    'var archive=JSON.parse(localStorage.getItem("sidera_research_archive_v1")||"null");' +
    'if(!archive) return {err:"no archive"};' +
    'for(var ci=0;ci<archive.cards.length;ci++){' +
    '  cards.value=archive.cards[ci].card_id;' +
    '  cards.dispatchEvent(new Event("change"));' +
    '  var stars=document.getElementById("obsStar");' +
    '  for(var si=0;si<stars.options.length;si++){' +
    '    var sid=stars.options[si].value;' +
    '    var tp=archive.cards[ci].target_predictions.filter(function(p){return p.star_id===sid;})[0];' +
    '    var want=!!(tp&&tp.predicted_visible); if(' + (flip ? 'si%2===1' : 'false') + ') want=!want;' +
    '    stars.value=sid;' +
    '    document.getElementById("observerId").value=' + JSON.stringify(observerId) + ';' +
    '    document.getElementById("state").value=want?"seen":"not_seen";' +
    '    document.getElementById("observedAt").value="2026-11-13T14:10";' +
    '    document.getElementById("cloud").value="clear"; document.getElementById("moon").value="none";' +
    '    document.getElementById("dark").value="25"; document.getElementById("method").value="point";' +
    '    document.getElementById("window").value="fist"; document.getElementById("obstruction").value="none";' +
    '    document.getElementById("nelm").value="5.5";' +
    '    document.getElementById("saveObservation").click();' +
    '    var st=document.getElementById("recordStatus").textContent;' +
    '    if(st.indexOf("已保存")<0) errs.push(st); else made++;' +
    '  }' +
    '}' +
    'return {made:made, errs:errs.slice(0,3), total:JSON.parse(localStorage.getItem("sidera_research_archive_v1")).observations.length};' +
    '})()';
  var r = await evalJS(expr);
  if (r.err) throw new Error('recordFor: ' + r.err);
  if (r.errs.length) throw new Error('记录被拒：' + r.errs.join(' / '));
  return r;
}

/* 读回页面实际渲染出来的东西（innerText，不是内部对象）——验收看的是用户看得见的字。 */
async function readStats() {
  var expr = '(function(){' +
    'var box=document.getElementById("statsBlock");' +
    'var rows=[].map.call(box.querySelectorAll("tbody tr"),function(tr){return [].map.call(tr.children,function(td){return td.textContent;});});' +
    'var heads=[].map.call(box.querySelectorAll("thead th"),function(th){return th.textContent;});' +
    'var paras=[].map.call(box.querySelectorAll("p"),function(p){return p.textContent;});' +
    'var badHue=[];' +
    'box.querySelectorAll("*").forEach(function(el){var cs=getComputedStyle(el).color;var o=cs.indexOf("(");if(o<0)return;' +
    '  var c=cs.slice(o+1,cs.lastIndexOf(")")).split(",").map(function(x){return parseInt(x,10);});' +
    '  var r=c[0],g=c[1],b=c[2];if(isNaN(r)||isNaN(g)||isNaN(b))return;' +
    '  if((g>=r+30&&g>=b+30)||(r>=g+40&&r>=b+40)) badHue.push(el.tagName+":"+cs);});' +
    'var styled=[].filter.call(box.querySelectorAll("*"),function(el){return /background|border-color/.test(el.getAttribute("style")||"");}).length;' +
    'return {heads:heads, rows:rows, paras:paras, badHue:Array.from(new Set(badHue)), styled:styled,' +
    '  tables:box.querySelectorAll("table").length, err:window.__STATS_ERR||null,' +
    '  statsView:(document.getElementById("statsView").textContent||"").length};' +
    '})()';
  return evalJS(expr);
}
function rowFor(view, key) {
  return (view.rows || []).filter(function (r) { return r[0].indexOf(key) === 0; })[0];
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

  if (!await waitFor('window.RESEARCH && window.PREDICT && window.M1 && window.STATS && document.getElementById("statsBlock")', 40000)) {
    throw new Error('页面脚本或 #statsBlock 未就绪');
  }
  ok('page.STATS 已加载且版本为 1.0.0', await evalJS('!!window.STATS && window.STATS.VERSION === "1.0.0"'));
  ok('page.表头挂载在板块 4 内', await evalJS(
    '(function(){var s=document.getElementById("statsBlock").closest("section");return !!s && /^4\\./.test(s.querySelector("h2").textContent);})()'));
  ok('page.新增块无内联脚本属性', await evalJS(
    '!document.querySelector("[onclick],[onload],script:not([src])")'));

  /* ---------- 状态一：无数据（不得显示 0 当成结论，须显式「样本不足」） ---------- */
  var limA = await createDemoBatch();
  var cardLimA = await evalJS('(function(){return JSON.parse(localStorage.getItem("sidera_research_archive_v1")).cards[0].limiting_magnitude;})()');
  ok('fixture.卡 A 的极限星等＝内核档表读数（夹具不手工夹带别的值）', String(cardLimA) === String(limA), '卡内 ' + cardLimA + ' / 内核 ' + limA);
  var divA = await divergenceCount(0), divB = await divergenceCount(1);
  ok('fixture.卡 A 真有 M0≠B0 的分歧星（否则配对检验空跑）', divA >= 1, '分歧 ' + divA + ' 颗');
  say('夹具点位 A Bortle ' + DEMO_BORTLE_A + '／内核档表 limit ' + limA + ' 分歧 ' + divA + ' 颗；点位 B 分歧 ' + divB + ' 颗');
  await evalJS('document.getElementById("analyze").click();1');
  if (!await waitFor('document.querySelectorAll("#statsBlock tbody tr").length === 3', 20000)) {
    var diag = await evalJS('(function(){var b=document.getElementById("statsBlock");return {err:window.__STATS_ERR,' +
      'html:(b.innerHTML||"").slice(0,300),text:(b.textContent||"").slice(0,300),rows:b.querySelectorAll("tbody tr").length,' +
      'trs:b.querySelectorAll("tr").length};})()');
    throw new Error('无数据态未渲染三行表 :: ' + JSON.stringify(diag));
  }
  var v0 = await readStats();
  ok('empty.三行来源齐（M0/B0/B1）', ['M0', 'B0', 'B1'].every(function (k) { return !!rowFor(v0, k); }),
    v0.rows.map(function (r) { return r[0].slice(0, 2); }).join(','));
  ok('empty.n=0 显式说样本不足', v0.paras.join('|').indexOf('样本不足（n=0）') >= 0);
  ok('empty.区间为 —（不填 0 冒充）', rowFor(v0, 'M0').slice(5).every(function (c) { return c === '—'; }), rowFor(v0, 'M0').slice(5).join(' '));
  ok('empty.两次检验行都在', /M0 vs B0/.test(v0.paras.join('|')) && /M0 vs B1/.test(v0.paras.join('|')));
  ok('empty.无颜色好坏标识', v0.badHue.length === 0 && v0.styled === 0, JSON.stringify(v0.badHue));
  ok('empty.无方向性结论措辞', !/更优|显著优于|提升|贡献度/.test(v0.paras.join('|') + JSON.stringify(v0.rows)));
  ok('empty.统计层未报错', v0.err === null, String(v0.err));
  /* 判别力对照①：「不用颜色表好坏」这条检查本身必须有牙——给一行染绿必须被抓到，否则它是摆设。 */
  await evalJS('(function(){var tr=document.querySelector("#statsBlock tbody tr");if(!tr)throw new Error("no row");tr.style.color="rgb(40, 200, 90)";})()');
  var vh = await readStats();
  ok('negctl.色标检测会红（注入绿即抓到 ' + vh.badHue.length + ' 处）', vh.badHue.length > 0, JSON.stringify(vh.badHue));
  await evalJS('(function(){var tr=document.querySelector("#statsBlock tbody tr");if(tr)tr.style.color="";return 1;})()');
  ok('negctl.还原后色标检测回绿', (await readStats()).badHue.length === 0);
  await shot('无数据态', '#statsBlock');

  /* ---------- 状态二：演示夹具 8 星 × 2 卡 = 16 条（n<30，仍须标样本不足） ---------- */
  var r16 = await recordFor('DEMO-OBS-A', false);
  ok('fixture.16 条记录全部通过卡片校验', r16.total === 16, '记录数=' + r16.total);
  await evalJS('document.getElementById("analyzeAll").click();1');
  if (!await waitFor('document.getElementById("statsBlock").textContent.indexOf("n=16")>=0', 20000)) throw new Error('n=16 未渲染');
  var v16 = await readStats();
  var accRe = /^\d+\.\d% \[\d+\.\d%, \d+\.\d%\]$/;
  ok('n16.三行准确率都带区间', ['M0', 'B0', 'B1'].every(function (k) { return accRe.test(rowFor(v16, k)[5]); }),
    ['M0', 'B0', 'B1'].map(function (k) { return rowFor(v16, k)[5]; }).join(' | '));
  ok('n16.n=16 仍标样本不足', v16.paras.join('|').indexOf('样本不足（n=16') >= 0);
  ok('n16.检验行含 b/c/p', /b=\d+，c=\d+，n=16，p=[\d.]+/.test(v16.paras.join('|')),
    (v16.paras.filter(function (p) { return /M0 vs B0/.test(p); })[0] || '').slice(0, 80));
  /* 差异对必须真被造出来：b=0 且 c=0 的 McNemar 是空跑，证明不了配对检验这条链路。 */
  var bc16 = ((v16.paras.filter(function (p) { return /M0 vs B0/.test(p); })[0] || '')
    .match(/b=(\d+)，c=(\d+)/) || []);
  ok('n16.M0 与去消光基线确有差异对（b+c>0）', Number(bc16[1]) + Number(bc16[2]) > 0, 'b=' + bc16[1] + ' c=' + bc16[2]);
  ok('n16.无颜色好坏标识', v16.badHue.length === 0 && v16.styled === 0, JSON.stringify(v16.badHue));
  ok('n16.原始 JSON 可读回', v16.statsView > 500, 'statsView 长度=' + v16.statsView);
  await shot('演示夹具n16', '#statsBlock');

  /* ---------- 状态三：4 名演示观察者 = 64 条，跨过 MIN_N=30 的判定分档 ---------- */
  await recordFor('DEMO-OBS-B', true);
  await recordFor('DEMO-OBS-C', true);
  await recordFor('DEMO-OBS-D', false);
  await evalJS('document.getElementById("analyzeAll").click();1');
  if (!await waitFor('document.getElementById("statsBlock").textContent.indexOf("n=64")>=0', 20000)) throw new Error('n=64 未渲染');
  var v64 = await readStats();
  ok('n64.n=64 不再标样本不足', v64.paras.join('|').indexOf('样本不足') < 0);
  ok('n64.判定文字只在三档内', v64.paras.every(function (p) {
    if (!/M0 vs B/.test(p)) return true;
    return /未见统计证据（p=|在该样本上差异具备统计证据（p=/.test(p);
  }), (v64.paras.filter(function (p) { return /M0 vs B/.test(p); }).map(function (p) { return p.slice(-40); })).join(' || '));
  ok('n64.夜数与卡数显式呈现', /1 个夜晚、2 张预测卡/.test(v64.paras.join('|')),
    (v64.paras.filter(function (p) { return /夜晚/.test(p); }).join(' ')).slice(0, 90));
  ok('n64.涉及星数不等于记录数', /涉及 8 颗星/.test(v64.paras.join('|')));
  ok('n64.无颜色好坏标识', v64.badHue.length === 0 && v64.styled === 0, JSON.stringify(v64.badHue));
  ok('n64.无方向性结论措辞', !/更优|显著优于|提升|贡献度/.test(v64.paras.join('|') + JSON.stringify(v64.rows)));
  await shot('演示夹具n64', '#statsBlock');
  fs.writeFileSync(path.join(OUT, TAG + '_板块4统计_渲染回读.txt'),
    ['表头：' + v64.heads.join(' | ')].concat(v64.rows.map(function (r) { return r.join(' | '); }))
      .concat([''], v64.paras).concat([''],
        ['以上为页面 #statsBlock 的 innerText 逐格回读（非内核对象）。'],
        ['数据性质：协议演示夹具（data_origin=simulated_demo），点位 A 取 Bortle ' + DEMO_BORTLE_A + '／内核档表极限星等 ' + limA + '，' +
          '卡 A 有 ' + divA + ' 颗 M0≠B0 的分歧星；不是真实观测，不构成任何模型优劣结论。'])
      .join('\n') + '\n');

  /* ---------- 判别力对照：把统计层换成残缺对象，页面必须走降级而不是静默空白 ---------- */
  await evalJS('(function(){window.__GOODSTATS=window.STATS;window.STATS={VERSION:"broken"};})()');
  await evalJS('document.getElementById("analyze").click();1');
  if (!await waitFor('document.getElementById("statsBlock").textContent.indexOf("统计层降级")>=0', 10000)) {
    ok('negctl.缺层时页面降级', false, '未出现降级文案');
  } else {
    var vn = await readStats();
    ok('negctl.缺层时页面降级', true);
    ok('negctl.降级写入 __STATS_ERR', !!vn.err, String(vn.err));
    ok('negctl.降级不影响既有指标块', await evalJS('document.querySelectorAll("#metrics .metric").length>=8'));
  }
  await evalJS('(function(){window.STATS=window.__GOODSTATS;delete window.__GOODSTATS;})()');
  await evalJS('document.getElementById("analyze").click();1');
  ok('negctl.还原后恢复渲染', await waitFor('document.getElementById("statsBlock").textContent.indexOf("统计层降级")<0', 10000));

  ok('runtime.页面无未捕获错误', pageErrors.length === 0, pageErrors.slice(0, 3).join(' / '));
  say('');
  say('PASS=' + pass + ' FAIL=' + fail);
  fs.writeFileSync(path.join(OUT, TAG + '_板块4统计_探针日志.txt'), lines.join('\n') + '\n');
  if (fail || pageErrors.length) process.exitCode = 1;
})().catch(async function (e) {
  lines.push('ERROR ' + e.message);
  console.log('ERROR ' + e.message);
  try { fs.mkdirSync(OUT, { recursive: true }); fs.writeFileSync(path.join(OUT, TAG + '_板块4统计_探针日志.txt'), lines.join('\n') + '\n'); } catch (x) { /* 落盘失败不掩盖原错 */ }
  process.exitCode = 1;
}).finally(async function () {
  try { if (ws) ws.close(); } catch (e) { /* 忽略 */ }
  drv.kill('SIGTERM');
  // profile 是本次专用临时目录：改名移走再删，避免 Windows 下删缓存目录挂死
  try { var trash = profile + '-gone'; fs.renameSync(profile, trash); fs.rmSync(trash, { recursive: true, force: true, maxRetries: 3 }); } catch (e) { /* 留给系统清理 */ }
});
