#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""线上（已部署版本）研究状态视觉取证。

与 20261109_evidence_shots.py 的差别，只有两处，且都是刻意保留的：
  1) 文件名带日期与线上版本，不覆写 09 那批历史截图（同一目录两套证据并存，可对照）；
  2) 不生成 06_postcard_prediction.png —— 那张是缺陷口径的历史样卡，规定不覆写、不重制。
输出五个研究状态截图 + 每个状态的取数原文（分界线数字、找星方位行、坍缩图取样像素）。
任何运行时异常或截图过小 → exit 1。
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.environ.get('OUT') or os.path.join(ROOT, '_shots')
os.makedirs(OUT, exist_ok=True)
OUT = os.path.abspath(OUT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import site_ver  # noqa: E402  版本号只有一个来源：被验代码自己
_VER = site_ver.from_disk(ROOT)
PREFIX = os.environ.get('PREFIX') or time.strftime('%Y%m%d_') + '线上v' + _VER + '_'
EXPECT_VER = os.environ.get('EXPECT_VER') or _VER
BASE = os.environ.get('URL') or 'https://sidera-ex97vduzzp1.qoder.zone'
URL = BASE if 'selftest' in BASE else (BASE + ('&' if '?' in BASE else '?') + 'selftest=1&shot=1')
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9500 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcevlive')

STEPS = [
    ('01_光害面板.png', r"""
        (async function(){ function s(ms){return new Promise(function(r){setTimeout(r,ms);});}
          for(var k=0;k<90&&GX.mode()!=='ground';k++){var sk=document.getElementById('introSkip');if(sk)sk.click();await s(200);}
          await s(600);
          var n=document.querySelector('#nav button[data-sec="light"]');if(n)n.click();await s(800);
          return JSON.stringify({mode:GX.mode(), bortle:GX.getBortle(), card:GX.verifyState()}); })()"""),
    ('02_暗夜分界线.png', r"""
        (async function(){ function s(ms){return new Promise(function(r){setTimeout(r,ms);});}
          document.getElementById('btnSplit').click(); await s(1000);
          return JSON.stringify(GROUND.splitInfo()); })()"""),
    ('03_找星方位.png', r"""
        (async function(){ function s(ms){return new Promise(function(r){setTimeout(r,ms);});}
          document.getElementById('btnSplit').click(); await s(400);
          document.getElementById('btnHunt').click();
          for(var w=0;w<40&&!document.getElementById('huntHud').classList.contains('on');w++)await s(150);
          await s(900);
          return document.getElementById('huntBearing').textContent; })()"""),
    ('04_数据坍缩图.png', r"""
        (async function(){ function s(ms){return new Promise(function(r){setTimeout(r,ms);});}
          document.getElementById('huntExit').click(); await s(300);
          var n=document.querySelector('#nav button[data-sec="data"]');if(n)n.click();await s(1200);
          var c=document.getElementById('vizCanvas');
          return c ? (c.getContext('2d').getImageData(300,200,1,1).data.join(',')) : 'no-canvas'; })()"""),
    ('05_行动证据分级.png', r"""
        (async function(){ function s(ms){return new Promise(function(r){setTimeout(r,ms);});}
          var n=document.querySelector('#nav button[data-sec="act"]');if(n)n.click();await s(900);
          var t=(document.getElementById('panelBody')||{}).innerText||'';
          return t ? 'act-ok len='+t.length : 'act-empty'; })()"""),
]

proc = subprocess.Popen([
    EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--use-gl=angle', '--use-angle=swiftshader', '--allow-file-access-from-files',
    '--window-size=1280,820', '--hide-scrollbars', '--disable-extensions',
    '--mute-audio', URL], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

ws = None
rc = 1
events = []
try:
    target = None
    for _ in range(120):
        time.sleep(0.25)
        try:
            data = json.loads(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2).read())
        except Exception:
            continue
        for t in data:
            if t.get('type') == 'page' and 'sidera-ex97vduzzp1' in t.get('url', ''):
                target = t
                break
        if target:
            break
    if not target:
        print('NO_TARGET')
        sys.exit(2)

    ws = create_connection(target['webSocketDebuggerUrl'], timeout=240)
    ws.settimeout(240)
    mid = [0]

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get('id') == mid[0]:
                return msg.get('result', {})
            if msg.get('method'):
                events.append(msg)

    def ev(expr, awaitp=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': awaitp})
        if 'exceptionDetails' in r:
            print('EVAL_ERR', json.dumps(r['exceptionDetails'], ensure_ascii=False)[:600])
            return None
        return r.get('result', {}).get('value')

    send('Runtime.enable'); send('Page.enable'); send('Log.enable')
    ready = False
    for _ in range(120):
        if ev("(!!(window.GX && window.GROUND) && typeof window.__SIDERA_VER__ !== 'undefined')") is True:
            ready = True
            break
        time.sleep(0.5)
    ver = ev("window.__SIDERA_VER__")
    print('ENGINE_READY', ready, 'VER', ver, 'EXPECT_VER', EXPECT_VER)
    if not ready:
        print('VERDICT FAIL')
        sys.exit(1)
    if ver != EXPECT_VER:
        print('VERDICT FAIL 截图版本与断言版本不符（截图不能对外声称来自该版本）')
        sys.exit(1)

    shots_ok = True
    for name, expr in STEPS:
        state = ev(expr, True)
        print('STATE', name, str(state)[:200])
        if state is None or 'no-canvas' in str(state) or 'act-empty' in str(state):
            shots_ok = False
        r = send('Page.captureScreenshot', {'format': 'png'})
        b64 = r.get('data', '')
        if len(b64) < 20000:
            print('SHOT_TOO_SMALL', name, len(b64))
            shots_ok = False
            continue
        with open(os.path.join(OUT, PREFIX + name), 'wb') as f:
            f.write(base64.b64decode(b64))
        print('SHOT', PREFIX + name, len(b64))

    ws.settimeout(2)
    while True:
        try:
            msg = json.loads(ws.recv())
        except Exception:
            break
        if msg.get('method'):
            events.append(msg)
    errs = []
    for msg in events:
        if msg.get('method') == 'Runtime.exceptionThrown':
            errs.append(json.dumps(msg.get('params', {}), ensure_ascii=False)[:300])
        elif msg.get('method') == 'Log.entryAdded':
            e = msg.get('params', {}).get('entry', {})
            if e.get('level') == 'error' and 'favicon' not in str(e.get('url', '')) + str(e.get('text', '')):
                errs.append('LOG:' + str(e.get('text'))[:200])
    print('PAGE_ERRORS', json.dumps(errs, ensure_ascii=False)[:1000])
    ok = shots_ok and not errs
    print('VERDICT', 'PASS' if ok else 'FAIL')
    rc = 0 if ok else 1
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
    sys.exit(rc)
