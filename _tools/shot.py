#!/usr/bin/env python3
"""Headless Edge + CDP 截图/探针。用法:
  python shot.py <url> <out.png> [js_expr] [wait_s] [w] [h]
js_expr 在页面里以 async 函数体执行（可 await），用于摆状态。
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
from websocket import create_connection, WebSocketTimeoutException

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = sys.argv[1]
OUT = sys.argv[2]
JS = sys.argv[3] if len(sys.argv) > 3 else ''
WAIT = float(sys.argv[4]) if len(sys.argv) > 4 else 4.0
W = sys.argv[5] if len(sys.argv) > 5 else '474'
H = sys.argv[6] if len(sys.argv) > 6 else '772'
EXTRA = os.environ.get('EDGE_FLAGS', '').split()
PORT = 9330 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcprof')

proc = subprocess.Popen([
    EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
    '--window-size=%s,%s' % (W, H), '--hide-scrollbars', '--disable-extensions',
    '--mute-audio', URL] + EXTRA,
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

ws = None
try:
    target = None
    for _ in range(80):
        time.sleep(0.25)
        try:
            data = json.loads(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2).read())
        except Exception:
            continue
        for t in data:
            u = t.get('url', '')
            if t.get('type') == 'page' and (u.startswith('file:') or u.startswith('http')):
                target = t
                break
        if target:
            break
    if not target:
        print('NO_TARGET'); sys.exit(2)
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=90)
    ws.settimeout(90)
    mid = [0]
    events = []

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get('id') == mid[0]:
                return msg.get('result', {})
            if msg.get('method') in ('Runtime.exceptionThrown', 'Log.entryAdded', 'Runtime.consoleAPICalled'):
                events.append(msg)

    def ev(expr, awaitp=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': awaitp})
        if 'exceptionDetails' in r:
            return 'ERR:' + json.dumps(r['exceptionDetails'])[:400]
        return r.get('result', {}).get('value')

    send('Runtime.enable')
    send('Page.enable')
    send('Log.enable')
    ev("window.__CLCK__=[];addEventListener('error',function(e){__CLCK__.push(String(e.message))});true")
    time.sleep(WAIT)
    if JS:
        print('JS_RESULT', json.dumps(ev(JS, True), ensure_ascii=False)[:2000])
    # 统一推几帧，避免无头 rAF 节流导致画面陈旧
    ev("(function(){var t=performance.now();for(var i=0;i<3;i++){try{window.GROUND&&window.GROUND.update&&window.GROUND.update(t+i*16);window.GROUND&&window.GROUND.render&&window.GROUND.render(window.renderer);}catch(e){}}return 'pumped';})()")
    time.sleep(0.4)
    shot = send('Page.captureScreenshot', {'format': 'png'})
    data = shot.get('data')
    if data:
        with open(OUT, 'wb') as f:
            f.write(base64.b64decode(data))
        print('WROTE', OUT, os.path.getsize(OUT))
    else:
        print('NO_SHOT')
    errs = []
    while True:
        try:
            msg = json.loads(ws.recv())
        except WebSocketTimeoutException:
            break
        except Exception:
            break
        if msg.get('method') == 'Runtime.exceptionThrown':
            errs.append(json.dumps(msg.get('params', {}), ensure_ascii=False)[:400])
        elif msg.get('method') == 'Log.entryAdded':
            e = msg.get('params', {}).get('entry', {})
            if e.get('level') == 'error':
                errs.append('LOG:' + str(e.get('text'))[:300])
    print('PAGE_ERRORS', json.dumps(errs, ensure_ascii=False)[:2000])
finally:
    try:
        if ws:
            ws.close()
    except Exception:
        pass
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()
