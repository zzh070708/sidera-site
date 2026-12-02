r"""
两处红门的取证：不猜，逐帧量。

  B 段（缺陷④的剩余那一半 / L2b）：视口挤到 760×430 之后，逐帧同时记三件事——
     1) 角色剪影矩形对界面浮层的最大交集面积 ov、出框像素 out；
     2) 用产品自己的避让表 + 自己的 EDGE_M，在这一帧的画面上数「零重叠位置」到底有几个；
     3) 角色是不是「停稳」了（parked，决定产品那条 0.5s 复核闸会不会放行）。
  「有干净位却不挪」和「这一帧真的没有干净位」是两种完全不同的修法，所以这三列必须同帧取。

  C 段（缺陷① / O2）：静止状态下逐帧记语泡框的整数坐标 + 角色位置的浮点原值。
     如果两个取值来回跳、而 nav 的浮点只在零点几像素里漂，那抖动就不是「界面在动」，
     而是 placeBox 的「最近干净位」在两个几乎等距的候选间被亚像素漂移翻面——迟滞半径该覆盖它。

全部读数都走 NAVIGATOR.state() 与真实 DOM，不注入、不改产品状态（freeze 只关主动性）。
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
profile = tempfile.mkdtemp(prefix='qcbady')

# 逐帧：ov/out（与 xz_dir_probe 的 OV 同一把尺）+ 同帧「零重叠位置」普查 + parked
TRACE = ("(async function(n){var out=[],E=16;"
         "for(var i=0;i<n;i++){await new Promise(function(r){requestAnimationFrame(r);});"
         "var st=NAVIGATOR.state(),f=st.foot||{l:30,r:30,t:37,b:31};"
         "var L=st.nav.x-f.l,T=st.nav.y-f.t,R=st.nav.x+f.r,B=st.nav.y+f.b,ov=0,worst=null;"
         "var ol=st.overlays||[];"
         "for(var k=0;k<ol.length;k++){var q=ol[k];"
         "var w=Math.min(R,q.right)-Math.max(L,q.left),h=Math.min(B,q.bottom)-Math.max(T,q.top);"
         "var a=(w>0&&h>0)?w*h:0;if(a>ov){ov=a;worst=[Math.round(q.left),Math.round(q.top),"
         "Math.round(q.right),Math.round(q.bottom)];}}"
         "var wd=R-L,ht=B-T,zero=0,bad=0;"
         "for(var t=E;t<=innerHeight-E-ht;t+=4){for(var l=E;l<=innerWidth-E-wd;l+=4){"
         "var hit=0;for(var m=0;m<ol.length;m++){var p=ol[m];"
         "if(l+wd>p.left&&l<p.right&&t+ht>p.top&&t<p.bottom){hit=1;break;}}"
         "if(hit)bad++;else zero++;}}"
         "out.push({i:i,x:+st.nav.x.toFixed(2),y:+st.nav.y.toFixed(2),"
         "tx:+st.nav.tx.toFixed(2),ty:+st.nav.ty.toFixed(2),"
         "ov:Math.round(ov),out:Math.round(Math.max(0,E-L)+Math.max(0,R-innerWidth+E)"
         "+Math.max(0,E-T)+Math.max(0,B-innerHeight+E)),"
         "zero:zero,bad:bad,parked:Math.hypot(st.nav.tx-st.nav.x,st.nav.ty-st.nav.y)<40,worst:worst});}"
         "return out;})")

# 逐帧：语泡整数坐标 + 角色浮点位 + 泡尺寸（尺寸变了迟滞就不可比，必须一起看）
CAPTRACE = ("(async function(n){var out=[];"
            "for(var i=0;i<n;i++){await new Promise(function(r){requestAnimationFrame(r);});"
            "var st=NAVIGATOR.state(),b=st.capBox;"
            "out.push({i:i,l:b.l,t:b.t,x:+st.nav.x.toFixed(3),y:+st.nav.y.toFixed(3),"
            "w:b.w,h:b.h});}return out;})")

# 逐帧：语泡框自己压了多少界面内容。泡是 z=23，压住就是真的盖住；
# 角色交给缩位解决以后，同一屏上这块「比角色大得多」的框有没有同样的问题，只能量。
CAPVS = ("(async function(n){var out=[],E=16;"
         "for(var i=0;i<n;i++){await new Promise(function(r){requestAnimationFrame(r);});"
         "var st=NAVIGATOR.state(),b=st.capBox||null,ol=st.overlays||[],mx=0,worst=null,"
         "outp=0;"
         "if(b){for(var k=0;k<ol.length;k++){var q=ol[k];"
         "var w=Math.min(b.l+b.w,q.right)-Math.max(b.l,q.left);"
         "var h=Math.min(b.t+b.h,q.bottom)-Math.max(b.t,q.top);"
         "var a=(w>0&&h>0)?w*h:0;if(a>mx){mx=a;worst=[Math.round(q.left),Math.round(q.top),"
         "Math.round(q.right),Math.round(q.bottom)];}}"
         "outp=Math.max(0,E-b.l)+Math.max(0,b.l+b.w-innerWidth+E)"
         "+Math.max(0,E-b.t)+Math.max(0,b.t+b.h-innerHeight+E);}"
         "out.push({ov:Math.round(mx),out:Math.round(outp),area:b?Math.round(b.w*b.h):0,"
         "sq:+(st.nav.sq||1).toFixed(3),worst:worst});}"
         "return out;})")

KWS = {'key': 'D', 'code': 'KeyD', 'windowsVirtualKeyCode': 68, 'nativeVirtualKeyCode': 68, 'modifiers': 9}


def run():
    proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                             '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
                             '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                             '--window-size=1280,800', PAGE],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
    if not target:
        print('no page target on port', PORT, flush=True)
        return 3
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=240)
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
        outer = r.get('result') or {}
        ed = r.get('exceptionDetails') or (outer.get('exceptionDetails') if isinstance(outer, dict) else None)
        if ed:
            return {'__evalerr__': str(ed)[:200]}
        return outer.get('value') if isinstance(outer, dict) else None

    send('Runtime.enable')
    rs = None
    for _ in range(30):
        rs = ev("document.readyState")
        if isinstance(rs, str) and rs:
            break
        time.sleep(0.5)
    if not isinstance(rs, str) or not rs:
        print('HARNESS FAULT: Runtime.evaluate 取不到值（探针接错线，不是页面没就绪）', flush=True)
        ws.close()
        return 4

    alive, t0 = False, time.time()
    while time.time() - t0 < 240:
        if ev("(function(){try{return NAVIGATOR.state().alive?'1':''}catch(e){return ''}})()"):
            alive = True
            break
        time.sleep(1)
    print('attached port %d, alive %s (%.0fs)' % (PORT, alive, time.time() - t0), flush=True)
    if not alive:
        ws.close()
        return 2

    # 与 L 段同一条件：漫游开着（那条 0.5s 复核闸只在停稳时放行，正是要验的行为），
    # 只把「主动性里的说话」留着不动画面；导演台开着，因为它自己也是一块要避让的浮层。
    if ev("GX.mode()") != 'ground':
        ev("document.getElementById('modeBtn').click()")
        time.sleep(1.5)
    ev("(function(){var s=document.getElementById('bortle');s.value='5';"
       "s.dispatchEvent(new Event('input'));})()")
    ws.send(json.dumps({'id': 901, 'method': 'Input.dispatchKeyEvent', 'params': dict(KWS, type='keyDown')}))
    json.loads(ws.recv())
    ws.send(json.dumps({'id': 902, 'method': 'Input.dispatchKeyEvent', 'params': dict(KWS, type='keyUp')}))
    json.loads(ws.recv())
    time.sleep(1.0)
    print('dir open:', ev("(function(){var d=document.getElementById('xzDir');"
                         "return !!(d&&d.classList.contains('on'));})()"), flush=True)

    # ---------- C 段：默认视口，停稳后逐帧量语泡（O2） ----------
    ev('NAVIGATOR.park(0.42,0.40)')
    time.sleep(2.0)
    ev("(function(){var b=document.querySelectorAll('#xzDir .btns button')[3];if(b)b.click();})()")
    time.sleep(2.0)
    cap = ev(CAPTRACE + "(30)", True)
    print('== C 语泡逐帧（默认视口 / 停稳） ==', flush=True)
    print(json.dumps(cap, ensure_ascii=False), flush=True)

    # ---------- B 段：挤到 760×430，逐帧量剪影 + 同帧干净位普查（L2b） ----------
    send('Emulation.setDeviceMetricsOverride', {'width': 760, 'height': 430,
                                               'deviceScaleFactor': 1, 'mobile': False})
    time.sleep(1.0)
    tr = ev(TRACE + "(26)", True)
    print('== B 760x430 逐帧 ==', flush=True)
    if isinstance(tr, list):
        for row in tr:
            print(json.dumps(row, ensure_ascii=False), flush=True)
        red = [r for r in tr if (r.get('ov') or 0) > 0]
        print('红帧 %d/%d，其中「同帧明明有干净位」%d 帧' % (
            len(red), len(tr), len([r for r in red if r.get('zero', 0) > 0])), flush=True)
    else:
        print(json.dumps(tr, ensure_ascii=False)[:400], flush=True)

    # ---------- D 段：同一屏上语泡自己压了多少界面（角色让位以后，泡没有让位机制） ----------
    vs = ev(CAPVS + "(16)", True)
    print('== D 760x430 语泡逐帧压界面 ==', flush=True)
    if isinstance(vs, list):
        mx = max([(r.get('ov') or 0) for r in vs])
        mo = max([(r.get('out') or 0) for r in vs])
        print('泡面积 %s，落定帧最大压界面 %d，最大出框 %d，sq=%s' % (
            json.dumps([r.get('area') for r in vs][:6]), mx, mo,
            json.dumps([r.get('sq') for r in vs][:6])), flush=True)
        print(json.dumps(vs[:8], ensure_ascii=False), flush=True)
    else:
        print(json.dumps(vs, ensure_ascii=False)[:400], flush=True)

    send('Emulation.clearDeviceMetricsOverride')
    ws.close()
    return 0


sys.exit(run())
