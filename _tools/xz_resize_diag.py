"""
缩窗到 760×430 后，星仔到底有没有「既不出框也不压内容」的干净位可站？
L2b 只报了「重叠 465 px²」，但那既可能是产品无处可去，也可能是 placeBox 的候选集漏了。
两种情形的修法完全相反，所以这一支把话说死：用产品自己的口径（foot 实测象限 +
uiAvoid 返回的同一批矩形 + 同一个 EDGE_M=16 / out*12+Σov 代价）在全视口 4px 网格上扫一遍，
直接回答「零代价解存不存在、在哪、有几个」。
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = 'file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/')
PORT = 9200 + (os.getpid() % 60)
profile = tempfile.mkdtemp(prefix='qcresz')

SWEEP = ("(function(){var st=NAVIGATOR.state();var f=st.foot;"
         "var w=f.l+f.r,h=f.t+f.b,M=16,W=innerWidth,H=innerHeight;"
         "var av=st.overlays||[];"
         "function cost(l,t){var vis=Math.max(0,Math.min(l+w,W-M)-Math.max(l,M))*"
         "Math.max(0,Math.min(t+h,H-M)-Math.max(t,M));var out=w*h-vis,ov=0,bi=0,which=null;"
         "for(var i=0;i<av.length;i++){var q=av[i],ow2=Math.min(l+w,q.right)-Math.max(l,q.left),"
         "oh2=Math.min(t+h,q.bottom)-Math.max(t,q.top);if(ow2>0&&oh2>0){ov+=ow2*oh2;"
         "if(ow2*oh2>bi){bi=ow2*oh2;which=i;}}}return{out:out,ov:ov,c:out*12+ov,bi:bi,which:which};}"
         "var best=[],zero=0,minC=1e18;"
         "for(var t=M;t<=H-h-M;t+=4)for(var l=M;l<=W-w-M;l+=4){"
         "var c=cost(l,t);if(c.c===0){zero++;if(best.length<8)best.push([l,t]);}"
         "if(c.c<minC){minC=c.c;}}var cur=cost(st.nav.x-f.l,st.nav.y-f.t);"
         "var rects=av.map(function(q,i){return[i,Math.round(q.left),Math.round(q.top),"
         "Math.round(q.right),Math.round(q.bottom)];});"
         "return {vw:W,vh:H,foot:f,sil:[w,h],zeroClean:zero,examples:best,minCostSeen:minC,"
         "cur:{l:Math.round(st.nav.x-f.l),t:Math.round(st.nav.y-f.t),nav:[Math.round(st.nav.x),Math.round(st.nav.y)],"
         "out:cur.out,ov:cur.ov,cost:cur.c,band:cur.bi,bandIdx:cur.which},rects:rects};})()")


def run():
    proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                             '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
                             '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                             '--window-size=1280,800', PAGE], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    target = None
    for _ in range(120):
        try:
            with urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2) as r:
                for t in json.load(r):
                    if t.get('type') == 'page' and 'index.html' in t.get('url', ''):
                        target = t
                        break
        except Exception:
            pass
        if target:
            break
        time.sleep(0.5)
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=180)
    mid = [0]

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == mid[0]:
                return m.get('result', {})

    def ev(expr, await_p=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True,
                                      'awaitPromise': bool(await_p)})
        res = r.get('result') or {}
        if res.get('type') == 'object' and 'value' in res:
            return res['value']
        return res.get('value', r.get('exceptionDetails', {}).get('text'))

    send('Runtime.enable')
    t0 = time.time()
    ready = False
    while time.time() - t0 < 90:
        if ev("(function(){try{return !!(window.NAVIGATOR&&NAVIGATOR.state&&NAVIGATOR.state().alive)"
              "?'1':'';}catch(e){return '';}})()"):
            ready = True
            break
        time.sleep(1)
    print('alive:', ready, flush=True)
    if not ready:
        return 2

    ev('NAVIGATOR.freeze(true)')          # 与 xz_dir_probe 的 L 段同一前置：关掉自主，只剩几何
    send('Emulation.setDeviceMetricsOverride', {'width': 760, 'height': 430,
                                                'deviceScaleFactor': 1, 'mobile': False})
    time.sleep(2.5)
    for _ in range(30):
        send('Page.captureScreenshot', {'format': 'jpeg', 'quality': 10})
        time.sleep(0.1)
    print('== 760x430 无导演台 ==')
    print(json.dumps(ev(SWEEP), ensure_ascii=False), flush=True)

    # 再把导演台开出来，复现 L 段的真实遮挡集
    ws.send(json.dumps({'id': 900, 'method': 'Input.dispatchKeyEvent', 'params': {
        'type': 'keyDown', 'key': 'D', 'code': 'KeyD', 'windowsVirtualKeyCode': 68,
        'nativeVirtualKeyCode': 68, 'modifiers': 9}}))
    json.loads(ws.recv())
    time.sleep(1.5)
    print('== 760x430 开了导演台 ==')
    print(json.dumps(ev(SWEEP), ensure_ascii=False), flush=True)
    ws.close()
    return 0


sys.exit(run())
