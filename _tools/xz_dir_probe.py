#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星仔「隐秘导演台 + 直接拖拽」取证（v20261113b）。

用户这轮的反馈是「线上没办法操控星仔」——根因是导演台只活在 _preview/navigator.html，
接入生产时被刻意去掉（常驻调试面板会把作品变成后台）。所以本脚本验三件事：

  ① 召唤是真的隐秘：默认不建 DOM、不占层级；只有长按星仔或 Shift+Alt+D 才出现，Esc 收起。
  ② 每一个旋钮都真的改到行为，而不是只翻标志位：
       减弱动效 → 点击层 top 与 nav.y 的抖动差恒为 0（navBob 被关掉）
       字幕常驻 → 内部计时 capT.timer 恒 999；关掉后同一节奏下必须递减
       飞行速度 → S.speed 落到状态口
       休息/继续 → dir.rest + 自主开口随动
       说一句   → 文本进语泡，且 HTML 片段只当字面文字（零 innerHTML 的行为证明）
  ③ 操控与既有硬约束不打架：拎着星仔穿过右侧面板也必须被解算到外面；
     导演台自己（z=25）必须自动进避让表——否则「互不遮挡」又多一个漏管的层级。

安全侧另附静态扫描：产品文件里不许出现 innerHTML / eval / new Function / fetch /
XMLHttpRequest / localStorage / document.write / srcdoc / javascript:。
"""
import json
import os
import re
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
PORT = 9500 + (os.getpid() % 90)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import site_ver  # noqa: E402  版本号只有一个来源：被验代码自己
VER = os.environ.get('VER') or site_ver.from_disk(ROOT)
profile = tempfile.mkdtemp(prefix='qcdir')

# 剪影与各浮层的最大交集面积 / 出框像素：与 nav_visual.py 同一把尺子，两条硬要求共用一把尺才可比
OV = ("(function(){var st=NAVIGATOR.state();var f=st.foot||{l:70,r:70,t:70,b:70};"
      "var L=st.nav.x-f.l,T=st.nav.y-f.t,R=st.nav.x+f.r,B=st.nav.y+f.b;var ov=0,best=null;"
      "(st.overlays||[]).forEach(function(q){"
      "var w=Math.min(R,q.right)-Math.max(L,q.left);var h=Math.min(B,q.bottom)-Math.max(T,q.top);"
      "var a=(w>0&&h>0)?w*h:0;if(a>ov){ov=a;best=[Math.round(q.left),Math.round(q.top),Math.round(q.right),Math.round(q.bottom)];}});"
      "var M=16,outX=Math.round(Math.max(0,M-L)+Math.max(0,R-innerWidth+M)),"
      "outY=Math.round(Math.max(0,M-T)+Math.max(0,B-innerHeight+M));"
      "return {ov:Math.round(ov),out:outX+outY,n:(st.overlays||[]).length,"
      "nav:[Math.round(st.nav.x),Math.round(st.nav.y)],worst:best};})()")

# 逐真实帧采样的避让取证。为什么不再用上面那个一次性读数：
# 产品的设计口径是「航线穿过浮层不算压住，落定还被压着才算」（navigator.js 0.5s 复核闸），
# 单帧快照既可能冤枉飞行途中那一帧，也可能正好错过落定后被压的那一帧。
# 这里把三条要求分开取：out 任何一帧都要零；ov 只看「已经落定」的帧；
# zero 在同帧普查「这一屏有几个不压任何浮层的位置」，红的时候一眼分得清「没得选」还是「有得选没挪」。
OVS = ("(async function(n){var out=[],E=16;"
       "for(var i=0;i<n;i++){await new Promise(function(r){requestAnimationFrame(r);});"
       "var st=NAVIGATOR.state(),f=st.foot||{l:30,r:30,t:37,b:31};"
       "var L=st.nav.x-f.l,T=st.nav.y-f.t,R=st.nav.x+f.r,B=st.nav.y+f.b,ov=0,worst=null;"
       "var ol=st.overlays||[];"
       "for(var k=0;k<ol.length;k++){var q=ol[k];"
       "var w=Math.min(R,q.right)-Math.max(L,q.left),h=Math.min(B,q.bottom)-Math.max(T,q.top);"
       "var a=(w>0&&h>0)?w*h:0;if(a>ov){ov=a;worst=[Math.round(q.left),Math.round(q.top),"
       "Math.round(q.right),Math.round(q.bottom)];}}"
       "var wd=R-L,ht=B-T,zero=0;"
       "for(var t=E;t<=innerHeight-E-ht;t+=4){for(var l=E;l<=innerWidth-E-wd;l+=4){"
       "var hit=0;for(var m=0;m<ol.length;m++){var p=ol[m];"
       "if(l+wd>p.left&&l<p.right&&t+ht>p.top&&t<p.bottom){hit=1;break;}}"
       "if(!hit)zero++;}}"
       "out.push({ov:Math.round(ov),x:+st.nav.x.toFixed(1),y:+st.nav.y.toFixed(1),"
       "tx:+st.nav.tx.toFixed(1),ty:+st.nav.ty.toFixed(1),sq:+(st.nav.sq||1).toFixed(2),"
       "ft:[Math.round(f.l),Math.round(f.r),Math.round(f.t),Math.round(f.b)],"
       "out:Math.round(Math.max(0,E-L)+Math.max(0,R-innerWidth+E)"
       "+Math.max(0,E-T)+Math.max(0,B-innerHeight+E)),"
       "parked:Math.hypot(st.nav.tx-st.nav.x,st.nav.ty-st.nav.y)<2,zero:zero,worst:worst});}"
       "return out;})")


def grade(rows):
    """把逐帧读数折成三个数：任何帧的最大出框、落定帧的最大重叠、落定帧数。
       纯函数，不碰浏览器：判定口径只有这一份，改了参数不用重跑探针就能自查。"""
    if not rows:
        return None
    parked = [r for r in rows if r.get('parked')]
    outs = [r.get('out') or 0 for r in rows]
    ovs = [r.get('ov') or 0 for r in parked]
    zeros = [r.get('zero') or 0 for r in parked]
    return {'out_max': max(outs) if outs else None,
            'ov_max': max(ovs) if ovs else None,
            'parked': len(parked),
            'zero_min': min(zeros) if zeros else None,
            'worst': next((r.get('worst') for r in parked if (r.get('ov') or 0) > 0), None),
            'n': len(rows)}


# 在页内真的跑 n 帧 rAF（软件渲染约 6fps，40 帧≈6~7 秒真实时间、≈2 秒内部时间）
FRAMES = ("(async function(n){for(var i=0;i<n;i++){await new Promise(function(r){requestAnimationFrame(r);});}"
          "return NAVIGATOR.state().capT;})(%d)")

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

results = []
errors, csp, netbad, warns = [], [], [], []
ws = None


def chk(name, ok, detail=''):
    results.append(('PASS' if ok else 'FAIL', name, detail))
    print(('PASS ' if ok else 'FAIL ') + name + (' :: ' + str(detail) if detail else ''), flush=True)


try:
    target = None
    for _ in range(80):
        try:
            lst = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2))
            target = next((t for t in lst if t.get('type') == 'page' and HOSTKEY in t.get('url', '')), None)
            if target:
                break
        except Exception:
            pass
        time.sleep(0.5)
    if not target:
        raise SystemExit('FAIL no page target')
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=180)
    mid = [0]

    def handle(m):
        if m.get('method') == 'Runtime.exceptionThrown':
            errors.append('EXC ' + json.dumps(m['params'])[:200])
        elif m.get('method') == 'Network.responseReceived':
            r = m['params']['response']
            if r.get('status', 0) >= 400:
                netbad.append((r['status'], r['url']))
        elif m.get('method') == 'Log.entryAdded':
            e = m['params']['entry']
            if e.get('level') == 'error':
                txt = e.get('text', '')
                url = e.get('url', '') or ''
                if 'Content Security Policy' in txt or e.get('source') == 'security':
                    csp.append(txt[:200])
                elif url.rstrip('/').endswith('favicon.ico'):
                    warns.append('favicon 404 (expected)')
                else:
                    errors.append('LOG ' + txt[:120])

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == mid[0]:
                return m
            handle(m)

    def ev(expr, await_p=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': await_p})
        outer = r.get('result', {})
        if outer.get('exceptionDetails'):
            return {'__evalerr__': (outer['exceptionDetails'].get('exception') or {}).get(
                'description', outer['exceptionDetails'].get('text'))[:160]}
        return (outer.get('result') or {}).get('value')

    send('Runtime.enable'); send('Page.enable'); send('Log.enable'); send('Network.enable')

    def pump():
        ws.settimeout(0.2)
        try:
            while True:
                handle(json.loads(ws.recv()))
        except Exception:
            pass
        ws.settimeout(180)

    def state():
        return ev('NAVIGATOR.state()') or {}

    def settle(timeout=60):
        t0 = time.time()
        while time.time() - t0 < timeout:
            pump()
            s = state()
            if s and s.get('nav') and abs(s['nav']['x'] - s['nav']['tx']) < 8 and abs(s['nav']['y'] - s['nav']['ty']) < 8:
                return s
            time.sleep(0.4)
        return state()

    # ---------- 0. 就绪 ----------
    alive = None
    t0 = time.time()
    while time.time() - t0 < 200:
        s = state()
        if s and s.get('alive'):
            alive = s
            break
        time.sleep(1.0)
    chk('A1 星仔已在场', bool(alive), (alive or {}).get('err'))
    if not alive:
        raise SystemExit('FAIL not alive')

    chk('A2 版本常量 %s' % VER, ev('window.__SIDERA_VER__') == VER, ev('window.__SIDERA_VER__'))
    ev('NAVIGATOR.freeze(true)')          # 关掉主动性：几何/点击断言不能被自走自说污染

    # ---------- 1. 默认真的不出现 ----------
    chk('B1 未召唤时导演台不建 DOM', ev('!!document.getElementById("xzDir")') is False)
    chk('B2 状态口 dir.on=false', state()['dir']['on'] is False, state()['dir'])

    # ---------- 2. Shift+Alt+D 召唤 ----------
    for typ in ('keyDown', 'keyUp'):
        send('Input.dispatchKeyEvent', {'type': typ, 'key': 'D', 'code': 'KeyD',
                                        'windowsVirtualKeyCode': 68, 'nativeVirtualKeyCode': 68,
                                        'modifiers': 9})           # Shift(8)+Alt(1)
    pump(); time.sleep(0.6)
    geom = ev("(function(){var d=document.getElementById('xzDir');if(!d)return{none:1};"
              "var r=d.getBoundingClientRect();var ov=NAVIGATOR.state().overlays||[],hit=false;"
              "for(var i=0;i<ov.length;i++){var q=ov[i];"
              "if(q.left-20<=r.left&&q.top-20<=r.top&&q.right+20>=r.right&&q.bottom+20>=r.bottom){hit=true;break;}}"
              "return{on:d.classList.contains('on'),box:[Math.round(r.left),Math.round(r.top),"
              "Math.round(r.right),Math.round(r.bottom)],invp:(r.left>=0&&r.top>=0&&r.right<=innerWidth&&r.bottom<=innerHeight),"
              "covered:hit,n:ov.length,sw:document.querySelectorAll('#xzDir .sw').length,"
              "btn:document.querySelectorAll('#xzDir .btns button').length};})()")
    chk('C1 召唤后面板出现且 .on', bool(geom) and geom.get('on') is True, geom)
    chk('C2 面板完整落在视口内', bool(geom) and geom.get('invp') is True, (geom or {}).get('box'))
    chk('C3 面板 7 个开关 + 4 个按钮', bool(geom) and geom.get('sw') == 7 and geom.get('btn') == 4,
        {'sw': (geom or {}).get('sw'), 'btn': (geom or {}).get('btn')})
    chk('C4 导演台自动进避让表（z=25 不是漏管层级）', bool(geom) and geom.get('covered') is True,
        {'covered': (geom or {}).get('covered'), 'n': (geom or {}).get('n')})

    # ---------- 3. 每个旋钮翻位并验行为 ----------
    def click_sw(i):
        return ev("(function(){var b=document.querySelectorAll('#xzDir .sw')[" + str(i) + "]"
                  ";if(!b)return{err:1};b.click();return NAVIGATOR.state().dir;})()")

    d = click_sw(0); chk('D1 星屑拖尾 off', d and d.get('trail') is False, d)
    d = click_sw(0); chk('D1b 星屑拖尾 回 on', d and d.get('trail') is True, d)
    d = click_sw(1); chk('D2 聚光指星 off', d and d.get('spot') is False, d)
    d = click_sw(1); chk('D2b 聚光指星 回 on', d and d.get('spot') is True, d)
    d = click_sw(2); chk('D3 自由漫游 off', d and d.get('roam') is False, d)
    d = click_sw(3); chk('D4 自主开口 off', d and d.get('talk') is False, d)
    d = click_sw(2); chk('D3b 自由漫游 回 on', d and d.get('roam') is True, d)
    d = click_sw(3); chk('D4b 自主开口 回 on', d and d.get('talk') is True, d)

    # 速度滑杆：值必须真的落到 S.speed
    sp = ev("(function(){var s=document.querySelector('#xzDir input[type=range]');"
            "if(!s)return{err:1};s.value='1.8';s.dispatchEvent(new Event('input'));"
            "return NAVIGATOR.state().dir.speed;})()")
    chk('D5 飞行速度滑杆 → S.speed=1.8', abs((sp or 0) - 1.8) < 1e-6, sp)
    ev("(function(){var s=document.querySelector('#xzDir input[type=range]');"
       "s.value='1';s.dispatchEvent(new Event('input'));})()")

    # 减弱动效的真判据是「点击层还浮不浮」。navBob 用 performance.now()，
    # 而同步 for 里连调 20 次 render 几乎不推进时钟——那样量出来的「恒 0」是量错了对象。
    # 所以这里等 30 个真实 rAF，逐帧采 top − nav.y，看的是极差：
    #   关：只剩 toFixed(1) 的 0.1px 量化，极差 ≤0.15；开：±4px 浮动，极差 ≥3。
    BOB = ("(async function(n){var s=NAVIGATOR.state();var v=[];"
           "for(var i=0;i<n;i++){await new Promise(function(r){requestAnimationFrame(r);});"
           "v.push(parseFloat(document.getElementById('xzHit').style.top)-NAVIGATOR.state().nav.y);}"
           "var mn=Math.min.apply(null,v),mx=Math.max.apply(null,v);"
           "return {range:Math.round((mx-mn)*100)/100,abs:Math.round(Math.max.apply(null,"
           "v.map(function(q){return Math.abs(q);}))*100)/100};})(%d)")
    d = click_sw(4)
    chk('D6a 减弱动效 on（dir.reduced）', d and d.get('reduced') is True, d)
    ev('NAVIGATOR.park(0.42,0.40)'); settle()
    bob_off = ev(BOB % 30, True)
    chk('D6b 减弱动效下逐帧浮动极差归零', bool(bob_off) and bob_off.get('range') <= 0.15, bob_off)
    d = click_sw(4)
    chk('D6c 减弱动效 off', d and d.get('reduced') is False, d)
    bob_on = ev(BOB % 30, True)
    chk('D6d 恢复后同一把尺子量出真实浮动（极差≥3）',
        bool(bob_on) and (bob_on.get('range') or 0) >= 3, bob_on)

    # 字幕常驻：内部计时必须钉在 999；关掉后同样的帧数里必须递减。
    # 台词走「说一句」而不是点角色：点角色的 hold 由回复分支决定（可能是 999 常驻），
    # 拿它当尺子会把「常驻是设计」误判成「常驻是 pin 的功劳」。说一句固定 12 秒，才是干净的反面。
    def ask_cap():
        ev("(function(){var a=document.querySelector('#xzDir .ask input');"
           "a.value='常驻验证';document.querySelector('#xzDir .ask button').click();})()")
        time.sleep(0.4); pump()

    ask_cap()
    d = click_sw(5)
    chk('E1a 字幕常驻 on', d and d.get('pin') is True, d)
    ask_cap()
    p1 = ev(FRAMES % 40, True)
    p2 = ev(FRAMES % 40, True)
    chk('E1b 常驻时 capT.timer 恒 999', p1 and p2 and p1['timer'] == 999 and p2['timer'] == 999,
        {'a': (p1 or {}).get('timer'), 'b': (p2 or {}).get('timer')})
    d = click_sw(5)
    chk('E1c 字幕常驻 off', d and d.get('pin') is False, d)
    ask_cap()
    q1 = ev(FRAMES % 40, True)
    q2 = ev(FRAMES % 40, True)
    chk('E1d 不常驻时 capT.timer 随帧递减',
        q1 and q2 and q1['timer'] < 900 and q2['timer'] < q1['timer'],
        {'a': (q1 or {}).get('timer'), 'b': (q2 or {}).get('timer')})

    d = click_sw(6); chk('D7 避让可视化 on', d and d.get('boxes') is True, d)
    d = click_sw(6); chk('D7b 避让可视化 off', d and d.get('boxes') is False, d)

    # ---------- 4. 说一句：文本进语泡，且 HTML 只当字面文字 ----------
    said = ev("(function(){var a=document.querySelector('#xzDir .ask input');if(!a)return{err:1};"
              "a.value='<img src=x onerror=alert(1)>'+String('X').repeat(60);"
              "document.querySelector('#xzDir .ask button').click();"
              "var s=NAVIGATOR.state();var box=document.querySelector('#xzCap .box');"
              "return{cap:s.cap,len:s.cap.length,img:document.querySelectorAll('#xzCap img').length,"
              "kids:box?box.children.length:-1,html:(document.getElementById('xzCap').innerHTML||'').slice(0,0)};})()")
    chk('F1 「说一句」文本进语泡且截到 40 字', bool(said) and said.get('len', 0) <= 40
        and (said.get('cap') or '').startswith('<img src=x'), said)
    chk('F2 HTML 片段只当字面文字（零 innerHTML 的行为证明）',
        bool(said) and said.get('img') == 0 and said.get('kids') == 4, said)

    # ---------- 5. 休息 / 继续 ----------
    rest = ev("(function(){var b=document.querySelectorAll('#xzDir .btns button')[1];b.click();"
              "return NAVIGATOR.state();})()")
    dd = (rest or {}).get('dir') or {}
    chk('G1 休息：dir.rest 且自主开口随停', dd.get('rest') is True and dd.get('roam') is False, dd)
    chk('G2 休息语泡常驻（capT.timer=999）', (rest or {}).get('capT', {}).get('timer') == 999,
        (rest or {}).get('capT'))
    go = ev("(function(){var b=document.querySelectorAll('#xzDir .btns button')[2];b.click();"
            "return NAVIGATOR.state().dir;})()")
    chk('G3 继续：dir.rest 解除', bool(go) and go.get('rest') is False, go)

    # ---------- 6. 长按召唤（真 pointer 事件） ----------
    ev('NAVIGATOR.freeze(true)')
    # 收起必须走产品自己的路径（Esc → toggleDir(false)）。上一版在这里直接摘 DOM class：
    # 那是「画面收起了、dir.on 还记着开着」的假状态，于是随后的长按被产品当成
    # 「已经开着 → 关掉」，H1/H2 一起红——红的是探针自己造的状态错位，不是召唤功能坏了。
    pre = ev("(function(){document.dispatchEvent(new KeyboardEvent('keydown',"
             "{key:'Escape',bubbles:true}));var d=document.getElementById('xzDir');"
             "return {on:!!(d&&d.classList.contains('on')),dirOn:NAVIGATOR.state().dir.on};})()")
    chk('H0 长按前导演台真的收起（DOM 与台账一致，探针不自造假状态）',
        bool(pre) and pre.get('on') is False and pre.get('dirOn') is False, pre)
    s = state()
    cx, cy = s['nav']['x'], s['nav']['y']
    send('Input.dispatchMouseEvent', {'type': 'mousePressed', 'x': cx, 'y': cy, 'button': 'left', 'clickCount': 1})
    time.sleep(0.9); pump()
    send('Input.dispatchMouseEvent', {'type': 'mouseReleased', 'x': cx, 'y': cy, 'button': 'left', 'clickCount': 1})
    time.sleep(0.6); pump()
    lp = ev("(function(){var d=document.getElementById('xzDir');var s=NAVIGATOR.state();"
            "return{on:d.classList.contains('on'),dirOn:s.dir.on,cap:s.cap};})()")
    chk('H1 长按星仔 900ms 召唤导演台', bool(lp) and lp.get('on') is True and lp.get('dirOn') is True, lp)
    chk('H2 长按不触发对话（click 被吞）', bool(lp) and (lp.get('cap') or '').startswith('导演台'),
        (lp or {}).get('cap'))

    # ---------- 7. 拎着穿过面板：落点必须被解算到外面 ----------
    s = state()
    x0, y0 = s['nav']['x'], s['nav']['y']
    panel = ev("(function(){var p=document.getElementById('panel');"
               "if(!p||!p.classList.contains('open'))return null;var r=p.getBoundingClientRect();"
               "return{x:Math.round(r.left+r.width/2),y:Math.round(r.top+140)};})()")
    if not panel:
        ev("document.getElementById('modeBtn')&&0;(function(){var b=document.getElementById('panelTab')||document.querySelector('#nav button');"
           "if(b)b.click();})()")
        time.sleep(2.0)
        panel = ev("(function(){var p=document.getElementById('panel');if(!p||!p.classList.contains('open'))return null;"
                   "var r=p.getBoundingClientRect();return{x:Math.round(r.left+r.width/2),y:Math.round(r.top+140)};})()")
    dragmid = {}
    if panel:
        send('Input.dispatchMouseEvent', {'type': 'mousePressed', 'x': x0, 'y': y0, 'button': 'left', 'clickCount': 1})
        pts = [(x0 + (panel['x'] - x0) * i / 5.0, y0 + (panel['y'] - y0) * i / 5.0) for i in range(1, 6)]
        for i, (px, py) in enumerate(pts):
            send('Input.dispatchMouseEvent', {'type': 'mouseMoved', 'x': px, 'y': py, 'button': 'left'})
            if i == 2:
                pump(); dragmid = (state().get('dir') or {})
        pump()
        send('Input.dispatchMouseEvent', {'type': 'mouseReleased', 'x': panel['x'], 'y': panel['y'],
                                          'button': 'left', 'clickCount': 1})
        time.sleep(0.5); pump()
        chk('I1 拖拽中被识别为 drag（不是点击）', dragmid.get('drag') is True, dragmid)
        settled = settle(70)
        ovv = ev(OV)
        cap = (settled or {}).get('cap') or ''
        chk('I2 松手后不落在面板里（ov=0）', bool(ovv) and ovv.get('ov') == 0, ovv)
        chk('I3 松手后仍在页面内（out=0）', bool(ovv) and ovv.get('out') == 0, ovv)
        chk('I4 松手说的是「放这儿」而不是「蹭了蹭你」', cap.startswith('就停这儿'), cap)
    else:
        chk('I0 右侧面板没能打开，拖拽穿越无从验', False, 'panel not open')

    # ---------- 8. 静态安全扫描 ----------
    # 扫描的对象是「可执行写法」：属性访问 .innerHTML / 下标 ["innerHTML"]。
    # 裸词 innerHTML 会撞上 J2 要求存在的那句安全边界注释，那是文档不是代码——
    # 把注释也算成违规，只会逼着产品把安全声明删掉，属于门禁自己写的错。
    src = open(os.path.join(ROOT, 'core', 'navigator.js'), encoding='utf-8').read()
    bad = [k for k in ('.innerHTML', '["innerHTML"]', "['innerHTML']",
                       'eval(', 'new Function', 'fetch(', 'XMLHttpRequest',
                       'localStorage', 'sessionStorage', 'document.write', 'srcdoc',
                       'javascript:', 'postMessage', '.cookie') if k in src]
    chk('J1 产品文件零危险原语', bad == [], bad)
    chk('J2 导演台段落存在且被注释标明边界', '隐秘导演台' in src and '零 innerHTML' in src)

    # ---------- 9. 视口变化后必须重新钳位（用户报的「飞到下面、飞出页面」） ----------
    # 这条以前验不了：旧版 resize() 只重算画布尺寸，目标点/nav 坐标一律不重解，
    # 视口一变小，角色就会继续朝「上次那个还在画面里的下面」飞，而那个下面现在在画面外。
    # 取证口径也换了：以前是「停稳后读一帧」，但上一轮的 FAIL 就是那样读来的——
    # 那一帧角色还在飞向漫游点的路上（_tools/xz_body_760_diag.py 同帧普查证实
    # 760×430 这一屏始终有 2700+ 个零重叠位置，落定点本身 ov=0）。
    # 飞行途中穿过浮层是路线本身，产品的复核闸只在落定后放行改道，这是设计而非缺陷；
    # 所以这里逐真实帧采样，把「永不出框」（任何一帧）与「落定必不压内容」（只看落定帧）分开说死，
    # 并要求落定帧足够多，免得采到一帧没落定就空判通过。
    def sample(tag, n=24):
        rows = ev(OVS + '(%d)' % n, True)
        g = grade(rows if isinstance(rows, list) else None)
        if g:
            # 红帧要看清让步发生在哪：sq=产品自己收小的档位（1=满尺寸没缩过）
            g['sq'] = ev("(function(){var v=NAVIGATOR.state().nav;"
                         "return {sq:v.sq,size:v.size};})()")
        if isinstance(rows, list):
            # 逐帧序列：区分「 transient 一两帧脏」和「落定后一直骑在界面上」——两者修法不同
            g['series'] = [(r.get('ov') or 0) if r.get('parked') else None for r in rows]
            # 脏的那几帧到底在动还是在缩：位置/目标/体积档/剪影框同帧取，才分得清根因
            g['dirty'] = [[r.get('ov'), r.get('x'), r.get('y'), r.get('tx'), r.get('ty'),
                           r.get('sq'), r.get('ft')] for r in rows
                          if r.get('parked') and (r.get('ov') or 0) > 0][:6]
        if g and g.get('ov_max'):
            g['overlays'] = ev("(function(){return (NAVIGATOR.state().overlays||[])"
                               ".map(function(q){return [Math.round(q.left),Math.round(q.top),"
                               "Math.round(q.right),Math.round(q.bottom)];});})()")
        print('   [%s] %s' % (tag, json.dumps(g, ensure_ascii=False)[:900]), flush=True)
        return g

    ev('NAVIGATOR.park(0.42,0.72)'); settle()
    base = sample('缩窗前')
    chk('L0 缩窗前落点合规（任何一帧都不出框）', bool(base) and base.get('out_max') == 0, base)

    # 900×560：空间仍够，落定的每一帧都必须既不出框也不压内容。
    send('Emulation.setDeviceMetricsOverride', {'width': 900, 'height': 560,
                                                'deviceScaleFactor': 1, 'mobile': False})
    time.sleep(1.0); settle(50); pump()
    vp900 = sample('900x560')
    chk('L1a 缩到 900×560 后 out=0', bool(vp900) and vp900.get('out_max') == 0, vp900)
    chk('L2a 900×560 落定帧零重叠（且真的落定过）',
        bool(vp900) and vp900.get('ov_max') == 0 and vp900.get('parked', 0) >= 6, vp900)

    # 760×430：上一轮在这里给了「重叠 <8%」的让步，理由是「顶栏横贯全屏，根本没有干净位」。
    # _tools/xz_resize_diag.py 用产品自己的口径在 4px 网格上扫过：这一屏有 4104 个零代价位置，
    # 让步的前提是错的。_tools/xz_body_760_diag.py 进一步逐帧证实落定点 ov=0，
    # 红的是单帧读数抓到的飞行途中——所以这里不换判据，只把读数改成逐帧，并把「有得选」一起量出来：
    # zero_min 若在红帧上仍然 >0，那就是产品该挪没挪，责任在产品侧，不在判据太苛刻。
    send('Emulation.setDeviceMetricsOverride', {'width': 760, 'height': 430,
                                                'deviceScaleFactor': 1, 'mobile': False})
    time.sleep(1.0); settle(50); pump()
    small = sample('760x430')
    chk('L1b 挤到 760×430 仍绝不出框（任何一帧 out=0）',
        bool(small) and small.get('out_max') == 0, small)
    chk('L2b 挤到 760×430 落定的每一帧都不压界面内容（ov=0）',
        bool(small) and small.get('ov_max') == 0 and small.get('parked', 0) >= 6, small)
    tg = ev("(function(){var s=NAVIGATOR.state();return{x:Math.round(s.nav.tx),y:Math.round(s.nav.ty),"
            "iw:innerWidth,ih:innerHeight};})()")
    chk('L3 目标点本身也重解进了新画面', bool(tg) and 16 <= tg['x'] <= tg['iw'] - 16
        and 16 <= tg['y'] <= tg['ih'] - 16, tg)
    send('Emulation.clearDeviceMetricsOverride')
    time.sleep(1.0); settle(50); pump()
    back = sample('还原视口')
    chk('L4 还原视口后依然合规（out=0 且落定帧 ov=0）',
        bool(back) and back.get('out_max') == 0 and back.get('ov_max') == 0
        and back.get('parked', 0) >= 6, back)

    # 缩位是「让步」不是「新默认」：回到宽敞画面后必须自己长回满尺寸，
    # 否则用户会因为一次小窗挤压永久失去满个的角色。24 帧窗口里可能刚好卡在放回路上，
    # 所以这里给一个独立的限时等待，并要求它自己完成（不是我再去动它）。
    ev('NAVIGATOR.park(0.5,0.42)'); settle(50)
    t_sq, sq_now = time.time(), None
    while time.time() - t_sq < 14:
        pump()
        sq_now = ev("(function(){return NAVIGATOR.state().nav.sq;})()")
        if sq_now == 1:
            break
        time.sleep(0.5)
    chk('L5 回到宽敞画面后体积自己放回满档（让步是临时的）', sq_now == 1,
        {'sq': sq_now, 'waited': round(time.time() - t_sq, 1)})

    # ---------- 10. 体色必须跟着 Bortle 与场景走（用户报的「进宇宙也不变色」） ----------
    BLUE, AMBER = (186, 214, 255), (232, 182, 84)      # autoHue 色带的两端，与产品同一组数

    def dist(c1, c2):
        return round(sum((a - b) ** 2 for a, b in zip(c1, c2)) ** 0.5, 1)

    def rgb_of(h):
        try:
            return [int(h[i:i + 2], 16) for i in (1, 3, 5)]
        except Exception:
            return None

    def set_bortle(v):
        return ev("(function(){var s=document.getElementById('bortle');if(!s)return null;"
                  "s.value='%d';s.dispatchEvent(new Event('input'));return GX.getBortle();})()" % v)

    def wait_hue(target, timeout=30):
        t0 = time.time()
        last = None
        while time.time() - t0 < timeout:
            pump()
            st = state()
            h = st.get('hue')
            if h is None and st.get('__evalerr__'):
                return {'evalerr': st['__evalerr__']}
            if isinstance(h, str) and not (len(h) == 7 and h[0] == '#'):
                # 上一轮就是被这一步骗了：体色串坏成 '#aN'，解析不出来就被当成「还没读到」，
                # 四条 M 门禁全红却看不出是产品坏了。坏值必须原样报出来。
                return {'malformed': h}
            c = rgb_of(h) if h else None
            if c:
                last = {'hue': h, 'd': dist(c, target)}
                if last['d'] <= 12:
                    return last
            time.sleep(0.5)
        return last

    def wait_mode(want, timeout=40):
        t0 = time.time()
        while time.time() - t0 < timeout:
            pump()
            if ev("GX.mode()") == want:
                return True
            time.sleep(0.6)
        return False

    if ev("GX.mode()") != 'ground':                    # 体色的基准场景是地面幕，先回到它
        ev("document.getElementById('modeBtn').click()")
        wait_mode('ground')
    b9 = set_bortle(9)
    chk('M0 真实滑杆把 Bortle 拨到 9', b9 == 9, b9)
    m1 = wait_hue(AMBER)
    chk('M1 城市档体色转暖（贴 autoHue(9)）', bool(m1) and m1['d'] <= 12, m1)
    b1 = set_bortle(1)
    m2 = wait_hue(BLUE)
    chk('M2 暗空档体色转冷（贴 autoHue(1)）', bool(m2) and m2['d'] <= 12, {'b': b1, 'h': m2})
    set_bortle(9)
    wait_hue(AMBER)                                  # 先坐实在城市档，再只改场景这一个变量
    ev("document.getElementById('modeBtn').click()")
    in_space = wait_mode('space')
    m3 = wait_hue(BLUE) if in_space else None
    chk('M3 进宇宙幕（Bortle 仍为 9）体色转冷', bool(m3) and m3['d'] <= 12,
        {'space': in_space, 'bortle': ev('GX.getBortle()'), 'h': m3})
    ev("document.getElementById('modeBtn').click()")
    back_ground = wait_mode('ground')
    m4 = wait_hue(AMBER)
    chk('M4 站回地面体色又转暖（可逆，不是单向动画）', bool(m4) and back_ground and m4['d'] <= 12,
        {'ground': back_ground, 'h': m4})
    set_bortle(8)

    # ---------- 12. 蓝圈取证：圈心的投影数学必须和拾取缓冲指向同一颗星 ----------
    # 用户报「蓝色圆圈指的位置也不对」。圈心来自 GROUND.screenOf(beamIdx)（投影），
    # 反向 oracle 用 GROUND.pickStar(x,y)（拾取缓冲，另一条数据通路，且内含地平线与光害门限）。
    # 两条路不一致 = 圈落在了「此刻根本没有画出来那颗星」的地方，那就是指着空处。
    # 前置：地面幕 + 一个「天上真有星可指」的光害档。M 段结束时停在大城市档 9，
    # 那一档下极限星等压不住几颗星，产品本来就会回答「这会儿没有可讲的星」——那是正确的行为，
    # 但我要验的是圈指得准不准，所以先把条件摆对（用真实滑杆，不碰内部状态）。
    set_bortle(5)
    wait_mode('ground')
    # narrate() 在「场景正在切换 / 正被带飞」这些时刻会直接不吃这次请求（产品的正常守卫），
    # 所以这里按固定节拍反复按，直到它真的指上一颗星为止；一次按不动就判 FAIL 是探针的错。
    CLICK = ("(function(){var b=document.querySelectorAll('#xzDir .btns button')[3];"
             "if(!b)return{no_btn:1};b.click();return 1;})()")
    beam_i = -1
    t0 = time.time()
    while time.time() - t0 < 45:
        ev(CLICK)
        for _ in range(6):
            time.sleep(0.4)
            beam_i = (state() or {}).get('beam', -1)
            if isinstance(beam_i, int) and beam_i >= 0:
                break
        if isinstance(beam_i, int) and beam_i >= 0:
            break
    ring = ev("(function(){var st=NAVIGATOR.state();var i=st.beam;if(i<0)return{skip:1};"
              "var p=GROUND.screenOf(i);if(!p)return{none:1};"
              # 反向 oracle 必须走 window.GROUND 实际挂出来的名字：ground.js 对外是 pick，
              # pickStar 只是模块内的函数名。上一版写 GROUND.pickStar 取到 undefined，
              # 三元直接落 null——N2 于是「永远红」，红的还不是产品。
              "var f=GROUND.pick||GROUND.pickStar;"
              "var j=f?f.call(GROUND,p.x,p.y):null;"
              "var w=GROUND.whereIs?GROUND.whereIs(i):null;"
              "var nm=(GX.starInfo&&GX.starInfo(i))?String(GX.starInfo(i).name||''):'';"
              "return{i:i,p:[Math.round(p.x),Math.round(p.y)],front:p.front,alt:Math.round(p.alt),"
              "pickFn:String(typeof f),vis:!!(w&&w.visible),mEff:w?+w.mEff.toFixed(2):null,lim:w?w.limit:null,"
              "pickBack:j?j.i:null,nm:nm.slice(0,10),"
              "mg:(GX.starInfo&&GX.starInfo(i))?GX.starInfo(i).mag:null,"
              "pc:(GX.starInfo&&GX.starInfo(i))?GX.starInfo(i).distPc:null,"
              "iw:innerWidth,ih:innerHeight};})()")
    pt = (ring or {}).get('p')
    chk('N1 「讲一颗星」确实指了星（beam>=0）', bool(ring) and (ring.get('i') or -1) >= 0, ring)
    # N2 以前写的是 pickBack == i，两边同时为 None 也会「通过」——那是假绿。
    # 现在先要求 i 是个真索引，再要求拾取缓冲反查回来的就是它：圈下必须真有一颗星。
    chk('N2 圈心反查拾取缓冲得到同一颗星（指着真空=FAIL）',
        isinstance(ring.get('i'), int) and ring['i'] >= 0 and ring.get('pickBack') == ring['i'],
        {'i': ring.get('i'), 'pickBack': ring.get('pickBack'), 'alt': ring.get('alt'), 'nm': ring.get('nm')})
    chk('N3 圈心在画面内', bool(pt) and 0 <= pt[0] <= (ring.get('iw') or 0)
        and 0 <= pt[1] <= (ring.get('ih') or 0), ring)
    # N4 以前拿 GX.starInfo(i).name（拉丁名 "Capella"）去字幕里找——产品念的是中文名「五车二」，
    # 于是永远 False，是探针的口径错，不是产品的错。改成三枚「数据指纹」：字幕念出的
    # 视星等 / 光年 / 高度 必须与被圈那颗星在 HYG 里的真值一致（星等与距离是逐星唯一的，
    # 比名字字符串更难蒙对）。
    cap = (state() or {}).get('cap') or ''
    m_mg = re.search(r'视星等 (-?[\d.]+)', cap)
    m_ly = re.search(r'距离约 ([\d.]+) 光年', cap)
    m_alt = re.search(r'高度 (-?\d+)°', cap)
    fingerprints = {'cap': cap[:120], 'mg': ring.get('mg'), 'alt': ring.get('alt'),
                    'cap_mg': m_mg and float(m_mg.group(1)),
                    'cap_ly': m_ly and float(m_ly.group(1)),
                    'cap_alt': m_alt and int(m_alt.group(1))}
    chk('N4 字幕念的星等/光年/高度与被圈那颗星的真值一致（三指纹）',
        bool(m_mg) and bool(m_ly) and bool(m_alt)
        and ring.get('mg') is not None and ring.get('pc') is not None
        and abs(fingerprints['cap_mg'] - ring['mg']) <= 0.006
        and abs(fingerprints['cap_ly'] - ring['pc'] * 3.26156) <= 0.11
        and abs(fingerprints['cap_alt'] - ring['alt']) <= 1,
        fingerprints)

    # ---------- 13. 字幕抖动取证：静止状态下逐帧量语泡框 ----------
    # 用户 mp4 无法抽帧（本机没有 ffmpeg），所以把「抖」变成可数的数：
    # 语泡框的整数坐标在 30 个真实帧里必须只有一个取值。
    # 上一版这条红得不公平：它只 park() 就开量，而漫游与自主开口都还开着——
    # 角色每 3.5~7.5 秒自己换停靠位、泡宽还会随新句变化，「抖」和「它在动」混在一个数里。
    # 所以先把场景真的摆成静止（走真控件关漫游/自主开口，量完复原），再等它到位。
    # 到位的判据不用墙钟也不用「差 8px 就算到」：指数逼近差最后那口气时，
    # 语泡的槽位选择会被零点几像素的漂移翻面，那正是用户报的抖——必须差到 0 才算停稳。
    click_sw(2); click_sw(3)
    ev('NAVIGATOR.park(0.42,0.40)')
    still, t0 = False, time.time()
    while time.time() - t0 < 40:
        s = state()
        nv = (s.get('nav') or {})
        if abs(nv.get('x', 1e9) - nv.get('tx', -1e9)) < 0.6 \
                and abs(nv.get('y', 1e9) - nv.get('ty', -1e9)) < 0.6:
            still = True
            break
        pump(); time.sleep(0.4)
    jit = ev("(async function(n){var seen={},order=[],dmax=0,prev=null;"
             "for(var i=0;i<n;i++){await new Promise(function(r){requestAnimationFrame(r);});"
             "var b=NAVIGATOR.state().capBox;var k=b.l+','+b.t;"
             "if(!(k in seen)){seen[k]=1;order.push(k);}"
             "if(prev){dmax=Math.max(dmax,Math.abs(b.l-prev[0])+Math.abs(b.t-prev[1]));}prev=[b.l,b.t];}"
             "return {uniq:order.length,first:order.slice(0,6),step:dmax,on:NAVIGATOR.state().cap.length>0};})(30)", True)
    chk('O1 语泡确实在显示（否则抖动无从谈起）', bool(jit) and jit.get('on') is True, jit)
    # O0 是这条断言的地基：没真的静止就没资格谈「零抖动」，缺了它 O2 通过也证明不了什么。
    chk('O0 测量前角色真的到位（差值已归零、漫游与自主开口已用真控件关掉）', still,
        {'still': still, 'dir': (state() or {}).get('dir')})
    chk('O2 静止时语泡框零抖动（30 帧内整数坐标只有一种）',
        bool(jit) and still and jit.get('uniq') == 1 and jit.get('step') == 0, jit)
    click_sw(3); click_sw(2)          # 复原：主动性不许被一次取证悄悄关掉留在后面几节里

    # ---------- 14. 收尾回归 ----------
    ev("(function(){var d=document.getElementById('xzDir');if(d&&d.classList.contains('on')){"
       "document.querySelector('#xzDir h3 button').click();}})()")
    time.sleep(0.5); pump()
    chk('K1 Esc 外的收起按钮能关掉面板',
        ev("(function(){var d=document.getElementById('xzDir');return !d||!d.classList.contains('on');})()") is True)
    chk('K2 零运行时异常', errors == [], errors[:4])
    chk('K3 零 CSP 违规', csp == [], csp[:4])
    chk('K4 零意外网络错误', netbad == [], netbad[:4])
    chk('K5 星仔自身无错误位', (state() or {}).get('err') is None, (state() or {}).get('err'))
except Exception as e:
    chk('Z1 探针自身跑完', False, repr(e))
finally:
    try:
        if ws:
            ws.close()
    except Exception:
        pass
    try:
        proc.terminate()
    except Exception:
        pass

fails = [r for r in results if r[0] == 'FAIL']
print('\nwarns:', warns)
print('VERDICT: ' + ('ALL PASS' if not fails else 'FAIL (%d)' % len(fails)))
for f in fails:
    print('  ', f[1], '::', f[2])
sys.exit(0 if not fails else 1)
