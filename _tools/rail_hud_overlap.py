#!/usr/bin/env python3
"""手势开启时，左缘位置导航不得被左上角手势预览面板遮挡：
   1) 真点 gestFab 开启手势（假摄像头），等 active + body.gest-on + #gestHud.on；
   2) 进宇宙幕等 #locRail.show；
   3) 断言导航矩形与手势面板矩形不相交（横向让位）；
   4) 逐枚按钮做 elementFromPoint(中心) 命中自检——被面板盖住就会命中面板而非按钮；
   5) 截图 + 零运行时错误。URL 环境变量可指向线上。"""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = os.environ.get('URL') or 'http://127.0.0.1:8765/index.html?selftest=1'
OUTDIR = os.path.join(ROOT, '_shots')
W, H = '1280', '820'
PORT = 9700 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcoverlap')

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--use-gl=angle', '--use-angle=swiftshader', '--allow-file-access-from-files',
    '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream',
    '--window-size=%s,%s' % (W, H), '--hide-scrollbars', '--disable-extensions', '--mute-audio', URL],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
fails = []
def chk(name, ok, extra=''):
    print(('PASS ' if ok else 'FAIL ') + name + ('  ' + extra if extra else ''))
    if not ok: fails.append(name)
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
    send('Runtime.enable'); send('Page.enable')
    ev("window.__ERRS=[];addEventListener('error',function(e){window.__ERRS.push(String(e.message||e));});")
    ready = False
    for _ in range(140):
        if ev("!!(window.GX && window.GESTURE && document.getElementById('gestFab'))") is True:
            ready = True; break
        time.sleep(0.5)
    print('APP_READY', ready)
    if not ready: sys.exit(2)

    # 退片头到地面
    for _ in range(60):
        ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
        time.sleep(0.3)
        if ev("(GX.mode()==='ground' && window.__SIDERA_INTRO__===false)") is True: break
    # 进宇宙幕
    ev("(function(){var m=document.getElementById('modeBtn');if(GX.mode()!=='space'&&m)m.click();return 1;})()")
    for _ in range(30):
        time.sleep(0.3)
        if ev("GX.mode()==='space'") is True: break
    for _ in range(20):
        if ev("!!(document.getElementById('locRail')&&document.getElementById('locRail').classList.contains('show'))") is True: break
        time.sleep(0.3)

    # 真点手势按钮开启（假摄像头）
    ev("(function(){var f=document.getElementById('gestFab');if(f){f.classList.add('show');f.click();}return 1;})()")
    active = False
    for _ in range(200):
        time.sleep(0.2)
        if ev("!!(window.GESTURE&&GESTURE.active())") is True:
            active = True; break
    print('GESTURE_ACTIVE', active)
    chk('gesture_active', active)
    # 等 body.gest-on + HUD.on 落定
    for _ in range(20):
        if ev("!!(document.body.classList.contains('gest-on')&&document.getElementById('gestHud').classList.contains('on'))") is True: break
        time.sleep(0.3)

    geo = ev(r"""(function(){
      function box(el){ if(!el) return null; var r=el.getBoundingClientRect();
        return {l:r.left,r:r.right,t:r.top,b:r.bottom,w:r.width,h:r.height}; }
      var hud=document.getElementById('gestHud'), rail=document.getElementById('locRail');
      var bs=[].slice.call(rail.querySelectorAll('button[data-loc]'));
      var hits=bs.map(function(b){
        var r=b.getBoundingClientRect();
        var el=document.elementFromPoint(r.left+r.width/2, r.top+r.height/2);
        var ok = !!el && (el===b || b.contains(el));
        return {loc:b.getAttribute('data-loc'), ok:ok, top:el?(el.id||el.className||el.tagName):null};
      });
      return {hud:box(hud), rail:box(rail), railShown:rail.classList.contains('show'),
              gestOn:document.body.classList.contains('gest-on'), hits:hits};
    })()""")
    print('GEO', json.dumps(geo, ensure_ascii=False))
    hud, rail = geo.get('hud'), geo.get('rail')
    chk('hud_on_and_rail_shown', bool(hud) and bool(rail) and geo.get('railShown') and geo.get('gestOn'))
    intersect = not (hud['r'] <= rail['l'] or rail['r'] <= hud['l'] or hud['b'] <= rail['t'] or rail['b'] <= hud['t'])
    chk('rail_clears_hud', not intersect, 'hud.r=%.0f rail.l=%.0f' % (hud['r'], rail['l']))
    bad = [h for h in geo.get('hits', []) if not h['ok']]
    chk('all_buttons_hittable', len(bad) == 0 and len(geo.get('hits', [])) == 13,
        'bad=%s' % json.dumps(bad, ensure_ascii=False))

    errs = ev("JSON.stringify(window.__ERRS||[])")
    errs = json.loads(errs) if errs else []
    chk('zero_runtime_errors', len(errs) == 0, json.dumps(errs, ensure_ascii=False)[:200])

    os.makedirs(OUTDIR, exist_ok=True)
    shot = send('Page.captureScreenshot', {'format': 'png'})
    png = base64.b64decode(shot['data'])
    open(os.path.join(OUTDIR, 'rail_hud_overlap.png'), 'wb').write(png)
    print('SHOT _shots/rail_hud_overlap.png bytes=%d' % len(png))
finally:
    try:
        if ws: ws.close()
    except Exception:
        pass
    proc.terminate()

print('RESULT', 'ALL_PASS' if not fails else ('FAILED:' + ','.join(fails)))
sys.exit(0 if not fails else 1)