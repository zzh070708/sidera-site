# -*- coding: utf-8 -*-
"""列出线上页面所有 >=400 的响应与加载失败请求，带真实 URL（不猜 favicon）。"""
import json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = os.environ.get('URL') or 'https://sidera-ex97vduzzp1.qoder.zone'
PORT = 9700 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcnet')
proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
bad, failed, logs = [], [], []
try:
    target = None
    for _ in range(80):
        try:
            lst = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2))
            target = next((t for t in lst if t.get('type') == 'page' and 'qoder.zone' in t.get('url', '')), None)
            if target:
                break
        except Exception:
            pass
        time.sleep(0.5)
    if not target:
        raise SystemExit('no target')
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=30)
    mid = [0]

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == mid[0]:
                return m

    send('Network.enable')
    send('Log.enable')
    send('Runtime.enable')

    def ev(expr):
        return send('Runtime.evaluate', {'expression': expr, 'returnByValue': True}).get('result', {}).get('result', {}).get('value')

    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    time.sleep(3)
    # 复刻 nav_visual 的驱动路径（不截图，快），让交互期才触发的请求也暴露出来
    for expr, hold in [("document.getElementById('xzChip').click()", 3),
                       ("document.getElementById('xzChip').click()", 5),
                       ("document.getElementById('xzPlan').children[2].click()", 4),
                       ("document.getElementById('xzPlan').children[3].click()", 4),
                       ("document.getElementById('xzPlanFree').click()", 3),
                       ("(function(){var l=GROUND.brightest(20);for(var i=0;i<l.length;i++){var p=GROUND.screenOf(l[i].i);"
                        "if(p&&p.front&&p.x>40&&p.x<innerWidth*0.62&&p.y>60&&p.y<innerHeight-140){var g=GROUND.whereIs(l[i].i);"
                        "GX.onSelect({kind:'star',i:l[i].i,alt:g.alt,az:g.az});return l[i].i;}}return -1;})()", 3)]:
        ev(expr)
        time.sleep(hold)
    t0 = time.time()
    ws.settimeout(0.3)
    while time.time() - t0 < 12:
        try:
            m = json.loads(ws.recv())
        except Exception:
            continue
        meth = m.get('method')
        if meth == 'Network.responseReceived':
            r = m['params']['response']
            if r.get('status', 0) >= 400:
                bad.append((r['status'], r['url']))
        elif meth == 'Network.loadingFailed':
            failed.append((m['params'].get('errorText'), m['params'].get('type')))
        elif meth == 'Log.entryAdded':
            e = m['params']['entry']
            if e.get('level') == 'error':
                logs.append((e.get('source'), e.get('url'), e.get('text', '')[:120]))
    print('HTTP>=400:', json.dumps(bad, ensure_ascii=False))
    print('loadingFailed:', json.dumps(failed, ensure_ascii=False))
    print('log-errors:', json.dumps(logs, ensure_ascii=False))
finally:
    try:
        if ws:
            ws.close()
    except Exception:
        pass
    try:
        proc.terminate(); proc.wait(timeout=15)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
