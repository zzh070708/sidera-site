# -*- coding: utf-8 -*-
"""光害档漂移诊断：动时刻滑块 / 换城市，会不会把当前 Bortle 档悄悄改掉。

起因：口径闸门里先 setBortle(8) 再派发 hourRange 的 input 事件，
结果卡片回读成 Bortle 1（极限星等 7.6）——若属实，「改时刻」这条最常见的操作
会把预测卡的光害前提换掉，等于换了前提还在沿用旧承诺。
逐步打印 setSite / setBortle / 派发 input 前后的 GROUND.state().bortle 与卡片星数。
"""
import json, os, subprocess, sys, tempfile, time, urllib.request

sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = 'file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/')
PORT = 9800 + (os.getpid() % 150)
profile = tempfile.mkdtemp(prefix='qcmdrift')
proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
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
        raise SystemExit('no target')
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

    send('Runtime.enable')
    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    for _ in range(90):
        if ev("(function(){return !!(window.GROUND&&GROUND.windowCount);})()"):
            break
        time.sleep(0.5)

    SNAP = ("(function(){var w=GROUND.windowCount(661);var s=GROUND.state();"
            "return {b:s.bortle, hours:s.hours, city:s.city, count:w&&w.count, "
            "lim:w&&w.limit, uiB:(function(){var el=document.querySelector('[data-bortle],#bortleSel');"
            "return el?el.value||el.getAttribute('data-bortle'):null;})()};})()")
    print('T0 初始            ', json.dumps(ev(SNAP), ensure_ascii=False))
    print('T1 setBortle(8)    ', json.dumps(ev("(function(){GROUND.setBortle(8);return 1;})()") and ev(SNAP), ensure_ascii=False))
    print('T2 hourRange=22+input', json.dumps(ev(
        "(function(){var h=document.getElementById('hourRange');if(h){h.value='22';"
        "h.dispatchEvent(new Event('input',{bubbles:true}));}return 1;})()") and ev(SNAP), ensure_ascii=False))
    time.sleep(1.0)
    print('T3 input 后 1s      ', json.dumps(ev(SNAP), ensure_ascii=False))
    print('T4 卡片文本         ', (ev("(function(){return (document.getElementById('verifyCard')||{}).textContent||'';})()") or '')[:150])
    # 谁改的：GX 与 GROUND 两条入口都装记录器（app.js 走 GX，GROUND 内部引用可能绕过导出对象）
    ev("(function(){window.__CALLS__=[];"
       "var og=GROUND.setBortle;GROUND.setBortle=function(b,l){window.__CALLS__.push({via:'GROUND',b:b,"
       "stack:(new Error()).stack.split('\\n').slice(1,6).join(' | ')});return og.apply(GROUND,arguments);};"
       "var ox=GX.setBortle;GX.setBortle=function(b){window.__CALLS__.push({via:'GX',b:b,"
       "get:GX.getBortle(),stack:(new Error()).stack.split('\\n').slice(1,6).join(' | ')});"
       "return ox.apply(GX,arguments);};return 1;})()")
    ev("(function(){var h=document.getElementById('hourRange');if(h){h.value='23';"
       "h.dispatchEvent(new Event('input',{bubbles:true}));}return 1;})()")
    time.sleep(1.0)
    print('T5 setBortle 调用栈  ', json.dumps(ev("window.__CALLS__"), ensure_ascii=False)[:1600])
    print('T6 末态             ', json.dumps(ev(SNAP), ensure_ascii=False))
    print('T7 GX/INTRO 侧      ', json.dumps(ev(
        "(function(){return {gxGet:GX.getBortle(), introFrozen:(window.INTRO&&INTRO.frozen),"
        " mode:GX.mode(), bortleSlider:(document.getElementById('bortle')||{}).value,"
        " bortleVal:(document.getElementById('bortleVal')||{}).textContent};})()"), ensure_ascii=False))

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
