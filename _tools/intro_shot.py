#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""#24 片头去 AI 味取证：非对称星图图册版式 + 真实星数读数。

用 selftest 冻结钩子把四个叙事 beat 变成确定值（不赌时序），每个 beat：
  页内原子求值 freeze(t) -> 等 2 次 rAF 落位 -> 量测 DOM 几何/opacity/真实星数 -> 整页截图。
断言（任一失败 exit 1）：
  结构：标题实心 'SIDERA'、零逐字 span、无金线 rule、无中心暗幕 scrim、页眉 plate 存在。
  版式：plate / title / readout 三者左缘对齐同一栏距，且 < 视口宽 30%（非对称左栏，非居中）。
  字体：标题字距为负（紧排实心衬线），左对齐。
  叙事：Bortle 1->5->9->1；真实星数先 collapse（b1>b9）后回升（lockup>=b1）；城市辉光随之 0->0.9->0。
  字幕：每个 intertitle beat 只有一句在场（其余 opacity<0.05），命名锁版 beat 三句全退。
"""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = os.environ.get('URL') or 'http://127.0.0.1:8765/index.html?selftest=1'
OUT = os.path.join(ROOT, '_shots')
PORT = 9900 + (os.getpid() % 90)
profile = tempfile.mkdtemp(prefix='qcintro24')

BEAT = r"""
(async function (t) {
  var T = window.__SIDERA_INTRO_TEST__;
  if (!T) return { err: 'no-test-hook' };
  T.freeze(t);
  await new Promise(function (res) { requestAnimationFrame(function () { requestAnimationFrame(res); }); });
  function op(id) { var e = document.getElementById(id); if (!e) return null;
    return +parseFloat(e.style.opacity || getComputedStyle(e).opacity || 0).toFixed(3); }
  function rect(id) { var e = document.getElementById(id); if (!e) return null; var r = e.getBoundingClientRect();
    return { l: Math.round(r.left), t: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height) }; }
  var rc = document.getElementById('roCount');
  var zh = document.querySelector('#introTitle .zh');
  var sub = document.querySelector('#introTitle .sub');
  return {
    t: t,
    roCount: rc ? rc.textContent : null,
    roCountNum: rc ? parseInt(rc.textContent.replace(/[^0-9]/g, ''), 10) : null,
    roMeta: (document.getElementById('roMeta') || {}).textContent || null,
    bortle: (window.GX && GX.getBortle) ? GX.getBortle() : null,
    il1: op('il1'), il2: op('il2'), il3: op('il3'),
    titleOp: op('introTitle'),
    subOp: sub ? +parseFloat(sub.style.opacity || 0).toFixed(3) : null,
    readoutOp: op('introReadout'),
    glowOp: op('introGlow'),
    titleRect: rect('introTitle'), readoutRect: rect('introReadout'), plateRect: rect('introPlate'),
    zhText: zh ? zh.textContent.trim() : null,
    zhSpans: document.querySelectorAll('#introTitle .zh span').length,
    zhTracking: zh ? getComputedStyle(zh).letterSpacing : null,
    zhAlign: zh ? getComputedStyle(zh).textAlign : null,
    ruleCount: document.querySelectorAll('#intro .rule, #introTitle .rule').length,
    scrim: !!document.getElementById('introScrim'),
    vw: innerWidth, vh: innerHeight
  };
})(%d)
"""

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
            if t.get('type') == 'page' and t.get('url', '').startswith('http'):
                target = t; break
        if target: break
    if not target:
        print('NO_TARGET'); sys.exit(2)
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=180); ws.settimeout(180)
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
        if ev("(document.readyState==='complete' && !!window.GX && typeof window.__SIDERA_VER__!=='undefined' && !!window.__SIDERA_INTRO_TEST__)") is True:
            ready = True; break
        time.sleep(0.5)
    print('READY', ready)
    if not ready:
        print('VERDICT', 'FAIL', 'not-ready'); sys.exit(1)
    beats = [(2000, 'intro_b1.png'), (4500, 'intro_collapse.png'), (9000, 'intro_b9.png'), (14500, 'intro_lockup.png')]
    states = {}
    for t, name in beats:
        s = ev(BEAT % t, True)
        states[str(t)] = s
        print('BEAT', t, json.dumps(s, ensure_ascii=False)[:600])
        if isinstance(s, dict) and not s.get('err'):
            shot(name)
    errs = []
    while True:
        try: msg = json.loads(ws.recv())
        except Exception: break
        if msg.get('method') == 'Runtime.exceptionThrown':
            errs.append(json.dumps(msg.get('params', {}), ensure_ascii=False)[:300])
        elif msg.get('method') == 'Log.entryAdded':
            e = msg.get('params', {}).get('entry', {}); txt = str(e.get('text', ''))
            if e.get('level') == 'error':
                if 'favicon' in txt.lower(): continue
                errs.append('LOG:' + txt[:200])
    print('PAGE_ERRORS', json.dumps(errs, ensure_ascii=False)[:1200])
    b1 = states.get('2000') or {}; col = states.get('4500') or {}; b9 = states.get('9000') or {}; lock = states.get('14500') or {}
    def num(x): return x.get('roCountNum') if isinstance(x.get('roCountNum'), int) else -1
    tr = lock.get('titleRect') or {}; rr = lock.get('readoutRect') or {}; pr = lock.get('plateRect') or {}
    vw = lock.get('vw') or 1280
    sameLeft = bool(tr) and bool(rr) and bool(pr) and tr.get('l') == rr.get('l') == pr.get('l')
    leftCol = bool(tr) and tr.get('l', 9999) < vw * 0.30
    tracking = lock.get('zhTracking') or '0px'
    checks = {
        'allBeatsCaptured': all(isinstance(states.get(str(t)), dict) and not states[str(t)].get('err') for t, _ in beats),
        'wordmarkSolidSIDERA': lock.get('zhText') == 'SIDERA',
        'zeroLetterSpans': lock.get('zhSpans') == 0,
        'noGoldRule': lock.get('ruleCount') == 0,
        'noCenterScrim': lock.get('scrim') is False,
        'plateExists': bool(pr),
        'leftMarginAligned': sameLeft,
        'asymmetricLeftColumn': leftCol,
        'tightNegativeTracking': float(tracking.replace('px', '') or 0) < 0,
        'wordmarkLeftAligned': lock.get('zhAlign') in ('left', 'start'),
        'bortleNarrative': b1.get('bortle') == 1 and col.get('bortle') == 5 and b9.get('bortle') == 9 and lock.get('bortle') == 1,
        'countCollapses': num(b1) > num(b9) > 0,
        'countRecovers': num(lock) >= num(b1) > 0,
        'glowRisesFalls': b1.get('glowOp', 0) < 0.05 and b9.get('glowOp', 0) > 0.8 and lock.get('glowOp', 0) < 0.05,
        'il1Solo': b1.get('il1', 0) > 0.8 and b1.get('il2', 1) < 0.05 and b1.get('il3', 1) < 0.05,
        'il2Solo': col.get('il2', 0) > 0.8 and col.get('il1', 1) < 0.05 and col.get('il3', 1) < 0.05,
        'il3Solo': b9.get('il3', 0) > 0.8 and b9.get('il1', 1) < 0.05 and b9.get('il2', 1) < 0.05,
        'lockupTitleIn': lock.get('titleOp', 0) > 0.9 and lock.get('subOp', 0) > 0.8,
        'lockupLinesCleared': all(lock.get(k, 0) < 0.05 for k in ('il1', 'il2', 'il3')),
        'lockupReadoutVisible': lock.get('readoutOp', 0) > 0.9,
        'noRuntimeErrors': not errs,
    }
    ok = all(bool(v) for v in checks.values())
    print('CHECKS', json.dumps(checks, ensure_ascii=False))
    print('COUNTS', json.dumps({'b1': num(b1), 'collapse': num(col), 'b9': num(b9), 'lockup': num(lock)}, ensure_ascii=False))
    print('VERDICT', 'PASS' if ok else 'FAIL')
    rc = 0 if ok else 1
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    proc.terminate()
    try: proc.wait(timeout=5)
    except Exception: proc.kill()
sys.exit(rc)