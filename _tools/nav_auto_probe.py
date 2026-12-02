#!/usr/bin/env python3
"""定向证伪：重播+自动推进是否真的从第 0 站重新走。
先跑完一遍航线→重播→原子读重置态→开自动→8s/11s 两次读，断言正在途中而非旧终态。"""
import json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = 'file:///' + os.path.join(ROOT, '_preview', 'navigator.html').replace('\\', '/')
PORT = 9600 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcnavauto')
proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
try:
    target = None
    for _ in range(60):
        try:
            lst = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2))
            target = next((t for t in lst if t.get('type') == 'page' and 'navigator' in t.get('url', '')), None)
            if target: break
        except Exception: pass
        time.sleep(0.5)
    if not target: raise SystemExit('FAIL no target')
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=30)
    mid = [0]
    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == mid[0]: return m
    def ev(expr, await_p=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': await_p})
        return r.get('result', {}).get('result', {}).get('value')
    send('Runtime.enable')
    fails = []
    def check(name, ok, extra=''):
        print(('PASS ' if ok else 'FAIL ') + name + (' ' + str(extra) if extra else ''))
        if not ok: fails.append(name)

    for _ in range(60):
        if ev('!!window.__NAV__'): break
        time.sleep(0.5)
    time.sleep(1.5)

    # 先正常跑完末站，进入 free 终态（复刻主探针的前置状态）
    ev('__NAV__.enterStop(3)')
    time.sleep(0.5)
    ev('document.getElementById("capChip").click()')
    time.sleep(7.5)
    st = ev('__NAV__.stop()')
    check('pre-finished', st['idx'] == 4 and st['free'] and st['complete'], st)

    # 重播：点击与读态同帧原子完成
    r = ev('(function(){document.getElementById("dReplay").click();return {st:__NAV__.stop(),auto:__NAV__.dir.auto};})()')
    st = r['st']
    check('replay-resets', st['idx'] == 0 and not st['free'] and not st['complete'] and not any(st['done']), (st, r['auto']))

    ev('document.getElementById("dAuto").click()')
    check('auto-on', ev('__NAV__.dir.auto') is True)
    # 无头 rAF 被节流，自动闸按帧时间触发 → 用轮询代替固定 sleep。
    # 核心证伪：第 0 站完成后进入第 1 站的瞬间，done[1] 必须仍为 false
    # （旧版自动闸每帧重复点火，stop0 的迟到滑杆回调会越站完成 stop1）。
    st0 = None
    for _ in range(80):
        st0 = ev('__NAV__.stop()')
        if st0['done'][0]: break
        time.sleep(0.5)
    check('auto-stop0-done', st0['done'][0] and st0['idx'] == 0 and not st0['free'], st0)
    st1 = None
    for _ in range(80):
        st1 = ev('__NAV__.stop()')
        if st1['idx'] >= 1: break
        time.sleep(0.5)
    check('auto-advanced-no-leak', st1['idx'] == 1 and st1['done'][0] and not st1['done'][1] and not st1['free'], st1)
    time.sleep(5)
    st5 = ev('__NAV__.stop()')
    check('stop1-not-precompleted', st5['idx'] == 1 and not st5['done'][1], st5)
    ev('document.getElementById("dAuto").click()')
    check('auto-off', ev('__NAV__.dir.auto') is False)
    check('no-err', ev('__NAV__.err()') is None, ev('__NAV__.err()'))
    print('FAILS=%d' % len(fails))
    sys.exit(1 if fails else 0)
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    proc.terminate()