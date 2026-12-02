#!/usr/bin/env python3
"""机制补齐取证：M1 出门核对 / M2 找星清单由 Bortle 决定 / M3 现实杠杆文本。

全部为确定性断言：
  M1: verifyCard 数字 == 直接调 GROUND.windowCount 的复算值（两遍一致）；
      复算一律用卡面自己报的角半径 r（= 一拳宽 / 2），不得写死拳宽；
      Bortle 变暗后同锚点窗口星数必须变多。
  M2: 找星 HUD 内核行显示当前 Bortle/极限星等/可见星数；5 个目标每颗 whereIs().visible 为真；
      hunt 进行中改 Bortle → 清单重算（note 出现、目标全部在新门限下可见）。
  M3: 行动节正文含《生态环境法典》「光污染防治」专章与 12345 路径。
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection, WebSocketTimeoutException

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = os.environ.get('URL') or 'http://127.0.0.1:8765/index.html?selftest=1'
W, H = '1240', '820'
PORT = 9500 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcmech')

MAIN = r"""
(async function () {
  var out = {};
  function fail(m) { out.fatal = m; return out; }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  try {
    if (!(window.GX && window.GROUND && GROUND.windowCount)) return fail('engine-not-ready');
    for (var k = 0; k < 60 && GX.mode() !== 'ground'; k++) {
      var sk = document.getElementById('introSkip');
      if (sk) sk.click();
      await sleep(250);
    }
    if (GX.mode() !== 'ground') return fail('still-in-space-mode');

    /* ---------- M1 出门核对 ---------- */
    var nav = document.querySelector('#nav button[data-sec="light"]');
    nav.click();
    await sleep(700);
    var card = document.getElementById('verifyCard');
    out.m1 = { text: card.textContent.slice(0, 260) };
    var v1 = GX.verifyState();
    out.m1.v1 = v1;
    if (!v1) return fail('verify-state-null');
    /* 独立复算：绕开 UI，直接调引擎，数字必须一致。
       半径口径取卡面自己报的 r（= 一拳宽 / 2），不许写死 10——
       2026-11-13 那次修正把「拳宽」从角半径改成了直径（core/ground.js:580-588），
       这里若再写死 10 就等于拿 4 倍面积的窗口去对 UI 的数，必然不等（假阳性）。 */
    var w1 = GROUND.windowCount(v1.anchor, v1.r);
    out.m1.recount = w1 && w1.count;
    out.m1.limitMatch = w1 && Math.abs(w1.limit - v1.limit) < 1e-9 && w1.bortle === v1.bortle;
    /* 确定性＝同一套条件、同一局，读两次必须是同一颗、同一个数（不是「点两次也得同一个数」——
       2026-11-19 用户实测「换一局点了没反应」，原来这里断言的正是那个缺陷形态：
       把「怎么点都不换」钉成了判据，所以门禁全绿而功能是坏的。换局与签名复位单独验。 */
    var v1b = GX.verifyState();
    out.m1.reread = { anchor: v1b && v1b.anchor, count: v1b && v1b.count, round: v1b && v1b.round };
    /* 真换局：点一次，局数 +1、锚点必须换一颗 */
    document.getElementById('btnVerify').click();
    await sleep(150);
    var vNext = GX.verifyState();
    out.m1.next = { anchor: vNext && vNext.anchor, count: vNext && vNext.count, round: vNext && vNext.round };
    /* 条件签名变了要复位到第 1 局：改光害（离开再回来）后必须回到首锚点，
       否则「第 k 局」就依赖点击顺序，同条件出同卡的可复现性就没了。 */
    var bBefore = GX.getBortle();
    GX.setBortle(Math.max(1, bBefore - 4));
    await sleep(300);
    var vDark = GX.verifyState();
    var wDark = GROUND.windowCount(vDark.anchor, vDark.r);
    out.m1.dark = { bortle: vDark.bortle, direct: wDark.count, viaUi: vDark.count,
                    round: vDark.round, anchor: vDark.anchor };
    /* 直接复算值与 UI 渲染值口径一致（同一锚点、同一半径，否则就是口径漂移） */
    GX.setBortle(bBefore);
    await sleep(300);
    var vBack = GX.verifyState();
    out.m1.afterReset = { round: vBack && vBack.round, anchor: vBack && vBack.anchor };

    /* ---------- 卡片可证伪句 + Bortle 同步（setBortle 后核对值必须跟随，不许滞后） ---------- */
    GX.setBortle(3);
    await sleep(800);
    var v3 = GX.verifyState();
    var w3 = v3 ? GROUND.windowCount(v3.anchor, v3.r) : null;
    var line = GX.__cardVerifyLine ? GX.__cardVerifyLine() : '';
    var du = GX.__cardDataURL ? GX.__cardDataURL() : '';
    out.card = { bortle: v3 && v3.bortle,
                 syncOk: !!v3 && v3.bortle === 3 && !!w3 && w3.count === v3.count,
                 line: line,
                 lineCountOk: !!v3 && line.indexOf(v3.count + ' 颗') >= 0 && line.indexOf(v3.name) >= 0,
                 png: du.length, pngErr: du.indexOf('ERR') === 0 ? du.slice(0, 140) : null };
    GX.setBortle(bBefore);
    await sleep(800);

    /* ---------- M2 找星清单由 Bortle 决定 ---------- */
    document.getElementById('btnHunt').click();
    await sleep(800);
    var hk = document.getElementById('huntKernel');
    out.m2 = { kernel: hk ? hk.textContent : '', prog: document.getElementById('huntProg').textContent,
               targets: GX.huntState().targets };
    if (!out.m2.targets.length) return fail('hunt-no-targets');
    /* 每个目标必须在当前 Bortle 下真实可见 */
    var visBad = [];
    out.m2.targets.forEach(function (i) {
      var w = GROUND.whereIs(i);
      if (!w || !w.visible) visBad.push(i);
    });
    out.m2.allVisible = visBad.length === 0;
    out.m2.badIds = visBad;
    /* 局中改光害：清单必须重算。注意口径——
       变暗(8→2)时最亮前 5 的名字不变是真实天象（最亮的星还是最亮），
       所以这里断言的是：重算确实执行（提示出现）、源池由 Bortle 门控（变亮必收缩）、
       且任一 Bortle 下目标全部 ⊆ 当前天空。 */
    var t0 = out.m2.targets.join(',');
    GX.setBortle(2);
    await sleep(900);
    var t1 = GX.huntState().targets.join(',');
    var poolDark = GROUND.brightest(1000).length;
    out.m2.after = { targets: t1, changed: t1 !== t0,
                     hint: document.getElementById('huntHint').textContent.slice(0, 120),
                     kernel2: document.getElementById('huntKernel').textContent };
    var visBad2 = [];
    GX.huntState().targets.forEach(function (i) {
      var w = GROUND.whereIs(i);
      if (!w || !w.visible) visBad2.push(i);
    });
    out.m2.allVisibleAfter = visBad2.length === 0;
    out.m2.badIds2 = visBad2;
    /* 变亮到 9（极限星等 3.5）：候选源池必须严格收缩；重算后目标仍全部可见 */
    GX.setBortle(9);
    await sleep(900);
    var poolWorse = GROUND.brightest(1000).length;
    var visBad3 = [];
    GX.huntState().targets.forEach(function (i) {
      var w = GROUND.whereIs(i);
      if (!w || !w.visible) visBad3.push(i);
    });
    out.m2.pool = { dark: poolDark, worse: poolWorse };
    out.m2.allVisibleAt9 = visBad3.length === 0;
    out.m2.badIds3 = visBad3;
    document.getElementById('huntExit').click();
    await sleep(300);
    GX.setBortle(8);
    await sleep(300);

    /* ---------- M3 现实杠杆 ---------- */
    var nav2 = document.querySelector('#nav button[data-sec="act"]');
    nav2.click();
    await sleep(500);
    var body = document.getElementById('panelBody').innerText;
    out.m3 = {
      hasCode: body.indexOf('生态环境法典') >= 0,
      hasChapter: body.indexOf('光污染防治') >= 0,
      hasHotline: body.indexOf('12345') >= 0,
      hasRhetoric: body.indexOf('修辞') >= 0,
      hasShanghai: body.indexOf('上海市环境保护条例') >= 0,
      snippet: body.slice(0, 60)
    };
    return out;
  } catch (e) {
    out.fatal = 'EXC:' + String((e && e.message) || e);
    return out;
  }
})()
"""

proc = subprocess.Popen([
    EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--use-gl=angle', '--use-angle=swiftshader', '--allow-file-access-from-files',
    '--window-size=%s,%s' % (W, H), '--hide-scrollbars', '--disable-extensions',
    '--mute-audio', URL], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

ws = None
rc = 1
try:
    target = None
    for _ in range(120):
        time.sleep(0.25)
        try:
            data = json.loads(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2).read())
        except Exception:
            continue
        for t in data:
            if t.get('type') == 'page' and t.get('url', '').startswith('http'):
                target = t
                break
        if target:
            break
    if not target:
        print('NO_TARGET'); sys.exit(2)

    ws = create_connection(target['webSocketDebuggerUrl'], timeout=180)
    ws.settimeout(180)
    mid = [0]

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get('id') == mid[0]:
                return msg.get('result', {})

    def ev(expr, awaitp=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': awaitp})
        if 'exceptionDetails' in r:
            print('EVAL_ERR', json.dumps(r['exceptionDetails'], ensure_ascii=False)[:600])
            return None
        return r.get('result', {}).get('value')

    send('Runtime.enable'); send('Page.enable'); send('Log.enable')
    ready = False
    for _ in range(120):
        if ev("!!(window.GX && window.GROUND && GROUND.windowCount && typeof GROUND.windowCount === 'function')") is True:
            ready = True; break
        time.sleep(0.5)
    print('ENGINE_READY', ready)
    if not ready:
        print('VERDICT FAIL'); sys.exit(1)

    res = ev(MAIN, True)
    print('RESULT', json.dumps(res, ensure_ascii=False)[:3800])

    errs = []
    while True:
        try:
            msg = json.loads(ws.recv())
        except (WebSocketTimeoutException, Exception):
            break
        if msg.get('method') == 'Runtime.exceptionThrown':
            errs.append(json.dumps(msg.get('params', {}), ensure_ascii=False)[:400])
        elif msg.get('method') == 'Log.entryAdded':
            e = msg.get('params', {}).get('entry', {})
            if e.get('level') == 'error':
                errs.append('LOG:' + str(e.get('text'))[:300])
    print('PAGE_ERRORS', json.dumps(errs, ensure_ascii=False)[:1500])

    if isinstance(res, dict) and not res.get('fatal') and not errs:
        m1 = res.get('m1') or {}
        m2 = res.get('m2') or {}
        m3 = res.get('m3') or {}
        card = res.get('card') or {}
        dk = m1.get('dark') or {}
        checks = {
            'cardBortleSyncs': card.get('bortle') == 3 and card.get('syncOk') is True,
            'cardLineHasPrediction': '一拳' in (card.get('line') or '') and '预测' in (card.get('line') or ''),
            'cardLineMatchesEngine': card.get('lineCountOk') is True,
            'cardPngReal': (card.get('png') or 0) > 60000,
            'verifyText': '一拳' in (m1.get('text') or '') and '预测' in (m1.get('text') or ''),
            # UI 显示的数 == 引擎独立复算的数（同一口径，可被打脸的就是这个数）
            'verifyMatchesEngine': m1.get('v1') and m1.get('recount') == m1['v1'].get('count'),
            'verifyLimitMatch': m1.get('limitMatch') is True,
            # 半径口径门禁：卡面 r 必须是「一拳宽」的一半（直径），写死成拳宽即 2026-11-13 那个缺陷复现
            'verifyRadiusIsHalfFist': bool(m1.get('v1')) and 2 * m1['v1'].get('r') == m1['v1'].get('fist'),
            # 确定性：同条件同局读两次必须是同一颗星同一个数（对的是「不点就不动」，不是「点了也不换」）
            'verifyDeterministic': bool(m1.get('v1')) and m1.get('reread') == {
                'anchor': m1['v1'].get('anchor'), 'count': m1['v1'].get('count'), 'round': m1['v1'].get('round')},
            # 换局真换（2026-11-19 用户实测「点了没反应」的回归门禁）：局数 +1 且锚点必须换一颗
            'verifyClickAdvances': bool(m1.get('v1')) and bool(m1.get('next'))
                                   and m1['next'].get('round') == m1['v1'].get('round') + 1
                                   and m1['next'].get('anchor') != m1['v1'].get('anchor'),
            # 候选池至少两颗，否则「换一局」名不副实
            'verifyPoolHasRounds': bool(m1.get('v1')) and (m1['v1'].get('rounds') or 0) >= 2,
            # 条件签名一变（光害改走再改回）游标复位：必须回到第 1 局、回到首锚点
            'verifySigResetsRound': bool(m1.get('v1')) and bool(m1.get('afterReset'))
                                    and m1['afterReset'].get('round') == 1
                                    and m1['afterReset'].get('anchor') == m1['v1'].get('anchor'),
            # 变暗一档：窗口里可见星必须严格变多（内核单调性）
            'verifyDarkerMore': dk.get('direct') is not None and dk.get('direct') > (m1.get('recount') or 0),
            # 变暗后复算值必须等于 UI 值（同一锚点、同一半径，否则就是口径漂移）
            'verifyDarkRecountMatchesUi': dk.get('direct') is not None and dk.get('direct') == dk.get('viaUi'),
            'kernelLine': '清单由光害决定' in (m2.get('kernel') or '') and 'Bortle' in (m2.get('kernel') or ''),
            'targetsVisible': m2.get('allVisible') is True and len(m2.get('targets') or []) >= 3,
            # 重算执行的证据：提示出现（不要求 8→2 时前 5 名字变化——那反而是假断言）
            'reBortleRepick': '重算' in (m2.get('after', {}).get('hint') or ''),
            'reBortleVisible': m2.get('after', {}).get('targets') and m2.get('allVisibleAfter') is True,
            'kernelFollowsBortle': 'Bortle 2' in (m2.get('after', {}).get('kernel2') or ''),
            # 源池由 Bortle 门控：光害更重（9 级，极限 3.5）候选必须严格收缩，且目标仍全部可见
            'poolGatedByBortle': (m2.get('pool') or {}).get('worse') is not None
                                  and m2['pool']['worse'] < m2['pool']['dark'],
            'targetsVisibleAtWorst': m2.get('allVisibleAt9') is True,
            'actCode': m3.get('hasCode') is True and m3.get('hasChapter') is True,
            'actHotline': m3.get('hasHotline') is True,
            'actRhetoric': m3.get('hasRhetoric') is True and m3.get('hasShanghai') is True,
        }
        print('CHECKS', json.dumps(checks, ensure_ascii=False))
        ok = all(checks.values())
        print('VERDICT', 'PASS' if ok else 'FAIL')
        rc = 0 if ok else 1
    else:
        print('VERDICT FAIL')
finally:
    try:
        if ws: ws.close()
    except Exception:
        pass
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()
sys.exit(rc)
