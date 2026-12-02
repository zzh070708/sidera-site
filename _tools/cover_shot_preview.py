# -*- coding: utf-8 -*-
"""封面底图预览取数：在线上新版本拍一张 1280x720 的光害对照面板。

只写 _scratch/cover_preview/，不碰 _shots/ 里的历史证据，也不改任何材料。
拍完自检两件事：版本号是被验的那一版、顶栏品牌位文案已是「星阑归序」。
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, '_scratch', 'cover_preview')
os.makedirs(OUT, exist_ok=True)
BASE = 'https://sidera-ex97vduzzp1.qoder.zone'
URL = BASE + '?selftest=1&shot=1'
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9300 + (os.getpid() % 150)
profile = tempfile.mkdtemp(prefix='qccov')

proc = subprocess.Popen([
    EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--use-gl=angle', '--use-angle=swiftshader', '--allow-file-access-from-files',
    '--window-size=1280,760', '--hide-scrollbars', '--disable-extensions',
    '--mute-audio', URL], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

rc = 1
ws = None
try:
    target = None
    for _ in range(120):
        time.sleep(0.25)
        try:
            data = json.loads(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2).read())
        except Exception:
            continue
        for t in data:
            if t.get('type') == 'page' and 'sidera-ex97vduzzp1' in t.get('url', ''):
                target = t
                break
        if target:
            break
    if not target:
        print('NO_TARGET')
        sys.exit(2)

    ws = create_connection(target['webSocketDebuggerUrl'], timeout=240)
    ws.settimeout(240)
    mid = [0]

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get('id') == mid[0]:
                return msg.get('result', {})
            if msg.get('method'):
                pass

    def ev(expr, awaitp=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': awaitp})
        if 'exceptionDetails' in r:
            print('EVAL_ERR', json.dumps(r['exceptionDetails'], ensure_ascii=False)[:500])
            return None
        return r.get('result', {}).get('value')

    send('Runtime.enable')
    send('Page.enable')

    ready = None
    for _ in range(120):
        ready = ev('(function(){return window.__SIDERA_VER__ && window.GX ? window.__SIDERA_VER__ : null})()')
        if ready:
            break
        time.sleep(0.5)
    if not ready:
        print('NOT_READY')
        sys.exit(2)
    print('VER', ready)

    MODE = os.environ.get('MODE') or 'light'
    JS_LIGHT = r"""(async function(){
      function s(ms){return new Promise(function(r){setTimeout(r,ms);});}
      for(var k=0;k<90&&GX.mode()!=='ground';k++){var sk=document.getElementById('introSkip');if(sk)sk.click();await s(200);}
      await s(800);
      var n=document.querySelector('#nav button[data-sec="light"]');if(n)n.click();
      await s(1500);
      var b=(document.querySelector('#brand .zh')||{}).textContent||'';
      var e=(document.querySelector('#brand .en')||{}).textContent||'';
      return JSON.stringify({mode:GX.mode(),bortle:GX.getBortle(),brand:b,en:e,
                             count:(document.querySelector('#brand')||{}).innerText||''});
    })()"""
    JS_SPLIT = r"""(async function(){
      function s(ms){return new Promise(function(r){setTimeout(r,ms);});}
      for(var k=0;k<90&&GX.mode()!=='ground';k++){var sk=document.getElementById('introSkip');if(sk)sk.click();await s(200);}
      await s(800);
      var n=document.querySelector('#nav button[data-sec="light"]');if(n)n.click();
      await s(1200);
      var bs=document.getElementById('btnSplit');if(bs)bs.click();
      await s(1800);
      var b=(document.querySelector('#brand .zh')||{}).textContent||'';
      return JSON.stringify({mode:GX.mode(),bortle:GX.getBortle(),brand:b,
                             split:(window.GROUND&&GROUND.splitInfo)?GROUND.splitInfo():null});
    })()"""
    goto = JS_SPLIT if MODE == 'split' else JS_LIGHT
    st = json.loads(ev(goto, True))
    print('STATE', json.dumps(st, ensure_ascii=False))

    if os.environ.get('CLEAN') == '1':
        ev("""(function(){
          var st=document.createElement('style'); st.id='shotClean';
          st.textContent='#xzLayer,#xzCap{display:none !important}';
          document.head.appendChild(st); return 'ok';
        })()""")
        time.sleep(1.0)
        hidden = ev("""(function(){var o={};
          ['xzLayer','xzCap'].forEach(function(i){var e=document.getElementById(i);
            o[i]= e ? getComputedStyle(e).display : 'absent';});
          return JSON.stringify(o);})()""")
        print('HIDDEN', hidden)
        if '"none"' not in hidden:
            print('VERDICT: FAIL')
            print('  [FAIL] 领航员图层未被隐藏（rAF 会重画 display）：', hidden)
            sys.exit(1)

    SHOT_W = int(os.environ.get('W') or 1280)
    SHOT_H = int(os.environ.get('H') or 720)
    send('Emulation.setDeviceMetricsOverride',
         {'width': SHOT_W, 'height': SHOT_H, 'deviceScaleFactor': 1, 'mobile': False})
    time.sleep(1.2)
    shot = send('Page.captureScreenshot', {'format': 'png', 'clip':
                                           {'x': 0, 'y': 0, 'width': SHOT_W, 'height': SHOT_H, 'scale': 1}})
    raw = base64.b64decode(shot['data'])
    f = os.path.join(OUT, 'cover_%s_%s%s_%dx%d.png' % (
        MODE, ready, '_clean' if os.environ.get('CLEAN') == '1' else '', SHOT_W, SHOT_H))
    open(f, 'wb').write(raw)
    print('SHOT', f, len(raw), 'bytes')

    bad = []
    if st['brand'] != '星阑归序':
        bad.append('品牌位文案不是星阑归序：%r' % st['brand'])
    if 'SIDERA' in (st.get('count') or st.get('brand') or '').upper():
        bad.append('品牌位仍带旧名：%r' % st)
    if len(raw) < 30000:
        bad.append('截图疑似空白：%d bytes' % len(raw))
    if bad:
        print('VERDICT: FAIL')
        for b in bad:
            print('  [FAIL]', b)
        rc = 1
    else:
        print('VERDICT: ALL PASS')
        rc = 0
except Exception as e:
    print('ERR', type(e).__name__, e)
    rc = 1
finally:
    try:
        if ws:
            ws.close()
    except Exception:
        pass
    proc.terminate()
sys.exit(rc)
