#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星仔领航助手·桌面宽度取证（1440x900 真实视口）。
在真实浏览器里断言：
  - 桌面宽度下迷你球默认显示，且与 #panel / #nav 几何不相交（不遮挡）
  - 展开卡片不压住底部 #nav
  - 画布真的绘制（非透明像素 > 阈值），无 __XZ_ERR / 运行时异常
  - guide() 返回真实亮星坐标；onVerdict(confirm/falsify) 真的触发情绪
截图存会话工作区，供 Read 亲眼复核。
"""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection, WebSocketTimeoutException

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
# 取证对象就是「这份包里的站点自己」：站点根由本文件位置推导，不必再指回某台机器的工作区。
STG = os.environ.get('SITE_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if not os.path.isfile(os.path.join(STG, 'index.html')):
    raise SystemExit('站点根下没有 index.html：%s（可用 SITE_ROOT 指定）' % STG)
URL = os.environ.get('URL') or ('file:///' + STG.replace('\\', '/') + '/index.html')
OUT = os.environ.get('XZ_OUT') or tempfile.gettempdir()
TAG = os.environ.get('XZ_TAG') or 'c3_desk_'
W, H = '1440', '900'
PORT = 9700 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcxzdesk')

proc = subprocess.Popen([
    EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--use-gl=angle', '--use-angle=swiftshader', '--allow-file-access-from-files',
    '--window-size=%s,%s' % (W, H), '--hide-scrollbars', '--disable-extensions',
    '--mute-audio', URL], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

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
            u = t.get('url', '')
            if t.get('type') == 'page' and (u.startswith('file:') or u.startswith('http')):
                target = t; break
        if target: break
    if not target:
        print('NO_TARGET'); sys.exit(2)
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=120); ws.settimeout(120)
    mid = [0]
    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get('id') == mid[0]: return msg.get('result', {})
    def ev(expr, awaitp=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': awaitp})
        if 'exceptionDetails' in r:
            print('EVAL_ERR', json.dumps(r['exceptionDetails'], ensure_ascii=False)[:400]); return None
        return r.get('result', {}).get('value')
    def shot(name):
        d = send('Page.captureScreenshot', {'format': 'png'}).get('data')
        p = os.path.join(OUT, name)
        if d:
            with open(p, 'wb') as f: f.write(base64.b64decode(d))
        return os.path.getsize(p) if d else 0

    send('Runtime.enable'); send('Page.enable'); send('Log.enable')
    ready = False
    for _ in range(120):
        if ev("!!(window.GX && window.GROUND && window.COMPANION)") is True:
            ready = True; break
        time.sleep(0.5)
    print('APP_READY', ready, 'VER', ev("window.__SIDERA_VER__"))
    if not ready: sys.exit(2)

    # 真实退出片头
    ev("(async function(){function s(ms){return new Promise(function(r){setTimeout(r,ms);});}"
       "for(var k=0;k<60 && GX.mode()!=='ground';k++){var sk=document.getElementById('introSkip');if(sk)sk.click();await s(200);}"
       "await s(800);return GX.mode();})()", True)
    time.sleep(1.0)

    # 几何 + 绘制探针（桌面默认态：迷你球）
    GEO = r"""
    (function(){
      function box(id){var e=document.getElementById(id);if(!e)return null;var r=e.getBoundingClientRect();
        var cs=getComputedStyle(e);if(cs.display==='none'||cs.visibility==='hidden')return {hidden:true};
        return {l:Math.round(r.left),t:Math.round(r.top),r:Math.round(r.right),b:Math.round(r.bottom),w:Math.round(r.width),h:Math.round(r.height)};}
      function overlap(a,b){if(!a||!b||a.hidden||b.hidden)return false;return !(a.l>=b.r||b.l>=a.r||a.t>=b.b||b.t>=a.b);}
      var dock=box('xzDock'),panel=box('panel'),nav=box('nav'),card=box('xzCard'),top=box('xzTopBtn');
      var cv=document.getElementById('xzCanvas');var painted=0,cw=0,ch=0;
      if(cv){cw=cv.width;ch=cv.height;try{var x=cv.getContext('2d');var d=x.getImageData(0,0,cv.width,cv.height).data;
        for(var i=3;i<d.length;i+=4){if(d[i]>8)painted++;}}catch(e){}}
      var ctl=[];document.querySelectorAll('#xzCtl button').forEach(function(b){var r=b.getBoundingClientRect();
        if(r.width<2)return;var hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
        ctl.push({a:b.getAttribute('data-a'),ok:hit===b||b.contains(hit)});});
      return {ver:window.__SIDERA_VER__,xzerr:window.__XZ_ERR||null,gxerr:window.__GX_RENDER_ERR||null,
        vw:innerWidth,vh:innerHeight,dock:dock,panel:panel,nav:nav,card:card,topBtn:top,
        dockVsPanel:overlap(dock,panel),dockVsNav:overlap(dock,nav),cardVsNav:overlap(card,nav),
        painted:painted,cw:cw,ch:ch,ctl:ctl,open:!!(document.getElementById('xzDock')||{}).classList&&document.getElementById('xzDock').classList.contains('open'),
        state:window.COMPANION.state?window.COMPANION.state():null};
    })()
    """
    g1 = ev(GEO)
    print('DESKTOP_COLLAPSED', json.dumps(g1, ensure_ascii=False))
    s1 = shot(TAG + 'collapsed.png')

    # 面板打开态（桌面真实遮挡风险）：迷你球仍须不压面板
    ev("(function(){var p=document.getElementById('panel');if(p)p.classList.add('open');return 1;})()")
    time.sleep(0.6)
    g1b = ev(GEO)
    print('DESKTOP_PANELOPEN', json.dumps(g1b, ensure_ascii=False))
    s1b = shot(TAG + 'panelopen.png')
    ev("(function(){var p=document.getElementById('panel');if(p)p.classList.remove('open');return 1;})()")
    time.sleep(0.4)

    # 展开卡片
    ev("(function(){if(window.COMPANION&&COMPANION.setOpen)COMPANION.setOpen(true);return 1;})()")
    time.sleep(1.2)
    g2 = ev(GEO)
    print('DESKTOP_OPEN', json.dumps(g2, ensure_ascii=False))
    s2 = shot(TAG + 'open.png')

    # guide + verdict 驱动
    drv = ev("(async function(){function s(ms){return new Promise(function(r){setTimeout(r,ms);});}"
      "try{COMPANION.guide();await s(400);var bub=(document.getElementById('xzBubble')||{}).textContent||'';"
      "COMPANION.onVerdict('confirm',1);await s(300);var e1=(document.getElementById('xzEmo')||{}).textContent||'';"
      "COMPANION.onVerdict('falsify',5);await s(300);var e2=(document.getElementById('xzEmo')||{}).textContent||'';"
      "return {bubble:bub.slice(0,80),emoConfirm:e1,emoFalsify:e2,xzerr:window.__XZ_ERR||null};}catch(e){return {err:String(e&&e.message||e)};}})()", True)
    print('DRIVE', json.dumps(drv, ensure_ascii=False))
    s3 = shot(TAG + 'guide.png')

    errs = []
    ws.settimeout(2)
    while True:
        try: msg = json.loads(ws.recv())
        except Exception: break
        if msg.get('method') == 'Runtime.exceptionThrown':
            errs.append(json.dumps(msg.get('params', {}), ensure_ascii=False)[:300])
        elif msg.get('method') == 'Log.entryAdded':
            e = msg.get('params', {}).get('entry', {})
            if e.get('level') == 'error': errs.append('LOG:' + str(e.get('text'))[:200])
    print('PAGE_ERRORS', json.dumps(errs, ensure_ascii=False)[:1200])

    g1 = g1 or {}; g1b = g1b or {}; g2 = g2 or {}; drv = drv or {}
    checks = {
        'version': g1.get('ver') == (os.environ.get('XZ_VER') or '20261111b'),
        'desktopWidth': (g1.get('vw') or 0) >= 1200,
        'miniVisibleDesktop': bool(g1.get('dock')) and not g1['dock'].get('hidden'),
        'noXzErr': not g1.get('xzerr') and not g2.get('xzerr') and not drv.get('xzerr'),
        'noPageErrors': not errs,
        'painted': (g1.get('painted') or 0) > 300,
        'dockClearsPanel': not g1.get('dockVsPanel'),
        'dockClearsPanelOpen': not g1b.get('dockVsPanel'),
        'dockClearsNav': not g1.get('dockVsNav'),
        'openCardClearsNav': not g2.get('cardVsNav'),
        'controlsClickable': bool(g2.get('ctl')) and all(c.get('ok') for c in g2.get('ctl', [])),
        'guideRealStar': ('方位' in (drv.get('bubble') or '')) or ('等' in (drv.get('bubble') or '')),
        'verdictFires': bool(drv.get('emoConfirm')) and bool(drv.get('emoFalsify')),
    }
    print('CHECKS', json.dumps(checks, ensure_ascii=False))
    print('SHOTS', s1, s2, s3)
    ok = all(checks.values())
    print('VERDICT', 'PASS' if ok else 'FAIL')
    rc = 0 if ok else 1
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    proc.terminate()
    try: proc.wait(timeout=5)
    except Exception: proc.kill()
sys.exit(rc)