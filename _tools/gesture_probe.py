#!/usr/bin/env python3
"""手势链路取证：真模型 + 真相机(假设备) + 生产代码 act()。

做四件事，任何一步失败即 exit 1：
  1. 在 http://127.0.0.1 上打开站点，点「手势」，确认真的拿到摄像头轨道并进入 active
  2. 用页面自己加载的 HandLandmarker 对一张真实手掌照片推理，必须得到 21 个关键点；
     再对一张没有手的图推理，必须得到 0 个（证明不是「永远说有手」）
  3. 把真实关键点喂进生产代码的 act()：
     张掌「滑动」必须转视角（地面 yaw / 宇宙 az），且绝不能顺手改 Bortle；
     捏合是「连续变焦」——两指张开期间视场/视距必须持续收窄（一直放大），
     两指捏紧期间必须持续放宽（一直缩小），而不是只动一下；
     指住 0.9 秒必须走到空间拾取
  4. 全程不得向任何第三方域名发请求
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
OUT = os.environ.get('OUT') or os.path.join(ROOT, '_shots', 'gesture_live.png')
W, H = '1240', '820'
PORT = 9500 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcgest')
EXTRA = []
FAKE_Y4M = os.environ.get('FAKE_Y4M')
if FAKE_Y4M:
    EXTRA.append('--use-file-for-fake-video-capture=' + FAKE_Y4M)

MAIN = r"""
(async function () {
  var out = { steps: [] };
  function fail(m) { out.fatal = m; return out; }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  try {
    out.protocol = location.protocol;
    out.secure = !!window.isSecureContext;
    out.ready = !!(window.GESTURE && window.GX && window.GROUND);
    if (!out.ready) return fail('app-not-ready');

    /* 跳过片头，进入地面幕。
       按钮的监听器由 app.js 末尾绑定，可能晚于前面的脚本就绪，
       所以反复点、直到真的切到 ground，而不是睡一个固定时长赌它绑好了。 */
    for (var k = 0; k < 60 && GX.mode() !== 'ground'; k++) {
      var sk = document.getElementById('introSkip');
      if (sk) sk.click();
      await sleep(250);
    }
    await sleep(600);
    out.mode = GX.mode();
    if (out.mode !== 'ground') return fail('still-in-space-mode');

    /* 真点一次 UI 按钮，走用户路径而不是直接调 GESTURE.start() */
    var fab = document.getElementById('gestFab');
    if (!fab) return fail('no-gesture-button');
    fab.classList.add('show');
    fab.click();

    for (var i = 0; i < 400 && !GESTURE.active(); i++) {
      await sleep(100);
    }
    out.active = GESTURE.active();
    if (!out.active) return fail('gesture-never-became-active');
    await sleep(1200);
    out.state = GESTURE.__state ? GESTURE.__state() : null;
    out.hud = (function () {
      var h = document.getElementById('gestHud');
      return h ? { on: h.classList.contains('on'),
                   status: (document.getElementById('gestStatus') || {}).textContent || '',
                   read: (document.getElementById('gestRead') || {}).textContent || '' } : null;
    })();
    out.video = (function () {
      var v = document.getElementById('gestVideo');
      if (!v) return null;
      var s = v.srcObject;
      var t = s && s.getVideoTracks ? s.getVideoTracks() : [];
      return { w: v.videoWidth, h: v.videoHeight, ready: v.readyState,
               tracks: t.length, label: t.length ? t[0].label : '',
               live: t.length ? t[0].readyState === 'live' : false };
    })();

    /* 实时链路：不注入关键点，让摄像头画面里那只自己动的手去转天/变焦。
       新模型下张掌滑动改 yaw、捏合改 fov（不再拨 Bortle），所以追踪 yaw/fov。 */
    var yawStart = GX.groundState().yaw, fovStart = GX.groundState().fov, kinds = {}, trace = [];
    for (var q = 0; q < 34; q++) {
      await sleep(100);
      var stq = GESTURE.__state ? GESTURE.__state() : null;
      if (stq && stq.kind) kinds[stq.kind] = (kinds[stq.kind] || 0) + 1;
      trace.push(+GX.groundState().yaw.toFixed(2));
    }
    out.live = { yaw0: +yawStart.toFixed(2), yaw1: +GX.groundState().yaw.toFixed(2),
                 fov0: +fovStart.toFixed(2), fov1: +GX.groundState().fov.toFixed(2),
                 kinds: kinds, trace: trace,
                 read: (document.getElementById('gestRead') || {}).textContent || '' };

    /* 真模型：手掌照片应当识别出 21 个关键点 */
    out.detHand = await GESTURE.__detect('/_shots/hand4.jpg');
    if (out.detHand.err) return fail('detect-error:' + out.detHand.err);
    /* 反证：没有手的画面必须得到 0 个点 */
    out.detNone = await GESTURE.__detect('/_shots/verify_all.png');
    if (!out.detHand.lm || out.detHand.lm.length !== 21) return out;

    /* 注入测法：先停掉实时循环，注入的姿势与读数才一一对应，不会被摄像头帧打断 */
    GESTURE.stop();
    await sleep(300);

    var L = out.detHand.lm;
    function palmCenter(p) {
      var sx = 0, kk = [0, 5, 9, 13, 17];
      kk.forEach(function (i) { sx += p[i].x; });
      return sx / kk.length;
    }
    /* 把手整体平移到画面某个横向位置：原始相机坐标 cx 越小 = 镜像预览里越靠右 */
    function poseAt(cx) {
      var d = cx - palmCenter(L);
      return L.map(function (p) { return { x: p.x + d, y: p.y, z: p.z || 0 }; });
    }
    /* 把手整体绕手腕转 deg 度（图像坐标，y 轴朝下）。
       「转手」读的是手腕→中指根的倾角，所以这能精确地制造一个纯转动、
       而手腕位置（光污染旋钮的基准）一动不动。 */
    function rotatePose(p, deg) {
      var a = deg * Math.PI / 180, ca = Math.cos(a), sa = Math.sin(a);
      var ox = p[0].x, oy = p[0].y;
      return p.map(function (q) {
        var dx = q.x - ox, dy = q.y - oy;
        return { x: ox + dx * ca - dy * sa, y: oy + dx * sa + dy * ca, z: q.z || 0 };
      });
    }
    function feedN(pose, n) {
      var last = null;
      for (var j = 0; j < n; j++) last = GESTURE.__feed(pose, false);
      return last;
    }
    /* 把拇指尖(4)与食指尖(8)的距离改成掌宽的 ratio 倍，其余不变 */
    function setPinch(p, ratio) {
      var s = Math.hypot(p[0].x - p[9].x, p[0].y - p[9].y, (p[0].z || 0) - (p[9].z || 0));
      var a = p[4], b = p[8];
      var mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2, mz = ((a.z || 0) + (b.z || 0)) / 2;
      var dx = b.x - a.x, dy = b.y - a.y, dz = (b.z || 0) - (a.z || 0);
      var d = Math.hypot(dx, dy, dz) || 1, half = s * ratio / 2;
      return p.map(function (q, i) {
        if (i === 4) return { x: mx - dx / d * half, y: my - dy / d * half, z: mz - dz / d * half };
        if (i === 8) return { x: mx + dx / d * half, y: my + dy / d * half, z: mz + dz / d * half };
        return { x: q.x, y: q.y, z: q.z || 0 };
      });
    }
    /* 变焦姿势：拇指+食指张开到 ratio，但中指/无名指/小指收回 ——
       真实手势是「两指张开」而非整掌张开；整掌张开会被 act() 当成退出变焦。
       收回三指后 openPalm()=false，捏合状态保持，zoomFrame 才能持续积分。 */
    function zoomPose(p, ratio) {
      var q = setPinch(p, ratio);
      return q.map(function (pt, i) {
        if (i === 12) return { x: p[10].x, y: p[10].y, z: p[10].z || 0 };
        if (i === 16) return { x: p[14].x, y: p[14].y, z: p[14].z || 0 };
        if (i === 20) return { x: p[18].x, y: p[18].y, z: p[18].z || 0 };
        return pt;
      });
    }
    /* 食指伸直、中指与无名指收回 —— 只用来验证「指住」分支的派发 */
    function pointingPose(p) {
      return p.map(function (q, i) {
        if (i === 12) return { x: p[10].x, y: p[10].y, z: p[10].z || 0 };
        if (i === 16) return { x: p[14].x, y: p[14].y, z: p[14].z || 0 };
        return { x: q.x, y: q.y, z: q.z || 0 };
      });
    }

    /* ---- 地面幕：张掌「滑动」= 转天（恢复滑动操控），且绝不能顺手拨光污染 ---- */
    var bSlide0 = GX.getBortle();
    var leftPose = poseAt(0.62);    // 锚点
    var rightPose = poseAt(0.30);   // 镜像后手向右滑
    GESTURE.__feed(leftPose, true);
    feedN(leftPose, 5);
    await sleep(400);
    var yawA = GX.groundState().yaw;
    feedN(rightPose, 16);
    await sleep(700);
    var yawB = GX.groundState().yaw;
    out.groundSlide = { yawA: +yawA.toFixed(2), yawB: +yawB.toFixed(2),
                        dyaw: +(yawB - yawA).toFixed(2), b0: bSlide0, b1: GX.getBortle() };

    /* 手抖死区：锚点附近极小位移（< 0.0012 归一化）不能转天。
       先轮询等上一段滑动真正落位（yaw 连续多次不再变化），否则量到的是残余收敛不是手抖。
       地面 yaw 每帧只追 18%，软件渲染低帧率下要数秒才收敛，固定 sleep 会赌输。 */
    var yawPrev = GX.groundState().yaw, stable = 0;
    for (var wt = 0; wt < 80 && stable < 5; wt++) {
      await sleep(150);
      var yn = GX.groundState().yaw;
      if (Math.abs(yn - yawPrev) < 0.02) stable++; else stable = 0;
      yawPrev = yn;
    }
    GESTURE.__feed(leftPose, true);
    feedN(leftPose, 5);
    await sleep(300);
    var yawQ = GX.groundState().yaw;
    feedN(poseAt(0.6204), 12);
    await sleep(500);
    out.tremor = { dyaw: +(GX.groundState().yaw - yawQ).toFixed(3), settled: stable >= 5 };

    /* ---- 地面幕：捏合 = 连续变焦（张指一直放大 / 收指一直缩小） ----
       分三批喂同一姿势并读视场：只要两指保持张开，视场必须一批比一批小（持续放大），
       而不是只动一下就停。收指同理必须持续放宽。
       先把视场推到 75°（远离 40/88 两端钳制），三批积分才有空间单调变化，
       否则撞到钳制位会让「持续」被误判成「停住」。 */
    GX.groundState();
    GROUND.setFov(75);
    await sleep(1500);
    var fov0 = GX.groundState().fov;
    GESTURE.__feed(zoomPose(L, 0.30), true);   // 捏一下进入变焦（光圈 < 0.38）
    feedN(zoomPose(L, 0.30), 3);
    /* 变焦有 0.3 的 pinchS 平滑，从「捏合位」爬到目标开度要几帧才越过中位；
       每批给足帧数（10）让「持续放大/缩小」进入稳态再读数，避免把平滑爬升误当成停住。 */
    var zIn = [];
    for (var bi = 0; bi < 3; bi++) {
      for (var fi = 0; fi < 10; fi++) { GESTURE.__feed(zoomPose(L, 0.85), false); await sleep(120); }
      zIn.push(+GX.groundState().fov.toFixed(2));
    }
    var zOut = [];
    for (var bo = 0; bo < 3; bo++) {
      for (var fo = 0; fo < 10; fo++) { GESTURE.__feed(zoomPose(L, 0.15), false); await sleep(120); }
      zOut.push(+GX.groundState().fov.toFixed(2));
    }
    out.groundZoom = { fov0: +fov0.toFixed(2), zIn: zIn, zOut: zOut, b: GX.getBortle() };

    /* 同一块屏幕上的读数必须一致：提示卡不能停在落地那一刻的旧数字 */
    out.hint = (function () {
      var card = document.getElementById('firstHint');
      var t = document.getElementById('fhTitle'), d = document.getElementById('fhText');
      var tv = document.getElementById('statView');
      return { shown: !!(card && card.classList.contains('show')),
               title: t ? t.textContent : '', body: d ? d.textContent : '',
               bortle: GX.getBortle(), top: tv ? tv.textContent : '' };
    })();

    /* ---- 宇宙幕：张掌滑动 = 环视（同一套手感），且不改 Bortle ---- */
    GX.setMode('space');
    GX.setView({ logD: -3.32, az: 0.6, el: 0.35, target: [0, 0, 0] });
    GX.setBortle(5);
    await sleep(400);
    var bSpace0 = GX.getBortle();
    GESTURE.__feed(leftPose, true);
    feedN(leftPose, 5);
    var azA = GX.state().az;
    feedN(rightPose, 16);
    var azB = GX.state().az;
    out.spaceSlide = { azA: +azA.toFixed(3), azB: +azB.toFixed(3),
                       daz: +(azB - azA).toFixed(3), b0: bSpace0, b1: GX.getBortle() };

    /* ---- 宇宙幕：捏合 = 沿视距连续推近 / 拉远（以太阳系为中心） ---- */
    GX.setView({ logD: -3.32, az: 0.6, el: 0.35, target: [0, 0, 0] });
    var d0 = GX.state().logD;
    GESTURE.__feed(zoomPose(L, 0.30), true);
    feedN(zoomPose(L, 0.30), 3);
    var dIn = [];
    for (var si = 0; si < 3; si++) {
      for (var fs = 0; fs < 6; fs++) { GESTURE.__feed(zoomPose(L, 0.85), false); await sleep(120); }
      dIn.push(+GX.state().logD.toFixed(3));
    }
    var dOut = [];
    for (var so = 0; so < 3; so++) {
      for (var fso = 0; fso < 6; fso++) { GESTURE.__feed(zoomPose(L, 0.15), false); await sleep(120); }
      dOut.push(+GX.state().logD.toFixed(3));
    }
    out.spaceZoom = { d0: +d0.toFixed(3), dIn: dIn, dOut: dOut, b: GX.getBortle() };

    /* ---- 宇宙幕：指住 0.9 秒 = 选中天体（间谍证明手势真的走到空间拾取） ---- */
    var spy = null, picked = null;
    var origPick = GX.pickAt, origSel = GX.onSelect;
    GX.pickAt = function (x, y) { spy = { x: Math.round(x), y: Math.round(y) }; return { kind: 'star', i: 0 }; };
    GX.onSelect = function (b) { picked = b; };
    var P = pointingPose(L);
    out.pinchRatio = +(Math.hypot(P[4].x - P[8].x, P[4].y - P[8].y, (P[4].z || 0) - (P[8].z || 0)) /
                        Math.hypot(P[0].x - P[9].x, P[0].y - P[9].y, (P[0].z || 0) - (P[9].z || 0))).toFixed(3);
    GESTURE.__feed(P, true);
    await sleep(500);
    GESTURE.__feed(P, false);
    await sleep(900);
    GESTURE.__feed(P, false);
    out.point = { spy: spy, picked: picked };
    GX.pickAt = origPick; GX.onSelect = origSel;

    /* 收尾：回到地面幕并重新打开实时手势，让截图停在「手正在拨动城市灯光」这一刻 */
    GX.setMode('ground');
    await GESTURE.start().catch(function () {});
    for (var s = 0; s < 80 && !GESTURE.active(); s++) await sleep(150);
    await sleep(1200);
    /* 截图前等一帧「张掌」并暂停画面：假设备里的手会扫出画面，
       冻结在这一帧，取证图才停得住「手正握着天空」这件事。
       暂停后仍可能有一帧已排队的回调把状态改成「没手」，所以暂停后要复查、必要时重来。 */
    var vEl = document.getElementById('gestVideo');
    for (var attempt = 0; attempt < 6; attempt++) {
      for (var w = 0; w < 40; w++) {
        var kw = (GESTURE.__state && GESTURE.__state().kind) || '';
        if (kw.indexOf('张掌') >= 0) break;
        await sleep(100);
      }
      try { vEl.pause(); } catch (e) {}
      await sleep(250);
      var k2 = (GESTURE.__state && GESTURE.__state().kind) || '';
      if (k2.indexOf('张掌') >= 0) break;
      try { vEl.play(); } catch (e) {}
    }
    out.shotState = { mode: GX.mode(), active: GESTURE.active(), bortle: GX.getBortle(),
                      kind: (GESTURE.__state && GESTURE.__state().kind) || '',
                      status: (document.getElementById('gestStatus') || {}).textContent || '',
                      read: (document.getElementById('gestRead') || {}).textContent || '' };

    /* 隐私/安全：手势全程不应向任何第三方域名发请求 */
    out.external = (performance.getEntriesByType ? performance.getEntriesByType('resource') : [])
      .map(function (e) { return e.name; })
      .filter(function (n) {
        return n.indexOf(location.origin) !== 0 && n.indexOf('data:') !== 0 && n.indexOf('blob:') !== 0;
      });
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
    '--mute-audio', URL] + EXTRA, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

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

    def ev(expr, awaitp=False, timeout_note=''):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': awaitp})
        if 'exceptionDetails' in r:
            print('EVAL_ERR', timeout_note, json.dumps(r['exceptionDetails'], ensure_ascii=False)[:600])
            return None
        return r.get('result', {}).get('value')

    send('Runtime.enable')
    send('Page.enable')
    send('Log.enable')

    ready = False
    for _ in range(120):
        v = ev("!!(window.GESTURE && window.GX && window.GROUND && document.getElementById('introSkip'))")
        if v is True:
            ready = True
            break
        time.sleep(0.5)
    print('APP_READY', ready)

    res = ev(MAIN, True)
    if isinstance(res, str):
        try:
            res = json.loads(res)
        except Exception:
            pass
    print('RESULT', json.dumps(res, ensure_ascii=False)[:4000])

    shot = send('Page.captureScreenshot', {'format': 'png'})
    data = shot.get('data')
    if data:
        with open(OUT, 'wb') as f:
            f.write(base64.b64decode(data))
        print('WROTE', OUT, os.path.getsize(OUT))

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
    print('PAGE_ERRORS', json.dumps(errs, ensure_ascii=False)[:2000])

    if isinstance(res, dict) and not res.get('fatal'):
        gs = res.get('groundSlide') or {}
        gz = res.get('groundZoom') or {}
        ss = res.get('spaceSlide') or {}
        sz = res.get('spaceZoom') or {}
        pt = res.get('point') or {}
        zIn = gz.get('zIn') or []
        zOut = gz.get('zOut') or []
        dIn = sz.get('dIn') or []
        dOut = sz.get('dOut') or []

        def decreasing(a):
            return len(a) == 3 and a[0] > a[1] > a[2]

        def increasing(a):
            return len(a) == 3 and a[0] < a[1] < a[2]

        checks = {
            'active': res.get('active') is True,
            'hand21': isinstance(res.get('detHand'), dict) and res['detHand'].get('n') == 21,
            'none0': isinstance(res.get('detNone'), dict) and res['detNone'].get('n') == 0,
            'video': res.get('video', {}).get('tracks', 0) >= 1,
            'noExternal': not res.get('external'),
            # 张掌滑动 = 转天（地面 yaw），且绝不能顺手改 Bortle
            'groundSlide': abs(gs.get('dyaw') or 0) > 20 and gs.get('b0') == gs.get('b1'),
            'noTremor': abs((res.get('tremor') or {}).get('dyaw') or 0) < 0.05,
            # 捏合连续变焦：张指三批视场单调收窄（一直放大），收指三批单调放宽（一直缩小）
            'groundZoomIn': decreasing(zIn) and ((gz.get('fov0') or 0) - zIn[2]) > 8,
            'groundZoomOut': increasing(zOut) and (zOut[2] - zIn[2]) > 8,
            'groundZoomBortle': gz.get('b') == gs.get('b0'),
            'hintConsistent': (not (res.get('hint') or {}).get('shown'))
                              or ((res['hint'].get('title') or '').startswith('Bortle ' + str(res['hint'].get('bortle')))
                                  and ('Bortle ' + str(res['hint'].get('bortle'))) in (res['hint'].get('top') or '')),
            # 宇宙幕同一套手感：张掌滑动 = 环视（az），不改 Bortle
            'spaceSlide': abs(ss.get('daz') or 0) > 0.4 and ss.get('b0') == ss.get('b1'),
            # 宇宙捏合 = 沿视距连续推近/拉远（以太阳系为中心）
            'spaceZoomIn': decreasing(dIn) and ((sz.get('d0') or 0) - dIn[2]) > 0.4,
            'spaceZoomOut': increasing(dOut) and (dOut[2] - dIn[2]) > 0.4,
            'pointDispatch': bool(pt.get('spy')) and (pt.get('picked') or {}).get('kind') == 'star',
        }
        ok = all(checks.values())
        if FAKE_Y4M:
            live = res.get('live') or {}
            moved = abs((live.get('yaw1') or 0) - (live.get('yaw0') or 0)) > 1 \
                or abs((live.get('fov1') or 0) - (live.get('fov0') or 0)) > 1
            gestured = any(('张掌' in k) or ('捏合' in k) for k in (live.get('kinds') or {}))
            live_ok = moved and gestured
            print('LIVE_MOVE', 'yaw', live.get('yaw0'), '->', live.get('yaw1'),
                  'fov', live.get('fov0'), '->', live.get('fov1'),
                  'KINDS', json.dumps(live.get('kinds'), ensure_ascii=False))
            checks['liveCamera'] = live_ok
            ok = ok and live_ok
        print('CHECKS', json.dumps(checks, ensure_ascii=False))
        print('VERDICT', 'PASS' if ok else 'FAIL')
        rc = 0 if ok else 1
    else:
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
