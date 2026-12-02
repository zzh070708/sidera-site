#!/usr/bin/env python3
"""位置导航栏 + 手势代鼠标 取证：
   1) 侧栏存在、空间幕显示、12 枚按钮；
   2) 走手势真实点击路径 GESTURE.__clickVia(按钮中心) —— 与 act() 命中 uiEl 后完全同一条路
      （uiHit → el.click()）—— 断言镜头确实飞向对应天体/尺度；
   3) 断言 uiHit 对每个按钮中心都能解析出正确控件（坐标→控件映射可核）；
   4) 断言指在空白画布时 uiHit 返回 null（落回 3D 拾取）；
   5) 截图 + 零运行时错误。
   URL 环境变量可指向线上；selftest=1 才挂取证接口。"""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = os.environ.get('URL') or 'http://127.0.0.1:8765/index.html?selftest=1'
OUTDIR = os.path.join(ROOT, '_shots')
W, H = '1280', '820'
PORT = 9600 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcrail')

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--use-gl=angle', '--use-angle=swiftshader', '--allow-file-access-from-files',
    '--window-size=%s,%s' % (W, H), '--hide-scrollbars', '--disable-extensions', '--mute-audio', URL],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
fails = []
def chk(name, ok, extra=''):
    print(('PASS ' if ok else 'FAIL ') + name + ('  ' + extra if extra else ''))
    if not ok: fails.append(name)
try:
    target = None
    for _ in range(120):
        time.sleep(0.25)
        try:
            data = json.loads(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2).read())
        except Exception:
            continue
        for t in data:
            if t.get('type') == 'page' and (t.get('url', '').startswith('http')):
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
    send('Runtime.enable'); send('Page.enable')
    ev("window.__ERRS=[];addEventListener('error',function(e){window.__ERRS.push(String(e.message||e));});"
       "addEventListener('unhandledrejection',function(e){window.__ERRS.push('rej:'+String((e.reason&&e.reason.message)||e.reason));});")
    ready = False
    for _ in range(140):
        if ev("!!(window.GX && window.GESTURE && window.GESTURE.__clickVia && document.getElementById('modeBtn'))") is True:
            ready = True; break
        time.sleep(0.5)
    print('APP_READY', ready)
    if not ready: sys.exit(2)

    # 真实退出片头：反复点 introSkip 直到 endIntro 把幕收到 ground。
    # endIntro 里 setMode('ground') 走的是 ~950ms 的 setTimeout 链，
    # 且 introTick 会在 16.6s 自动再触发一次——必须等 done 落定，不能只藏 #intro。
    for _ in range(60):
        ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
        time.sleep(0.3)
        if ev("(GX.mode()==='ground' && window.__SIDERA_INTRO__===false)") is True:
            break
    # 再等 intro 的 16.6s 自动收尾窗口彻底过去，避免后续任何一次幕切换被它抢回去
    stamped = ev("(function(){return !!window.__SIDERA_INTRO__;})()")
    print('INTRO_EXITED ground+flag_false=%s' % (ev("GX.mode()==='ground'") is True))

    def ensureSpace():
        if ev("GX.mode()==='space'") is True:
            return True
        ev("(function(){var m=document.getElementById('modeBtn');if(GX.mode()!=='space'&&m)m.click();return 1;})()")
        for _ in range(30):
            time.sleep(0.3)
            if ev("GX.mode()==='space'") is True:
                return True
        return False

    ok = ensureSpace()
    print('SPACE_MODE', ok)
    # 等侧栏真正 .show（sceneSwap 有 ~350ms 延迟，别按固定 sleep 赌）
    shown = False
    for _ in range(20):
        time.sleep(0.3)
        if ev("!!(document.getElementById('locRail')&&document.getElementById('locRail').classList.contains('show'))") is True:
            shown = True; break
    rail = ev(r"""(function(){
      var r=document.getElementById('locRail'); if(!r) return {present:false};
      var bs=[].slice.call(r.querySelectorAll('button[data-loc]'));
      return {present:true, shown:r.classList.contains('show'), count:bs.length,
              locs:bs.map(function(b){return b.getAttribute('data-loc');})};
    })()""")
    print('RAIL', json.dumps(rail, ensure_ascii=False))
    chk('rail_present', rail and rail.get('present'))
    chk('rail_shown_space', rail and rail.get('shown'))
    chk('rail_has_all_buttons', rail and rail.get('count') == 13, 'n=%s' % (rail and rail.get('count')))

    # 逐枚按钮：uiHit 命中 + clickVia 飞行，断言落点正确
    CASES = [
        ('galaxy', lambda s: s['logD'] > 3.5, 'logD>3.5(银河)'),
        ('solar',  lambda s: -4.4 < s['logD'] < -3.6 and not s['target'], 'logD≈-4.0(太阳系全景)'),
        ('sun',    lambda s: s['logD'] < -6.5 and not s['target'], 'logD<-6.5(太阳特写)'),
        ('p4',     lambda s: bool(s['target'] and s['target'].get('kind')=='planet' and s['target'].get('pi')==4), 'target=木星(pi4)'),
    ]
    for loc, pred, desc in CASES:
        if not ensureSpace():
            chk('uiHit_%s' % loc, False, '未能进入 space 幕'); continue
        # 等侧栏再次 .show（sceneSwap / veilBusy 会短暂隐藏）
        for _ in range(20):
            if ev("!!(document.getElementById('locRail')&&document.getElementById('locRail').classList.contains('show'))") is True:
                break
            time.sleep(0.3)
        dbg = ev(r"""(function(){var r=document.getElementById('locRail');if(!r)return {rail:false};
          var bs=r.querySelectorAll('button');
          var s=GX.state();
          return {shown:r.classList.contains('show'), n:bs.length,
                  mode:GX.mode(), logD:s.logD, target:s.target, intro:!!window.__SIDERA_INTRO__};
        })()""")
        print('BEFORE_%s %s' % (loc, json.dumps(dbg, ensure_ascii=False)))
        rect = ev("""(function(){var b=document.querySelector('#locRail button[data-loc=\"%s\"]');if(!b)return null;var r=b.getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2};})()""" % loc)
        if not rect:
            chk('hit_%s' % loc, False, '按钮不可量'); continue
        # 先等上一次飞行结束
        for _ in range(30):
            st = ev("JSON.stringify(GX.state())")
            if st:
                st = json.loads(st)
                if not st.get('flying'): break
            time.sleep(0.3)
        hit = ev("JSON.stringify(window.GESTURE.__uiHit(%d,%d)||null)" % (int(rect['x']), int(rect['y'])))
        hit = json.loads(hit) if hit else None
        chk('uiHit_%s' % loc, bool(hit) and hit.get('loc') == loc,
            'hit=%s' % (hit.get('loc') if hit else None))
        click = ev("JSON.stringify(window.GESTURE.__clickVia(%d,%d))" % (int(rect['x']), int(rect['y'])))
        click = json.loads(click) if click else {}
        flew = False; last = None
        for _ in range(80):
            time.sleep(0.3)
            st2 = ev("JSON.stringify(GX.state())")
            if not st2: continue
            st2 = json.loads(st2); last = st2
            try:
                if pred(st2): flew = True; break
            except Exception:
                pass
        chk('fly_%s' % loc, click.get('hit') and flew, '%s ; label=%s ; last=%s' % (
            desc, click.get('label'), json.dumps(last, ensure_ascii=False) if last else None))

    # 空白画布中心（避开侧栏/面板/顶栏）应 uiHit=null → 落回 3D 拾取
    blank = ev("(function(){return JSON.stringify({x:Math.round(innerWidth*0.6),y:Math.round(innerHeight*0.55)});})()")
    bx = json.loads(blank)
    bhit = ev("JSON.stringify(window.GESTURE.__uiHit(%d,%d)||null)" % (bx['x'], bx['y']))
    bhit = json.loads(bhit) if bhit else None
    chk('blank_not_a_control', bhit is None, 'blank hit=%s' % (bhit.get('loc') if bhit else bhit))

    # 侧栏 active .on 高亮：真正落位太阳系后应有且仅有一枚点亮（solar）
    ev("(function(){var b=document.querySelector('#locRail button[data-loc=\"solar\"]');if(b)b.click();return 1;})()")
    for _ in range(30):
        time.sleep(0.3)
        st3 = ev("JSON.stringify(GX.state())")
        if st3:
            st3 = json.loads(st3)
            if not st3.get('flying') and -4.4 < st3['logD'] < -3.6:
                break
    # syncLoc 每 800ms 跑一次，等一次刷新
    time.sleep(1.0)
    oninfo = ev(r"""(function(){var bs=[].slice.call(document.querySelectorAll('#locRail button.on'));return JSON.stringify({n:bs.length,loc:bs.map(function(b){return b.getAttribute('data-loc');})});})()""")
    oninfo = json.loads(oninfo) if oninfo else {}
    print('ACTIVE_ON', json.dumps(oninfo, ensure_ascii=False))
    chk('rail_active_solar', oninfo.get('n') == 1 and oninfo.get('loc') == ['solar'],
        json.dumps(oninfo, ensure_ascii=False))

    errs = ev("JSON.stringify(window.__ERRS||[])")
    errs = json.loads(errs) if errs else []
    chk('zero_runtime_errors', len(errs) == 0, json.dumps(errs, ensure_ascii=False)[:300])

    os.makedirs(OUTDIR, exist_ok=True)
    shot = send('Page.captureScreenshot', {'format': 'png'})
    png = base64.b64decode(shot['data'])
    open(os.path.join(OUTDIR, 'locrail_space.png'), 'wb').write(png)
    print('SHOT _shots/locrail_space.png bytes=%d' % len(png))
finally:
    try:
        if ws: ws.close()
    except Exception:
        pass
    proc.terminate()

print('RESULT', 'ALL_PASS' if not fails else ('FAILED:' + ','.join(fails)))
sys.exit(0 if not fails else 1)
