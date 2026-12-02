r"""
蓝圈取证（像素级）。用户报「蓝色圆圈指的位置也不对」，这一支把它变成可判定的数：

  R3 圈必须成环——以 GROUND.screenOf(beam) 为圆心的环带上，八个扇区都得有蓝像素；
     只糊住一两个扇区的那是星仔拖尾，不是圈。
  R4 同一套检测器打在一个空白偏移点上必须报「没有圈」——证明它不是自己瞎报。
  R6 切到宇宙幕：地面相机不画了，圈必须消失。
  R7 整夜扫时刻：圈只允许「钉在这颗星身上」或「根本不存在」两种状态，
     第三种「投在空处」——就是用户截图里那件事。
  R9 内核一旦判「这颗不画了」，圈必须应声消失（这条用故障注入验，不靠运气等一颗星落下）。

为什么不看截图：#xzLayer 本身就是 2D 画布，圈就画在上面，getImageData 直接读得到，
比对着 PNG 目测准得多，也能在探针里断言。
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
PORT = 9000 + (os.getpid() % 60)
profile = tempfile.mkdtemp(prefix='qcring')

results = []


def chk(name, ok, detail=''):
    results.append(('PASS' if ok else 'FAIL', name, detail))
    print(('PASS ' if ok else 'FAIL ') + name + (' :: ' + str(detail)[:300] if detail else ''), flush=True)


# 以 pt 为圆心的环带（4~36 CSS px）里，圈用色 rgba(169,200,255,*) 的像素按八个扇区计数。
# full=1 表示这个环带完整落在画布里（否则离边缘太近，扇区数会因为被裁掉而失真）；
# 投影点整个跑出画面时返回 off=1，此时「画面上没有圈」是必然的，不能拿来当证据。
SIG = ("(function(pt){var cv=document.getElementById('xzLayer');if(!cv)return{nocanvas:1};"
       "var c=cv.getContext('2d');if(!c)return{noctx:1};"
       "var dpr=cv.width/(cv.clientWidth||innerWidth||1);"
       "var R=Math.ceil(40*dpr),cx=Math.round(pt[0]*dpr),cy=Math.round(pt[1]*dpr);"
       "var x0=Math.max(0,cx-R),y0=Math.max(0,cy-R),x1=Math.min(cv.width,cx+R),y1=Math.min(cv.height,cy+R);"
       "var full=(cx-R>=0&&cy-R>=0&&cx+R<=cv.width&&cy+R<=cv.height)?1:0;"
       "if(x1<=x0||y1<=y0)return{blue:0,sectors:0,full:0,off:1,px:[Math.round(pt[0]),Math.round(pt[1])]};  "
       "var im=c.getImageData(x0,y0,x1-x0,y1-y0),dd=im.data,ww=im.width;"
       "var hist=[0,0,0,0,0,0,0,0],n=0;"
       "for(var y=0;y<im.height;y++)for(var x=0;x<ww;x++){var o=(y*ww+x)*4;"
       "if(dd[o+3]<40)continue;var r=dd[o],g=dd[o+1],b=dd[o+2];"
       "if(!(b>150&&b-r>25&&b-g>15))continue;"
       "var ax=x-(cx-x0),ay=y-(cy-y0),rad=Math.hypot(ax,ay);"
       "if(rad<4*dpr||rad>36*dpr)continue;"
       "n++;var a=(Math.atan2(ay,ax)+Math.PI*2)%(Math.PI*2);"
       "hist[Math.min(7,Math.floor(a/(Math.PI/4)))]++;}"
       "var hits=0;for(var k=0;k<8;k++)if(hist[k]>0)hits++;"
       "return{px:[Math.round(pt[0]),Math.round(pt[1])],blue:n,sectors:hits,hist:hist,full:full,"
       "buf:[cv.width,cv.height],dpr:+dpr.toFixed(2)};})")

# 一次读完「该不该有圈」的全部依据：内核可见性 + 当前幕 + 投影点环带像素 + 空白对照
MEAS = ("(function(){var st=NAVIGATOR.state(),i=st.beam;if(i<0)return{nobeam:1};"
        "var p=GROUND.screenOf(i),w=GROUND.whereIs(i);if(!p)return{noscreen:1};"
        "var SIG=%s;"
        "var at=SIG([p.x,p.y]);"
        "var cx=Math.min(innerWidth-60,Math.max(60,p.x+260)),cy=Math.min(innerHeight-60,Math.max(60,p.y+150));"
        "var ctl=SIG([cx,cy]);"
        "return{i:i,mode:GX.mode(),alt:w?Math.round(w.alt):null,vis:!!(w&&w.visible),"
        "front:p.front,at:at,ctl:ctl};})()" % SIG)

SET_HOUR = ("(function(){var s=document.getElementById('hourRange');if(!s)return null;"
            "s.value='%s';s.dispatchEvent(new Event('input'));return GROUND.state().hours;})()")
SET_CITY = ("(function(){var s=document.getElementById('citySel');if(!s)return null;"
            "s.value='%s';s.dispatchEvent(new Event('change'));return GROUND.state().lat;})()")

CLICK = ("(function(){var b=document.querySelectorAll('#xzDir .btns button')[3];"
         "if(!b)return{no_btn:1};b.click();return 1;})()")

# 故障注入：把内核「这颗星此刻画不画」的口径强制拧成「不画」，再恢复。
INJ_ON = ("(function(){var G=GROUND;if(!window.__ORIG_WI)window.__ORIG_WI=G.whereIs;"
          "var o=window.__ORIG_WI;G.whereIs=function(i){var w=o.call(G,i);if(!w)return null;"
          "var c={};for(var k in w)c[k]=w[k];c.visible=false;c.mEff=99;return c;};"
          "return G.whereIs(NAVIGATOR.state().beam).visible;})()")
INJ_OFF = ("(function(){if(!window.__ORIG_WI)return 0;"
           "GROUND.whereIs=window.__ORIG_WI;delete window.__ORIG_WI;return 1;})()")

RING_WANT = lambda at: at.get('sectors', 0) >= 7 and at.get('blue', 0) >= 30
RING_NONE = lambda at: at.get('blue', 99) <= 8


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
        outer = r.get('result') or {}      # RemoteObject 与异常都在 CDP result 里面一层
        ed = r.get('exceptionDetails') or (outer.get('exceptionDetails') if isinstance(outer, dict) else None)
        if ed:
            return {'__evalerr__': str(ed)[:200]}
        return outer.get('value') if isinstance(outer, dict) else None

    def state():
        return ev('NAVIGATOR.state()') or {}

    def set_bortle(v):
        return ev("(function(){var s=document.getElementById('bortle');if(!s)return null;"
                  "s.value='%d';s.dispatchEvent(new Event('input'));return GX.getBortle();})()" % v)

    def wait_mode(want, timeout=40):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if ev("GX.mode()") == want:
                return True
            time.sleep(0.5)
        return False

    def ring_at_beam():
        mm = ev(MEAS)
        return mm, ((mm or {}).get('at') or {})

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

    ev('NAVIGATOR.freeze(true)')          # 主动性关掉：只剩「圈该不该在」这一个变量
    if ev("GX.mode()") != 'ground':
        ev("document.getElementById('modeBtn').click()")
        wait_mode('ground')
    set_bortle(5)
    ev(SET_CITY % '北京')
    ev(SET_HOUR % 22)
    time.sleep(1.0)

    # 召唤导演台 → 用真的「讲一颗星」按钮起圈（不走内部函数，验的就是用户点的那条路）。
    # 按键是外部事件，可能没送达：先确认面板真的开了、按钮真的在，再谈点不点得动。
    KWS = {'key': 'D', 'code': 'KeyD', 'windowsVirtualKeyCode': 68,
           'nativeVirtualKeyCode': 68, 'modifiers': 9}
    DIR_ON = ("(function(){var d=document.getElementById('xzDir');"
              "return !!(d&&d.classList.contains('on'));})()")
    BTN = ("(function(){var b=document.querySelectorAll('#xzDir .btns button')[3];"
           "return !!(b&&/讲一颗星/.test(b.textContent));})()")
    opened = (False, False)
    for _ in range(5):
        send('Input.dispatchKeyEvent', dict(KWS, type='keyDown'))
        send('Input.dispatchKeyEvent', dict(KWS, type='keyUp'))
        time.sleep(0.8)
        opened = (ev(DIR_ON), ev(BTN))
        if opened == (True, True):
            break
    chk('R0 隐秘控制台召得出来、按钮认得出来', opened == (True, True), opened)
    if opened != (True, True):
        ws.close()
        return 5

    beam, t0 = -1, time.time()
    while time.time() - t0 < 60:
        ev(CLICK)
        for _ in range(6):
            time.sleep(0.4)
            b = state().get('beam', -1)
            if isinstance(b, int) and b >= 0:
                beam = b
                break
        if beam >= 0:
            break
    chk('R1 真实按钮把星圈起来了（beam>=0）', beam >= 0, {'beam': beam, 'mode': ev("GX.mode()")})
    if beam < 0:
        ws.close()
        return 5

    ev("NAVIGATOR.park(0.5,0.80)")        # 星仔挪开：别用它的拖尾污染环带
    time.sleep(2.5)
    m, at = ring_at_beam()
    ctl = (m or {}).get('ctl') or {}
    chk('R2 读数正常（无 eval 异常、拿到投影点）',
        bool(m) and not m.get('__evalerr__') and bool(at.get('px')), m)
    chk('R3 圈确实成环：八扇区都有像素且量够', RING_WANT(at) and at.get('full') == 1, at)
    chk('R4 空白对照点检不出圈（检测器不自欺）', ctl.get('sectors', 9) <= 2, ctl)
    chk('R5 起圈时这颗星按内核口径确实可见（否则 R3 说明不了问题）',
        (m or {}).get('vis') is True and (m or {}).get('mode') == 'ground',
        {'vis': (m or {}).get('vis'), 'alt': (m or {}).get('alt')})

    # ---------- 三种「这颗星其实没被画出来」的真实情形 ----------
    ev("document.getElementById('modeBtn').click()")
    if wait_mode('space'):
        time.sleep(1.6)
        ms, ats = ring_at_beam()
        chk('R6 切到宇宙幕后圈消失（地面投影在那儿没有意义）',
            bool(ms) and ms.get('i') is not None and RING_NONE(ats),
            {'beam': (ms or {}).get('i'), 'at': ats})
    ev("document.getElementById('modeBtn').click()")
    wait_mode('ground')
    time.sleep(1.6)

    # 整夜扫时刻：圈只允许「钉在星上」或「不存在」，不许指着空处。
    # 北京北纬 39.9°，五车二（赤纬 +46°）是拱极星整夜不落，所以这一支主要验「钉没钉住」；
    # 「不可见」那一支真实操作里抽不到样本，交给 R9 用故障注入逼出来。
    viol, seen_vis, seen_gone, off = [], 0, 0, 0
    for hh in [18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29]:
        ev(SET_HOUR % hh)
        time.sleep(0.9)
        mm, a2 = ring_at_beam()
        if not mm or mm.get('__evalerr__') or mm.get('i') is None:
            viol.append({'h': hh, 'bad': mm})
            continue
        if not a2.get('full'):
            off += 1
        elif mm.get('vis'):
            seen_vis += 1
            if not RING_WANT(a2):
                viol.append({'h': hh, 'want': 'ring', 'alt': mm.get('alt'), 'at': a2})
        else:
            seen_gone += 1
            if not RING_NONE(a2):
                viol.append({'h': hh, 'want': 'none', 'alt': mm.get('alt'), 'at': a2})
    chk('R7 整夜逐时刻：圈只允许「钉在星上」或「不存在」，不许指着空处',
        not viol and seen_vis >= 3,
        {'viol': viol[:3], '钉住采样': seen_vis, '不可见采样': seen_gone, '出画采样': off})

    # 回到「这颗星本来就在天上」的那组条件：北京 / 22:00 / Bortle 5，全部走真控件
    ev(SET_CITY % '北京')
    ev(SET_HOUR % 22)
    set_bortle(5)
    t0 = time.time()
    while time.time() - t0 < 24 and not (ev(MEAS) or {}).get('vis'):
        time.sleep(1.2)          # 等属性，不等墙钟
    m8, at8 = ring_at_beam()
    chk('R8 星回到天上圈又回来（可逆，不是一次性藏掉）',
        bool(m8) and m8.get('vis') is True and RING_WANT(at8) and at8.get('full') == 1,
        {'vis': (m8 or {}).get('vis'), 'at': at8})

    # R9 故障注入：内核一判「这颗不画了」，圈必须立刻消失。
    # 必须在 R8 确认「圈此刻确实在」之后才注入——否则圈本来就因为出画不在，那条断言就成了假绿。
    inj = ev(INJ_ON)
    time.sleep(1.2)
    m9, at9 = ring_at_beam()
    ev(INJ_OFF)
    time.sleep(1.4)
    m10, at10 = ring_at_beam()
    chk('R9 内核判「这颗不画了」的当帧，圈必须消失（故障注入，不靠运气等星落）',
        inj is False and bool(m9) and RING_NONE(at9) and (m9 or {}).get('vis') is False,
        {'injected_vis': inj, 'at': at9})
    chk('R10 注入撤掉后圈自己回来了（是判定在起作用，不是把圈永久关掉了）',
        bool(m10) and m10.get('vis') is True and RING_WANT(at10), {'vis': (m10 or {}).get('vis'), 'at': at10})

    bad = [r for r in results if r[0] == 'FAIL']
    print('VERDICT: %s (%d)' % ('FAIL' if bad else 'ALL PASS', len(bad)), flush=True)
    ws.close()
    return 0 if not bad else 1


try:
    sys.exit(run())
finally:
    try:
        proc.terminate()      # type: ignore[name-defined]
    except Exception:
        pass
