#!/usr/bin/env python3
"""WebGL 上下文丢失/恢复取证：用 WEBGL_lose_context 扩展真实触发丢失与恢复，
断言「不刷新也能自动恢复」——丢失期间不弹致命横幅、恢复后画面重新渲染。
"""
import json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection, WebSocketTimeoutException

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = os.environ.get('URL') or 'http://127.0.0.1:8765/index.html?shot=1'
PORT = 9600 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcctx')

# 取一个稳定明亮的场景（银河上帝视角，暗空 Bortle 1）作为基线，
# 与 space_probe 里 brightPx>3000 的同一路径，避免落到黑暗的城市天幕导致假阴性。
SETUP_SCENARIO = r"""
(async function(){
  function sleep(ms){return new Promise(function(r){setTimeout(r,ms);});}
  for (var k=0;k<60 && GX.mode()!=='ground';k++){
    var sk=document.getElementById('introSkip'); if(sk) sk.click();
    await sleep(250);
  }
  await sleep(600);
  document.getElementById('modeBtn').click();   /* 进宇宙 */
  await sleep(2800);
  GX.setBortle(1);
  GX.flyTo({logD:4.5, az:0.6, el:0.95, target:[0,0,0], dur:600});
  await sleep(1200);
  return GX.mode();
})()
"""

# 上下文丢失后 getContextAttributes() 返回 null —— 必须空值兜底，否则整段探针崩成 null。
STATS = r"""
(function(){
  var cv=window.renderer.domElement; var c2=document.createElement('canvas');
  c2.width=cv.width; c2.height=cv.height;
  var x=c2.getContext('2d'); x.drawImage(cv,0,0);
  var d=x.getImageData(0,0,c2.width,c2.height).data, bright=0, mx=0;
  for(var i=0;i<d.length;i+=4){var L=(d[i]+d[i+1]+d[i+2])/3; if(L>40)bright++; if(L>mx)mx=L;}
  var f=document.getElementById('fatal');
  var gl=null; try{ gl=window.renderer.getContext(); }catch(e){}
  var ca=null; try{ ca = gl && gl.getContextAttributes ? gl.getContextAttributes() : null; }catch(e){}
  var ctxOk = !!(gl && !gl.isContextLost());
  return {brightPx:bright, maxL:mx,
          fatalDisp:f.style.display, fatalText:(f.textContent||'').slice(0,40),
          ctxLost: window.__GX_CTX_LOST__ ? window.__GX_CTX_LOST__() : 'no-hook',
          glLost: gl ? !!gl.isContextLost() : 'no-gl',
          pr: window.renderer.getPixelRatio(),
          pdb: !!(ca && ca.preserveDrawingBuffer)};
})()
"""

proc = subprocess.Popen([
    EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--use-gl=angle', '--use-angle=swiftshader', '--allow-file-access-from-files',
    '--window-size=1240,820', '--hide-scrollbars', '--disable-extensions',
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
                target = t; break
        if target: break
    if not target:
        print('NO_TARGET'); sys.exit(2)
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=120)
    ws.settimeout(120)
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
            print('EVAL_ERR', json.dumps(r['exceptionDetails'], ensure_ascii=False)[:500]); return None
        return r.get('result', {}).get('value')
    send('Runtime.enable'); send('Page.enable'); send('Log.enable')
    ready = False
    for _ in range(120):
        if ev("!!(window.GX && window.renderer && window.__GX_CTX_LOST__)") is True:
            ready = True; break
        time.sleep(0.5)
    print('APP_READY', ready)
    if not ready: sys.exit(2)
    # 落到明亮且稳定的银河场景作为基线（同 space_probe 的 galaxy_dark 路径）
    mode = ev(SETUP_SCENARIO, True)
    print('SCENARIO_MODE', mode)
    time.sleep(1.0)

    base = ev(STATS)
    print('BASE', json.dumps(base, ensure_ascii=False))

    # 1) 真实触发上下文丢失。
    #    关键：WEBGL_lose_context 必须在丢失【之前】拿到扩展句柄并全程复用；
    #    丢失后再 getContext().getExtension() 会拿到失效包装，restoreContext() 不生效。
    ev("(function(){var gl=window.renderer.getContext();"
       "window.__EXT=gl.getExtension('WEBGL_lose_context');return !!window.__EXT;})()")
    print('EXT_OK', ev("!!window.__EXT"))
    ev("window.__EXT.loseContext();'lost'")
    time.sleep(0.5)
    during = ev(STATS)
    print('DURING_LOST', json.dumps(during, ensure_ascii=False))

    # 2) 触发恢复（restoreContext 的 webglcontextrestored 是异步的，软件 GL 下要等数帧，轮询而非定长 sleep）
    ev("window.__EXT.restoreContext();'restored'")
    after = None
    for _ in range(40):                    # 最长约 8s 等恢复落位
        time.sleep(0.2)
        probe = ev("window.__GX_CTX_LOST__ ? window.__GX_CTX_LOST__() : 'no-hook'")
        if probe is False:
            break
    time.sleep(0.6)                        # 恢复后再给几帧把画面重绘出来
    after = ev(STATS)
    print('AFTER_RESTORE', json.dumps(after, ensure_ascii=False))

    errs = []
    ws.settimeout(2)
    while True:
        try:
            msg = json.loads(ws.recv())
        except Exception:
            break
        if msg.get('method') == 'Runtime.exceptionThrown':
            errs.append(json.dumps(msg.get('params', {}), ensure_ascii=False)[:300])
        elif msg.get('method') == 'Log.entryAdded':
            e = msg.get('params', {}).get('entry', {})
            if e.get('level') == 'error':
                errs.append('LOG:' + str(e.get('text'))[:200])
    print('PAGE_ERRORS', json.dumps(errs, ensure_ascii=False)[:1500])

    checks = {
        'rendererUp': bool(base) and base.get('brightPx', 0) > 2000 and base.get('glLost') is False,
        'pdbOnInShot': bool(base) and base.get('pdb') is True,
        'pixelRatioCapped': bool(base) and base.get('pr', 99) <= 1.5,
        'glReallyLost': bool(during) and during.get('glLost') is True,
        'ctxLostFlagged': bool(during) and during.get('ctxLost') is True,
        'noFatalWhileLost': bool(during) and ('自动恢复' in (during.get('fatalText') or '')) and ('刷新' not in (during.get('fatalText') or '')),
        'restored': bool(after) and after.get('ctxLost') is False and after.get('glLost') is False,
        'sceneBackAfterRestore': bool(after) and after.get('brightPx', 0) > 2000,
        'fatalClearedAfterRestore': bool(after) and (after.get('fatalDisp') == 'none'),
        'noErrors': not errs,
    }
    print('CHECKS', json.dumps(checks, ensure_ascii=False))
    rc = 0 if all(checks.values()) else 1
    print('VERDICT', 'PASS' if rc == 0 else 'FAIL')
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    proc.terminate()
sys.exit(rc)
