#!/usr/bin/env python3
"""宇宙幕取证：以太阳系为中心的无级缩放 + 真 3D 行星 + 银河清晰度。

走真实用户路径（点 modeBtn 进宇宙 → solarView），逐状态截图并客观量测：
  - 进宇宙默认落在太阳系（target≈[0,0,0]），而不是银心
  - 推近（logD 减小）目标始终钉在太阳 → 缩放有意义
  - 聚焦地球/土星：真 3D 球体真的渲染出来（__AV_PLANETS3D__ + 像素）
  - 拉远到银河尺度：分别在 Bortle 1（暗空）与 8（市中心）量「亮像素数」，
    用数据说明银河星星到底清不清楚，而不是靠肉眼猜
任何运行时异常一并抓出。截图存 _shots/space_<name>.png。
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
from websocket import create_connection, WebSocketTimeoutException

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = os.environ.get('URL') or 'http://127.0.0.1:8765/index.html?shot=1'
OUTDIR = os.path.join(ROOT, '_shots')
W, H = '1240', '820'
PORT = 9600 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcspace')

# 每个状态：name, 摆状态的 async JS, 落位等待毫秒
STATES = [
    ('solar_default', r"""
        /* 走真实片头退出路径：点 introSkip 直到 endIntro 把 INTRO.done 置真并落到地面。
           只把 #intro 藏掉是不够的——introTick/endIntro 的定时器仍会在十几秒后
           异步把模式切回 ground，污染后面的宇宙幕截图。 */
        for (var k=0;k<60 && GX.mode()!=='ground';k++){
          var sk=document.getElementById('introSkip'); if(sk) sk.click();
          await sleep(250);
        }
        await sleep(1200);
        document.getElementById('modeBtn').click();   /* 真实用户路径：回到宇宙 → solarView */
        await sleep(3200);                            /* 等 solarView(2600) 飞行落位 */
        return GX.state();
    """, 600),
    ('zoom_in', r"""
        GX.setView({logD:-5.6, az:0.62, el:0.42, target:[0,0,0]});
        await sleep(300); return GX.state();
    """, 500),
    ('earth', r"""
        GX.focusPlanet(2, 1800); await sleep(2400); return GX.state();
    """, 500),
    ('saturn', r"""
        GX.focusPlanet(5, 1800); await sleep(2400); return GX.state();
    """, 500),
    ('galaxy_dark', r"""
        GX.setBortle(1);
        /* flyTo 不带 follow 会清掉行星跟随，把注视点钉回太阳（setView 不清跟随） */
        GX.flyTo({logD:4.5, az:0.6, el:0.95, target:[0,0,0], dur:600});
        await sleep(1000); return GX.state();
    """, 700),
    ('galaxy_city', r"""
        GX.setBortle(8);
        GX.flyTo({logD:4.5, az:0.6, el:0.95, target:[0,0,0], dur:600});
        await sleep(1000); return GX.state();
    """, 700),
]

# 像素量测：把 WebGL 画布拷到 2D 读 luminance（preserveDrawingBuffer=true 才可读）
STATS_JS = r"""
(function(){
  var cv=GX.canvas; var c2=document.createElement('canvas');
  c2.width=cv.width; c2.height=cv.height;
  var x=c2.getContext('2d'); x.drawImage(cv,0,0);
  var d=x.getImageData(0,0,c2.width,c2.height).data;
  var bright=0,sum=0,n=d.length/4,mx=0,b2=0,cb=0;
  var cx0=Math.floor(c2.width/2-70),cx1=Math.floor(c2.width/2+70),cy0=Math.floor(c2.height/2-70),cy1=Math.floor(c2.height/2+70);
  for(var i=0;i<d.length;i+=4){var L=(d[i]+d[i+1]+d[i+2])/3; sum+=L; if(L>40)bright++; if(L>90)b2++; if(L>mx)mx=L;
    var px=(i/4)%c2.width, py=Math.floor((i/4)/c2.width); if(px>=cx0&&px<cx1&&py>=cy0&&py<cy1&&L>90)cb++;}
  var st=GX.state();
  return {logD:+st.logD.toFixed(3), az:+st.az.toFixed(3), el:+st.el.toFixed(3),
          target:st.target, mw:+st.mw.toFixed(3), bortle:st.bortle, drawn:st.drawn,
          anchor:st.anchor, planets3d:!!window.__AV_PLANETS3D__, flying:st.flying,
          meanL:+(sum/n).toFixed(2), brightPx:bright, veryBrightPx:b2, centerBright:cb, maxL:mx,
          w:cv.width, h:cv.height};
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
            print('EVAL_ERR', json.dumps(r['exceptionDetails'], ensure_ascii=False)[:500])
            return None
        return r.get('result', {}).get('value')

    send('Runtime.enable')
    send('Page.enable')
    send('Log.enable')

    ready = False
    for _ in range(120):
        if ev("!!(window.GX && window.GROUND && document.getElementById('modeBtn'))") is True:
            ready = True
            break
        time.sleep(0.5)
    print('APP_READY', ready)
    if not ready:
        sys.exit(2)

    results = []
    for name, setup, wait in STATES:
        expr = "(async function(){function sleep(ms){return new Promise(function(r){setTimeout(r,ms);});}try{" + setup + "}catch(e){return {err:String(e&&e.message||e)};}})()"
        st = ev(expr, True)
        time.sleep(wait / 1000.0)
        stats = ev(STATS_JS)
        shot = send('Page.captureScreenshot', {'format': 'png'})
        data = shot.get('data')
        path = os.path.join(OUTDIR, 'space_' + name + '.png')
        if data:
            with open(path, 'wb') as f:
                f.write(base64.b64decode(data))
        rec = {'name': name, 'setupState': st, 'stats': stats, 'png': os.path.getsize(path) if data else 0}
        results.append(rec)
        print('STATE', name, json.dumps(stats, ensure_ascii=False))

    errs = []
    ws.settimeout(2)   # 状态都截完了，排空事件只等 2s，别挂满 120s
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
    print('PAGE_ERRORS', json.dumps(errs, ensure_ascii=False)[:2000])

    # 客观断言
    by = {r['name']: (r['stats'] or {}) for r in results}
    sd = by.get('solar_default', {})
    zi = by.get('zoom_in', {})
    gd = by.get('galaxy_dark', {})
    gc = by.get('galaxy_city', {})
    # state().target 是「行星跟随对象」：钉在太阳时为 null；跟随行星时为 {kind,pi}
    checks = {
        'noErrors': not errs,
        'solarCentered': sd.get('target') is None and abs((sd.get('logD') or 99) - (-4.0)) < 0.06,
        'zoomInKeepsSun': zi.get('target') is None and (zi.get('logD') or 0) < (sd.get('logD') or 0),
        'zoomOutKeepsSun': gd.get('target') is None and gc.get('target') is None
                           and (gd.get('logD') or 0) > (sd.get('logD') or 0),
        'earth3d': by.get('earth', {}).get('planets3d') is True and (by.get('earth', {}).get('veryBrightPx') or 0) > 200,
        'saturn3d': by.get('saturn', {}).get('planets3d') is True and (by.get('saturn', {}).get('veryBrightPx') or 0) > 200,
        'galaxyDarkVisible': (gd.get('brightPx') or 0) > 3000,
        # 上帝视角的银河结构不该被城市 Bortle 抹掉（AstroVerse 做法）：
        # 市中心亮像素须达到暗空的一半以上，才证明旋臂结构真的在（而非只剩背景散星）
        'galaxyCityVisible': (gc.get('brightPx') or 0) > 0.5 * (gd.get('brightPx') or 0),
        # 太阳系锚点：银河尺度可见且居中发亮，太阳系近景淡出（不遮挡真实行星）
        'anchorInGalaxy': gd.get('anchor') is True and gc.get('anchor') is True and (gd.get('centerBright') or 0) > 150,
        'anchorHiddenInSolar': sd.get('anchor') is False and by.get('earth', {}).get('anchor') is False,
    }
    print('GALAXY_CLARITY', 'dark_brightPx', gd.get('brightPx'), 'city_brightPx', gc.get('brightPx'),
          'dark_mw', gd.get('mw'), 'city_mw', gc.get('mw'))
    print('CHECKS', json.dumps(checks, ensure_ascii=False))
    ok = all(checks.values())
    print('VERDICT', 'PASS' if ok else 'FAIL')
    rc = 0 if ok else 1
finally:
    try:
        if ws:
            ws.close()
    except Exception:
        pass
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()
sys.exit(rc)