#!/usr/bin/env python3
"""#22 指针增益取证：手留在画面中央即可把光标扫到屏幕四边，边缘不再脱框。

两层证明，任何一步失败即 exit 1：
  A. 纯函数 GESTURE.__pointMap（生产代码本体）：
     中心→屏幕中心；中央手部区域(mx/my∈[0.24,0.76])→四边；越界钳制；单调；
     扫满全屏所需的手部跨度 < 0.6（即手不必移到摄像头视野边缘）。
  B. 驱动真实 act() 的「指住」分支：把真实手掌关键点摆成食指伸出姿势，
     指尖停在画面中央某处，喂若干帧让平滑收敛，读光标 DOM 的 transform，
     必须落在对应屏幕边缘附近——证明增益真的接进了生产链路，而非孤立函数。
  全程不得向第三方域名发请求；不得有运行时异常。
"""
import base64, json, os, re, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection, WebSocketTimeoutException

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = os.environ.get('URL') or 'http://127.0.0.1:8765/index.html?selftest=1'
W, H = 1240, 820
PORT = 9700 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcgain')

MAIN = r"""
(async function () {
  var out = {};
  function sleep(ms){ return new Promise(function(r){ setTimeout(r, ms); }); }
  try {
    out.ready = !!(window.GESTURE && window.GX && window.GROUND);
    if (!out.ready) { out.fatal='app-not-ready'; return out; }
    out.ver = window.__SIDERA_VER__ || null;
    out.vw = window.innerWidth; out.vh = window.innerHeight;
    if (typeof GESTURE.__pointMap !== 'function') { out.fatal='no-__pointMap'; return out; }

    /* ---- A. 纯函数 ---- */
    var pm = GESTURE.__pointMap, W = window.innerWidth, H = window.innerHeight;
    function near(a,b,tol){ return Math.abs(a-b) <= (tol||1); }
    var c = pm(0.5,0.5);
    out.pure = {
      center: { x:+c.x.toFixed(1), y:+c.y.toFixed(1), ok: near(c.x,W/2,1)&&near(c.y,H/2,1) },
      right: { x:+pm(0.76,0.5).x.toFixed(1), ok: pm(0.76,0.5).x >= 0.985*W },
      left:  { x:+pm(0.24,0.5).x.toFixed(1), ok: pm(0.24,0.5).x <= 0.015*W },
      top:   { y:+pm(0.5,0.24).y.toFixed(1), ok: pm(0.5,0.24).y <= 0.015*H },
      bottom:{ y:+pm(0.5,0.76).y.toFixed(1), ok: pm(0.5,0.76).y >= 0.985*H },
      clampHi: { x:+pm(0.99,0.99).x.toFixed(1), y:+pm(0.99,0.99).y.toFixed(1),
                 ok: near(pm(0.99,0.99).x,W,1)&&near(pm(0.99,0.99).y,H,1) },
      clampLo: { ok: near(pm(0.01,0.01).x,0,1)&&near(pm(0.01,0.01).y,0,1) },
      monotonic: pm(0.40,0.5).x < pm(0.60,0.5).x && pm(0.5,0.40).y < pm(0.5,0.60).y
    };
    /* 扫满全屏所需手部跨度：nx=0 → mx=0.5-0.5/G；nx=1 → mx=0.5+0.5/G */
    var lo=0.5, hi=0.5;
    for (var m=0; m<=1.0001; m+=0.002){ if (pm(m,0.5).x<=0.001*W) lo=m; if (pm(m,0.5).x>=0.999*W){ hi=m; break; } }
    out.pure.span = +(hi-lo).toFixed(3);
    out.pure.spanCentral = (hi-lo) < 0.60;

    /* ---- B. 驱动真实 act() 指住分支 ---- */
    for (var k=0;k<60 && GX.mode()!=='ground';k++){ var sk=document.getElementById('introSkip'); if(sk)sk.click(); await sleep(250); }
    await sleep(400);
    var fab=document.getElementById('gestFab'); if(fab){ fab.classList.add('show'); fab.click(); }
    for (var i=0;i<400 && !GESTURE.active();i++) await sleep(100);
    out.active = GESTURE.active();
    if (!out.active){ out.fatal='gesture-never-active'; return out; }
    await sleep(800);
    var det = await GESTURE.__detect('/_shots/hand4.jpg');
    if (!det.lm || det.lm.length!==21){ out.fatal='no-hand-21:'+(det.err||det.n); return out; }
    GESTURE.stop(); await sleep(300);
    var L = det.lm;
    function pointingPose(p){
      return p.map(function(q,i){
        if(i===12) return {x:p[10].x,y:p[10].y,z:p[10].z||0};
        if(i===16) return {x:p[14].x,y:p[14].y,z:p[14].z||0};
        return {x:q.x,y:q.y,z:q.z||0};
      });
    }
    var P0 = pointingPose(L);
    /* 把整只手平移，使食指尖(8)镜像后 mx=1-x 落到 targetMX，my=y 落到 targetMY */
    function tipAt(tmx,tmy){
      var dx=(1-tmx)-P0[8].x, dy=tmy-P0[8].y;
      return P0.map(function(q){ return {x:q.x+dx,y:q.y+dy,z:q.z||0}; });
    }
    function readDot(){
      var d=document.getElementById('gestDot'); if(!d) return null;
      var m=/translate\(([-\d.]+)px,\s*([-\d.]+)px\)/.exec(d.style.transform||'');
      return m?{x:+m[1],y:+m[2]}:{raw:d.style.transform};
    }
    function drive(tmx,tmy){
      var pose=tipAt(tmx,tmy);
      GESTURE.__feed(pose,true);
      for(var f=0;f<18;f++) GESTURE.__feed(pose,false);  /* 紧喂收敛平滑，真实时间几乎不流逝→不触发驻留点击 */
      return readDot();
    }
    out.driven = {
      center: drive(0.50,0.50),
      right:  drive(0.76,0.50),   /* 指尖镜像 mx=0.76（相机 x=0.24，画面中央偏左）→ 光标应到右边 */
      left:   drive(0.24,0.50),
      top:    drive(0.50,0.24),
      bottom: drive(0.50,0.76)
    };
    out.tipCamRight = +(1-0.76).toFixed(2);  /* 0.24：手在画面中央区域，未触边 */

    out.external = (performance.getEntriesByType?performance.getEntriesByType('resource'):[])
      .map(function(e){return e.name;})
      .filter(function(n){ return n.indexOf(location.origin)!==0 && n.indexOf('data:')!==0 && n.indexOf('blob:')!==0; });
    return out;
  } catch(e){ out.fatal='EXC:'+String((e&&e.message)||e); return out; }
})()
"""

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--use-gl=angle', '--use-angle=swiftshader', '--allow-file-access-from-files',
    '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream',
    '--window-size=%d,%d' % (W, H), '--hide-scrollbars', '--disable-extensions', '--mute-audio', URL],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None; rc = 1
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
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=180); ws.settimeout(180)
    mid = [0]
    def send(m, p=None):
        mid[0] += 1; ws.send(json.dumps({'id': mid[0], 'method': m, 'params': p or {}}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get('id') == mid[0]: return msg.get('result', {})
    def ev(e, a=False):
        r = send('Runtime.evaluate', {'expression': e, 'returnByValue': True, 'awaitPromise': a})
        if 'exceptionDetails' in r:
            print('EVAL_ERR', json.dumps(r['exceptionDetails'], ensure_ascii=False)[:500]); return None
        return r.get('result', {}).get('value')
    send('Runtime.enable'); send('Page.enable'); send('Log.enable')
    for _ in range(160):
        if ev("(document.readyState==='complete' && !!window.GX && typeof window.__SIDERA_VER__!=='undefined')") is True: break
        time.sleep(0.5)
    res = ev(MAIN, True)
    print('RESULT', json.dumps(res, ensure_ascii=False)[:3500])
    errs = []
    while True:
        try: msg = json.loads(ws.recv())
        except Exception: break
        if msg.get('method') == 'Runtime.exceptionThrown':
            errs.append(json.dumps(msg.get('params', {}), ensure_ascii=False)[:300])
        elif msg.get('method') == 'Log.entryAdded':
            e = msg.get('params', {}).get('entry', {})
            if e.get('level') == 'error': errs.append('LOG:' + str(e.get('text'))[:200])
    print('PAGE_ERRORS', json.dumps(errs, ensure_ascii=False)[:1500])
    if isinstance(res, dict) and not res.get('fatal'):
        p = res.get('pure', {}); d = res.get('driven', {}); vw = res.get('vw', W); vh = res.get('vh', H)
        def dx(v): return (v or {}).get('x')
        def dy(v): return (v or {}).get('y')
        checks = {
            'pure_center': p.get('center', {}).get('ok'),
            'pure_right': p.get('right', {}).get('ok'),
            'pure_left': p.get('left', {}).get('ok'),
            'pure_top': p.get('top', {}).get('ok'),
            'pure_bottom': p.get('bottom', {}).get('ok'),
            'pure_clampHi': p.get('clampHi', {}).get('ok'),
            'pure_clampLo': p.get('clampLo', {}).get('ok'),
            'pure_monotonic': p.get('monotonic'),
            'pure_spanCentral': p.get('spanCentral'),
            'active': res.get('active') is True,
            'drive_center': dx(d.get('center')) is not None and abs(dx(d['center']) - vw/2) < 3 and abs(dy(d['center']) - vh/2) < 3,
            'drive_rightEdge': dx(d.get('right')) is not None and dx(d['right']) >= 0.97*vw,
            'drive_leftEdge': dx(d.get('left')) is not None and dx(d['left']) <= 0.03*vw,
            'drive_topEdge': dy(d.get('top')) is not None and dy(d['top']) <= 0.03*vh,
            'drive_bottomEdge': dy(d.get('bottom')) is not None and dy(d['bottom']) >= 0.97*vh,
            'handCentralAtRight': res.get('tipCamRight', 1) < 0.35,
            'noExternal': not res.get('external'),
            'noRuntimeErrors': not errs,
        }
        ok = all(bool(v) for v in checks.values())
        print('CHECKS', json.dumps(checks, ensure_ascii=False))
        print('SPAN', p.get('span'), 'VW', vw, 'VH', vh)
        print('VERDICT', 'PASS' if ok else 'FAIL')
        rc = 0 if ok else 1
    else:
        print('VERDICT', 'FAIL', (res or {}).get('fatal'))
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    proc.terminate()
    try: proc.wait(timeout=5)
    except Exception: proc.kill()
sys.exit(rc)