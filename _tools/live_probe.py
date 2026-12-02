#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""线上端到端验真（真实浏览器打 https://sidera-ex97vduzzp1.qoder.zone）。
一次加载覆盖三项改动 + 版本自证 + 零运行时异常：
  #24 片头去 AI 味：plate/readout 存在、标题实心且与顶栏品牌同源、零逐字 span、无金线 rule、无中心暗幕 scrim、
      左对齐紧排（字距<0）、非对称左栏（标题左缘<视口 30%）、三句 intertitle 节点齐全（设计语言）。
  #21 找星标注：目标行含中文星座+亮度口语；方位行含转向+仰角区间；罗盘白针==yaw、金点==az 投影。
  #22 手势增益：GESTURE.__pointMap 纯函数把中央手部区域映射到全屏四边（gain=1.9）。
截图：live_hunt.png / live_ground.png。任何断言失败或真实异常 → exit 1。"""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import site_ver  # noqa: E402  版本号只有一个来源：被验代码自己
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
BASE = os.environ.get('URL') or 'https://sidera-ex97vduzzp1.qoder.zone'
# 取证钩子（GX.__cardVerifyLine / GX.__cardDataURL / GESTURE.__pointMap 等）按设计只在
# selftest 模式挂出；用 URL= 传裸地址时必须补回查询串，否则是探针传参缺失而不是站点缺功能。
URL = BASE if 'selftest' in BASE else (BASE + ('&' if '?' in BASE else '?') + 'selftest=1&shot=1')
EXPECT_VER = os.environ.get('EXPECT_VER') or site_ver.from_disk(ROOT)
from brand_criterion import wordmark_solid  # noqa: E402  品牌判据单一来源，见该文件
OUT = os.path.join(ROOT, '_shots')
PORT = 9900 + (os.getpid() % 90)
profile = tempfile.mkdtemp(prefix='qclive')

MAIN = r"""
(async function () {
  var out = {};
  function sleep(ms){ return new Promise(function(r){ setTimeout(r, ms); }); }
  function fail(m){ out.fatal=m; return out; }
  try {
    if (!(window.GX && window.GROUND)) return fail('app-not-ready');
    out.ver = window.__SIDERA_VER__ || null;
    out.protocol = location.protocol;

    /* #24 片头去 AI 味结构（动画时序/真实星数 collapse 已在本地同一份代码冻结取证；线上验设计语言齐全） */
    var zhEl = document.querySelector('#introTitle .zh');
    var titleEl = document.getElementById('introTitle');
    var titleRect = titleEl ? titleEl.getBoundingClientRect() : null;
    out.intro = {
      plate: !!document.getElementById('introPlate'),
      readout: !!document.getElementById('introReadout') && !!document.getElementById('roCount'),
      wordmark: zhEl ? zhEl.textContent.trim() : null,
      brand: (document.querySelector('#brand .zh') || {textContent: ''}).textContent.trim(),
      letterSpans: document.querySelectorAll('#introTitle .zh span').length,
      rule: document.querySelectorAll('#intro .rule, #introTitle .rule').length,
      scrim: !!document.getElementById('introScrim'),
      lines: ['il1','il2','il3'].every(function(id){ return !!document.getElementById(id); }),
      align: zhEl ? getComputedStyle(zhEl).textAlign : null,
      tracking: zhEl ? parseFloat(getComputedStyle(zhEl).letterSpacing) : null,
      leftRatio: titleRect ? +(titleRect.left / innerWidth).toFixed(3) : null
    };

    /* #22 手势增益纯函数：中央 ~53% 手幅映射全屏四边 */
    var pm = (window.GESTURE && GESTURE.__pointMap) ? GESTURE.__pointMap : null;
    out.gesture = { hasHook: !!pm,
                    hasDragHooks: !!(window.GESTURE && GESTURE.__twoFinger && GESTURE.__scroll && GESTURE.__drag) };
    if (pm) {
      var W = innerWidth, H = innerHeight;
      var c = pm(0.5, 0.5);
      var lo = 0.5 - 0.5/1.9, hi = 0.5 + 0.5/1.9;   /* 0.2368 / 0.7632 */
      var l = pm(lo, 0.5), r = pm(hi, 0.5), t = pm(0.5, lo), b = pm(0.5, hi);
      out.gesture.center = { x:Math.round(c.x), y:Math.round(c.y), ok: Math.abs(c.x-W/2)<2 && Math.abs(c.y-H/2)<2 };
      out.gesture.left   = { x:Math.round(l.x), ok: l.x <= 2 };
      out.gesture.right  = { x:Math.round(r.x), ok: r.x >= W-2 };
      out.gesture.top    = { y:Math.round(t.y), ok: t.y <= 2 };
      out.gesture.bottom = { y:Math.round(b.y), ok: b.y >= H-2 };
      out.gesture.spanNeeded = +(hi-lo).toFixed(3);   /* 0.526 → 中央 53% */
      out.gesture.edgesOk = out.gesture.left.ok && out.gesture.right.ok && out.gesture.top.ok && out.gesture.bottom.ok;
    }

    /* 跳过片头 → 地面 */
    for (var k=0;k<90 && GX.mode()!=='ground';k++){ var sk=document.getElementById('introSkip'); if(sk)sk.click(); await sleep(200); }
    await sleep(500);
    if (GX.mode()!=='ground') return fail('not-ground');

    /* #21 找星标注 */
    var hb=document.getElementById('btnHunt'); if(hb)hb.click();
    for (var w=0;w<40 && !document.getElementById('huntHud').classList.contains('on');w++) await sleep(150);
    await sleep(600);
    var hs = GX.huntState();
    if (!hs.targets.length) return fail('no-hunt-targets');
    var ti = hs.targets[0], wh = GROUND.whereIs(ti);
    out.targetText = document.getElementById('huntTarget').textContent;
    out.bearingText = document.getElementById('huntBearing').textContent;
    out.targetCon = GX.starInfo(ti).con;
    function compassRead(){
      var f=document.getElementById('hcFace'), t=document.getElementById('hcTarget');
      var m=/rotate\(([-\d.]+)/.exec(f.getAttribute('transform')||'');
      return { faceDeg:m?+m[1]:null, tx:+t.getAttribute('cx'), ty:+t.getAttribute('cy') };
    }
    var gs=GROUND.state(), c=compassRead(), a=wh.az*Math.PI/180;
    out.compass = { yaw:+gs.yaw.toFixed(1), faceDeg:c.faceDeg,
      faceOk: Math.abs(((c.faceDeg-gs.yaw+540)%360)-180) < 1.0,
      dotOk: Math.abs(c.tx-(50+44*Math.sin(a)))<0.6 && Math.abs(c.ty-(50-44*Math.cos(a)))<0.6 };

    /* 机制补齐：M2 内核行 → M1 核对卡（引擎复算一致）→ M3 现实杠杆文本 */
    var hk = document.getElementById('huntKernel');
    out.kernel = hk ? hk.textContent : '';
    document.getElementById('huntExit').click();
    await sleep(200);
    var navL = document.querySelector('#nav button[data-sec="light"]'); if (navL) navL.click();
    for (var q=0;q<40 && !(GX.verifyState && GX.verifyState());q++) await sleep(150);
    var vs = GX.verifyState ? GX.verifyState() : null;
    var vcard = document.getElementById('verifyCard') ? document.getElementById('verifyCard').textContent : '';
    if (vs) {
      /* 口径：卡片走的是内核默认角半径（= 拳宽/2）。探针必须用同一默认调用，
         并把「拳宽 == 2×角半径」写成断言——旧版在此硬写 10（缺陷口径：把拳宽当角半径），
         修正后必然不等，那 6 项红是探针预期过期，不是线上回归。 */
      var wc = GROUND.windowCount(vs.anchor);
      var fist = (GROUND.fistWidth ? GROUND.fistWidth() : 10);
      out.verify = { ok: !!wc && wc.count === vs.count && wc.bortle === vs.bortle
                       && Math.abs(wc.limit - vs.limit) < 1e-9
                       && Math.abs(wc.radius * 2 - fist) < 1e-9,
                     count: vs.count, radius: wc ? wc.radius : null, fist: fist,
                     text: vcard.slice(0, 60) };
    } else {
      out.verify = { ok: vcard.indexOf('核对') >= 0, noAnchor: true, text: vcard.slice(0, 60) };
    }
    var navA = document.querySelector('#nav button[data-sec="act"]'); if (navA) navA.click();
    await sleep(500);
    out.actText = (document.getElementById('panelBody') || {}).innerText || '';
    out.cardLine = GX.__cardVerifyLine ? GX.__cardVerifyLine() : '';
    out.cardHooks = { line: typeof GX.__cardVerifyLine, url: typeof GX.__cardDataURL };
    return out;
  } catch(e){ return fail('EXC:'+String((e&&e.message)||e)); }
})()
"""

print('TARGET', URL, 'EXPECT_VER', EXPECT_VER)
proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--use-gl=angle', '--use-angle=swiftshader', '--allow-file-access-from-files',
    '--window-size=1280,820', '--hide-scrollbars', '--disable-extensions', '--mute-audio', URL],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None; rc = 1
def shot(name):
    r = send('Page.captureScreenshot', {'format': 'png'})
    if r.get('data'):
        os.makedirs(OUT, exist_ok=True)
        open(os.path.join(OUT, name), 'wb').write(base64.b64decode(r['data']))
        print('SHOT', name)
try:
    target = None
    for _ in range(160):
        time.sleep(0.25)
        try:
            data = json.loads(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2).read())
        except Exception:
            continue
        for t in data:
            if t.get('type') == 'page' and 'qoder.zone' in t.get('url', ''):
                target = t; break
        if target: break
    if not target:
        print('NO_TARGET'); sys.exit(2)
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=200); ws.settimeout(200)
    mid = [0]
    def send(m, p=None):
        mid[0] += 1; ws.send(json.dumps({'id': mid[0], 'method': m, 'params': p or {}}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get('id') == mid[0]: return msg.get('result', {})
    def ev(e, a=False):
        r = send('Runtime.evaluate', {'expression': e, 'returnByValue': True, 'awaitPromise': a})
        if 'exceptionDetails' in r:
            print('EVAL_ERR', json.dumps(r['exceptionDetails'], ensure_ascii=False)[:500]); return None
        return r.get('result', {}).get('value')
    send('Runtime.enable'); send('Page.enable'); send('Log.enable')
    ready = False
    for _ in range(200):
        if ev("(document.readyState==='complete' && !!window.GX && typeof window.__SIDERA_VER__!=='undefined')") is True:
            ready = True; break
        time.sleep(0.5)
    print('READY', ready)
    res = ev(MAIN, True)
    print('RESULT', json.dumps(res, ensure_ascii=False)[:3500])
    if isinstance(res, dict) and not res.get('fatal'):
        ev("(function(){var hs=GX.huntState();var w=GROUND.whereIs(hs.targets[0]);GROUND.setYaw(w.az);GROUND.setFov(80);return 1;})()")
        time.sleep(1.2)
        shot('live_hunt.png')
    errs = []; warns = []
    while True:
        try: msg = json.loads(ws.recv())
        except Exception: break
        if msg.get('method') == 'Runtime.exceptionThrown':
            errs.append(json.dumps(msg.get('params', {}), ensure_ascii=False)[:300])
        elif msg.get('method') == 'Log.entryAdded':
            e = msg.get('params', {}).get('entry', {}); txt = str(e.get('text', ''))
            if e.get('level') == 'error':
                if 'favicon' in txt.lower() or ('404' in txt and ('media' in txt or 'favicon' in txt)):
                    warns.append('EXPECTED:' + txt[:160])
                else:
                    errs.append('LOG:' + txt[:200])
    print('PAGE_ERRORS', json.dumps(errs, ensure_ascii=False)[:1500])
    print('PAGE_WARNS', json.dumps(warns, ensure_ascii=False)[:600])
    if isinstance(res, dict) and not res.get('fatal'):
        tt = res.get('targetText', ''); bt = res.get('bearingText', ''); comp = res.get('compass', {})
        intro = res.get('intro', {}); gest = res.get('gesture', {}); con = res.get('targetCon')
        conOk = (not con) or ('（' in tt and '座' in tt)
        checks = {
            'versionIsNew': res.get('ver') == EXPECT_VER,
            'servedOverHttps': res.get('protocol') == 'https:',
            'm2KernelLine': '清单由光害决定' in (res.get('kernel') or '') and 'Bortle' in (res.get('kernel') or ''),
            'm1VerifyConsistent': (res.get('verify') or {}).get('ok') is True,
            'm3ActLevers': all(x in (res.get('actText') or '') for x in ['生态环境法典', '光污染防治', '12345', '上海市环境保护条例']),
            'cardVerifyLine': '一拳' in (res.get('cardLine') or '') and '预测' in (res.get('cardLine') or ''),
            'cardHooksLive': (res.get('cardHooks') or {}).get('line') == 'function' and (res.get('cardHooks') or {}).get('url') == 'function',
            'introPlate': intro.get('plate') is True,
            'introReadout': intro.get('readout') is True,
            'introWordmarkSolid': wordmark_solid(intro),
            'introZeroLetterSpans': intro.get('letterSpans') == 0,
            'introNoGoldRule': intro.get('rule') == 0,
            'introNoCenterScrim': intro.get('scrim') is False,
            'introThreeLines': intro.get('lines') is True,
            'introLeftAligned': intro.get('align') in ('left', 'start'),
            'introTightTracking': isinstance(intro.get('tracking'), (int, float)) and intro.get('tracking') < 0,
            'introAsymmetricLeft': isinstance(intro.get('leftRatio'), (int, float)) and intro.get('leftRatio') < 0.30,
            'gestureHook': gest.get('hasHook') is True,
            'gestureDragHooks': gest.get('hasDragHooks') is True,
            'gestureCenter': (gest.get('center') or {}).get('ok') is True,
            'gestureEdges': gest.get('edgesOk') is True,
            'targetHasMagWord': any(x in tt for x in ['极亮','很亮','中等亮度','偏暗']),
            'targetHasCon': conOk,
            'bearingHasTurn': any(x in bt for x in ['向右转','向左转','正对目标方向']),
            'bearingHasAltBand': any(x in bt for x in ['贴近地平','低空','半空','近头顶']),
            'compassFace': comp.get('faceOk') is True,
            'compassDot': comp.get('dotOk') is True,
            'noRuntimeErrors': not errs,
        }
        ok = all(bool(v) for v in checks.values())
        print('CHECKS', json.dumps(checks, ensure_ascii=False))
        print('VERDICT', 'PASS' if ok else 'FAIL')
        rc = 0 if ok else 1
    else:
        print('VERDICT', 'FAIL', (res or {}).get('fatal'))
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    proc.terminate()
    try: proc.wait(timeout=5)
    except Exception: proc.kill()
sys.exit(rc)