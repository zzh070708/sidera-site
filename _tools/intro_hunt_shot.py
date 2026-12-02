#!/usr/bin/env python3
"""现状取证：片头各阶段 + 找星 HUD。不改动页面，只截图供评审。"""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = os.environ.get('URL') or 'http://127.0.0.1:8765/index.html?selftest=1'
OUT = os.path.join(ROOT, '_shots')
PORT = 9860 + (os.getpid() % 60)
profile = tempfile.mkdtemp(prefix='qcintro')
proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--use-gl=angle', '--use-angle=swiftshader', '--allow-file-access-from-files',
    '--window-size=1280,820', '--hide-scrollbars', '--disable-extensions', '--mute-audio', URL],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
def shot(name):
    r = send('Page.captureScreenshot', {'format': 'png'})
    png = base64.b64decode(r['data'])
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, name), 'wb').write(png)
    print('SHOT', name, len(png))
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
                target = t; break
        if target: break
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=120); ws.settimeout(120)
    mid = [0]
    def send(m, p=None):
        mid[0] += 1; ws.send(json.dumps({'id': mid[0], 'method': m, 'params': p or {}}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get('id') == mid[0]: return msg.get('result', {})
    def ev(e, a=False):
        r = send('Runtime.evaluate', {'expression': e, 'returnByValue': True, 'awaitPromise': a})
        return r.get('result', {}).get('value')
    send('Runtime.enable'); send('Page.enable')
    for _ in range(160):
        if ev("(document.readyState==='complete' && !!window.GX && typeof window.__SIDERA_VER__!=='undefined')") is True: break
        time.sleep(0.5)
    t_ready = time.time()
    for wait, name in [(1.0, 'cur_intro_1.png'), (3.0, 'cur_intro_2.png'), (4.0, 'cur_intro_3.png'), (4.0, 'cur_intro_title.png')]:
        time.sleep(wait)
        print('STAGE', name, 'intro=', ev("window.__SIDERA_INTRO__"), 'elapsed=%.1f' % (time.time() - t_ready))
        shot(name)
    # 退片头 → 开找星
    for _ in range(60):
        ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
        time.sleep(0.3)
        if ev("(GX.mode()==='ground' && window.__SIDERA_INTRO__===false)") is True: break
    ev("(function(){var b=document.getElementById('btnHunt');if(b)b.click();return 1;})()")
    for _ in range(30):
        time.sleep(0.3)
        if ev("!!document.getElementById('huntHud').classList.contains('on')") is True: break
    time.sleep(1.0)
    print('HUNT_TARGET', ev("document.getElementById('huntTarget').textContent"))
    print('HUNT_HINT', ev("document.getElementById('huntHint').textContent"))
    shot('cur_hunt.png')
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    proc.terminate()