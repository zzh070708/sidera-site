#!/usr/bin/env python3
"""太阳系全景尺寸取证：dump 每颗球的世界半径 / 投影像素半径，定位「球体占满屏」根因。"""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection, WebSocketTimeoutException

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = os.environ.get('URL') or 'http://127.0.0.1:8765/index.html'
PORT = 9600 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcdiag')

DUMP = r"""
(async function(){
  function sleep(ms){return new Promise(function(r){setTimeout(r,ms);});}
  function snap(){
    var P = window.__AV_P3D__; if(!P) return {err:'no P3D'};
    var e = P.SPH['Earth'], s = P.SPH['Sun'];
    return { logD: window.logD, typeofLogD: typeof logD, typeofPLANET_SPR: typeof PLANET_SPR,
             earthCurR: e.curR, earthRotY: e.mesh.rotation.y, earthVisible: e.grp.visible,
             sunCurR: s.curR, nearScale: window.nearLayer.scale.x };
  }
  var a = snap(); await sleep(1500); var b = snap();
  return { t0: a, t1: b, curRChanged: (a.earthCurR!==b.earthCurR), rotChanged: (a.earthRotY!==b.earthRotY) };
})()
"""

proc = subprocess.Popen([
    EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--use-gl=angle', '--use-angle=swiftshader', '--allow-file-access-from-files',
    '--window-size=1240,820', '--hide-scrollbars', '--disable-extensions',
    '--mute-audio', URL], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
            if t.get('type') == 'page' and t.get('url', '').startswith('http'):
                target = t; break
        if target: break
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
            print('EVAL_ERR', json.dumps(r['exceptionDetails'], ensure_ascii=False)[:500]); return None
        return r.get('result', {}).get('value')
    send('Runtime.enable'); send('Page.enable')
    ready = False
    for _ in range(120):
        if ev("!!(window.GX && window.GROUND && document.getElementById('modeBtn'))") is True:
            ready = True; break
        time.sleep(0.5)
    print('APP_READY', ready)
    if not ready: sys.exit(2)
    setup = r"""
        for (var k=0;k<60 && GX.mode()!=='ground';k++){
          var sk=document.getElementById('introSkip'); if(sk) sk.click();
          await sleep(250);
        }
        await sleep(1200);
        document.getElementById('modeBtn').click();
        await sleep(3200);
        return GX.state();
    """
    st = ev("(async function(){function sleep(ms){return new Promise(function(r){setTimeout(r,ms);});}try{" + setup + "}catch(e){return {err:String(e&&e.message||e)};}})()", True)
    print('SETUP_STATE', json.dumps(st, ensure_ascii=False))
    time.sleep(0.6)
    print('DUMP', json.dumps(ev(DUMP, True), ensure_ascii=False))
    shot = send('Page.captureScreenshot', {'format': 'png'})
    if shot.get('data'):
        p = os.path.join(ROOT, '_shots', 'solar_diag.png')
        open(p, 'wb').write(base64.b64decode(shot['data']))
        print('SHOT', p)
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    proc.terminate()