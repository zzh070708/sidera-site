#!/usr/bin/env python3
"""「讲解位离目标够近（<480px）」在本地 v20261115c 复跑：落定之后仍然量到 600，判红。

上一轮我把这次红归给「补间没走完、量的是半途」，加「落定再量」后本地一次 284 通过就结了案。
本轮复跑同一份包、同一个 1280×800 窗口：navxy==tween（确实落定），dist 依旧 600。
所以「半途」不是全部原因，那条结案至少是不完整的——本脚本不再猜，直接量三件事实：

  ① 真实 stop3 路径（点 xzPlan 第 4 张航线卡 → 等落定）之后，角色到底站在哪、
     请求点在哪、面板矩形在哪、语泡落在哪一侧多宽（这些都是解算的输入）；
  ② 从请求点开始向左逐档 park（走同一条真实剪影解算路径），每档都量
     「剪影压所有浮层」+「语泡压所有浮层」+「剪影/语泡压卡片」——
     取全部为 0 的**最近**那一档；
  ③ 比较产品实际落点与「全部不压之中最近的一档」：
     相差 ≤8px → 产品已贴到几何上限，红是判据与「不压界面」这条更高规矩打架；
     差得多   → 产品退让过头，红是产品的锅。

不改判据、不改产品，只把这两个数拿到手。
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = os.environ.get('URL') or ('file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/'))
LIVE = bool(os.environ.get('URL'))
HOSTKEY = 'qoder.zone' if LIVE else 'index.html'
WIN = os.environ.get('WIN') or '1280,800'
PORT = 9600 + (os.getpid() % 90)
profile = tempfile.mkdtemp(prefix='xzretreat_')

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=' + WIN, PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None


def note(ok, msg):
    print(('  PASS ' if ok else '  FAIL ') + msg)


def send(method, params=None):
    global _id
    _id += 1
    ws.send(json.dumps({'id': _id, 'method': method, 'params': params or {}}))
    while True:
        m = json.loads(ws.recv())
        if m.get('id') == _id:
            return m


_id = 0
try:
    target = None
    for _ in range(120):
        try:
            lst = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2))
            target = next((t for t in lst if t.get('type') == 'page' and HOSTKEY in t.get('url', '')), None)
            if target:
                break
        except Exception:
            pass
        time.sleep(0.5)
    if not target:
        raise SystemExit('no target')
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=180)

    def ev(expr):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True})
        return r.get('result', {}).get('result', {}).get('value')

    send('Page.enable')
    send('Runtime.enable')

    def wait(cond, secs, what):
        t0 = time.time()
        while time.time() - t0 < secs:
            try:
                if cond():
                    return True
            except Exception:
                pass
            time.sleep(0.4)
        print('  超时未等到：' + what)
        return False

    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    ok = wait(lambda: ev("(function(){var n=window.NAVIGATOR;return n&&n.state().alive?1:0;})()") == 1,
              150, '领航员上线')
    if not ok:
        raise SystemExit('FAIL 领航员没上线，无法取证')

    # ---- 复刻 nav_visual 的真实 stop3 路径（不是自己造的干净场景）----
    ev("document.getElementById('xzPlan').children[3].click()")
    wait(lambda: ev("(function(){var s=NAVIGATOR.state();return s.spot==='verifyCard'||s.idx===3?1:0;})()") == 1,
         40, 'stop3 站点')
    SETTLE = ("(function(){var s=NAVIGATOR.state();"
              "return (Math.abs(s.nav.x-s.nav.tx)<1&&Math.abs(s.nav.y-s.nav.ty)<1)?1:0;})()")
    wait(lambda: ev(SETTLE) == 1, 30, 'stop3 落定')

    REAL = r"""(function(){
      var c=document.getElementById('verifyCard')||document.getElementById('m1Record');
      var r=c.getBoundingClientRect(), st=NAVIGATOR.state(), f=st.foot, x=st.nav.x, y=st.nav.y;
      var p=document.getElementById('panel'), pr=p?p.getBoundingClientRect():null;
      var cb=st.capBox||{l:0,t:0,w:0,h:0};
      function inter(a,b){var w=Math.min(a[2],b[1])-Math.max(a[0],b[0]);
                          var h=Math.min(a[3],b[3])-Math.max(a[1],b[1]);return (w>0&&h>0)?Math.round(w*h):0;}
      var body=[x-f.l,y-f.t,x+f.r,y+f.b];
      var cap=[cb.l,cb.t,cb.l+cb.w,cb.t+cb.h];
      var ovBody=0, ovCap=0, list=[];
      (st.overlays||[]).forEach(function(q){
        var a=inter(body,[q.left,q.top,q.right,q.bottom]), b=inter(cap,[q.left,q.top,q.right,q.bottom]);
        ovBody+=a; ovCap+=b; list.push([Math.round(q.left),Math.round(q.top),Math.round(q.right),
                                        Math.round(q.bottom),a,b]);});
      var cardR=[r.left,r.top,r.right,r.bottom];
      return {ver:window.__SIDERA_VER__, vw:innerWidth, vh:innerHeight, spot:st.spot,
              card:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)],
              cardCenter:[Math.round(r.left+r.width/2),Math.round(r.top+r.height/2)],
              panel:pr?null:[Math.round(pr.left),Math.round(pr.top),Math.round(pr.width),Math.round(pr.height)],
              panelOpen:!!(p&&p.classList.contains('open')),
              nav:[Math.round(x),Math.round(y)], tween:[Math.round(st.nav.tx),Math.round(st.nav.ty)],
              foot:[f.l,f.r,f.t,f.b],
              cap:[Math.round(cb.l),Math.round(cb.t),Math.round(cb.w),Math.round(cb.h)],
              capLen:((document.getElementById('xzCap')||{}).textContent||'').replace(/\s+/g,'').length,
              ovBody:ovBody, ovCap:ovCap, ovCard:inter(body,cardR), capCard:inter(cap,cardR),
              ovList:list,
              dist:Math.round(Math.hypot(x-(r.left+r.width/2),y-(r.top+r.height/2)))};})()"""
    real = ev(REAL)
    print('真实 stop3 落点：', json.dumps(real, ensure_ascii=False))
    if not real:
        raise SystemExit('FAIL 探针没取到量')

    W, H = real['vw'], real['vh']
    aim_side = -150 if real['cardCenter'][0] > W * 0.5 else 150
    req = {'x': real['cardCenter'][0] + aim_side, 'y': real['cardCenter'][1] - 104}
    print('aim() 公式的请求点：', json.dumps(req))

    ev('NAVIGATOR.freeze(true)')
    CHK = REAL.replace("(function(){", "(function(){", 1)
    PARK = "(function(fx,fy){NAVIGATOR.park(fx,fy);return 1;})"

    def park_and_measure(fx, fy):
        ev(PARK + '(%.6f,%.6f)' % (fx, fy))
        last = None
        for _ in range(40):
            time.sleep(0.5)
            m = ev(CHK)
            if m and abs(m['nav'][0] - m['tween'][0]) < 1 and abs(m['nav'][1] - m['tween'][1]) < 1:
                return m
            last = m
        return last

    rows = []
    step = 40
    # 从请求点向左一路撒到画布左缘：产品把角色放在了请求点左侧很远的地方，
    # 所以「最近可行」只能在请求点及其左侧找，向右撒是自我安慰。
    x = req['x']
    while x > 60:
        m = park_and_measure(x / W, req['y'] / H)
        if m:
            clean = (m['ovBody'] == 0 and m['ovCap'] == 0 and m['ovCard'] == 0 and m['capCard'] == 0)
            rows.append((m['nav'][0], m['nav'][1], m['dist'], m['ovBody'], m['ovCap'],
                         m['ovCard'], m['capCard'], clean, m['cap'], m['capLen']))
            print('  请求x=%4d → 落点(%d,%d) 中心距=%4d 剪影压浮层=%5d 语泡压浮层=%5d '
                  '剪影压卡=%5d 语泡压卡=%5d 语泡宽=%d 干净=%s'
                  % (round(x), m['nav'][0], m['nav'][1], m['dist'], m['ovBody'], m['ovCap'],
                     m['ovCard'], m['capCard'], m['cap'][2], clean))
            if clean:
                break
        x -= step
    clean_rows = [r for r in rows if r[7]]
    nearest = min(clean_rows, key=lambda r: r[2]) if clean_rows else None
    print('共试 %d 档，其中全干净 %d 档' % (len(rows), len(clean_rows)))
    if nearest:
        d = abs(nearest[0] - real['nav'][0])
        print('结论对照：产品实际中心距=%d，「全干净之中最近」中心距=%d（落点 %s），横向差 %d px'
              % (real['dist'], nearest[2], (nearest[0], nearest[1]), d))
        note(d <= 8, '产品落点已贴到「剪影+语泡都不压任何浮层与卡片」的几何上限（差 ≤8px）')
    else:
        note(False, '请求点向左 60px 之内没有全干净档——需要另找可行域')
    note(real['ovBody'] == 0 and real['ovCap'] == 0,
         '产品实际落点本身不压界面（剪影压浮层=%s 语泡压浮层=%s）' % (real['ovBody'], real['ovCap']))
    print('VERDICT:', 'SEE ABOVE' if nearest else 'NO CLEAN SLOT')
except Exception as e:
    print('EXC', type(e).__name__, e)
    raise
finally:
    try:
        proc.terminate()
    except Exception:
        pass
