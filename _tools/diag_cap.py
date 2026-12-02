#!/usr/bin/env python3
"""诊断：字幕在页内计算 opacity 与截图是否一致（软件渲染下 CSS transition 是否提交）。"""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = 'file:///' + os.path.join(ROOT, '_preview', 'navigator.html').replace('\\', '/')
PORT = 9800 + (os.getpid() % 150)
profile = tempfile.mkdtemp(prefix='qccap')
proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
try:
    target = None
    for _ in range(60):
        try:
            lst = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2))
            target = next((t for t in lst if t.get('type') == 'page' and 'navigator' in t.get('url', '')), None)
            if target: break
        except Exception: pass
        time.sleep(0.5)
    if not target: raise SystemExit('no target')
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=30)
    mid = [0]
    def send(m, p=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': m, 'params': p or {}}))
        while True:
            r = json.loads(ws.recv())
            if r.get('id') == mid[0]: return r
    def ev(e):
        return send('Runtime.evaluate', {'expression': e, 'returnByValue': True}).get('result', {}).get('result', {}).get('value')
    send('Runtime.enable'); send('Page.enable')
    for _ in range(60):
        if ev('!!window.__NAV__'): break
        time.sleep(0.5)
    time.sleep(1.0)
    # 进站并立即在页内读 opacity / rect / class
    r = ev('(function(){__NAV__.enterStop(0);var c=document.getElementById("cap");var s=getComputedStyle(c);var b=c.getBoundingClientRect();'
           'return {on:c.classList.contains("on"),op:s.opacity,trans:s.transitionDuration,x:b.x,y:b.y,w:b.width,h:b.height};})()')
    print('AT_ENTER', json.dumps(r))
    time.sleep(0.5)
    r2 = ev('(function(){var c=document.getElementById("cap");var s=getComputedStyle(c);var b=c.getBoundingClientRect();'
            'return {on:c.classList.contains("on"),op:s.opacity,x:b.x,y:b.y,w:b.width,h:b.height};})()')
    print('AT_0.5s', json.dumps(r2))
    shot = send('Page.captureScreenshot', {'format': 'png'})
    with open(os.path.join(ROOT, '_shots', 'diag_cap.png'), 'wb') as f:
        f.write(base64.b64decode(shot['result']['data']))
    r3 = ev('(function(){var c=document.getElementById("cap");return {on:c.classList.contains("on"),op:getComputedStyle(c).opacity};})()')
    print('AT_SHOT', json.dumps(r3))
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    proc.terminate()