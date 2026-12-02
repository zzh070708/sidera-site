#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""体色诊断：把「hueStep 有没有跑、state() 有没有抛、Bortle/场景变了没有」一次问清楚。
上一轮 xz_dir_probe 的 M1~M4 全部读到 hue=None，这有两种完全不同的成因：
  A. NAVIGATOR.state() 在那个阶段抛了（探针把异常吞成 None）；
  B. update() 根本没跑（alive=false / sceneBusy），所以体色无从变化。
分不清这两条就只能猜，所以这里把两条都单独打出来。
"""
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
PAGE = 'file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/')
PORT = 9400 + (os.getpid() % 60)
profile = tempfile.mkdtemp(prefix='qchue')

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

ws = None
errors = []


def handle(m):
    if m.get('method') == 'Runtime.exceptionThrown':
        errors.append('EXC ' + json.dumps(m['params'])[:220])


try:
    target = None
    t0 = time.time()
    while time.time() - t0 < 60:
        try:
            lst = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=1))
            target = next((x for x in lst if x.get('type') == 'page' and 'index.html' in x.get('url', '')), None)
            if target:
                break
        except Exception:
            pass
        time.sleep(0.4)
    ws = create_connection(target['webSocketDebuggerUrl'], max_size=None)
    mid = [0]

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == mid[0]:
                return m
            handle(m)

    def ev(expr, await_p=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': await_p})
        outer = r.get('result', {})
        if outer.get('exceptionDetails'):
            return {'__evalerr__': (outer['exceptionDetails'].get('exception') or {}).get(
                'description', outer['exceptionDetails'].get('text'))[:200]}
        return (outer.get('result') or {}).get('value')

    send('Runtime.enable'); send('Log.enable')
    ws.settimeout(180)

    t0 = time.time()
    while time.time() - t0 < 200:
        if ev("(function(){try{return !!(NAVIGATOR.state().alive)}catch(e){return 'ERR:'+e.message}})()") is True:
            break
        time.sleep(1.0)

    def snap(tag):
        o = ev("(function(){var o={};try{var s=NAVIGATOR.state();"
               "o.hue=s.hue;o.bortle=s.bortle;o.alive=s.alive;o.err=s.err;"
               "o.mode=(GX.mode&&GX.mode())||null;o.nav=[Math.round(s.nav.x),Math.round(s.nav.y)];"
               "}catch(e){o.throw=String(e&&e.message||e);}"
               "return o;})()")
        print('%-22s %s' % (tag, json.dumps(o, ensure_ascii=False)))
        return o

    snap('起点')
    ev("(function(){NAVIGATOR.freeze(true);var s=document.getElementById('bortle');"
       "s.value='9';s.dispatchEvent(new Event('input'));})()")
    time.sleep(1.0); snap('Bortle=9 之后 1s')
    time.sleep(6.0); snap('Bortle=9 之后 7s')
    ev("(function(){var s=document.getElementById('bortle');"
       "s.value='1';s.dispatchEvent(new Event('input'));})()")
    time.sleep(7.0); snap('Bortle=1 之后 7s')
    ev("document.getElementById('modeBtn').click()")
    time.sleep(12.0); snap('切场景之后 12s')
    print('自动求值异常:', errors[:3])
finally:
    try:
        if ws:
            ws.close()
    except Exception:
        pass
    try:
        proc.terminate()
    except Exception:
        pass
