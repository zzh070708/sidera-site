#!/usr/bin/env python3
"""领航员「点不动」根因取证。

现象：nav_visual.py 三轮 poke 全部 changed=False——点 #xzHit 之后语泡一个字都不变。
读代码看不出原因（监听器就在第 526 行），所以要浏览器里的硬证据，逐项排除：
  A 页面上 #xzHit 到底有几个（重复 id 会让 getElementById 拿到没有监听器的那一个）；
  B 这个节点上到底挂没挂 click 监听器（CDP DOMDebugger.getEventListeners，不看源码）；
  C 同步点一次：perched 会不会翻（翻了=处理器跑过）、cap 会不会变、try/catch 抓到什么；
  D 页面内自采的 window error（比 CDP 事件更近，杜绝丢事件）；
  E 换成真实 MouseEvent('click',{bubbles:true}) 再点一次，区分 .click() 与派发路径。
用法：python _tools/poke_dbg.py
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
PORT = 9600 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcpokedbg')

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
exc = []
try:
    target = None
    for _ in range(80):
        try:
            lst = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2))
            target = next((t for t in lst if t.get('type') == 'page' and 'index.html' in t.get('url', '')), None)
            if target:
                break
        except Exception:
            pass
        time.sleep(0.5)
    if not target:
        raise SystemExit('FAIL no page target')
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=60)
    mid = [0]

    def handle(m):
        if m.get('method') == 'Runtime.exceptionThrown':
            d = m['params'].get('exceptionDetails', {})
            desc = (d.get('exception') or {}).get('description') or d.get('text') or ''
            exc.append(str(desc)[:200])

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == mid[0]:
                return m
            handle(m)

    def ev(expr):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True})
        if r.get('exceptionDetails'):
            return 'EVALERR ' + json.dumps(r['exceptionDetails'])[:200]
        return r.get('result', {}).get('result', {}).get('value')

    send('Runtime.enable')
    send('Page.enable')

    # 等角色在场（片头跳过 + alive），最长 300 秒
    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    t0 = time.time()
    ready = None
    while time.time() - t0 < 300:
        ready = ev("(function(){return window.NAVIGATOR?NAVIGATOR.state().alive:null;})()")
        if ready is True:
            break
        time.sleep(1.0)
    print('ALIVE=%s 用时 %.0fs' % (ready, time.time() - t0))
    if ready is not True:
        raise SystemExit('FAIL not alive')

    ev("(function(){window.__PX=[];window.addEventListener('error',function(e){"
       "window.__PX.push(String(e.message));});return 1;})()")

    print('A 重复 id 数: ' + str(ev("(function(){return document.querySelectorAll('#xzHit').length;})()")))
    print('A2 角色在场状态: ' + json.dumps(ev(
        "(function(){var s=NAVIGATOR.state();var el=document.getElementById('xzHit');"
        "var r=el.getBoundingClientRect();"
        "return{perched:s.perched,idx:s.idx,free:s.free,cap:(s.cap||'').slice(0,18),"
        "chip:s.chip,rect:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)],"
        "vis:getComputedStyle(el).display,pe:getComputedStyle(el).pointerEvents,z:getComputedStyle(el).zIndex};"
        "})()"), ensure_ascii=False))

    # B：CDP 直接问 DOM 这个节点挂了哪些监听器
    r = send('Runtime.evaluate', {'expression': "document.getElementById('xzHit')"})
    oid = r.get('result', {}).get('result', {}).get('objectId')
    if oid:
        ls = send('DOMDebugger.getEventListeners', {'objectId': oid, 'depth': -1})
        items = ls.get('result', {}).get('listeners', [])
        print('B 监听器: ' + json.dumps([{'type': x.get('type'), 'line': (x.get('location') or {}).get('lineNumber'),
                                          'src': (x.get('script') or '').split('/')[-1]} for x in items],
                                        ensure_ascii=False))
    else:
        print('B 监听器: 取不到 objectId ' + json.dumps(r)[:200])

    # C：同步点一次，看 perched 是否翻转（处理器跑过的唯一不依赖文案的证据）
    print('C 同步点击: ' + json.dumps(ev(
        "(function(){var s0=NAVIGATOR.state();"
        "var b0={perched:s0.perched,cap:s0.cap,chip:s0.chip};"
        "var err=null;"
        "try{document.getElementById('xzHit').click();}catch(e){err=String(e&&e.message||e);}"
        "var s1=NAVIGATOR.state();"
        "return{err:err,before:b0,after:{perched:s1.perched,cap:(s1.cap||'').slice(0,24),chip:s1.chip},"
        "px:window.__PX};})()"), ensure_ascii=False))

    # E：换成真实事件派发再试一次（.click() 与 dispatchEvent 路径不同）
    print('E 派发事件: ' + json.dumps(ev(
        "(function(){var s0=NAVIGATOR.state();var b0={perched:s0.perched,cap:s0.cap};"
        "var el=document.getElementById('xzHit');"
        "el.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window}));"
        "var s1=NAVIGATOR.state();"
        "return{before:b0,after:{perched:s1.perched,cap:(s1.cap||'').slice(0,24),chip:s1.chip},px:window.__PX};})()"),
        ensure_ascii=False))

    # F：等 3 秒后再读一次（防止处理器是异步生效的）
    time.sleep(3.0)
    print('F 3 秒后: ' + json.dumps(ev(
        "(function(){var s=NAVIGATOR.state();return{perched:s.perched,cap:(s.cap||'').slice(0,24),"
        "chip:s.chip,px:window.__PX};})()"), ensure_ascii=False))

    # G：复现失败现场——等它「睡着歇在角落」（nav_visual 里点不动的那一态），再点一次
    t0 = time.time()
    p = None
    while time.time() - t0 < 90:
        p = ev("(function(){var s=NAVIGATOR.state();return{perched:s.perched,cap:(s.cap||'').slice(0,12),"
               "nav:[Math.round(s.nav.x),Math.round(s.nav.y)],err:s.err};})()")
        if p and p.get('perched') is True:
            break
        time.sleep(1.0)
    print('G0 等到睡着: ' + json.dumps(p, ensure_ascii=False) + ' 等 %.0fs' % (time.time() - t0))
    print('G1 睡着时点击: ' + json.dumps(ev(
        "(function(){var s0=NAVIGATOR.state();"
        "var b0={perched:s0.perched,cap:(s0.cap||'').slice(0,12),"
        "nav:[Math.round(s0.nav.x),Math.round(s0.nav.y)]};"
        "var err=null;"
        "try{document.getElementById('xzHit').click();}catch(e){err=String(e&&e.message||e);}"
        "var s1=NAVIGATOR.state();"
        "return{err:err,before:b0,after:{perched:s1.perched,cap:(s1.cap||'').slice(0,24),chip:s1.chip,"
        "target:[Math.round(s1.nav.tx),Math.round(s1.nav.ty)],size:s1.nav.size,err:s1.err},px:window.__PX};})()"),
        ensure_ascii=False))
    time.sleep(3.0)
    print('G2 3 秒后: ' + json.dumps(ev(
        "(function(){var s=NAVIGATOR.state();return{perched:s.perched,cap:(s.cap||'').slice(0,24),"
        "chip:s.chip,nav:[Math.round(s.nav.x),Math.round(s.nav.y)],"
        "target:[Math.round(s.nav.tx),Math.round(s.nav.ty)],err:s.err,px:window.__PX};})()"), ensure_ascii=False))

    print('CDP 异常: ' + json.dumps(exc[:6], ensure_ascii=False))
except Exception as e:
    print('DIAG ERROR ' + repr(e))
    raise
finally:
    try:
        if ws:
            ws.close()
    except Exception:
        pass
    try:
        proc.terminate()
        proc.wait(timeout=15)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
