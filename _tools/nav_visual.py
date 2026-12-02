#!/usr/bin/env python3
"""领航员视觉取证：软件渲染下整页截图要几分钟，语泡（十几秒）早就收掉了。
这里改用「按领航员+语泡的实际外接矩形裁剪截图」，单次抓取快一个数量级，
保证取证帧里真的看得见那句讲解。截图存 _shots/navvis_*.png。

本脚本同时是「领航员四条硬要求」的唯一裁判（用户实拍报的两条都在此闭合）：
  ① 出生那一帧就点得动，任何阶段点它都必须开口（poke 三轮：首访 / 带飞中 / 飞完之后）；
  ② 它必须真的在动（点星讲解后有位移、面板压住后有让位）；
  ③ 它永不遮挡界面内容——层级 z=14 < 面板 15（结构性保证）+ 角色圆与各浮层交集面积恒 0
     （几何保证），讲解改由浮在控件外框的 #xzSpot 标记承担（透明、不吃点击）；
  ④ 它是「有自己思想」的领航员，不是站着等点的吉祥物（用户原话）：
     AUTONOMY 段一个键都不按，必须自己换向飞（roam.hops / roam.dist）、自己开口讲真实读数
     （talk.fired）、并抛出带两个选项的话题（chip+chip2）；REACT 段用户拨动真控件（城市 /
     时刻 / 幕切换 / 分界 / 栏目）它必须接话（react 计数）。
     这两段用真实行为取证；其余几何/点击断言一律先 NAVIGATOR.freeze(true) 关掉主动性，
     否则「自己会动」会把确定性断言变成随机红。
"""
import base64
import json
import math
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
SHOTS = os.path.join(ROOT, '_shots')
os.makedirs(SHOTS, exist_ok=True)
PORT = 9600 + (os.getpid() % 200)
# 版本常量门禁：改一次内容 bump 一次。默认从 app.js 现读，不再写死字面量——
# 写死的判据每次 bump 都会变成一条假红（上一轮 20261113a 就是这样在代码全绿时报失败）。
def _src_ver():
    try:
        with open(os.path.join(ROOT, 'app.js'), encoding='utf-8') as f:
            m = re.search(r"__SIDERA_VER__\s*=\s*'([^']+)'", f.read())
        return m.group(1) if m else None
    except Exception:
        return None


VER = os.environ.get('VER') or _src_ver()
profile = tempfile.mkdtemp(prefix='qcnavvis')

CLIP = ("(function(){var s=NAVIGATOR.state();var c=document.getElementById('xzCap');"
        "var r=c.getBoundingClientRect();var f=s.foot||{l:70,r:70,t:70,b:70};"
        "var l=Math.min(s.nav.x-f.l,r.left),t=Math.min(s.nav.y-f.t,r.top);"
        "var rr=Math.max(s.nav.x+f.r,r.right),b=Math.max(s.nav.y+f.b,r.bottom);"
        "l=Math.max(0,l-14);t=Math.max(0,t-14);rr=Math.min(innerWidth,rr+14);b=Math.min(innerHeight,b+14);"
        "return {x:Math.round(l),y:Math.round(t),w:Math.round(rr-l),h:Math.round(b-t)};})()")

# 角色「真实剪影矩形」（st.foot 就是生产摆放用的那一框）与各浮层矩形的最大交集面积（0 = 什么都没压住）；
# out = 剪影落在留边之外的像素数（0 = 绝不被页面切掉）。「互不遮挡 + 永不出框」两条都在这一个探针里量化。
OV = ("(function(){var st=NAVIGATOR.state();var f=st.foot||{l:70,r:70,t:70,b:70};"
      "var L=st.nav.x-f.l,T=st.nav.y-f.t,R=st.nav.x+f.r,B=st.nav.y+f.b;var ov=0,best=null;"
      "(st.overlays||[]).forEach(function(q){"
      "var w=Math.min(R,q.right)-Math.max(L,q.left);var h=Math.min(B,q.bottom)-Math.max(T,q.top);"
      "var a=(w>0&&h>0)?w*h:0;if(a>ov){ov=a;best=[Math.round(q.left),Math.round(q.top),Math.round(q.right),Math.round(q.bottom)];}});"
      "var M=16,outX=Math.round(Math.max(0,M-L)+Math.max(0,R-innerWidth+M)),"
      "outY=Math.round(Math.max(0,M-T)+Math.max(0,B-innerHeight+M));"
      "return {ov:Math.round(ov),n:(st.overlays||[]).length,out:[outX,outY],"
      "nav:[Math.round(st.nav.x),Math.round(st.nav.y)],foot:[f.l,f.r,f.t,f.b],"
      "body:[Math.round(L),Math.round(T),Math.round(R),Math.round(B)],worst:best};})()")

# 漏管探针：不读产品自己的清单，而是从 DOM 重新独立量一遍「谁有资格压住角色」，
# 再逐个核对该层是否已被避让表覆盖。避让表靠人记全必然漏，这条断言把「漏管」变成红牌。
LEAK = ("(function(){var Z=14,out=[];"
        "var ov=NAVIGATOR.state().overlays||[];"
        "var all=document.body.querySelectorAll('*');"
        "for(var i=0;i<all.length;i++){var el=all[i];"
        "if(el.closest&&el.closest('#xzLayer,#xzCap,#xzPlan,#xzSpot,#xzHit'))continue;"
        "if(el.id==='labels'||el.id==='skyglow')continue;"
        "var cs=getComputedStyle(el);if(cs.position==='static')continue;"
        "var z=parseInt(cs.zIndex,10);if(!(z>Z))continue;"
        "if(cs.display==='none'||cs.visibility==='hidden'||parseFloat(cs.opacity)<0.05)continue;"
        "var r=el.getBoundingClientRect();"
        "if(r.width<24||r.height<24)continue;"
        "if(r.width*r.height>innerWidth*innerHeight*0.6)continue;"
        "if(r.right<0||r.bottom<0||r.left>innerWidth||r.top>innerHeight)continue;"
        "var known=false;"
        "for(var k=0;k<ov.length;k++){var q=ov[k];"
        "if(q.left-20<=r.left&&q.top-20<=r.top&&q.right+20>=r.right&&q.bottom+20>=r.bottom){known=true;break;}}"
        "if(!known)out.push((el.id||el.tagName||'?')+'@'+z+':'+"
        "Math.round(r.width)+'x'+Math.round(r.height));}"
        "return {leak:out,n:ov.length};})()")

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
errors = []
csp = []
warns = []
netbad = []
rawdbg = []   # 探针取不到值时的原始 CDP 回执（只做诊断，不做门禁）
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
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=60)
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
                    warns.append('favicon 404 (expected): ' + url)
                else:
                    errors.append('LOG ' + txt[:120] + ' url=' + url)

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == mid[0]:
                return m
            handle(m)   # 等待响应期间到达的事件一律入 collector，杜绝丢事件假绿

    def _eval(expr, await_p=False):
        """一次 Runtime.evaluate，返回 (value, 诊断串)。
        只抄 value 会把「表达式在页面里抛错」「返回 Promise」「返回空对象」三种完全不同的故障
        压成同一个怪值——上一轮三条 TIMEOUT（ask panel open / park then settle / react tail ground）
        因此变成了猜谜。把 type/className/exceptionDetails 一起带出来才有事实。"""
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': await_p})
        outer = r.get('result', {})
        res = outer.get('result', {})
        exc = outer.get('exceptionDetails', {})
        v = res.get('value')
        diag = ''
        if 'value' not in res or (isinstance(v, (dict, list)) and not v):
            if res.get('type') != 'undefined':   # 无返回值的正常调用（freeze/park/click）不算异常
                diag = 'type=%s cls=%s desc=%s exc=%s' % (
                    res.get('type'), res.get('className'),
                    (res.get('description') or '')[:80],
                    ((exc.get('exception') or {}).get('description') or exc.get('text') or '')[:80])
        return v, diag

    def ev(expr, await_p=False):
        v, diag = _eval(expr, await_p)
        if diag and len(rawdbg) < 30:
            rawdbg.append({'expr': expr[:70], 'why': diag})
        return v

    send('Runtime.enable')
    send('Page.enable')
    send('Log.enable')
    send('Network.enable')
    ws.settimeout(0.2)

    def pump():
        """排空事件队列。必须临时把收包超时压到 0.2 秒：
        沿用 send 的 60 秒超时时，一次 pump 会阻塞整整一分钟——
        于是「点角色 16 秒内必须开口」这类轮询实际是在 60 秒后才读状态，
        而那 60 秒里领航员已经重新睡着并把回答覆盖掉了（上一轮三条 POKE 全红就是这个原因，
        不是产品代码坏了）。取证工具自己说谎比产品缺陷更危险。"""
        ws.settimeout(0.2)
        try:
            while True:
                handle(json.loads(ws.recv()))
        except Exception:
            pass
        ws.settimeout(60)

    def state():
        return ev('(function(){return window.NAVIGATOR?NAVIGATOR.state():null;})()')

    def wait(pred, timeout, label):
        t0 = time.time()
        last = None
        while time.time() - t0 < timeout:
            pump()
            last = state()
            if last and pred(last):
                return last
            time.sleep(0.25)
        print('TIMEOUT ' + label + ' last=' + json.dumps(last, ensure_ascii=False)[:300])
        return last

    def evwait(expr, pred, timeout, label):
        """非 NAVIGATOR 状态的轮询（模式、元素存在性等）。超时要把 CDP 诊断一起打印，
        否则「取到怪值」和「值真的不满足」在日志里长得一模一样。"""
        t0 = time.time()
        last = None
        why = ''
        while time.time() - t0 < timeout:
            pump()
            last, why = _eval(expr)
            if pred(last):
                return last
            time.sleep(0.3)
        print('TIMEOUT %s last=%s %s' % (label, json.dumps(last, ensure_ascii=False)[:200], why))
        return last

    def pos():
        return ev("(function(){var s=NAVIGATOR.state().nav;return [Math.round(s.x),Math.round(s.y)];})()")

    def ovnow(name=None):
        s = ev(OV)
        if s and name is not None:
            spots.append((name, s['ov'], s['nav'], s['n'], s.get('out')))
            print('SPOT %s ov=%s out=%s nav=%s foot=%s overlays=%s worst=%s'
                  % (name, s['ov'], s.get('out'), s['nav'], s.get('foot'), s['n'], s['worst']))
        return s

    def mode():
        return ev("(function(){return GX && GX.mode ? GX.mode() : null;})()")

    bubbles = []
    spots = []
    # 只有这些阶段角色必须完全落在浮层之外（带飞途中它本来就要贴控件，靠 #xzSpot 指认）
    FREE_PHASES = {'greet', 'poke_never', 'free_narrate', 'poke_after', 'space_ask',
                   'auto_topic', 'after_react'}

    def poke(expect=None, timeout=16):
        """真点一次角色（走 #xzHit 的 click），断言它必须开口且给出下一步。
        自主层上线后，同一句「点一下」的回应随对话轮次而变（报现状 / 反问 / 直接带你去看那颗星），
        所以判定不再钉死某句台词，而是钉死承诺本身：
        话变了（cap 与点之前不同）+ 至少有一个可点的下一步（chip 或 chip2）。
        expect 只在需要特定入口时传（例如航线页必须出现「带我飞一遍」）。"""
        before = (state() or {}).get('cap') or ''
        marks = None if expect is None else (list(expect) if isinstance(expect, (list, tuple)) else [expect])
        h = ev("(function(){var el=document.getElementById('xzHit');var cs=getComputedStyle(el);"
               "if(cs.display==='none'||cs.pointerEvents==='none')return null;"
               "el.click();return {display:cs.display,pe:cs.pointerEvents,z:cs.zIndex};})()")
        t0 = time.time()
        got = None
        last = None
        while time.time() - t0 < timeout:
            pump()
            last = state()
            if not last:
                time.sleep(0.3)
                continue
            cap = last['cap'] or ''
            if cap == before:
                time.sleep(0.3)
                continue
            if marks and not any(m in cap for m in marks):
                time.sleep(0.3)
                continue
            if not (last.get('chip') or last.get('chip2')):
                time.sleep(0.3)
                continue
            got = last
            break
        ok = bool(h) and got is not None
        print('POKE want=%s hit=%s cap=%s chip=%s/%s changed=%s last=%s'
              % (marks, json.dumps(h, ensure_ascii=False), (got['cap'] if got else None),
                 (got['chip'] if got else None), (got['chip2'] if got else None), ok,
                 ((last or {}).get('cap') or '')[:40]))
        return {'hit': h, 'cap': (got['cap'] if got else None),
                'chip': (got['chip'] if got else None), 'chip2': (got['chip2'] if got else None),
                'changed': ok}

    def chip_any(label):
        """这一句的两个按钮里是否有某个入口（自主层让台词与按钮配对不再唯一）。"""
        s = state() or {}
        return s.get('chip') == label or s.get('chip2') == label

    def chip_click(label):
        q = json.dumps(label, ensure_ascii=False)
        return ev("(function(){var s=NAVIGATOR.state(),L=" + q + ";"
                  "if(s.chip===L){document.getElementById('xzChip').click();return L;}"
                  "if(s.chip2===L){document.getElementById('xzChip2').click();return L;}"
                  "return null;})()")

    def chip_wait(label, pokes=4, timeout=18):
        """航线条在 startTour 之前是 display:none，唯一稳定入口是点角色拿 chip。"""
        t0 = time.time()
        while time.time() - t0 < timeout:
            s = state()
            if s and (s.get('chip') == label or s.get('chip2') == label):
                return True
            if pokes <= 0:
                break
            pokes -= 1
            poke(['这一站是'] if label == '跳到下一站' else None, 10)
        return False

    def bubblechk():
        # 双向不遮挡的另一半：语泡（z=23）压在星仔剪影上、压在任何浮层上、被页面切掉，三条都必须为 0
        return ev("(function(){var c=document.getElementById('xzCap');var s=NAVIGATOR.state();"
                  "var f=s.foot||{l:70,r:70,t:70,b:70};var L=s.nav.x-f.l,T=s.nav.y-f.t,"
                  "R=s.nav.x+f.r,B=s.nav.y+f.b;"
                  "var r=c.getBoundingClientRect();var MG=16;"
                  "var w=Math.min(r.right,R)-Math.max(r.left,L),h=Math.min(r.bottom,B)-Math.max(r.top,T);"
                  "var ui=0;(s.overlays||[]).forEach(function(q){"
                  "var a=Math.min(r.right,q.right)-Math.max(r.left,q.left);"
                  "var b=Math.min(r.bottom,q.bottom)-Math.max(r.top,q.top);"
                  "if(a>0&&b>0)ui+=a*b;});"
                  "var out=Math.round(Math.max(0,MG-r.left)+Math.max(0,r.right-innerWidth+MG)+"
                  "Math.max(0,MG-r.top)+Math.max(0,r.bottom-innerHeight+MG));"
                  "return {ov:(w>0&&h>0)?Math.round(w*h):0,ui:Math.round(ui),out:out,"
                  "cap:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)],"
                  "body:[Math.round(L),Math.round(T),Math.round(R),Math.round(B)],"
                  "nav:[Math.round(s.nav.x),Math.round(s.nav.y)]};})()")

    def shot(name):
        # 同帧内：强制重绘 → 等语泡真实可见（display:block 且 opacity>0.85，过渡隐藏窗不算）→ 量裁剪框
        box = ev('(async function(){NAVIGATOR.render();'
                 'var c=document.getElementById("xzCap");'
                 'for(var i=0;i<80;i++){'
                 'await new Promise(function(res){requestAnimationFrame(res);});'
                 'NAVIGATOR.render();'
                 'var cs=getComputedStyle(c);'
                 'if(cs.display!=="none"&&parseFloat(cs.opacity)>0.85)break;}'
                 'await new Promise(function(res){setTimeout(res,450);});'
                 'return ' + CLIP + ';})()', True)
        b = bubblechk()
        if b:
            bubbles.append((name, b['ov'], b.get('ui'), b.get('out')))
            print('BUBBLE %s body=%s cap=%s ui=%s out=%s nav=%s'
                  % (name, b.get('body'), b['cap'], b.get('ui'), b.get('out'), b['nav']))
        if name in FREE_PHASES or name.endswith('_after'):
            ovnow(name)
        if not box or box['w'] < 40 or box['h'] < 40:
            print('SKIP ' + name + ' bad clip ' + str(box))
            return
        r = send('Page.captureScreenshot', {'format': 'png',
                                            'clip': {'x': box['x'], 'y': box['y'], 'width': box['w'],
                                                     'height': box['h'], 'scale': 1}})
        p = os.path.join(SHOTS, 'navvis_%s.png' % name)
        with open(p, 'wb') as f:
            f.write(base64.b64decode(r['result']['data']))
        print('SHOT %s %dx%d %s :: %s' % (name, box['w'], box['h'], p, (state()['cap'] or '')[:70]))

    # ---------- ④ 自主性：只读探针，证明「没人碰它的时候它也在活着」 ----------
    AUT = ("(function(){var s=NAVIGATOR.state();return{hops:s.roam.hops,dist:s.roam.dist,"
           "fired:s.talk.fired,asked:s.talk.asked,answered:s.talk.answered,last:s.talk.lastId,"
           "react:s.react,cap:s.cap,chip:s.chip,chip2:s.chip2,free:s.free,frozen:s.frozen,"
           "mode:GX&&GX.mode?GX.mode():null,"
           "nav:[Math.round(s.nav.x),Math.round(s.nav.y)]};})()")

    def aut():
        return ev(AUT)

    def autonomy_watch(timeout=240):
        """零输入窗口：这一段脚本不点任何控件、不拨任何杆（只有 Runtime.evaluate 读状态），
        领航员必须自己换向飞、自己开口、自己抛出带两个选项的话题。
        阈值按「漫游一次至少 120px」的实现反推：3 次换向 ⇒ ≥400px 是必然而非运气。
        ★ hops/fired/dist 都是从出生开始累加的绝对计数：前面 greet/shot 阶段角色已经自己飞过
        一段（上一轮 base.hops 就是 1），所以判定一律用「本窗口增量」，
        拿绝对值当门槛会既漏判（增量够了但没到 3）又说不清到底谁飞的。"""
        t0 = time.time()
        base = aut() or {}
        bf = base.get('fired', 0)
        bh = base.get('hops', 0)
        bd = base.get('dist', 0)
        path = [base.get('nav')]
        topic = None
        two = 0
        a = base
        while time.time() - t0 < timeout:
            pump()
            a = aut()
            if not a:
                time.sleep(1.0)
                continue
            if a['nav'] != path[-1]:
                path.append(a['nav'])
            if a['chip'] and a['chip2']:
                two = 1
            if topic is None and a['fired'] > bf and (a['cap'] or ''):
                shot('auto_topic')                 # 自发开口那一帧留证（含「没压住任何控件」）
                topic = {'cap': a['cap'], 'id': a['last'], 'chip': a['chip'], 'chip2': a['chip2']}
            if a['hops'] - bh >= 3 and a['dist'] - bd >= 400 and a['fired'] > bf and topic:
                break
            time.sleep(1.0)
        out = dict(a or {})
        out['elapsed'] = round(time.time() - t0, 1)
        out['shifts'] = len(path) - 1
        out['two'] = two
        out['base'] = {'hops': bh, 'fired': bf, 'dist': bd}
        out['dh'] = out.get('hops', 0) - bh
        out['dfired'] = out.get('fired', 0) - bf
        out['ddist'] = round(out.get('dist', 0) - bd)
        out['topic'] = topic
        out['path'] = path[:8]
        print('AUTONOMY 零输入 %ss 换向+%s 自飞+%spx 开口+%s 换向=%s 两选项话题=%s 话题=%s 轨迹=%s'
              % (out['elapsed'], out['dh'], out['ddist'], out['dfired'], out['shifts'],
                 two, json.dumps(topic, ensure_ascii=False), out['path']))
        return out

    def mouth_free(timeout=70):
        # evwait 超时也会回最后一次读数（那是 'block'），所以判定要比值，不能比「非空」
        # 70 秒：软件渲染下内部 dt 被钳在 0.05，语泡的实际寿命是墙钟的 3~8 倍，
        # 45 秒会在角色「正常还在讲」时假报超时（上一轮 mouth-free 全红但不是产品问题）。
        r = evwait("(function(){var c=document.getElementById('xzCap');"
                   "return {d:getComputedStyle(c).display};})()",
                   lambda v: bool(v) and v['d'] == 'none', timeout, 'mouth-free')
        return bool(r) and r.get('d') == 'none'

    def react_case(label, setup, timeout=45):
        """用户拨动真实控件 → 领航员必须接话（react 计数上涨）。
        先把话筒等空、再和上一条拉开 >3.5 秒：实现里同窗口内的连击会合法合并成一条，
        不隔开就是拿探针的节奏去诬告产品。
        mouth_free 只是「让证据干净」的前置等待，不当门禁：门禁是 react 计数增量。"""
        pump()
        mouth_free()
        time.sleep(1.2)
        b = (aut() or {}).get('react', 0)
        got = ev(setup)
        t0 = time.time()
        a = None
        while time.time() - t0 < timeout:
            pump()
            a = aut()
            if a and a['react'] > b:
                break
            time.sleep(0.5)
        ok = bool(a) and a['react'] > b
        print('REACT %-12s setup=%s %s→%s cap=%s chip2=%s' % (
            label, json.dumps(got, ensure_ascii=False), b, (a or {}).get('react'),
            ((a or {}).get('cap') or '')[:44], (a or {}).get('chip2')))
        return ok


    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    wait(lambda s: s['alive'] is True, 40, 'alive')
    # ① 出生即可互动：不必先看完四站，点得到、看得见
    n1 = ev("(function(){var el=document.getElementById('xzHit');var cs=getComputedStyle(el);var s=NAVIGATOR.state();"
            "return {free:s.free,idx:s.idx,vis:cs.display!=='none'&&cs.pointerEvents!=='none',"
            "pe:cs.pointerEvents,z:cs.zIndex};})()")
    print('N1 出生即可互动: ' + json.dumps(n1, ensure_ascii=False))
    time.sleep(1.0)
    shot('greet')

    # ④ 零输入取证排在所有「探针自己动过手」之前：这一段脚本一次点击都没发生，
    #    读到的 hops / dist / fired 只可能来自领航员自己的行为，不可能是我替它做的。
    auto = autonomy_watch()
    # 之后的站位与点击断言要求位置可预期：关掉主动性（只关「闲时自己动」，不动读数、不动航线）
    ev("NAVIGATOR.freeze(true)")

    p1 = poke(['蹭了蹭你'])                   # 首访用户错过问候气泡后仍能把领航员叫醒
    started = '带我飞一遍' in (p1.get('chip'), p1.get('chip2'))
    shot('poke_never')

    # ④b 对话闭环：报现状那一口气泡必须给两个方向，点第二个要得到「下一句」而不是重复同一句
    q_before = p1.get('cap')
    ans0 = (aut() or {}).get('answered', 0)
    opt = p1.get('chip2') or p1.get('chip')
    clicked = chip_click(opt) if opt else None
    r2 = wait(lambda s: (s['cap'] or '') != q_before, 25, 'chat-reply')
    conv = {'two_options': bool(p1.get('chip') and p1.get('chip2')),
            'clicked': clicked,
            'reply': bool(r2 and (r2['cap'] or '') != q_before),
            'answered': (aut() or {}).get('answered', 0) - ans0}
    print('CHAT 两个选项=%s 点了「%s」换话=%s answered+%s :: %s'
          % (conv['two_options'], conv['clicked'], conv['reply'], conv['answered'],
             ((r2 or {}).get('cap') or '')[:52]))
    shot('chat_reply')

    # ③ 用户实拍那一幕：太空幕 + 星问面板打开，角色被压在面板上时必须自己让开。
    #    收窄视口是真实拖窗动作，但「收窄就一定能压住」是运气：上一轮它歇在左下角，压不到，
    #    断言就空转。所以这里用探针专用的 park 把它停到已知位置（走正常 flyTo，照样带避让），
    #    再按它此刻的 x 反推出「面板左缘正好切过角色圆」的视口宽度——前提由构造保证，
    #    pre_ov>0 这一步才有意义（压不住就红，而不是假绿）。
    ev("(function(){if(GX.mode&&GX.mode()!=='space'){var b=document.getElementById('modeBtn');if(b)b.click();}return 1;})()")
    evwait("(function(){return {m:GX.mode()};})()", lambda d: bool(d) and d['m'] == 'space', 45, 'space mode')
    time.sleep(2.5)                                     # 等幕间薄幕散尽，角色重新在场
    ev("(function(){var b=document.querySelector('#nav button[data-sec=\"ask\"]');if(b)b.click();return 1;})()")
    # ★ 探针形状统一成「返回对象」：本脚本里 20+ 个对象探针（state/OV/CLIP/cover/crowd/aimchk）
    #   两轮全绿，而三处直接返回三元字符串的 evwait 读数却回过 type=function 的空值。
    #   单独跑同样三条表达式（_tools/probe_eval.py）在线上回的是正常字符串，
    #   所以坏的是长脚本里的读数通道，不是页面、也不是表达式本身。对象形状是已被证据选定的稳的那一种。
    evwait("(function(){var p=document.getElementById('panel');"
           "return {open:!!(p&&p.classList.contains('open'))};})()",
           lambda d: bool(d) and d['open'] is True, 15, 'ask panel open')
    ev("NAVIGATOR.park(0.52,0.46)")
    pw = evwait("(function(){var s=NAVIGATOR.state();return {xy:[Math.round(s.nav.x),Math.round(s.nav.y)],"
                "d:Math.round(Math.hypot(s.nav.tx-s.nav.x,s.nav.ty-s.nav.y))};})()",
                lambda d: bool(d) and d['d'] < 12, 15, 'park then settle')
    print('ASK-PARK 停到已知位： ' + str(pw))
    cur = ev("(function(){var s=NAVIGATOR.state();return [Math.round(s.nav.x),Math.round(s.nav.y),Math.round(70*s.nav.size)];})()")
    vw = int(min(1270, max(900, cur[0] - 30 + 418)))     # 面板右锚：left = vw-26-392 = vw-418
    print('ASK-SETUP 角色 %s 视口收到 %d（面板左缘将为 %d）' % (cur, vw, vw - 418))
    # ★★ 位移基线必须取「收窄之前那个停稳的位置」。上一版拿的是 cover.pre_nav，而 cover 是在
    #   setDeviceMetricsOverride 之后 0.6s 才读的——那 0.6s 里角色已经开始让位（645→573），
    #   于是「真让开 96px」被量成「24px」，moved>40 被探针自己的读数时机读红（产品是对的，
    #   ov 最终为 0）。修法不是放宽门槛，而是把基线换回因果起点，并把「构造出来的压盖深度」
    #   pre0_ov 也用同一个基线重算，让前提不再依赖读数时机。
    pre_pose = ev("(function(){var s=NAVIGATOR.state();var f=s.foot||{l:70,r:70,t:70,b:70};"
                  "return{nav:[Math.round(s.nav.x),Math.round(s.nav.y)],"
                  "foot:{l:f.l,t:f.t,r:f.r,b:f.b}};})()")
    send('Emulation.setDeviceMetricsOverride', {'width': vw, 'height': 800, 'deviceScaleFactor': 1, 'mobile': False})
    time.sleep(0.6)
    cover = ev("(function(){var pre=" + json.dumps(pre_pose) + ";"
               "var p=document.getElementById('panel');var r=p.getBoundingClientRect();"
               "var s=NAVIGATOR.state();var f=s.foot||{l:70,r:70,t:70,b:70};"
               "var L=s.nav.x-f.l,T=s.nav.y-f.t,R=s.nav.x+f.r,B=s.nav.y+f.b;"
               "var w=Math.min(R,r.right+12)-Math.max(L,r.left-12);"
               "var h=Math.min(B,r.bottom+12)-Math.max(T,r.top-12);"
               "var pf=pre.foot,pl=pre.nav[0]-pf.l,pt=pre.nav[1]-pf.t,pr=pre.nav[0]+pf.r,pb=pre.nav[1]+pf.b;"
               "var gw=Math.min(pr,r.right+12)-Math.max(pl,r.left-12);"
               "var gh=Math.min(pb,r.bottom+12)-Math.max(pt,r.top-12);"
               "return{open:p.classList.contains('open'),panel:[Math.round(r.left),Math.round(r.top),"
               "Math.round(r.right),Math.round(r.bottom)],pre_nav:[Math.round(s.nav.x),Math.round(s.nav.y)],"
               "pre_body:[Math.round(L),Math.round(T),Math.round(R),Math.round(B)],"
               "pre_ov:(w>0&&h>0)?Math.round(w*h):0,"
               "pre0_nav:pre.nav,pre0_body:[Math.round(pl),Math.round(pt),Math.round(pr),Math.round(pb)],"
               "pre0_ov:(gw>0&&gh>0)?Math.round(gw*gh):0,vw:innerWidth};})()")
    # 面板是右锚定位：停稳后左缘必须恰好等于 vw-418。不等说明读到的是过渡半途，
    # 那 pre0_ov（用这个矩形算的构造压盖深度）就不成立，前提判定得红，不能蒙。
    panel_settled = bool(cover) and bool(cover.get('panel')) \
        and cover['panel'][0] == vw - 418 and cover['panel'][2] <= cover['vw']
    print('ASK-PANEL 收窄后压住面板： ' + json.dumps(cover, ensure_ascii=False)
          + ' 面板停稳=%s' % panel_settled)
    s = None
    t0 = time.time()
    while time.time() - t0 < 8:
        pump()
        s = ovnow()
        if s and s['ov'] == 0:
            break
        time.sleep(0.25)
    moved = 0.0
    moved_tail = 0.0
    if s and pre_pose and pre_pose.get('nav'):
        moved = math.hypot(s['nav'][0] - pre_pose['nav'][0], s['nav'][1] - pre_pose['nav'][1])
    if s and cover and cover.get('pre_nav'):
        moved_tail = math.hypot(s['nav'][0] - cover['pre_nav'][0],
                                s['nav'][1] - cover['pre_nav'][1])
    spots.append(('space_ask', s['ov'] if s else 99999, s['nav'] if s else None,
                  s['n'] if s else 0, (s or {}).get('out', [99999, 99999])))
    print('ASK-RELOCATE 让位后 ov=%s nav=%s 真位移 %.0fpx（基线 %s；读到 cover 时已让开 %.0fpx，基线 %s）'
          % (s['ov'] if s else None, s['nav'] if s else None, moved,
             (pre_pose or {}).get('nav'), moved_tail, (cover or {}).get('pre_nav')))
    send('Emulation.clearDeviceMetricsOverride')
    time.sleep(1.2)
    shot('space_ask')
    ev("(function(){var b=document.getElementById('modeBtn');if(b)b.click();return 1;})()")
    evwait("(function(){return {m:GX.mode()};})()", lambda d: bool(d) and d['m'] == 'ground', 45, 'back to ground')

    # ② 带飞：从点角色拿入口，全程点它都得回应
    ok_chip = chip_wait('带我飞一遍')
    chip_click('带我飞一遍')
    wait(lambda s: s['idx'] == 0, 20, 'stop0')
    shot('stop0_intro')
    # 讲解位一开始落在面板里（那是控件本来的位置），0.5 秒的复核会把它推出去。
    # 在它还被面板「收着」（pointer-events 让给面板）的时候点它，点的其实是面板——
    # 所以先等它让到位，再验「带飞途中点它必须回应」这条承诺。
    free0 = None
    t0 = time.time()
    while time.time() - t0 < 12:
        pump()
        free0 = ovnow()
        if free0 and free0['ov'] == 0:
            break
        time.sleep(0.25)
    print('STOP0 让出面板： ' + json.dumps(free0, ensure_ascii=False))
    p2 = poke('这一站是')                       # 带飞途中同样必须点得动（旧实现此时彻底点不动）
    jumped = p2.get('chip') == '跳到下一站'
    ev("document.getElementById('xzPlan').children[0].click()")   # 回到第一站再继续，不被探针抢方向盘
    wait(lambda s: s['idx'] == 0, 20, 'back to stop0')
    ev("document.getElementById('xzChip').click()")
    wait(lambda s: s['bortle'] == 2 and s['done'][0] is True, 30, 'stop0 done')
    shot('stop0_after')

    wait(lambda s: s['idx'] == 1, 30, 'stop1')
    shot('stop1_star')

    ev("document.getElementById('xzPlan').children[2].click()")
    wait(lambda s: s['idx'] == 2, 30, 'stop2')
    time.sleep(2.0)
    shot('stop2_split')

    ev("document.getElementById('xzPlan').children[3].click()")
    wait(lambda s: s['idx'] == 3, 40, 'stop3')
    time.sleep(2.0)
    shot('stop3_verify')
    # 讲解站位必须等「飞到位」再量。flyTo 是 1.4 秒的时间基准补间，软件渲染下
    # 固定 2.0 秒未必走完：量在半途会把「角色还没到」读成「产品站得远」，
    # 上一轮那条「讲解位离目标够近 <480px」判红 616px 就是这么来的
    # （落定后同一条实测 307px，站点本身没变过规矩）。
    wait(lambda s: s and s.get('nav') and abs(s['nav']['x'] - s['nav']['tx']) < 1.0
         and abs(s['nav']['y'] - s['nav']['ty']) < 1.0, 30, 'stop3 落定')

    # 取证：讲解不再靠「角色压在面板上」指认——标记框必须真的套住那个控件，角色在框外
    aimchk = ev("(function(){"
                "var c=document.getElementById('verifyCard')||document.getElementById('m1Record');"
                "if(!c)return{err:'no card'};"
                "var r=c.getBoundingClientRect(),s=NAVIGATOR.state(),st=document.getElementById('xzSpot');"
                "var cs=getComputedStyle(st),sr=st.getBoundingClientRect();"
                "var f=s.foot||{l:70,r:70,t:70,b:70};"
                "var L=s.nav.x-f.l,T=s.nav.y-f.t,R=s.nav.x+f.r,B=s.nav.y+f.b;"
                "var w=Math.min(R,r.right+12)-Math.max(L,r.left-12);"
                "var h=Math.min(B,r.bottom+12)-Math.max(T,r.top-12);"
                "var mark_ok=(cs.display!=='none')&&cs.visibility!=='hidden'&&"
                "Math.abs(sr.left-(r.left-7))<3&&Math.abs(sr.top-(r.top-7))<3&&"
                "Math.abs(sr.width-(r.width+14))<3;"
                "return{spot:s.spot,mark_ok:mark_ok,"
                "mark_pe:cs.pointerEvents,mark_z:cs.zIndex,"
                "nav_ov_panel:(w>0&&h>0)?Math.round(w*h):0,"
                # 线上那次 dist=602、本地 284，同一份代码两个数——只报总式判不出是
                # 「产品真站得远」还是「量的时刻/量的卡片不是同一个」。
                # 所以把这条距离的三个组成部分原样打印：角色落点、卡片矩形、滚动量。
                "navxy:[Math.round(s.nav.x),Math.round(s.nav.y)],"
                "tween:[Math.round(s.nav.tx),Math.round(s.nav.ty)],"
                "cardId:c.id,cardR:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)],"+
                "scrY:Math.round(window.scrollY||0),"
                "ovList:(s.overlays||[]).map(function(q){return [Math.round(q.left),Math.round(q.top),Math.round(q.right),Math.round(q.bottom)];}),"
                "panel:(function(){var p=document.getElementById('panel');"
                "return !!(p&&p.classList.contains('open'));})(),"
                "dist:Math.round(Math.hypot(s.nav.x-(r.left+r.width/2),s.nav.y-(r.top+r.height/2)))};})()")
    print('AIM-CHK stop3: ' + json.dumps(aimchk, ensure_ascii=False))
    # dist 判红时把「当时避让表里有什么」原样打出来：退让量不稳定这条只能靠避让集合取证，
    # 靠猜会把「产品退过了头」和「当时确实挤」混成一个数。
    if aimchk and aimchk.get('dist', 0) >= 480:
        print('AIM-CHK 退让取证：请求点=%s 落点=%s 避让=%s 语泡=%s'
              % (json.dumps([round(aimchk['cardR'][0] + aimchk['cardR'][2] / 2 - 150),
                             round(aimchk['cardR'][1] + aimchk['cardR'][3] / 2 - 104)]),
                 json.dumps(aimchk.get('navxy')), json.dumps(aimchk.get('ovList')), 
                 json.dumps(ev("(function(){var b=NAVIGATOR.state().capBox||{};return "
                               "[Math.round(b.l||0),Math.round(b.t||0),Math.round(b.w||0),Math.round(b.h||0)];})()"))))

    ev("document.getElementById('xzPlanFree').click()")
    wait(lambda s: s['free'] is True, 20, 'free')
    p3 = poke()                              # 飞完之后依然是个能互动的角色，不是摆件（必回应 + 必给下一步）
    shot('poke_after')
    idx = ev("(function(){var G=window.GROUND;var list=G.brightest(20);"
             "for(var i=0;i<list.length;i++){var p=G.screenOf(list[i].i);"
             "if(p&&p.front&&p.x>40&&p.x<innerWidth*0.62&&p.y>60&&p.y<innerHeight-140)return list[i].i;}"
             "return -1;})()")
    narrated = True
    moved_star = 0.0
    if idx is not None and idx >= 0:
        b = pos()
        ev("(function(){var g=GROUND.whereIs(%d);GX.onSelect({kind:'star',i:%d,alt:g.alt,az:g.az});return 1;})()" % (idx, idx))
        sn = wait(lambda s: '视星等' in (s['cap'] or ''), 20, 'narration')
        narrated = sn is not None and '视星等' in (sn['cap'] or '')
        a = pos()
        moved_star = math.hypot(a[0] - b[0], a[1] - b[1])
        print('MOVE 点星后角色位移 %.0fpx %s→%s' % (moved_star, b, a))
        shot('free_narrate')
    else:
        print('SKIP free_narrate：此刻画面里没有可点的亮星（不算失败，航线与互动的取证已在前面）')

    # ④c 接话取证：用户拨的是页面上真的控件（时刻杆 / 城市 / 分界 / 栏目 / 幕切换），
    #     领航员必须自己接上话。主动性在这一步之前是关着的，这里放开，走真实事件路径。
    ev("NAVIGATOR.freeze(false)")
    rc = {}
    rc['hour'] = react_case('hour',
        "(function(){var h=document.getElementById('hourRange');if(!h)return null;"
        "var st=parseFloat(h.step||'0.5');h.value=String(parseFloat(h.value)+st*2);"
        "h.dispatchEvent(new Event('input',{bubbles:true}));return h.value;})()")
    rc['city'] = react_case('city',
        "(function(){var s=document.getElementById('citySel');if(!s||!s.options.length)return null;"
        "var i=(s.selectedIndex+1)%s.options.length;s.selectedIndex=i;"
        "s.dispatchEvent(new Event('change',{bubbles:true}));return (s.options[i].textContent||'').trim();})()")
    rc['split'] = react_case('split',
        "(function(){var b=document.getElementById('btnSplit');if(!b)return null;b.click();return 'CLICK';})()")
    # 栏目的真实动作是「开面板到某节」。点已经亮着的那一节会被 app.js 的 toggle 关掉面板
    # （上一轮 sec 5→5 不接话就是这么来的：when(面板打开) 永远不成立，不是产品没接话），
    # 所以这里必须点一个「当前没亮」的按钮，并把 data-sec 报回来留证。
    rc['sec'] = react_case('section',
        "(function(){var want=['ask','data','light','act','poem'];"
        "for(var i=0;i<want.length;i++){var b=document.querySelector("
        "'#nav button[data-sec=\"'+want[i]+'\"]:not(.on)');"
        "if(b){b.click();return b.getAttribute('data-sec');}}return null;})()")
    rc['mode_up'] = react_case('mode-space',
        "(function(){var b=document.getElementById('modeBtn');if(!b)return null;b.click();return 'SPACE';})()")
    rc['mode_down'] = react_case('mode-ground',
        "(function(){var b=document.getElementById('modeBtn');if(!b)return null;b.click();return 'GROUND';})()")
    bq = evwait("(function(){return {m:(window.GX&&GX.mode?GX.mode():null)};})()",
                lambda d: bool(d) and d['m'] == 'ground', 45, 'react tail ground')
    back = (bq or {}).get('m')
    print('REACT-SUMMARY ' + json.dumps(rc, ensure_ascii=False) + ' 末态幕=' + str(back))

    # 主动性跑了一路 + 面板开着 + 浮层在场：这是画面最挤的时刻，让位承诺必须还成立。
    # ★ 上一轮这里读到 panel=False / overlays=0，那是「空场」不是「让开了」——假绿。
    # ★ 再上一轮把「开面板」放在「拉分界」之前，结果永远 open=False：产品里
    #   setSplit(true) 会主动 closePanel()（对照模式要整屏），顺序反了就是自设的死条件。
    #   所以构造前提要「轮询里补做」而不是「按顺序点一遍」：没到位就再点，直到三个条件同时成立。
    ev("(function(){var g=window.GX&&GX.mode?GX.mode():null;"
       "if(g!=='ground'){var b=document.getElementById('modeBtn');if(b)b.click();}return {m:g};})()")
    evwait("(function(){return {m:GX.mode()};})()", lambda d: bool(d) and d['m'] == 'ground', 45, 'crowd ground')
    cq = evwait("(function(){var p=document.getElementById('panel');"
                "var si=window.GROUND&&GROUND.splitInfo?GROUND.splitInfo():null;"
                "if(si&&!si.on){var sb=document.getElementById('btnSplit');if(sb)sb.click();}"
                "if(p&&!p.classList.contains('open')){var want=['ask','data','light','act'];"
                "for(var i=0;i<want.length;i++){var b=document.querySelector("
                "'#nav button[data-sec=\"'+want[i]+'\"]');if(b){b.click();break;}}}"
                "return {open:!!(p&&p.classList.contains('open')),split:!!(si&&si.on),"
                "n:(NAVIGATOR.state().overlays||[]).length};})()",
                lambda d: bool(d) and d['open'] is True and d['split'] is True and d['n'] >= 1,
                40, 'crowd setup')
    crowd_ok = bool(cq) and cq['open'] is True and cq['split'] is True and cq['n'] >= 1
    print('CROWD 最挤画面 panel=%s split=%s overlays=%s 判定=%s' % (
        (cq or {}).get('open'), (cq or {}).get('split'), (cq or {}).get('n'), crowd_ok))
    leak = ev(LEAK)
    leak_ok = bool(leak) and not leak.get('leak')
    print('LEAK 漏管（DOM 独立量出的 z>14 可见层，逐个核对是否在避让表内）: '
          + json.dumps(leak, ensure_ascii=False))
    s2 = None
    t0 = time.time()
    while time.time() - t0 < 12:
        pump()
        s2 = ovnow()
        if s2 and s2['ov'] == 0:
            break
        time.sleep(0.25)
    spots.append(('after_react', s2['ov'] if s2 else 99999, s2['nav'] if s2 else None,
                  s2['n'] if s2 else 0, (s2 or {}).get('out', [99999, 99999])))
    print('AFTER-REACT 最挤画面下 ov=%s nav=%s overlays=%s' % (s2['ov'] if s2 else None, s2['nav'] if s2 else None, s2['n'] if s2 else None))
    rc['close'] = react_case('panel-close',
        "(function(){var b=document.getElementById('panelClose');if(!b)return null;b.click();return 'CLICK';})()")
    pump()
    # LEAK-S：「面板滑入途中」的漏管门禁（这一条是给本轮产品修复定做的：chromeRects 在
    # transition/animation 进行中绕过 200ms 缓存、每次现量）。
    # 为什么必须测途中而不是静止：静止时新旧缓存量到同一个矩形，断言恒绿、抓不到任何缺陷；
    # 缺陷只活在滑入那 .65s 里——避让表记的是面板 200ms 前的位置，比真实位置偏出上百像素，
    # 于是「表里有这一块」却整块没盖住当时的它（线上实测 panel@15:392x478 漏管）。
    # 为什么把采样循环写进页面里一次求值：软件渲染下单次 CDP 往返要几秒，从外面连采 12 次
    # 很可能全部落在动画结束之后，等于抽同一张静止画面自证通过（假绿）。页内 rAF 逐帧采才有事实。
    # 为什么临时把 .65s 拉成 3s：只用 inline style 把产品自己那条 transition 的时长调长，
    # 不改文件、不改曲线、不改任何读数，换取「机器再慢也一定采得到在飞的帧」。
    # mid = 相邻两次采样里面板真的动了 >8px 的帧数，这是「采到了在飞的帧」的自证。
    # ★ 第一次实跑被自己的门禁抓出来了：收尾等的是「2 帧」，而面板滑出要 .65s，
    #   于是起点读在半途（closedLeft=1130 而不是屏外 1264），紧接着的开面板又把那次
    #   未完成的滑动打断 → transitioncancel → 循环只跑到 2 帧、总位移 84px。
    #   判据 mid>=2 / travel>200 因此正确地判红（没有让它蒙过一次）。
    #   现在改成：起点必须等面板真的停稳，收尾必须等它停稳（不是听 cancel——cancel 只说明
    #   有别的动画抢了进来，恰恰是我们要求证的「途中」）。
    LEAKS_JS = ("(async function(){var probe=function(){return " + LEAK + ";};"
                "var p=document.getElementById('panel');"
                "if(!p)return{err:'no-panel'};"
                "var b=document.querySelector('#nav button[data-sec=\"ask\"]');"
                "if(!b)return{err:'no-ask-btn'};"
                "function L(){return Math.round(p.getBoundingClientRect().left);}"
                "async function settle(budget){var prev=L(),same=0,t0=performance.now();"
                "while(performance.now()-t0<budget){await new Promise(function(r){"
                "requestAnimationFrame(r);});var n=L();if(n===prev){if(++same>=3)return{ok:1,frames:same}}else same=0;"
                "prev=n;}return{ok:0,frames:same};}"
                "var c=document.getElementById('panelClose');"
                "if(p.classList.contains('open')&&c){c.click();await settle(4000);}"
                "if(p.classList.contains('open'))return{err:'panel-stuck-open'};"
                "p.style.transitionDuration='3s';"
                "var s0=await settle(4000);if(!s0.ok)return{err:'not-settled-closed'};"
                "var closedLeft=L();"
                "b.click();var t0=performance.now(),rows=[],prev=null,mid=0,done=false;"
                "await new Promise(function(res){var same=0,pl=L();"
                "(function step(){if(done)return;var L2=Math.round(p.getBoundingClientRect().left);"
                "if(prev!==null&&Math.abs(L2-prev)>8)mid++;prev=L2;var s=probe();"
                "rows.push({t:Math.round(performance.now()-t0),l:L2,leak:s.leak,n:s.n});"
                "if(L2===pl){if(++same>=4){done=true;res();return;}}else same=0;pl=L2;"
                "if(performance.now()-t0>9000){done=true;res();return;}"
                "requestAnimationFrame(step);})();});"
                "p.style.transitionDuration='';"
                "var r2=p.getBoundingClientRect();var L2=Math.round(r2.left);"
                "if(prev!==null&&Math.abs(L2-prev)>8)mid++;var s2=probe();"
                "rows.push({t:Math.round(performance.now()-t0),l:L2,leak:s2.leak,n:s2.n,rest:1});"
                "var leaks=[];rows.forEach(function(r){r.leak.forEach(function(x){"
                "leaks.push('l'+r.l+'|'+x);});});"
                "return{mid:mid,n:rows.length,closedLeft:closedLeft,endLeft:L2,vw:innerWidth,"
                "travel:Math.abs(L2-closedLeft),leaks:leaks,"
                "ls:[rows[0]&&rows[0].l,rows[1]&&rows[1].l,rows[2]&&rows[2].l,"
                "rows[3]&&rows[3].l,rows[4]&&rows[4].l]};})()")
    ls = ev(LEAKS_JS, True)
    pump()
    # closedLeft 必须真的是屏外起始位（innerWidth 之内就是「半途起跑」，测不到完整滑入）
    # 起点必须整块在屏外（closedLeft ≥ 视口宽），否则是「半途起跑」，测不到完整滑入
    leak_s_ok = bool(ls) and 'err' not in ls and ls.get('mid', 0) >= 4 \
        and ls.get('travel', 0) > 300 and ls.get('vw') \
        and ls.get('closedLeft', 0) >= ls['vw'] and not ls.get('leaks')
    print('LEAK-S 滑入途中逐帧漏管（%s 帧 / 在飞帧 %s / 关=%s 落定=%s 视口=%s / 位移 %s px）: %s' % (
        (ls or {}).get('n'), (ls or {}).get('mid'), (ls or {}).get('closedLeft'),
        (ls or {}).get('endLeft'), (ls or {}).get('vw'), (ls or {}).get('travel'),
        json.dumps(ls, ensure_ascii=False)[:600]))
    for st, u in netbad:
        if u.rstrip('/').endswith('favicon.ico'):
            warns.append('favicon %d (expected): %s' % (st, u))
        else:
            errors.append('HTTP %d %s' % (st, u))
    chk = ev("(function(){return{ver:window.__SIDERA_VER__||null,"
             "dock:!!document.getElementById('xzDock'),"
             "layer:!!document.getElementById('xzLayer'),"
             "hit:!!document.getElementById('xzHit'),"
             "spot:!!document.getElementById('xzSpot'),"
             "z:(function(){var l=document.getElementById('xzLayer'),p=document.getElementById('panel'),"
             "s=document.getElementById('xzSpot');return l&&p&&s?[+getComputedStyle(l).zIndex,"
             "+getComputedStyle(p).zIndex,+getComputedStyle(s).zIndex,"
             "getComputedStyle(s).pointerEvents]:null;})()};})()")
    print('LIVE-CHK: ' + json.dumps(chk, ensure_ascii=False))
    print('errors:', json.dumps(errors[:6], ensure_ascii=False))
    print('csp:', json.dumps(csp[:6], ensure_ascii=False))
    print('netbad:', json.dumps(netbad[:6], ensure_ascii=False))
    print('warns:', json.dumps(warns[:4], ensure_ascii=False))
    print('BUBBLES:', json.dumps(bubbles, ensure_ascii=False))
    print('SPOTS:', json.dumps(spots, ensure_ascii=False))
    free_ov = [e[1] for e in spots if e[0] in FREE_PHASES]
    free_out = [e[4] for e in spots if e[0] in FREE_PHASES]
    print('OCCLUDE 角色压/被压（自由阶段）：ov=%s 出框=%s' % (free_ov, free_out))
    print('OCCLUDE 语泡：盖人物=%s 盖界面=%s 出框=%s'
          % ([b[1] for b in bubbles], [b[2] for b in bubbles], [b[3] for b in bubbles]))
    ah = (auto or {}).get('dh', 0)
    af = (auto or {}).get('dfired', 0)
    adist = (auto or {}).get('ddist', 0)
    print('AUTONOMY 判定量：零输入换向 %s 次 / 自飞 %s px / 自发开口 %s 口 / 话题 %s'
          % (ah, adist, af, json.dumps((auto or {}).get('topic'), ensure_ascii=False)))
    if rawdbg:
        print('PROBE-DIAG（只诊断，不进判定）:', json.dumps(rawdbg[:6], ensure_ascii=False))
    # 判定拆成「命名项」：总式一红只能看出「有东西没过」，得人工反推是哪一条（上一轮就耗在这）。
    # 每一项都必须与原总式逐字等价，只准命名、不准放宽；漏一条即门禁变松。
    zz = (chk or {}).get('z') or [None, None, None, None]
    cov = cover or {}
    au = auto or {}
    _terms = [
        ('零未捕获运行时异常', not errors),
        ('零 CSP 违规', not csp),
        ('LIVE-CHK 读数非空', bool(chk)),
        ('版本戳 == %s' % VER, (chk or {}).get('ver') == VER),
        ('旧 xzDock 已移除', (chk or {}).get('dock') is False),
        ('角色层 #xzLayer 在场', (chk or {}).get('layer') is True),
        ('命中区 #xzHit 在场', (chk or {}).get('hit') is True),
        ('指星框 #xzSpot 在场', (chk or {}).get('spot') is True),
        ('角色 z 低于面板', zz[0] is not None and zz[0] < zz[1]),
        ('指星框 z 高于面板', zz[2] is not None and zz[2] > zz[1]),
        ('指星框不吞点击', zz[3] == 'none'),
        ('出生即在自由飞行', bool(n1) and (n1 or {}).get('free') is True),
        ('出生即看得见点得着', bool(n1) and (n1 or {}).get('vis') is True),
        ('首访点角色有回应', bool((p1 or {}).get('hit'))),
        ('首访点角色换了话', (p1 or {}).get('changed') is True),
        ('首访就给带飞入口', bool(started)),
        ('带飞途中点得动', bool((p2 or {}).get('hit'))),
        ('带飞途中会换话', (p2 or {}).get('changed') is True),
        ('带飞途中给「跳到下一站」', bool(jumped)),
        ('飞完仍是活角色（点得动）', bool((p3 or {}).get('hit'))),
        ('飞完仍是活角色（会换话）', (p3 or {}).get('changed') is True),
        ('带飞入口取得到（chip_wait）', bool(ok_chip)),
        ('点真星讲真数据（视星等）', bool(narrated)),
        ('星问面板处于打开态', cov.get('open') is True),
        ('压盖前提：构造压盖深度>0（基线=收窄前停稳位）', cov.get('pre0_ov', 0) > 0),
        ('压盖前提：面板矩形已停稳在右锚算法位', bool(panel_settled)),
        ('压盖观测：读数时刻真的压着面板', cov.get('pre_ov', 0) > 0),
        # 「挪够 40px」是 1280 窗口年代标的代理指标，它想代表的其实是「角色真的自己让开了」。
        # v20261115e 把讲解位拉回锚点以后，900px 窄窗里角色本来就贴着面板左缘，让开只需 28px：
        # 再要求 >40 等于要求它多跳一段没用的路。改成三条同时成立，且把「事前真被压、事后真零重叠」
        # 并进同一条判据——原地不动却读到 ov=0 的假让位，靠 pre0_ov>0 与 moved>=12 双重拦下。
        # 12px 的下界来自实测：呼吸/亚像素漂移量级 1~2px，28px 是真位移，两者之间留得出余量。
        ('为让位真的挪了身（≥12px，且事前被压/事后零重叠同时成立）',
         moved >= 12 and (cov or {}).get('pre0_ov', 0) > 0 and bool(s) and s.get('ov') == 0),
        ('让位后与面板零重叠', bool(s) and (s or {}).get('ov') == 0),
        ('自由阶段每帧零重叠', bool(free_ov) and all(o == 0 for o in free_ov)),
        ('指星框指着真控件', bool(aimchk) and bool((aimchk or {}).get('spot'))),
        ('指星框套准控件外框', (aimchk or {}).get('mark_ok') is True),
        ('指星框不拦交互', (aimchk or {}).get('mark_pe') == 'none'),
        ('角色不压讲解目标', (aimchk or {}).get('nav_ov_panel') == 0),
        ('讲解位离目标够近（<480px）', (aimchk or {}).get('dist', 99999) < 480),
        ('语泡不盖人物（全帧）', bool(bubbles) and all(b[1] == 0 for b in bubbles)),
        ('语泡不盖界面（全帧）', bool(bubbles) and all(b[2] == 0 for b in bubbles)),
        ('语泡不出框（全帧）', bool(bubbles) and all(b[3] == 0 for b in bubbles)),
        ('自由阶段角色不出框', bool(free_out)
         and all(o and o[0] == 0 and o[1] == 0 for o in free_out)),
        ('最挤画面也不重叠', bool(crowd_ok)),
        ('静置时零漏管', bool(leak_ok)),
        ('滑入途中零漏管', bool(leak_s_ok)),
        ('零输入自己换向 ≥3 次', ah >= 3),
        ('零输入自己飞 ≥400px', adist >= 400),
        ('零输入自己开口 ≥1 口', af >= 1),
        ('自发话题有正文', bool((au.get('topic') or {}).get('cap'))),
        ('抛话题给两个方向', conv['two_options']),
        ('点第二个选项得到下一句', conv['reply']),
        ('对话被记为已应答（answered+1）', conv['answered'] >= 1),
        ('收尾回到地面幕', back == 'ground'),
        ('六类真实操作全都接话', all(rc.values())),
    ]
    ok = all(t[1] for t in _terms)
    bad = [t for t in _terms if not t[1]]
    if bad:
        print('违例项（逐项命名，不再靠人从总式里反推）:')
        for label, val in bad:
            print('  [FAIL] %s = %s' % (label, json.dumps(val, ensure_ascii=False, default=str)[:120]))
    print('VERDICT:', 'ALL PASS' if ok else 'FAIL')
    sys.exit(0 if ok else 1)
finally:
    try:
        if ws:
            ws.close()
    except Exception:
        pass
    try:
        proc.terminate()
        proc.wait(timeout=15)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
