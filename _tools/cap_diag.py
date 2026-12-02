# -*- coding: utf-8 -*-
"""语泡可见性诊断：量 #xzCap 的真实几何/计算样式/遮挡关系，不靠猜。"""
import json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = os.environ.get('URL') or ('file:///' + os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'index.html').replace('\\', '/'))
KEY = 'qoder.zone' if os.environ.get('URL') else 'index.html'
PORT = 9800 + (os.getpid() % 150)
profile = tempfile.mkdtemp(prefix='qccap')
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
            target = next((t for t in lst if t.get('type') == 'page' and KEY in t.get('url', '')), None)
            if target:
                break
        except Exception:
            pass
        time.sleep(0.5)
    if not target:
        raise SystemExit('no target')
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=60)
    mid = [0]

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == mid[0]:
                return m

    def ev(expr, aw=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': aw})
        return r.get('result', {}).get('result', {}).get('value')

    send('Runtime.enable')
    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")

    def st():
        return ev("(function(){return window.NAVIGATOR?NAVIGATOR.state():null;})()")

    t0 = time.time()
    s = None
    while time.time() - t0 < 90:
        s = st()
        if s and s.get('alive') and s.get('cap'):
            break
        time.sleep(0.5)
    print('READY after %.1fs cap=%s' % (time.time() - t0, (s or {}).get('cap', '')[:30]))
    series = []
    for i in range(14):
        d = ev("(function(){var c=document.getElementById('xzCap');var cs=getComputedStyle(c);"
               "var r=c.getBoundingClientRect();"
               "var v=document.getElementById('veil'),f=document.getElementById('introFade'),hh=document.getElementById('huntHud');"
               "return{o:+cs.opacity,d:cs.display,"
               "r:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)],"
               "veil:v?+getComputedStyle(v).opacity:null,intro:f?+getComputedStyle(f).opacity:null,"
               "hunt:hh?hh.className:null,warp:!!(window.WARP&&WARP.active&&WARP.active()),"
               "introFlag:!!window.__SIDERA_INTRO__,hidden:document.hidden};})()")
        series.append(d)
        time.sleep(0.5)
    print('SERIES: ' + json.dumps(series, ensure_ascii=False))
    ev("document.getElementById('xzChip').click()")
    time.sleep(2)
    ev("document.getElementById('xzChip').click()")
    t0 = time.time()
    while time.time() - t0 < 40:
        s = st()
        if s and s.get('idx') == 1:
            break
        time.sleep(0.5)
    time.sleep(2)
    diag = ev("(function(){var c=document.getElementById('xzCap');if(!c)return{err:'no cap'};"
              "var cs=getComputedStyle(c),r=c.getBoundingClientRect();"
              "var b=c.querySelector('.box'),br=b?b.getBoundingClientRect():null,bs=b?getComputedStyle(b):null;"
              "var cx=r.left+r.width/2,cy=r.top+r.height/2;"
              "var top=document.elementFromPoint(cx,cy);"
              "return{rect:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)],"
              "opacity:cs.opacity,display:cs.display,visibility:cs.visibility,z:cs.zIndex,transform:cs.transform,"
              "boxRect:br?[Math.round(br.left),Math.round(br.top),Math.round(br.width),Math.round(br.height)]:null,"
              "boxOpacity:bs?bs.opacity:null,boxDisplay:bs?bs.display:null,"
              "text:(c.textContent||'').slice(0,40),"
              "topAtCenter:top?(top.id||top.className||top.tagName):null,"
              "vw:innerWidth,vh:innerHeight,"
              "parent:c.parentNode?(c.parentNode.id||c.parentNode.tagName):null};})()")
    print('CAP-DIAG: ' + json.dumps(diag, ensure_ascii=False))
    loop = ev('(async function(){var c=document.getElementById("xzCap");var seen=[];'
              'for(var i=0;i<80;i++){await new Promise(function(res){requestAnimationFrame(res);});'
              'NAVIGATOR.render();var cs=getComputedStyle(c);'
              'if(i%10===0)seen.push(cs.display+"/"+cs.opacity);}'
              'var cs2=getComputedStyle(c);return{seen:seen,final:cs2.display+"/"+cs2.opacity};})()', True)
    print('RENDER-LOOP: ' + json.dumps(loop, ensure_ascii=False))
    # 再等 3 秒看淡入是否推进
    time.sleep(3)
    diag2 = ev("(function(){var c=document.getElementById('xzCap');var cs=getComputedStyle(c);"
               "var r=c.getBoundingClientRect();return{opacity:cs.opacity,display:cs.display,"
               "rect:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)]};})()")
    print('CAP-DIAG+3s: ' + json.dumps(diag2, ensure_ascii=False))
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
