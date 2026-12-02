#!/usr/bin/env python3
"""手势拖拽/滑屏取证：真模型 + 生产代码 act()，合成关键点喂进 __feed。

证明三件事（任何一步失败即 exit 1）：
  1. 食指+中指并拢、整手上移 → #panelBody.scrollTop 必须增加；手停住 → 不再变化（死区）
  2. 指住滑杆 #bortle 必须「抓住」并左右拖动取值（走 input 事件），且与 Bortle 内核同步
  3. 指住分界线把手必须抓住并左右拖动，GROUND.splitInfo().x 必须跟指尖屏幕位置一致
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection, WebSocketTimeoutException

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = os.environ.get('URL') or 'http://127.0.0.1:8765/index.html?selftest=1'
W, H = '1240', '820'
PORT = 9500 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcdrag')

MAIN = r"""
(async function () {
  var out = { steps: [] };
  function fail(m) { out.fatal = m; return out; }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  try {
    if (!(window.GESTURE && window.GX && window.GROUND)) return fail('app-not-ready');
    for (var k = 0; k < 60 && GX.mode() !== 'ground'; k++) {
      var sk = document.getElementById('introSkip');
      if (sk) sk.click();
      await sleep(250);
    }
    if (GX.mode() !== 'ground') return fail('still-in-space-mode');

    /* 真点一次「手势」按钮：让模型真正加载（__detect 需要 state.lm） */
    var fab = document.getElementById('gestFab');
    if (!fab) return fail('no-gesture-button');
    fab.classList.add('show');
    fab.click();
    for (var i = 0; i < 400 && !GESTURE.active(); i++) await sleep(100);
    if (!GESTURE.active()) return fail('gesture-never-became-active');
    await sleep(800);

    var det = await GESTURE.__detect('/_shots/hand4.jpg');
    if (det.err) return fail('detect-error:' + det.err);
    if (!det.lm || det.lm.length !== 21) return fail('hand-not-21');
    var L = det.lm;

    /* 停掉实时循环：注入姿势与读数一一对应，不会被摄像头帧打断 */
    GESTURE.stop();
    await sleep(300);

    /* ---------- 姿势构造 ---------- */
    function palmCenter(p) {
      var sx = 0, kk = [0, 5, 9, 13, 17];
      kk.forEach(function (i) { sx += p[i].x; });
      return sx / kk.length;
    }
    function shiftY(p, dy) {
      return p.map(function (q) { return { x: q.x, y: q.y + dy, z: q.z || 0 }; });
    }
    function dist(a, b) { return Math.hypot(a.x - b.x, a.y - b.y, (a.z || 0) - (b.z || 0)); }
    function palmScale(p) { return Math.max(0.04, dist(p[0], p[9])); }
    /* 食指+中指伸直且并拢、无名指与小指收回 —— __twoFinger 必须认它 */
    function twoFingerPose(p) {
      var q = p.map(function (pt, i) {
        if (i === 16) return { x: p[14].x, y: p[14].y, z: p[14].z || 0 };
        if (i === 20) return { x: p[18].x, y: p[18].y, z: p[18].z || 0 };
        return { x: pt.x, y: pt.y, z: pt.z || 0 };
      });
      /* 中指尖(12)贴到食指尖(8)旁：两点相距 < 0.55 掌宽 */
      var t = { x: q[8].x, y: q[8].y - 0.01, z: q[8].z || 0 };
      q[12] = t;
      return q;
    }
    /* 反向解 pointMap：给定目标屏幕坐标 (sx,sy)，让食指尖落上去。
       做法是先摆好「指住」手型（中指/无名指/小指收回），再把整只手平移，
       使食指尖的归一化坐标等于目标 —— 相对形状不变，pointing/pinch 判据不受影响。 */
    function fingerAt(p, sx, sy) {
      var mx = 0.5 + (sx / window.innerWidth - 0.5) / 1.9;
      var my = 0.5 + (sy / window.innerHeight - 0.5) / 1.9;
      var tx = 1 - mx, ty = my;
      var q = p.map(function (pt, i) {
        if (i === 12) return { x: p[10].x, y: p[10].y, z: p[10].z || 0 };
        if (i === 16) return { x: p[14].x, y: p[14].y, z: p[14].z || 0 };
        if (i === 20) return { x: p[18].x, y: p[18].y, z: p[18].z || 0 };
        return { x: pt.x, y: pt.y, z: pt.z || 0 };
      });
      var dx = tx - q[8].x, dy = ty - q[8].y;
      return q.map(function (pt) { return { x: pt.x + dx, y: pt.y + dy, z: pt.z || 0 }; });
    }
    function feedN(pose, n) {
      var last = null;
      for (var j = 0; j < n; j++) last = GESTURE.__feed(pose, false);
      return last;
    }

    /* ---------- 1) 双指并拢 = 上下滚页 ---------- */
    var TF = twoFingerPose(L);
    out.twoFingerRecognized = GESTURE.__twoFinger(TF) === true;
    if (!out.twoFingerRecognized) return fail('twofinger-not-recognized');

    /* 用真实导航按钮打开侧栏（light 节），确认 #panelBody 可滚 */
    var nav = document.querySelector('#nav button[data-sec="light"]');
    if (!nav) return fail('no-light-nav');
    nav.click();
    await sleep(600);
    var pb = document.getElementById('panelBody');
    out.panel = { open: document.getElementById('panel').classList.contains('open'),
                  scrollable: pb.scrollHeight > pb.clientHeight + 4 };
    if (!out.panel.open || !out.panel.scrollable) return fail('panel-not-scrollable');
    pb.scrollTop = 0;
    await sleep(100);

    GESTURE.__feed(TF, true);          /* 锚定 scrollY */
    feedN(TF, 4);
    var s0 = GESTURE.__scroll();
    /* 整手在画面里向上移（c.y 减小）→ scrollTop 必须增大（触摸同向） */
    var ups = [];
    for (var u = 1; u <= 8; u++) ups.push(+u);
    ups.forEach(function () {});
    var trace = [];
    for (var u2 = 1; u2 <= 8; u2++) {
      var P = shiftY(TF, -0.012 * u2);
      if (!GESTURE.__twoFinger(P)) return fail('twofinger-lost-at-' + u2);
      feedN(P, 4);
      trace.push(GESTURE.__scroll().scrollTop);
    }
    await sleep(150);
    var s1 = GESTURE.__scroll();
    /* 死区：手停住不动，再喂 12 帧，scrollTop 必须纹丝不动 */
    var holdPose = shiftY(TF, -0.012 * 8);
    feedN(holdPose, 12);
    var s2 = GESTURE.__scroll();
    out.scroll = { t0: s0.scrollTop, trace: trace, t1: s1.scrollTop,
                   t2: s2.scrollTop, max: s1.max, id: s1.id };

    /* ---------- 2) 指住滑杆 = 拖动取值 ---------- */
    var sl = document.getElementById('bortle');
    var r = sl.getBoundingClientRect();
    out.sliderRect = { x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height) };
    if (!r.width) return fail('slider-not-visible');
    var yMid = r.top + r.height / 2;
    var before = sl.value;
    /* 先指到滑杆右端（Bortle 大） */
    var PR = fingerAt(L, r.left + r.width * 0.92, yMid, false);
    var pinchAtTarget = dist(PR[4], PR[8]) / palmScale(PR);
    out.pinchAtTarget = +pinchAtTarget.toFixed(3);
    GESTURE.__feed(PR, true);
    feedN(PR, 14);                     /* curMX 平滑收敛 */
    var dR1 = GESTURE.__drag();
    var vRight = sl.value;
    /* 再拖到左端 */
    var PL = fingerAt(L, r.left + r.width * 0.08, yMid, false);
    feedN(PL, 14);
    var dR2 = GESTURE.__drag();
    var vLeft = sl.value;
    await sleep(200);                  /* 等 app 侧 input 监听把 Bortle 落进内核 */
    out.range = { drag1: dR1, drag2: dR2, before: before, vRight: vRight, vLeft: vLeft,
                  min: sl.min, max: sl.max, step: sl.step, gx: GX.getBortle(),
                  kind: (GESTURE.__state().kind || '') };

    /* ---------- 3) 指住分界线把手 = 拖动分界 ---------- */
    GX.setBortle(8);
    var btnSplit = document.getElementById('btnSplit');
    if (!btnSplit) return fail('no-split-button');
    btnSplit.click();
    await sleep(600);
    var bar = document.getElementById('splitBar');
    if (!bar.classList.contains('on')) return fail('split-not-on');
    var grip = bar.querySelector('.grip');
    var gr = grip.getBoundingClientRect();
    out.gripRect = { x: Math.round(gr.left), y: Math.round(gr.top), w: Math.round(gr.width), h: Math.round(gr.height) };
    if (!gr.width) return fail('grip-not-visible');
    var gy = gr.top + gr.height / 2;
    var x0 = GROUND.splitInfo().x;
    var PG = fingerAt(L, gr.left + gr.width / 2, gy, false);
    GESTURE.__feed(PG, true);
    feedN(PG, 10);
    var dS1 = GESTURE.__drag();
    var x1 = GROUND.splitInfo().x;
    /* 向右拖 220px：splitInfo().x 必须跟到 ≈ (抓点+220)/innerWidth */
    var PG2 = fingerAt(L, gr.left + gr.width / 2 + 220, gy, false);
    feedN(PG2, 10);
    var dS2 = GESTURE.__drag();
    var x2 = GROUND.splitInfo().x;
    var expect2 = (gr.left + gr.width / 2 + 220) / window.innerWidth;
    out.split = { x0: +x0.toFixed(3), x1: +x1.toFixed(3), x2: +x2.toFixed(3),
                  expect2: +expect2.toFixed(3), drag1: dS1, drag2: dS2,
                  barLeft: bar.style.left };

    /* ---------- 4) 松开（张掌）必须放下抓手，不会一路拖着走 ---------- */
    var OPEN = L.map(function (pt) { return { x: pt.x, y: pt.y, z: pt.z || 0 }; });
    /* hand4.jpg 本身就是一只张开的手 */
    feedN(OPEN, 6);
    var dAfterRelease = GESTURE.__drag();
    var x3 = GROUND.splitInfo().x;
    feedN(OPEN, 8);
    out.release = { drag: dAfterRelease, x3: +x3.toFixed(3),
                    x4: +GROUND.splitInfo().x.toFixed(3) };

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
    '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream',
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
        print('NO_TARGET')
        sys.exit(2)

    ws = create_connection(target['webSocketDebuggerUrl'], timeout=180)
    ws.settimeout(180)
    mid = [0]
    events = []

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get('id') == mid[0]:
                return msg.get('result', {})
            if msg.get('method') in ('Runtime.exceptionThrown', 'Log.entryAdded'):
                events.append(msg)

    def ev(expr, awaitp=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': awaitp})
        if 'exceptionDetails' in r:
            print('EVAL_ERR', json.dumps(r['exceptionDetails'], ensure_ascii=False)[:600])
            return None
        return r.get('result', {}).get('value')

    send('Runtime.enable')
    send('Page.enable')
    send('Log.enable')

    ready = False
    for _ in range(120):
        v = ev("!!(window.GESTURE && window.GX && window.GROUND && typeof GESTURE.__twoFinger === 'function')")
        if v is True:
            ready = True
            break
        time.sleep(0.5)
    print('HOOKS_READY', ready)
    if not ready:
        print('VERDICT', 'FAIL')
        sys.exit(1)

    res = ev(MAIN, True)
    if isinstance(res, str):
        try:
            res = json.loads(res)
        except Exception:
            pass
    print('RESULT', json.dumps(res, ensure_ascii=False)[:4200])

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
        sc = res.get('scroll') or {}
        rg = res.get('range') or {}
        sp = res.get('split') or {}
        rl = res.get('release') or {}
        trace = sc.get('trace') or []
        checks = {
            'twoFingerRecognized': res.get('twoFingerRecognized') is True,
            'panelScrollable': (res.get('panel') or {}).get('scrollable') is True,
            # 上滑=滚下去：scrollTop 单调增，且确实动了 >80px
            'scrollUp': len(trace) == 8 and all(b >= a for a, b in zip(trace, trace[1:]))
                        and (sc.get('t1', 0) - sc.get('t0', 0)) > 80,
            # 死区：手停住 12 帧后 scrollTop 不再变
            'scrollDead': abs(sc.get('t2', 0) - sc.get('t1', 0)) < 2,
            # 指住滑杆：抓住（drag.range=bortle）、右端值 > 左端值、且都落在 min/max
            'rangeLatch': (rg.get('drag1') or {}).get('range') == 'bortle'
                          and (rg.get('drag2') or {}).get('range') == 'bortle',
            'rangeValues': float(rg.get('vRight') or 0) > float(rg.get('vLeft') or 0)
                           and float(rg.get('vLeft') or 99) >= float(rg.get('min') or 0),
            # input 事件真的进了内核：GX.getBortle() 与滑杆当前值一致
            'rangeKernel': str(rg.get('gx')) == str(rg.get('vLeft')),
            # 指住分界线把手：抓住且 splitInfo().x 跟到指尖屏幕位置
            'splitLatch': (sp.get('drag1') or {}).get('split') is True
                          and (sp.get('drag2') or {}).get('split') is True,
            'splitFollow': abs((sp.get('x2') or 0) - (sp.get('expect2') or 0)) < 0.03
                           and abs((sp.get('x2') or 0) - (sp.get('x1') or 0)) > 0.1,
            # 张掌松开：抓手必须放下，分界线不再跟着漂
            'release': (rl.get('drag') or {}).get('split') is False
                       and abs((rl.get('x4') or 0) - (rl.get('x3') or 0)) < 0.005,
        }
        print('CHECKS', json.dumps(checks, ensure_ascii=False))
        ok = all(checks.values())
        print('VERDICT', 'PASS' if ok else 'FAIL')
        rc = 0 if ok else 1
    else:
        print('CHECKS', '{}')
        print('VERDICT', 'FAIL')
finally:
    try:
        if ws:
            ws.close()
    except Exception:
        pass
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()
sys.exit(rc)
