#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性取证：把「同一句表达式在 CDP 里到底回了什么」原样打出来。
nav_visual 里三条 TIMEOUT 的 last 都是 {}，诊断行只给了 type=function。
表达式明明只可能回 string/null/object，回一个 function 说明「读到的东西」和
「我以为读到的东西」不是一回事——猜没有意义，只能把 raw 回执摊开看。"""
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
HOSTKEY = 'qoder.zone' if os.environ.get('URL') else 'index.html'
PORT = 9400 + (os.getpid() % 150)
profile = tempfile.mkdtemp(prefix='qcprobe')

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
CASES = [
    ("plain-number", "(function(){return 1?2:3;})()"),
    ("plain-string", "(function(){var t=true;return t?'OPEN':'CLOSED';})()"),
    ("real-panel", "(function(){var p=document.getElementById('panel');"
                   "return p&&p.classList.contains('open')?'OPEN':'CLOSED';})()"),
    ("real-mode", "(function(){return GX&&GX.mode?GX.mode():null;})()"),
    ("bare-mode", "GX.mode"),
    ("typeof-mode", "(function(){return typeof GX.mode;})()"),
    ("real-park", "(function(){var s=NAVIGATOR.state();return Math.hypot(s.nav.tx-s.nav.x,s.nav.ty-s.nav.y)<12"
                  "?JSON.stringify([Math.round(s.nav.x),Math.round(s.nav.y)]):null;})()"),
    ("mouth", "(function(){var c=document.getElementById('xzCap');return getComputedStyle(c).display;})()"),
]
try:
    target = None
    for _ in range(80):
        try:
            lst = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2))
            target = next((t for t in lst if t.get('type') == 'page' and HOSTKEY in t.get('url', '')), None)
            if target:
                break
        except Exception:
            pass
        time.sleep(0.5)
    if not target:
        raise SystemExit('FAIL no page target')
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=60)
    mid = [0]

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == mid[0]:
                return m

    send('Runtime.enable')
    send('Runtime.evaluate', {'expression':
        "(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()",
        'returnByValue': True})
    # 先确认领航员活着，否则 state() 为 null 会把结论带偏
    for _ in range(60):
        a = send('Runtime.evaluate', {'expression':
            "(function(){var s=window.NAVIGATOR&&NAVIGATOR.state();"
            "return s?(s.alive?'ALIVE':'not-alive'):'no NAVIGATOR';})()", 'returnByValue': True})
        if json.dumps(a).find('ALIVE') >= 0:
            break
        time.sleep(1.0)
    print('pre-flight:', json.dumps(a['result']['result'])[:120])
    for label, expr in CASES:
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': False})
        print('%-13s RAW %s' % (label, json.dumps(r, ensure_ascii=False)[:420]))
finally:
    try:
        ws.close()
    except Exception:
        pass
    proc.terminate()
    try:
        proc.wait(timeout=15)
    except Exception:
        proc.kill()
