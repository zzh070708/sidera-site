#!/usr/bin/env python3
"""门禁项「讲解位离目标够近（<480px）」在线上报红：这条到底是产品站得远，还是判据量错东西。

判据量的是「角色中心 ↔ 卡片中心」的欧氏距离。卡片本身有几百 px 宽，
而产品有一条优先级更高的规矩：剪影与语泡都不许压住界面（nav_ov_panel 必须是 0）。
所以中心距天生含着一整块卡片半径，和「离得近不近」不是一回事。

本脚本不停在断言层，而是实测三件事：
  ① 真的按 aim() 的公式发一个停靠请求，看解算后落点离卡片**边缘**还有几 px；
  ② 在卡片四周撒一圈候选位，逐个走同一条 park→解算路径，取「不压面板」之中中心距最小的；
  ③ 比较「产品实际落点」和「可行解里最近的那个」——
     相等（≤8px）说明产品已经贴到最近了，红是判据的锅；
     差得多说明产品真的可以站得更近，红是产品的锅。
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
PAGE = os.environ.get('URL') or ('file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/'))
LIVE = bool(os.environ.get('URL'))
HOSTKEY = 'qoder.zone' if LIVE else 'index.html'
# 默认用 nav_visual 的窗口尺寸：那条红就是在这个尺寸下量的，换个尺寸等于换了道题
WIN = os.environ.get('WIN') or '1280,800'
PORT = 9600 + (os.getpid() % 90)
profile = tempfile.mkdtemp(prefix='xzaim_')

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=' + WIN, PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
fails = []


def note(ok, msg):
    print(('  PASS ' if ok else '  FAIL ') + msg)
    if not ok:
        fails.append(msg)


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
        return False

    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    ok = wait(lambda: ev("(function(){var n=window.NAVIGATOR;return n&&n.state().alive?1:0;})()") == 1, 150, '领航员上线')
    if not ok:
        raise SystemExit('FAIL 领航员没上线，无法取证')

    # 走到 stop3 的真实场景：打开「光害」一节 + 真的点出核对卡
    ev("(function(){var b=document.querySelector('#nav button[data-sec=\"light\"]');if(b)b.click();return 1;})()")
    time.sleep(1.0)
    ev("(function(){var b=document.getElementById('btnVerify');if(b&&document.getElementById('verifyCard')"
       "&&getComputedStyle(document.getElementById('verifyCard')).display==='none')b.click();return 1;})()")
    ok = wait(lambda: ev("(function(){var c=document.getElementById('verifyCard');if(!c)return 0;"
                         "var r=c.getBoundingClientRect();return (r.width>50&&r.height>50)?1:0;})()") == 1, 40, '核对卡可见')
    if not ok:
        raise SystemExit('FAIL 核对卡没能摆到屏幕上，场景不成立')

    ev("NAVIGATOR.freeze(true)")   # 关掉漫游，免得候选位之间被自己飞走

    GEO = r"""(function(){
      var c=document.getElementById('verifyCard');
      /* 照抄 aim() 的前置动作：卡片中心掉出可视带就先把它滚进来。
         不滚就没法比——产品讲解的是「屏幕上的卡」，探针量屏幕外的卡片中心是自欺。 */
      var r=c.getBoundingClientRect(), scrolled=0;
      if(r.top+r.height/2<64||r.top+r.height/2>innerHeight-64){
        try{c.scrollIntoView({block:'center'});}catch(e){try{c.scrollIntoView();}catch(e2){}}
        scrolled=1; r=c.getBoundingClientRect();
      }
      var st=NAVIGATOR.state();
      return {vw:innerWidth, vh:innerHeight, scrolled:scrolled, cx:r.left+r.width/2, cy:r.top+r.height/2,
              w:r.width, h:r.height, l:r.left, t2:r.top, rt:r.right, bt:r.bottom,
              nav:{x:st.nav.x,y:st.nav.y}, foot:st.foot, ov:st.overlays.length, ver:window.__SIDERA_VER__};})()"""
    geo = ev(GEO)
    print('核对卡几何：', json.dumps(geo, ensure_ascii=False))

    PARK = r"""(function(fx,fy){NAVIGATOR.park(fx,fy);return 1;})"""
    CHK = r"""(function(){
      var c=document.getElementById('verifyCard'), r=c.getBoundingClientRect();
      var st=NAVIGATOR.state(), f=st.foot, x=st.nav.x, y=st.nav.y;
      var bl=x-f.l, bt2=y-f.t, br=x+f.r, bb=y+f.b;
      /* 语泡当前落位（capBox 是左上角+宽高）*/
      var cb=st.capBox||{l:0,t:0,w:0,h:0};
      function inter(a,b){var w=Math.min(a[2],b.right)-Math.max(a[0],b.left);
        var h=Math.min(a[3],b.bottom)-Math.max(a[1],b.top);return (w>0&&h>0)?w*h:0;}
      var body=[bl,bt2,br,bb];
      var capRect=[cb.l,cb.t,cb.l+cb.w,cb.t+cb.h];
      /* 剪影到卡片边缘的净距：负=压进去多少 */
      var gap=Math.max(bl-r.right, r.left-br, bt2-r.bottom, r.top-bb);
      var ovBody=0;
      (st.overlays||[]).forEach(function(q){ovBody+=inter(body,q);});
      return {x:Math.round(x),y:Math.round(y),
              dcenter:Math.round(Math.hypot(x-(r.left+r.width/2),y-(r.top+r.height/2))),
              gap:Math.round(gap), ovBody:Math.round(ovBody),
              ovCap:Math.round(inter(capRect,{left:r.left,top:r.top,right:r.right,bottom:r.bottom})),
              reached:Math.round(Math.hypot(x-st.nav.tx,y-st.nav.ty))};})()"""

    def park_and_measure(fx, fy):
        ev(PARK + '(%.6f,%.6f)' % (fx, fy))
        last = None
        for _ in range(40):
            time.sleep(0.5)
            m = ev(CHK)
            if m and m.get('reached', 99) < 1.0:
                return m
            last = m
        return last

    aim_side = -150 if geo['cx'] > geo['vw'] * 0.5 else 150
    req = {'x': geo['cx'] + aim_side, 'y': geo['cy'] - 104}
    act = park_and_measure(req['x'] / geo['vw'], req['y'] / geo['vh'])
    print('按 aim() 公式发的停靠请求 CSS(%s,%s) → 解算落点：' % (round(req['x']), round(req['y'])),
          json.dumps(act, ensure_ascii=False))

    # 四周撒候选：上/下/左/右各 4 个距离档，走同一条解算路径
    cands = []
    for side in ('l', 'r', 't', 'b'):
        for d in (30, 70, 110, 160, 220):
            if side == 'l':
                p = {'x': geo['l'] - d, 'y': geo['cy']}
            elif side == 'r':
                p = {'x': geo['rt'] + d, 'y': geo['cy']}
            elif side == 't':
                p = {'x': geo['cx'], 'y': geo['t2'] - d}
            else:
                p = {'x': geo['cx'], 'y': geo['bt'] + d}
            if 40 < p['x'] < geo['vw'] - 40 and 40 < p['y'] < geo['vh'] - 40:
                cands.append(p)
    rows = []
    for p in cands:
        m = park_and_measure(p['x'] / geo['vw'], p['y'] / geo['vh'])
        if not m:
            continue
        rows.append((m['dcenter'], m['ovBody'], m['ovCap'], m['gap'], p, m))
    clean = [r for r in rows if r[1] == 0 and r[2] == 0]
    print('候选 %d 个，其中「剪影与语泡都不压卡」的 %d 个' % (len(rows), len(clean)))
    for r in sorted(rows, key=lambda q: q[0])[:10]:
        print('  中心距=%4d  剪影压卡=%5d 语泡压卡=%5d 边缘净距=%5d  请求=%s 落点=(%d,%d)' %
              (r[0], r[1], r[2], r[3], (round(r[4]['x']), round(r[4]['y'])), r[5]['x'], r[5]['y']))

    note(bool(rows), '候选位实测跑通（%d 个样本，0 个说明 park 路径没生效）' % len(rows))
    if act:
        note(act['ovBody'] == 0 and act['ovCap'] == 0,
             '产品真实落点确实不压核对卡（剪影 %d px² / 语泡 %d px²）' % (act['ovBody'], act['ovCap']))
    if clean:
        best = min(clean, key=lambda q: q[0])
        print('可行解里中心距最小的：中心距=%d 边缘净距=%d（产品落点中心距=%s）' %
              (best[0], best[3], act and act['dcenter']))
        slack = (act['dcenter'] - best[0]) if act else 9999
        if best[0] < 480 and slack > 8:
            note(False, '存在既不压卡、中心距又 <480 的位（%d px），产品却停在 %d px——多走 %d px 是产品的事' %
                 (best[0], act['dcenter'], slack))
        elif best[0] >= 480:
            note(True, '「不压卡」的可行解最小中心距就是 %d px ≥480：卡片宽 %d 高 %d，480 这条线比卡片自身半径还短，'
                       '判据量错了东西（应量边缘净距，实测 %d px）' % (best[0], round(geo['w']), round(geo['h']), best[3]))
        else:
            note(True, '产品已停在可行解最近处（差 %d px ≤8），480 这条线本身够不到——判据口径问题' % slack)
    else:
        note(False, '一个「不压卡」的候选位都没找到：这一站根本站不住，需要看是不是卡片铺满了画面')

    print('\n版本：__SIDERA_VER__=%s  视口=%sx%s' % (geo.get('ver'), geo['vw'], geo['vh']))
    if fails:
        print('\nFAIL %d 项' % len(fails))
        for m in fails:
            print('  ·', m)
        raise SystemExit(1)
    print('\nOK 判据口径已判定')
finally:
    if ws:
        ws.close()
    proc.kill()
