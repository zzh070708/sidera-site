#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""探测线上平台注入徽标（Made with Qoder）的几何 / pointer-events / z-index，
判断它是否真的遮挡星仔控件（功能性）还是仅视觉覆盖。"""
import json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = os.environ.get('URL') or 'https://sidera-ex97vduzzp1.qoder.zone'
PORT = 9800 + (os.getpid() % 150)
profile = tempfile.mkdtemp(prefix='qcbadge')
proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--user-data-dir=' + profile,
    '--remote-debugging-port=%d' % PORT, '--use-gl=angle', '--use-angle=swiftshader',
    '--allow-file-access-from-files', '--window-size=1440,900', '--hide-scrollbars',
    '--disable-extensions', '--mute-audio', URL], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
try:
    target = None
    for _ in range(120):
        time.sleep(0.25)
        try: data = json.loads(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2).read())
        except Exception: continue
        for t in data:
            if t.get('type') == 'page' and t.get('url', '').startswith('http'): target = t; break
        if target: break
    if not target: print('NO_TARGET'); sys.exit(2)
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=60); ws.settimeout(60)
    mid = [0]
    def send(m, p=None):
        mid[0] += 1; ws.send(json.dumps({'id': mid[0], 'method': m, 'params': p or {}}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get('id') == mid[0]: return msg.get('result', {})
    def ev(e, ap=False):
        r = send('Runtime.evaluate', {'expression': e, 'returnByValue': True, 'awaitPromise': ap})
        return r.get('result', {}).get('value')
    send('Runtime.enable')
    for _ in range(120):
        if ev("!!(window.COMPANION)") is True: break
        time.sleep(0.5)
    ev("(function(){if(window.COMPANION&&COMPANION.setOpen)COMPANION.setOpen(true);return 1;})()")
    time.sleep(1.0)
    out = ev(r"""
    (function(){
      var res=[];
      document.querySelectorAll('body *').forEach(function(e){
        var t=(e.textContent||'').trim();
        var cs=getComputedStyle(e); var r=e.getBoundingClientRect();
        if(r.width<10||r.height<8) return;
        if(cs.position!=='fixed') return;
        // 平台徽标特征：含 Made with / Qoder 字样，或 iframe / 注入 shadow
        if(/Made with|Qoder|qoder/.test(t) && t.length<40){
          res.push({tag:e.tagName,id:e.id,cls:String(e.className).slice(0,40),text:t.slice(0,30),
            l:Math.round(r.left),t:Math.round(r.top),r:Math.round(r.right),b:Math.round(r.bottom),
            pe:cs.pointerEvents,z:cs.zIndex});
        }
      });
      // 控件按钮几何 +  elementFromPoint 命中测试（判断是否被徽标拦截点击）
      var ctl=[];
      document.querySelectorAll('#xzCtl button').forEach(function(b){
        var r=b.getBoundingClientRect(); var cx=r.left+r.width/2, cy=r.top+r.height/2;
        var hit=document.elementFromPoint(cx,cy);
        ctl.push({a:b.getAttribute('data-a'),l:Math.round(r.left),t:Math.round(r.top),r:Math.round(r.right),b:Math.round(r.bottom),
          hitIsSelf:hit===b||b.contains(hit),hitTag:hit?hit.tagName+'#'+hit.id:'null'});
      });
      var dock=document.getElementById('xzDock').getBoundingClientRect();
      var dhit=document.elementFromPoint(dock.left+dock.width/2, dock.top+12);
      return {badges:res,controls:ctl,dockTopHit:dhit?dhit.tagName+'#'+dhit.id:'null',vw:innerWidth,vh:innerHeight};
    })()
    """)
    print(json.dumps(out, ensure_ascii=False, indent=1))
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    proc.terminate()
    try: proc.wait(timeout=5)
    except Exception: proc.kill()