# -*- coding: utf-8 -*-
"""语泡可见性诊断：量 #xzCap 的真实几何/计算样式/遮挡关系，不靠猜。"""
import json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = os.environ.get('URL') or ('file:///' + os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'index.html').replace('\\', '/'))
KEY = 'qoder.zone' if os.environ.get('URL') else 'index.html'
PORT = 9800 + (os.getpid() % 150)
profile = tempfile.mkdtemp(prefix='qccap')
proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
try:
    target = None
    for _ in range(80):
        try:
            lst = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2))
            target = next((t for t in lst if t.get('type') == 'page' and KEY in t.get('url', '')), None)
            if target:
                break
        except Exception:
            pass
        time.sleep(0.5)
    if not target:
        raise SystemExit('no target')
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=60)
    mid = [0]

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == mid[0]:
                return m

    def ev(expr, aw=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': aw})
        return r.get('result', {}).get('result', {}).get('value')

    send('Runtime.enable')
    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")

    def st():
        return ev("(function(){return window.NAVIGATOR?NAVIGATOR.state():null;})()")

    t0 = time.time()
    s = None
    while time.time() - t0 < 90:
        s = st()
        if s and s.get('alive') and s.get('cap'):
            break
        time.sleep(0.5)
    print('READY after %.1fs cap=%s' % (time.time() - t0, (s or {}).get('cap', '')[:30]))
    series = []
    for i in range(14):
        d = ev("(function(){var c=document.getElementById('xzCap');var cs=getComputedStyle(c);"
               "var r=c.getBoundingClientRect();return{o:+cs.opacity,d:cs.display,"
               "r:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)]};})()")
        series.append(d)
        time.sleep(0.5)
    print('SERIES: ' + json.dumps(series, ensure_ascii=False))
    ev("document.getElementById('xzChip').click()")
    time.sleep(2)
    ev("document.getElementById('xzChip').click()")
    t0 = time.time()
    while time.time() - t0 < 40:
        s = st()
        if s and s.get('idx') == 1:
            break
        time.sleep(0.5)
    time.sleep(2)
    import base64
    box=None
    for i in range(60):
        box=ev("(function(){var c=document.getElementById('xzCap');var cs=getComputedStyle(c);"
               "if(cs.display==='none'||+cs.opacity<0.9)return null;var r=c.getBoundingClientRect();"
               "return{x:Math.max(0,Math.round(r.left)-16),y:Math.max(0,Math.round(r.top)-16),"
               "w:Math.round(r.width)+32,h:Math.round(r.height)+32};})()")
        if box: break
        time.sleep(0.3)
    print('BOX:',json.dumps(box))
    if box:
        r=send('Page.captureScreenshot',{'format':'png','clip':{'x':box['x'],'y':box['y'],'width':box['w'],'height':box['h'],'scale':1}})
        out=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),'_shots','cap_only.png')
        open(out,'wb').write(base64.b64decode(r['result']['data']))
        print('WROTE',out)
    diag = ev("(function(){var c=document.getElementById('xzCap');var cs=getComputedStyle(c);return{d:cs.display,o:cs.opacity};})()")
    print('AFTER-SHOT:',json.dumps(diag))
finally:
    try:
        if ws:
            ws.close()
    except Exception:
        pass
    try:
        proc.terminate(); proc.wait(timeout=15)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
