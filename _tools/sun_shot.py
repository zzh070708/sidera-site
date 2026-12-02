#!/usr/bin/env python3
"""太阳系全景单帧取证：走真实退出片头路径 → solarView 落位 → 等太阳本体/日冕平滑收敛 → 截图。
只验「太阳够不够大、够不够亮」，可反复跑调参。URL 环境变量可指向线上。"""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = os.environ.get('URL') or 'http://127.0.0.1:8765/index.html?shot=1'
OUTDIR = os.path.join(ROOT, '_shots')
W, H = '1240', '820'
PORT = 9600 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcsun')

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--use-gl=angle', '--use-angle=swiftshader', '--allow-file-access-from-files',
    '--window-size=%s,%s' % (W, H), '--hide-scrollbars', '--disable-extensions', '--mute-audio', URL],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=120); ws.settimeout(120)
    mid = [0]
    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get('id') == mid[0]: return msg.get('result', {})
    def ev(expr, awaitp=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': awaitp})
        if 'exceptionDetails' in r:
            print('EVAL_ERR', json.dumps(r['exceptionDetails'], ensure_ascii=False)[:400]); return None
        return r.get('result', {}).get('value')
    send('Runtime.enable'); send('Page.enable'); send('Log.enable')
    ready = False
    for _ in range(120):
        if ev("!!(window.GX && window.GROUND && document.getElementById('modeBtn'))") is True:
            ready = True; break
        time.sleep(0.5)
    print('APP_READY', ready)
    if not ready: sys.exit(2)
    # 真实退出片头 → 进宇宙 → solarView
    setup = r"""
    (async function(){function sleep(ms){return new Promise(function(r){setTimeout(r,ms);});}
      for (var k=0;k<60 && GX.mode()!=='ground';k++){ var sk=document.getElementById('introSkip'); if(sk) sk.click(); await sleep(250); }
      await sleep(1000);
      document.getElementById('modeBtn').click();
      await sleep(3400);
      return GX.state();
    })()"""
    st = ev(setup, True)
    print('STATE', json.dumps(st, ensure_ascii=False))
    # 太阳本体量测：中心 100x100 内暖亮像素 + 最大亮度
    probe = r"""
    (function(){
      var cv=GX.canvas; var c2=document.createElement('canvas');
      c2.width=cv.width; c2.height=cv.height;
      var x=c2.getContext('2d'); x.drawImage(cv,0,0);
      var d=x.getImageData(0,0,c2.width,c2.height).data;
      var cx0=Math.floor(c2.width/2-90),cx1=Math.floor(c2.width/2+90),cy0=Math.floor(c2.height/2-90),cy1=Math.floor(c2.height/2+90);
      var warm=0,hot=0,mx=0;
      for(var y=cy0;y<cy1;y++)for(var px=cx0;px<cx1;px++){
        var i=(y*c2.width+px)*4,r=d[i],g=d[i+1],b=d[i+2];var L=(r+g+b)/3;
        if(L>60&&r>=b)warm++; if(L>150&&r>=b)hot++; if(L>mx)mx=L;
      }
      return {logD:+GX.state().logD.toFixed(3), warmPx:warm, hotPx:hot, maxL:Math.round(mx), anchor:GX.state().anchor};
    })()"""
    time.sleep(1.5)
    print('SUN', json.dumps(ev(probe), ensure_ascii=False))
    shot = send('Page.captureScreenshot', {'format': 'png'})
    if shot.get('data'):
        p = os.path.join(OUTDIR, 'sun_view.png')
        with open(p, 'wb') as f: f.write(base64.b64decode(shot['data']))
        print('SHOT', p, os.path.getsize(p))
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    proc.terminate()
    try: proc.wait(timeout=5)
    except Exception: proc.kill()
