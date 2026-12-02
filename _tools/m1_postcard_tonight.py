# -*- coding: utf-8 -*-
"""真机出「双联明信片」：本地 v20261113b · 真实当前日期 · 现行口径。

产出是**模型输出**（卡面数字由产品内核此刻算出），不是观测。
本脚本不写入任何观测值，也不做任何「实测」断言。
用途：替换 PPT/视频里那张仍印着旧口径（6 颗 / 仰角 44°）的明信片截图。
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
from websocket import create_connection  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, '_tools')
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = 'file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/')
PORT = 9800 + (os.getpid() % 150)
profile = tempfile.mkdtemp(prefix='qmpost')
proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
fails = []
errs = []


def chk(name, ok, info):
    print(('PASS ' if ok else 'FAIL ') + name + ' :: ' + json.dumps(info, ensure_ascii=False)[:500])
    if not ok:
        fails.append(name)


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
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=180)
    mid = [0]

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('method') == 'Runtime.exceptionThrown':
                d = (m.get('params') or {}).get('exceptionDetails') or {}
                errs.append((d.get('text') or '') + ' ' +
                            str((d.get('exception') or {}).get('description') or '')[:200])
                continue
            if m.get('id') == mid[0]:
                return m

    def ev(expr):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True})
        return r.get('result', {}).get('result', {}).get('value')

    send('Runtime.enable')
    send('Page.enable')
    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    for _ in range(90):
        if ev("(function(){return !!(window.GROUND&&window.GX&&GROUND.windowCount&&GX.__cardDataURL);})()"):
            break
        time.sleep(0.5)

    # 前置：片头叙事补间（Bortle 1→9→1）必须已停手，否则明信片印的是移动中的档
    t0 = time.time()
    intro = None
    while time.time() - t0 < 30:
        intro = ev("(function(){return {disp:(document.getElementById('intro')||{}).style?"
                   "document.getElementById('intro').style.display:'?'};})()")
        if intro and intro.get('disp') == 'none':
            break
        time.sleep(0.5)
    settle = None
    for _ in range(40):
        b1 = ev("(function(){return GX.getBortle();})()")
        time.sleep(2.0)
        b2 = ev("(function(){return GX.getBortle();})()")
        if b1 == b2:
            settle = b2
            break
    chk('0 前置：片头已收、光害档 2 秒内不再自变', settle is not None, {'intro': intro, 'settle': settle})

    # 真实控件把档拧到 8（北京城区典型）
    ev("(function(){var s=document.getElementById('bortle');s.value='8';"
       "s.dispatchEvent(new Event('input',{bubbles:true}));return 1;})()")
    for _ in range(40):
        v = ev("(function(){return {g:GROUND.state().bortle,x:GX.getBortle()};})()")
        if v and v['g'] == 8 and v['x'] == 8:
            break
        time.sleep(0.35)
    time.sleep(1.4)

    line = ev("(function(){return GX.__cardVerifyLine?GX.__cardVerifyLine():null;})()")
    chk('A 明信片预测行取到且为现行口径（一拳宽=直径 10°，星数=内核）',
        bool(line) and ('一拳宽（10°）' in line) and ('6 颗' not in line), {'cardLine': line})

    data = None
    for _ in range(6):
        data = ev("(function(){try{return GX.__cardDataURL();}catch(e){return 'ERR:'+e.message;}})()")
        if isinstance(data, str) and data.startswith('data:image/png;base64,'):
            break
        time.sleep(1.5)
    shot = os.path.join(OUT, 'm1_postcard_tonight.png')
    ok = isinstance(data, str) and data.startswith('data:image/png;base64,')
    if ok:
        with open(shot, 'wb') as f:
            f.write(base64.b64decode(data.split(',', 1)[1]))
    chk('B 双联明信片画布已落盘（1200×750，非空白）',
        ok and os.path.exists(shot) and os.path.getsize(shot) > 60000,
        {'path': shot, 'bytes': (os.path.getsize(shot) if os.path.exists(shot) else 0),
         'head': (data[:40] if isinstance(data, str) else data)})

    chk('C 全程零未捕获异常', not errs, {'errs': errs[:5]})

    st = ev("(function(){var s=GROUND.state();return {ver:window.__SIDERA_VER__,city:s.city,"
            "hours:s.hours,bortle:s.bortle,now:new Date().toString()};})()")
    print('\n===== 这张明信片（模型输出，非观测） =====')
    print(json.dumps({'state': st, 'cardLine': line}, ensure_ascii=False, indent=1))
    print('\nVERDICT: %s' % ('ALL PASS' if not fails else 'FAIL x%d: %s' % (len(fails), ' / '.join(fails))))
    sys.exit(0 if not fails else 1)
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
