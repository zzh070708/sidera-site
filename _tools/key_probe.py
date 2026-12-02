#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""漏洞修复取证：DeepSeek Key 生命周期（v20261108t）。

旧漏洞：清空输入框后 getKey() 仍回读 localStorage 旧 Key——用户以为已离线，
实际每次提问仍在把旧 Key 发往 api.deepseek.com；且无任何清除入口。
修复断言（fetch 被拦截，零真实外发）：
  1. 全新 profile：无存储、无预填。
  2. 填 Key 提问 → 恰好 1 次外发（Authorization 正确）且写入存储。
  3. 清空输入 → 存储立即删除；再提问 → 0 次外发。
  4. 重新填 Key → 恢复外发（opt-out 可逆）。
  5. 点「清除 Key」→ 输入清空 + 存储删除；再提问 → 0 次外发。
  6. 本地检索回答不受影响。
URL 环境变量可打线上（URL=https://...）。"""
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
_raw = os.environ.get('URL') or 'http://127.0.0.1:8765/index.html?selftest=1'
URL = _raw if 'selftest' in _raw else (_raw + ('&' if '?' in _raw else '?') + 'selftest=1')
# 版本断言随被验代码走（本地与线上同源）；写死旧版会让探针在每次 bump 后假红。
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import site_ver  # noqa: E402
EXPECT_VER = os.environ.get('EXPECT_VER') or site_ver.from_disk(_ROOT)
W, H = '1240', '820'
PORT = 9500 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qckey')

MAIN = r"""
(async function () {
  var out = {};
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  try {
    for (var k = 0; k < 60 && window.GX && GX.mode() !== 'ground'; k++) {
      var sk = document.getElementById('introSkip');
      if (sk) sk.click();
      await sleep(250);
    }
    if (!window.GX) { out.fatal = 'engine-not-ready'; return out; }
    window.__KEY_CALLS__ = [];
    var realFetch = window.fetch;
    window.fetch = function (url, opts) {
      var u = String(url);
      window.__KEY_CALLS__.push({ url: u, auth: (opts && opts.headers && opts.headers.Authorization) || null });
      if (u.indexOf('api.deepseek.com') >= 0) {
        return Promise.resolve({ ok: true, json: function () {
          return Promise.resolve({ choices: [{ message: { content: 'TEST-REPLY' } }] });
        } });
      }
      return realFetch.apply(this, arguments);
    };
    var inp = document.getElementById('keyInput');
    var q = document.getElementById('askInput');
    if (!inp || !q || !document.getElementById('keyForget')) { out.fatal = 'key-ui-missing'; return out; }
    function setKey(v) { inp.value = v; inp.dispatchEvent(new Event('input', { bubbles: true })); }
    function ask() { q.value = '七月流火是什么意思'; document.getElementById('askBtn').click(); }
    function stored() { try { return localStorage.getItem('gx_ds_key'); } catch (e) { return 'ERR'; } }
    out.fresh = { stored: stored(), input: inp.value };
    setKey('sk-test1234567890'); ask(); await sleep(500);
    out.entered = { calls: window.__KEY_CALLS__.length, stored: stored(),
                    auth: (window.__KEY_CALLS__[0] || {}).auth };
    var n0 = window.__KEY_CALLS__.length;
    setKey(''); await sleep(120);
    out.cleared = { stored: stored() };
    ask(); await sleep(500);
    out.clearedNoSend = { newCalls: window.__KEY_CALLS__.length - n0 };
    setKey('sk-second99998888'); ask(); await sleep(500);
    out.reentered = { newCalls: window.__KEY_CALLS__.length - n0, stored: stored() };
    var n1 = window.__KEY_CALLS__.length;
    document.getElementById('keyForget').click(); await sleep(120);
    out.forget = { stored: stored(), input: inp.value };
    ask(); await sleep(500);
    out.forgetNoSend = { newCalls: window.__KEY_CALLS__.length - n1 };
    out.localAnswer = (document.getElementById('askOut').textContent || '').length > 20;
    out.ver = window.__SIDERA_VER__;
    return out;
  } catch (e) {
    out.fatal = 'EXC:' + String((e && e.message) || e);
    return out;
  }
})()
"""

proc = subprocess.Popen([
    EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--use-gl=angle', '--use-angle=swiftshader', '--allow-file-access-from-files',
    '--window-size=%s,%s' % (W, H), '--hide-scrollbars', '--disable-extensions',
    '--mute-audio', URL], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

ws = None
rc = 1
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
                target = t
                break
        if target:
            break
    if not target:
        print('NO_TARGET'); sys.exit(2)

    ws = create_connection(target['webSocketDebuggerUrl'], timeout=180)
    ws.settimeout(180)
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
            print('EVAL_ERR', json.dumps(r['exceptionDetails'], ensure_ascii=False)[:600])
            return None
        return r.get('result', {}).get('value')

    send('Runtime.enable'); send('Page.enable'); send('Log.enable')
    ready = False
    for _ in range(120):
        if ev("!!(window.GX && window.GROUND)") is True:
            ready = True; break
        time.sleep(0.5)
    print('ENGINE_READY', ready)
    if not ready:
        print('VERDICT FAIL'); sys.exit(1)

    res = ev(MAIN, True)
    print('RESULT', json.dumps(res, ensure_ascii=False)[:2500])

    errs = []
    while True:
        try:
            msg = json.loads(ws.recv())
        except (WebSocketTimeoutException, Exception):
            break
        if msg.get('method') == 'Runtime.exceptionThrown':
            errs.append(json.dumps(msg.get('params', {}), ensure_ascii=False)[:400])
        elif msg.get('method') == 'Log.entryAdded':
            e = msg.get('params', {}).get('entry', {})
            if e.get('level') == 'error':
                errs.append('LOG:' + str(e.get('text'))[:300])
    print('PAGE_ERRORS', json.dumps(errs, ensure_ascii=False)[:1500])

    if isinstance(res, dict) and not res.get('fatal') and not errs:
        fr = res.get('fresh') or {}
        en = res.get('entered') or {}
        checks = {
            'freshEmpty': fr.get('stored') is None and fr.get('input') == '',
            'enterSendsOnce': en.get('calls') == 1 and en.get('stored') == 'sk-test1234567890'
                              and en.get('auth') == 'Bearer sk-test1234567890',
            'clearDeletesStorage': (res.get('cleared') or {}).get('stored') is None,
            'clearStopsSending': (res.get('clearedNoSend') or {}).get('newCalls') == 0,
            'reenterResumes': (res.get('reentered') or {}).get('newCalls') == 1
                              and (res.get('reentered') or {}).get('stored') == 'sk-second99998888',
            'forgetClearsAll': (res.get('forget') or {}).get('stored') is None
                               and (res.get('forget') or {}).get('input') == '',
            'forgetStopsSending': (res.get('forgetNoSend') or {}).get('newCalls') == 0,
            'localAnswerAlive': res.get('localAnswer') is True,
            'versionIsNew': res.get('ver') == EXPECT_VER,
        }
        print('CHECKS', json.dumps(checks, ensure_ascii=False))
        ok = all(checks.values())
        print('VERDICT', 'PASS' if ok else 'FAIL')
        rc = 0 if ok else 1
    else:
        print('VERDICT FAIL')
finally:
    try:
        if ws: ws.close()
    except Exception:
        pass
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()
sys.exit(rc)