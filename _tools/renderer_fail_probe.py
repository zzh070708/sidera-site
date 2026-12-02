#!/usr/bin/env python3
"""渲染器创建失败的健壮性取证（对应「3D 引擎未能加载」那条崩溃路径）。

在新文档阶段拦截 HTMLCanvasElement.getContext，模拟真实 GPU 的两类失败：
  A) 只有高配档（antialias / preserveDrawingBuffer，最吃显存）创建失败
     → 断言引擎逐级降配后仍能起来（GX/renderer 存在、无致命横幅）。
  B) 每一档都创建失败（显存彻底不足）
     → 断言给出「显存/显卡驱动」这类可执行的中文指引，而不是一句无用的
        「请确认浏览器支持 WebGL」；且三个降级档都尝试过。
"""
import json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9800 + (os.getpid() % 60)
BASE_URL = 'http://127.0.0.1:8765/index.html?shot=1'


def run(scenario):
    profile = tempfile.mkdtemp(prefix='qcrf')
    proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--user-data-dir=' + profile,
      '--remote-debugging-port=%d' % PORT, '--use-gl=angle', '--use-angle=swiftshader',
      '--allow-file-access-from-files', '--window-size=1240,820', BASE_URL],
      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ws = None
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
                    target = t; break
            if target: break
        if not target:
            return {'err': 'NO_TARGET'}
        ws = create_connection(target['webSocketDebuggerUrl'], timeout=120); ws.settimeout(120)
        mid = [0]

        def send(m, p=None):
            mid[0] += 1; ws.send(json.dumps({'id': mid[0], 'method': m, 'params': p or {}}))
            while True:
                msg = json.loads(ws.recv())
                if msg.get('id') == mid[0]:
                    return msg.get('result', {})

        def ev(e):
            r = send('Runtime.evaluate', {'expression': e, 'returnByValue': True})
            if 'exceptionDetails' in r:
                return {'EVAL_ERR': json.dumps(r['exceptionDetails'])[:300]}
            return r.get('result', {}).get('value')

        send('Runtime.enable'); send('Page.enable')
        # 关键：THREE 除了 'webgl'/'webgl2' 还会退到 'experimental-webgl'，必须一并拦下，
        # 否则 scenario B 会从这条后门拿到真实上下文，测不出彻底失败。
        patch = ("(function(){var o=HTMLCanvasElement.prototype.getContext;"
          "window.__GC=[];"
          "HTMLCanvasElement.prototype.getContext=function(t,at){"
          "  var pdb=!!(at&&at.preserveDrawingBuffer); var aa=!!(at&&at.antialias);"
          "  window.__GC.push({t:t,aa:aa,pdb:pdb});"
          "  var mode='%s';" % scenario +
          "  if(t.indexOf('webgl')>=0||t==='experimental-webgl'){"
          "    if(mode==='tier1'&&(pdb||aa)) return null;"
          "    if(mode==='all') return null;"
          "  }"
          "  return o.call(this,t,at);};})()")
        send('Page.addScriptToEvaluateOnNewDocument', {'source': patch})
        send('Page.navigate', {'url': BASE_URL})
        st = None
        for _ in range(80):
            time.sleep(0.3)
            st = ev("(function(){var f=document.getElementById('fatal');return {"
                    "gx:!!window.GX, renderer:!!window.renderer,"
                    "initErr:window.__GX_INIT_ERR__||null,"
                    "fatalDisp:f?f.style.display:'no-el', fatalText:f?(f.textContent||'').slice(0,60):null,"
                    "gcCalls:(window.__GC?window.__GC.length:-1)};})()")
            if st and (st.get('gx') or (st.get('initErr') is not None)):
                break
        return st or {'err': 'timeout'}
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


a = run('tier1')
print('TIER1_FAIL', json.dumps(a, ensure_ascii=False))
b = run('all')
print('ALL_FAIL', json.dumps(b, ensure_ascii=False))

checksA = {
    'recoveredWithLowTier': bool(a) and a.get('gx') is True and a.get('renderer') is True,
    'noFatalBanner': bool(a) and (a.get('fatalDisp') in ('none', '', None)),
}
checksB = {
    'gxAbsent': bool(b) and b.get('gx') is False,
    'initErrSet': bool(b) and isinstance(b.get('initErr'), str) and ('显存' in b.get('initErr')),
    'fatalShowsActionableMsg': bool(b) and isinstance(b.get('fatalText'), str)
                               and ('显存' in b.get('fatalText')) and ('浏览器支持 WebGL' not in b.get('fatalText')),
    'allTiersAttempted': bool(b) and (b.get('gcCalls') or 0) >= 3,
}
print('CHECKS_A', json.dumps(checksA, ensure_ascii=False))
print('CHECKS_B', json.dumps(checksB, ensure_ascii=False))
ok = all(checksA.values()) and all(checksB.values())
print('VERDICT', 'PASS' if ok else 'FAIL')
sys.exit(0 if ok else 1)
