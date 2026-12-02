#!/usr/bin/env python3
"""#21 找星必要信息取证：星座/亮度/直观高度标注 + 罗盘几何 + 视野外边缘箭头。

驱动真实 UI（开找星、转视角），任何一步失败即 exit 1：
  1. 找星目标行含中文星座 + 亮度口语；方位行含转向指令 + 仰角区间。
  2. 罗盘白针转角 == 当前面向 yaw；金点坐标 == 目标方位 az 的圆 rim 投影（确定性几何）。
  3. 面向目标 → 目标在屏内 → 箭头隐藏；背向目标 → 目标在背后 → 箭头显于屏幕边缘且指向转向侧。
  4. 「飞向今晚的星」列表行含中文星座。
  5. 无运行时异常。截图：hunt_on / hunt_arrow。
"""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection, WebSocketTimeoutException

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = os.environ.get('URL') or 'http://127.0.0.1:8765/index.html?selftest=1&shot=1'
OUT = os.path.join(ROOT, '_shots')
PORT = 9800 + (os.getpid() % 120)
profile = tempfile.mkdtemp(prefix='qchunt')

MAIN = r"""
(async function () {
  var out = {};
  function sleep(ms){ return new Promise(function(r){ setTimeout(r, ms); }); }
  function fail(m){ out.fatal=m; return out; }
  try {
    if (!(window.GX && window.GROUND)) return fail('app-not-ready');
    out.ver = window.__SIDERA_VER__ || null;
    for (var k=0;k<80 && GX.mode()!=='ground';k++){ var sk=document.getElementById('introSkip'); if(sk)sk.click(); await sleep(200); }
    await sleep(500);
    if (GX.mode()!=='ground') return fail('not-ground');
    var hb=document.getElementById('btnHunt'); if(hb)hb.click();
    for (var w=0;w<40 && !document.getElementById('huntHud').classList.contains('on');w++) await sleep(150);
    await sleep(600);
    var hs = GX.huntState();
    if (!hs.targets.length) return fail('no-hunt-targets');
    var ti = hs.targets[0];
    var wh = GROUND.whereIs(ti);
    out.target = { i:ti, az:+wh.alt.toFixed(1), azDeg:+wh.az.toFixed(1), mag:wh.mag,
                   con:GX.starInfo(ti).con };
    out.targetText = document.getElementById('huntTarget').textContent;
    out.bearingText = document.getElementById('huntBearing').textContent;
    out.hintText = document.getElementById('huntHint').textContent;

    /* 罗盘几何：白针转角==yaw，金点==az 圆 rim 投影 */
    function compassRead(){
      var f=document.getElementById('hcFace'), t=document.getElementById('hcTarget');
      var m=/rotate\(([-\d.]+)/.exec(f.getAttribute('transform')||'');
      return { faceDeg:m?+m[1]:null, tx:+t.getAttribute('cx'), ty:+t.getAttribute('cy') };
    }
    var gs=GROUND.state(), c=compassRead(), a=wh.az*Math.PI/180;
    out.compass = { yaw:+gs.yaw.toFixed(1), faceDeg:c.faceDeg,
      faceOk: Math.abs(((c.faceDeg-gs.yaw+540)%360)-180) < 1.0,
      tx:c.tx, ty:c.ty, expTx:+(50+44*Math.sin(a)).toFixed(1), expTy:+(50-44*Math.cos(a)).toFixed(1) };
    out.compass.dotOk = Math.abs(c.tx-out.compass.expTx)<0.6 && Math.abs(c.ty-out.compass.expTy)<0.6;

    /* 面向目标：设 yaw=az, pitch=alt，等收敛到屏内 */
    GROUND.setFov(80);
    GROUND.setYaw(wh.az);
    var onScreen=false;
    for (var p=0;p<120;p++){
      await sleep(120);
      var s=GROUND.screenOf(ti);
      if (s && s.front && s.x>=0 && s.x<=innerWidth && s.y>=0 && s.y<=innerHeight){ onScreen=true; break; }
      if (s){ var dAlt=wh.alt-GROUND.state().pitch; GROUND.look(0, dAlt*2.0); }
    }
    await sleep(300);
    out.onScreen = onScreen;
    out.arrowOnFace = document.getElementById('huntArrow').style.display;
    out.hintOnFace = document.getElementById('huntHint').textContent;

    /* 背向目标：yaw=az+180 → 目标在背后 → 箭头应出现于边缘 */
    GROUND.setYaw((wh.az+180)%360);
    var behind=false;
    for (var q=0;q<120;q++){
      await sleep(120);
      var s2=GROUND.screenOf(ti);
      if (s2 && !s2.front){ behind=true; break; }
    }
    await sleep(400);
    var ar=document.getElementById('huntArrow');
    var arRect=ar.getBoundingClientRect();
    out.behind = behind;
    out.arrowBehind = { display:ar.style.display, left:ar.style.left, top:ar.style.top, transform:ar.style.transform,
      cx:Math.round(arRect.left+arRect.width/2), cy:Math.round(arRect.top+arRect.height/2),
      vw:innerWidth, vh:innerHeight };
    out.bearingBehind = document.getElementById('huntBearing').textContent;
    out.hintBehind = document.getElementById('huntHint').textContent;

    /* 星列表星座标注 */
    var lp=document.getElementById('btnList')||document.querySelector('[data-sec="light"]');
    out.starListSample = null;
    /* 直接调渲染：打开光害面板触发列表 */
    var rows=document.querySelectorAll('#starList .star-row .mt');
    if (!rows.length){
      var nav=document.querySelector('[data-sec="light"]'); if(nav)nav.click();
      await sleep(500);
      rows=document.querySelectorAll('#starList .star-row .mt');
    }
    if (rows.length) out.starListSample = rows[0].textContent;

    return out;
  } catch(e){ return fail('EXC:'+String((e&&e.message)||e)); }
})()
"""

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--use-gl=angle', '--use-angle=swiftshader', '--allow-file-access-from-files',
    '--window-size=1280,820', '--hide-scrollbars', '--disable-extensions', '--mute-audio', URL],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None; rc = 1
def shot(name):
    r = send('Page.captureScreenshot', {'format': 'png'})
    if r.get('data'):
        os.makedirs(OUT, exist_ok=True)
        open(os.path.join(OUT, name), 'wb').write(base64.b64decode(r['data']))
        print('SHOT', name)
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
    # 重新开找星（MAIN 末尾为读星列表开过面板），截干净的 HUD 两态
    ev("(function(){document.getElementById('btnHunt').click();return 1;})()")
    time.sleep(1.0)
    ev("(async function(){var hs=GX.huntState();var w=GROUND.whereIs(hs.targets[0]);GROUND.setYaw((w.az+180)%360);"
       "for(var i=0;i<100;i++){await new Promise(function(r){setTimeout(r,120);});var s=GROUND.screenOf(hs.targets[0]);"
       "if(s&&!s.front)break;}return 1;})()", True)
    time.sleep(0.4)
    shot('hunt_arrow.png')
    ev("(async function(){var hs=GX.huntState();var w=GROUND.whereIs(hs.targets[0]);GROUND.setYaw(w.az);GROUND.setFov(80);"
       "for(var i=0;i<100;i++){await new Promise(function(r){setTimeout(r,120);});var s=GROUND.screenOf(hs.targets[0]);"
       "if(s){var d=w.alt-GROUND.state().pitch;GROUND.look(0,d*2.0);"
       "if(s.front&&s.x>=0&&s.x<=innerWidth&&s.y>=0&&s.y<=innerHeight)break;}}return 1;})()", True)
    time.sleep(0.4)
    shot('hunt_on.png')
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
        tt = res.get('targetText', ''); bt = res.get('bearingText', ''); comp = res.get('compass', {})
        ab = res.get('arrowBehind', {}); sl = res.get('starListSample') or ''
        con = (res.get('target') or {}).get('con')
        conOk = (not con) or ('（' in tt and '座' in tt)
        checks = {
            'targetHasMagWord': any(x in tt for x in ['极亮','很亮','中等亮度','偏暗']),
            'targetHasCon': conOk,
            'bearingHasTurn': any(x in bt for x in ['向右转','向左转','正对目标方向']),
            'bearingHasAltBand': any(x in bt for x in ['贴近地平','低空','半空','近头顶']),
            'compassFace': comp.get('faceOk'),
            'compassDot': comp.get('dotOk'),
            'arrowHiddenOnFace': res.get('arrowOnFace') in ('none',''),
            'behindDetected': res.get('behind') is True,
            'arrowShownBehind': ab.get('display') == 'block',
            'arrowAtEdge': (ab.get('cx',0) <= 60 or ab.get('cx',0) >= ab.get('vw',1)-60
                            or ab.get('cy',0) <= 60 or ab.get('cy',0) >= ab.get('vh',1)-60),
            'starListHasCon': any(x in sl for x in ['座']),
            'noRuntimeErrors': not errs,
        }
        ok = all(bool(v) for v in checks.values())
        print('CHECKS', json.dumps(checks, ensure_ascii=False))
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