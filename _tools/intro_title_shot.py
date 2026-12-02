#!/usr/bin/env python3
"""片头主标题取证：强制把 #introTitle（SIDERA + 金色副标题）显形，量副标题字号与宽度并截图。
副标题字号由 JS 逐帧按片头时序设 opacity，这里用注入 !important 样式越过动画直接展示，
只为核对 CSS 尺寸，不改任何产品文件。URL 环境变量可打线上。"""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
LIVE = os.environ.get('URL')
URL = LIVE or 'http://127.0.0.1:8765/index.html?shot=1'
OUTDIR = os.path.join(ROOT, '_shots')
W, H = '1240', '820'
PORT = 9600 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qctitle')

FORCE = r"""
(function(){
  var s=document.createElement('style');
  s.id='__forceTitle';
  s.textContent='#intro{display:flex !important;opacity:1 !important}#introTitle{display:block !important;opacity:1 !important;transform:translate(-50%,-50%) scale(1) !important}'
    +'#introTitle .sub{opacity:1 !important}#introTitle .rule{width:200px !important;opacity:1 !important}'
    +'#introFade,#veil{opacity:0 !important}';
  document.head.appendChild(s);
  var it=document.getElementById('introTitle'); if(it) it.style.display='';
  var sub=it?it.querySelector('.sub'):null, zh=it?it.querySelector('.zh'):null;
  function m(el){ if(!el) return null; var r=el.getBoundingClientRect(); var cs=getComputedStyle(el);
    var rg=document.createRange(); rg.selectNodeContents(el); var tr=rg.getBoundingClientRect();
    return {fs:cs.fontSize, ls:cs.letterSpacing, w:Math.round(r.width), h:Math.round(r.height),
            textW:Math.round(tr.width),
            x:Math.round(r.x), y:Math.round(r.y), color:cs.color, text:el.textContent}; }
  return {ver:window.__SIDERA_VER__||null, zh:m(zh), sub:m(sub), vw:innerWidth, vh:innerHeight};
})()
"""

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--use-gl=angle', '--use-angle=swiftshader', '--allow-file-access-from-files',
    '--window-size=%s,%s' % (W, H), '--hide-scrollbars', '--disable-extensions', '--mute-audio', URL],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None; rc = 1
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
                if 'qoder.zone' in u: target = t; break
            elif u.startswith('http') and 'index.html' in u: target = t; break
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
    if LIVE:
        send('Page.navigate', {'url': URL})
    ready = False
    for _ in range(120):
        if ev("!!(window.GX && document.getElementById('introTitle'))") is True: ready = True; break
        time.sleep(0.5)
    print('APP_READY', ready)
    if not ready: sys.exit(2)
    info = ev(FORCE)
    print('MEASURE', json.dumps(info, ensure_ascii=False))
    time.sleep(0.6)
    shot = send('Page.captureScreenshot', {'format': 'png'})
    if shot.get('data'):
        p = os.path.join(OUTDIR, 'intro_title.png')
        with open(p, 'wb') as f: f.write(base64.b64decode(shot['data']))
        print('SHOT', p)
    sub = (info or {}).get('sub') or {}
    zh = (info or {}).get('zh') or {}
    checks = {
        'subReadable': float((sub.get('fs') or '0').replace('px','')) >= 20,      # 副标题字号 ≥20px（原 13px）
        'subTextGrew': (sub.get('textW') or 0) >= 300,                            # 副标题文本宽度较原 13px 明显变大
        'subWithinViewport': (sub.get('textW') or 99999) <= (info or {}).get('vw', 0),
        'subNarrowerThanTitle': (sub.get('textW') or 99999) < (zh.get('textW') or 0),  # 文本宽度须窄于主标题，构图才稳
    }
    print('CHECKS', json.dumps(checks, ensure_ascii=False))
    ok = all(checks.values()); print('VERDICT', 'PASS' if ok else 'FAIL'); rc = 0 if ok else 1
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    proc.terminate()
    try: proc.wait(timeout=5)
    except Exception: proc.kill()
sys.exit(rc)
