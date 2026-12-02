#!/usr/bin/env python3
"""片头取证：验证「太阳系 · 你在这里」锚点在开幕全程不出现，片头结束后银河幕仍正常显示。

不点 skip，直接在 16.6s 片头内多次采样：
  - __SIDERA_INTRO__ === true（片头标志在场）
  - GX.state().anchor === false（锚点强制隐藏）
  - 画布中心亮像素不出现青白团（辅助：centerBright 低）
随后点 skip 退出 → 进宇宙 → 银河尺度：__SIDERA_INTRO__ 应为 false 且 anchor 恢复 True
（证明本次改动没把银河幕的太阳系标记一起改掉）。截图存 _shots/intro_<t>.png。
URL 环境变量可打线上（URL=https://...）。"""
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
LIVE = os.environ.get('URL')
URL = LIVE or 'http://127.0.0.1:8765/index.html?shot=1'
OUTDIR = os.path.join(ROOT, '_shots')
W, H = '1240', '820'
PORT = 9600 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcintro')

# 中心 140x140 亮像素 + 状态探针
PROBE = r"""
(function(){
  if(!window.GX || !GX.canvas || !GX.state) return {notready:true};
  var cv=GX.canvas, c2=document.createElement('canvas');
  c2.width=cv.width; c2.height=cv.height;
  var x=c2.getContext('2d'); x.drawImage(cv,0,0);
  var d=x.getImageData(0,0,c2.width,c2.height).data;
  var cx0=Math.floor(c2.width/2-70),cx1=Math.floor(c2.width/2+70),cy0=Math.floor(c2.height/2-70),cy1=Math.floor(c2.height/2+70);
  var cb=0;
  for(var i=0;i<d.length;i+=4){var L=(d[i]+d[i+1]+d[i+2])/3;
    var px=(i/4)%c2.width, py=Math.floor((i/4)/c2.width);
    if(px>=cx0&&px<cx1&&py>=cy0&&py<cy1&&L>90)cb++;}
  var st=GX.state();
  return {intro:!!window.__SIDERA_INTRO__, anchor:st.anchor, logD:+st.logD.toFixed(3),
          mode:GX.mode(), centerBright:cb, ver:window.__SIDERA_VER__||null};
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
            if t.get('type') != 'page':
                continue
            u = t.get('url', '')
            if LIVE:
                if 'qoder.zone' in u:
                    target = t; break
            elif u.startswith('http') and 'index.html' in u:
                target = t; break
    if not target:
        print('NO_TARGET'); sys.exit(2)
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=120)
    ws.settimeout(120)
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
            print('EVAL_ERR', json.dumps(r['exceptionDetails'], ensure_ascii=False)[:500])
            return None
        return r.get('result', {}).get('value')

    send('Runtime.enable'); send('Page.enable'); send('Log.enable')

    ready = False
    for _ in range(120):
        if ev("!!(window.GX && window.GROUND && document.getElementById('modeBtn'))") is True:
            ready = True; break
        time.sleep(0.5)
    print('APP_READY', ready)
    if not ready:
        sys.exit(2)

    # WS 已连好后重新导航：让 16.6s 片头时钟从此刻起步。
    # （swiftshader 建页 + 建连本身要十几秒，若不 reload，片头会在采样前就跑完。）
    send('Page.navigate', {'url': URL})
    ver = None
    samples = []       # 仅收集片头进行中（intro===True）的帧
    shot_done = False
    miss = 0
    for _ in range(200):
        time.sleep(0.22)
        s = ev(PROBE)
        if not s or s.get('notready'):
            continue
        ver = s.get('ver') or ver
        if s.get('intro') is True:
            miss = 0
            samples.append(s)
            if not shot_done and len(samples) >= 6:        # 片头中段截一张给肉眼复核
                shot = send('Page.captureScreenshot', {'format': 'png'})
                if shot.get('data'):
                    with open(os.path.join(OUTDIR, 'intro_mid.png'), 'wb') as f:
                        f.write(base64.b64decode(shot['data']))
                shot_done = True
        elif samples:
            miss += 1
            if miss >= 4:                                   # 片头确实结束了，收手
                break
    print('INTRO_SAMPLES', len(samples))
    if samples:
        print('FIRST', json.dumps(samples[0], ensure_ascii=False))
        print('LAST', json.dumps(samples[-1], ensure_ascii=False))

    # 退出片头（若还没退）→ 进宇宙 → 银河尺度，确认锚点恢复
    exit_expr = ("(async function(){function sleep(ms){return new Promise(function(r){setTimeout(r,ms);});}"
                 "try{for(var k=0;k<60 && GX.mode()!=='ground';k++){var sk=document.getElementById('introSkip');"
                 "if(sk) sk.click();await sleep(250);}await sleep(1200);"
                 "document.getElementById('modeBtn').click();await sleep(3000);"
                 "GX.setBortle(1);GX.flyTo({logD:4.5,az:0.6,el:0.95,target:[0,0,0],dur:600});await sleep(1000);"
                 "return null;}catch(e){return String(e&&e.message||e);}})()")
    err = ev(exit_expr, True)
    after = ev(PROBE)
    print('AFTER_INTRO', json.dumps(after, ensure_ascii=False), 'err=', err)

    # 断言：片头进行中的每一帧都必须「space 幕 + anchor=False」。
    # anchor 就是引擎里的 SOL_ANCHOR.visible：置 False 后其辉光/定位环/文字三个 sprite
    # 整体不进入渲染，是权威判据。centerBright 只是背景星点，不能区分锚点，故仅打印参考。
    intro_samples_ok = bool(samples) and all(
        s.get('intro') is True and s.get('anchor') is False and s.get('mode') == 'space' for s in samples)
    galaxy_restored = bool(after) and after.get('intro') is False and after.get('anchor') is True
    checks = {
        'introAnchorHidden': intro_samples_ok,
        'galaxyAnchorRestored': galaxy_restored,
    }
    print('CHECKS', json.dumps(checks, ensure_ascii=False))
    print('REF intro_centerBright', [s.get('centerBright') for s in samples][:1],
          '...', [s.get('centerBright') for s in samples][-1:], 'galaxy_centerBright',
          (after or {}).get('centerBright'))
    ok = all(checks.values())
    print('VERDICT', 'PASS' if ok else 'FAIL')
    print('VER', ver)
    rc = 0 if ok else 1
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
