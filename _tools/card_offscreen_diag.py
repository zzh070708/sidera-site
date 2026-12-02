#!/usr/bin/env python3
"""1250 CSS px 窗口下，可证伪核对卡到底在不在屏幕里。

起因：nav_aim_near_diag 量到 verifyCard 左边缘 1287 > 视口宽 1250，
而 html,body 是 overflow:hidden —— 滚不动，就意味着用户看不见、也填不了。
本脚本把这个状态原样截图并列出所有横向出界的可交互卡片，判定是「布局缺陷」还是「量错了」。
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = os.environ.get('URL') or ('file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/'))
LIVE = bool(os.environ.get('URL'))
HOSTKEY = 'qoder.zone' if LIVE else 'index.html'
WIN = os.environ.get('WIN') or '1280,800'
PORT = 9600 + (os.getpid() % 90)
profile = tempfile.mkdtemp(prefix='xzcut_')
OUT = os.path.join(ROOT, '_scratch', 'beam', 'card_offscreen_%s.png' % os.getpid())

probe = r"""(function(){
  var ids=['panel','verifyCard','m1Record','m1Actual','btnVerify','xzCap'];
  var out=[];
  ids.forEach(function(id){var e=document.getElementById(id); if(!e)return;
    var r=e.getBoundingClientRect(), cs=getComputedStyle(e);
    out.push({id:id, l:Math.round(r.left), t:Math.round(r.top), rt:Math.round(r.right),
              b:Math.round(r.bottom), w:Math.round(r.width), h:Math.round(r.height),
              disp:cs.display, vis:cs.visibility, op:cs.opacity,
              cutRight:Math.round(r.right-innerWidth), cutLeft:Math.round(-r.left)});});
  return {vw:innerWidth, vh:innerHeight, dpr:devicePixelRatio,
          docScrollW:document.documentElement.scrollWidth, docScrollH:document.documentElement.scrollHeight,
          bodyOverflow:getComputedStyle(document.body).overflow,
          scrollLeft:document.documentElement.scrollLeft||document.body.scrollLeft,
          els:out};})()"""

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=' + WIN, PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
try:
    target = None
    for _ in range(120):
        try:
            lst = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2))
            target = next((t for t in lst if t.get('type') == 'page' and HOSTKEY in t.get('url', '')), None)
            if target:
                break
        except Exception:
            pass
        time.sleep(0.5)
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=120)
    mid = [0]

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == mid[0]:
                return m

    def ev(expr):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True})
        return r.get('result', {}).get('result', {}).get('value')

    send('Page.enable')
    send('Runtime.enable')
    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    t0 = time.time()
    while time.time() - t0 < 150:
        if ev("(function(){return window.NAVIGATOR&&NAVIGATOR.state().alive?1:0;})()") == 1:
            break
        time.sleep(0.5)
    ev("NAVIGATOR.freeze(true)")
    ev("(function(){var b=document.querySelector('#nav button[data-sec=\"light\"]');if(b)b.click();return 1;})()")
    time.sleep(1.2)
    ev("(function(){var b=document.getElementById('btnVerify');if(b)b.click();return 1;})()")
    time.sleep(1.5)
    d = ev(probe)
    print(json.dumps(d, ensure_ascii=False, indent=1))
    img = send('Page.captureScreenshot', {'format': 'png'})['result']['data']
    open(OUT, 'wb').write(base64.b64decode(img))
    print('截图：', OUT)
finally:
    if ws:
        ws.close()
    proc.kill()
