#!/usr/bin/env python3
"""领航员概念预览取证：真浏览器驱动整条航线 + 让路 + 指哪讲哪 + 证伪两分支。
任何断言失败或运行时异常即 exit 1。截图存 _shots/nav_*.png 供目检。"""
import base64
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
PAGE = os.environ.get('NAV_URL') or ('file:///' + os.path.join(ROOT, '_preview', 'navigator.html').replace('\\', '/'))
SHOTS = os.path.join(ROOT, '_shots')
os.makedirs(SHOTS, exist_ok=True)
PORT = 9600 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcnav')

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
try:
    target = None
    for _ in range(60):
        try:
            lst = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2))
            target = next((t for t in lst if t.get('type') == 'page' and 'navigator' in t.get('url', '')), None)
            if target: break
        except Exception: pass
        time.sleep(0.5)
    if not target: raise SystemExit('FAIL no page target')
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=30)
    mid = [0]
    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == mid[0]: return m
    def ev(expr, await_p=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': await_p})
        return r.get('result', {}).get('result', {}).get('value')
    send('Runtime.enable'); send('Log.enable'); send('Page.enable')
    errors = []
    ws.settimeout(0.2)
    def pump():
        try:
            while True:
                m = json.loads(ws.recv())
                if m.get('method') == 'Runtime.exceptionThrown':
                    errors.append('EXC ' + json.dumps(m['params'])[:300])
                elif m.get('method') == 'Log.entryAdded' and m['params']['entry'].get('level') == 'error':
                    errors.append('LOG ' + m['params']['entry'].get('text', '')[:200])
        except Exception: pass
    ws.settimeout(30)

    fails = []
    def check(name, ok, extra=''):
        print(('PASS ' if ok else 'FAIL ') + name + (' ' + str(extra) if extra else ''))
        if not ok: fails.append(name)
    def shot(name):
        pump()
        # 抓帧窗口长达数秒，12s 字幕保持期会在窗口内走完 → 取证前钉住字幕（同 perch 的 999）。
        ev('__NAV__.pinCap();')
        # 软件渲染下截图可能混合不同时刻的合成层：以 DOM 状态为准核对导演台/航线 chips 自洽。
        u = ev('(function(){var s=__NAV__.stop();var bs=document.getElementById("plan").children;var ch=[];'
               'for(var i=0;i<bs.length;i++)ch.push(bs[i].className);'
               'return {free:s.free,idx:s.idx,done:s.done,on:document.getElementById("dFree").classList.contains("on"),ch:ch};})()')
        ok = u['free'] == u['on'] and all(
            ('cur' in c) == (i == u['idx'] and not u['free']) and ('done' in c) == bool(u['done'][i])
            for i, c in enumerate(u['ch']))
        check(name + '-uisync', ok, u)
        # 软件渲染下 Page.captureScreenshot 可能取到过渡提交前的旧帧：
        # 先在页内等两帧 rAF，强制合成器提交字幕 opacity 与画布重绘，再抓帧。
        ev('(async function(){await new Promise(function(res){requestAnimationFrame(function(){requestAnimationFrame(res);});});return 1;})()', True)
        r = send('Page.captureScreenshot', {'format': 'png'})
        with open(os.path.join(SHOTS, 'nav_%s.png' % name), 'wb') as f:
            f.write(base64.b64decode(r['result']['data']))
        # 抓帧窗口内若有 say（如末站 6.5s 推进后的收束旁白）会被钉住挡掉，
        # 保证取证帧保留本分支自己的字幕；窗口结束后解除，恢复正常字幕流。
        ev('__NAV__.unpinCap();')
    def sleep(s):
        t0 = time.time()
        while time.time() - t0 < s:
            pump(); time.sleep(0.15)

    # 等就绪
    ready = False
    for _ in range(60):
        if ev('!!window.__NAV__'): ready = True; break
        sleep(0.5)
    check('app-ready', ready)
    if not ready: raise SystemExit('FAIL not ready')
    sleep(1.5)

    check('no-runtime-err-early', ev('__NAV__.err()') is None, ev('__NAV__.err()'))
    geo = ev('(function(){var c=document.getElementById("navLayer");return {w:c.width,dpr:Math.min(devicePixelRatio||1,1.5),iw:innerWidth,ih:innerHeight,pe:getComputedStyle(c).pointerEvents};})()')
    check('full-viewport-layer', abs(geo['w'] - geo['iw'] * geo['dpr']) < 2 and geo['pe'] == 'none', geo)
    hit = ev('(function(){var e=document.elementFromPoint(innerWidth*0.5,innerHeight*0.4);return e?e.id:null;})()')
    check('click-through-to-scene', hit == 'scene', hit)

    p0 = ev('__NAV__.pos()')
    ev('__NAV__.enterStop(1)'); sleep(0.7)
    p1 = ev('__NAV__.pos()')
    check('free-flight-moves', abs(p0['x'] - p1['x']) + abs(p0['y'] - p1['y']) > 8, (p0, p1))
    # 原子求值：进站与读字幕同帧完成，避免慢 CDP 往返期间字幕 12s 自动收掉造成假阴性
    r0 = ev('(function(){__NAV__.enterStop(0);return {st:__NAV__.stop(),cap:__NAV__.cap()};})()')
    st, cap = r0['st'], r0['cap']
    check('stop0-entered', st['idx'] == 0 and cap['on'] and '领航员' in cap['text'], cap)
    check('stop0-chip', cap['chip'] == '帮我拖到 2', cap['chip'])
    sp = ev('(async function(){await new Promise(function(res){requestAnimationFrame(function(){requestAnimationFrame(res);});});'
            'var r=document.getElementById("bortle").getBoundingClientRect();'
            'var c=document.getElementById("navLayer");var x=c.getContext("2d");'
            'var d=window.devicePixelRatio||1;var im=x.getImageData(Math.round((r.left-10)*d),Math.round((r.top-10)*d),'
            'Math.round((r.width+20)*d),Math.round((r.height+20)*d)).data;var n=0;'
            'for(var i=0;i<im.length;i+=4){if(im[i]>170&&im[i+1]>120&&im[i+2]<140&&im[i+3]>40)n++;}return n;})()', True)
    check('stop0-spot-visible', bool(sp) and sp > 0, sp)
    sleep(0.4)
    shot('stop0')

    ev('document.getElementById("capChip").click()'); sleep(3.2)
    st = ev('__NAV__.stop()'); cnt = ev('__NAV__.counts()')
    check('stop0-demo-completes', st['done'][0] and cnt['bortle'] == 2, (st, cnt))
    sleep(1.8)
    st = ev('__NAV__.stop()'); cap = ev('__NAV__.cap()'); br = ev('__NAV__.brightest()')
    check('stop1-brightest-capella', st['idx'] == 1 and br and br['zh'] == '五车二', (st, br))
    check('stop1-narration', '五车二' in cap['text'] and '方位' in cap['text'], cap['text'])
    # 光束/圈环必须真的留在导航层上（曾被 renderNav 的 clearRect 抹掉）：采样星点周围青色像素
    beam = ev('(function(){var c=document.getElementById("navLayer");var x=c.getContext("2d");var d=Math.min(devicePixelRatio||1,1.5);'
              'var b=__NAV__.brightest();var px=Math.round(b.x*d),py=Math.round(b.y*d),r=Math.round(14*d);'
              'var im=x.getImageData(px-r,py-r,2*r,2*r).data;var n=0;'
              'for(var i=0;i<im.length;i+=4){if(im[i+2]>180&&im[i+1]>140&&im[i]<160&&im[i+3]>40)n++;}'
              'return n;})()')
    check('stop1-beam-visible', bool(beam) and beam > 0, beam)
    shot('stop1')
    ev('document.getElementById("capChip").click()'); sleep(2.0)
    st = ev('__NAV__.stop()')
    check('stop1-mark-advances', st['done'][1] and st['idx'] == 2, st)
    gripOn = ev('document.getElementById("grip").classList.contains("on")')
    check('stop2-split-on', gripOn)
    sleep(1.8)
    cnt = ev('__NAV__.counts()')
    check('stop2-city-restored', cnt['bortle'] == 8, cnt)
    ct = ev('(function(){var c=document.getElementById("scene");var x=c.getContext("2d");var d=window.devicePixelRatio||1;'
            'function px(X,Y){var im=x.getImageData(Math.round(X*d),Math.round(Y*d),1,1).data;return [im[0],im[1],im[2]];}'
            'return {L:px(200,400),R:px(1050,400)};})()')
    check('stop2-contrast-visible', ct['R'][0] > ct['L'][0] + 15, ct)
    shot('stop2')
    ev('document.getElementById("capChip").click()'); sleep(2.0)
    st = ev('__NAV__.stop()'); cap = ev('__NAV__.cap()')
    check('stop3-prediction', st['idx'] == 3 and '预测' in cap['text'], cap['text'])
    shot('stop3')
    # 点核对与钉字幕同帧完成：runVerify 同步写入本分支字幕后立刻钉住，
    # 否则软件 GL 下 CDP 往返（每程可达数秒）会耗尽 6.5s 阅读窗，
    # finishTour 的收束旁白会在 shot 钉住之前覆盖字幕。
    ev('document.getElementById("capChip").click();__NAV__.pinCap();'); sleep(1.2)
    vd = ev('(function(){var e=document.getElementById("verdict");return {t:e.textContent,c:e.className};})()')
    check('verdict-confirm', vd['c'] == 'ok' and '扛住' in vd['t'], vd)
    vc = ev('__NAV__.cap()')
    check('verify-caption', '吻合' in vc['text'], vc['text'])
    shot('verify')
    sleep(5.5)
    st = ev('__NAV__.stop()')
    check('tour-finish-free', st['free'] and st['done'][3], st)

    # 指哪讲哪：点五车二
    br = ev('__NAV__.brightest()')
    ev('document.getElementById("scene").dispatchEvent(new PointerEvent("pointerdown",{clientX:%f,clientY:%f,bubbles:true}))' % (br['x'], br['y']))
    sleep(1.0)
    cap = ev('__NAV__.cap()')
    check('point-narrates', '五车二' in cap['text'] and '光年' in cap['text'], cap['text'])
    shot('free')

    # 让路：按住滑杆，领航员必须移开
    before = ev('__NAV__.pos()')
    ev('document.getElementById("bortle").dispatchEvent(new PointerEvent("pointerdown",{bubbles:true}))')
    sleep(1.0)
    during = ev('__NAV__.pos()')
    ev('document.getElementById("bortle").dispatchEvent(new PointerEvent("pointerup",{bubbles:true}))')
    check('yields-on-drag', abs(during['tx'] - before['tx']) > 40 or abs(during['ty'] - before['ty']) > 40, (before, during))

    # 休息 / 继续
    ev('document.getElementById("dRest").click()'); sleep(1.5)
    pos = ev('__NAV__.pos()'); cap = ev('__NAV__.cap()')
    check('perch-rest', pos['perch'] and pos['size'] < 0.8 and '楼顶' in cap['text'], (pos, cap['text']))
    shot('perch')
    ev('document.getElementById("dGo").click()'); sleep(0.8)
    pos = ev('__NAV__.pos()')
    check('resume', not pos['perch'], pos)

    # 自动推进（无人值守）：轮询等第 0 站完成，断言航线正在途中而非旧终态/越站。
    ev('document.getElementById("dReplay").click()'); sleep(0.5)
    rr = ev('(function(){return {st:__NAV__.stop(),auto:__NAV__.dir.auto};})()')
    check('replay-resets', rr['st']['idx'] == 0 and not rr['st']['free'] and not any(rr['st']['done']), rr)
    ev('document.getElementById("dAuto").click()')
    st = None
    for _ in range(50):
        st = ev('__NAV__.stop()')
        if st['done'][0]: break
        sleep(0.5)
    check('auto-advance', st['done'][0] and st['idx'] < 4 and not st['free'], st)
    ev('document.getElementById("dAuto").click()')
    sleep(7)  # 等自动链里可能挂起的末站推进落地，避免覆盖证伪取证帧

    # 证伪分支：进站→点核对→读判定与字幕，全部同帧原子完成。
    # 末站推进有 6.5s 阅读延迟，取证帧落在延迟内，字幕即证伪旁白。
    ev('__NAV__.dir.bias = true;')
    rf = ev('(function(){__NAV__.enterStop(3);document.getElementById("capChip").click();__NAV__.pinCap();'
            'var e=document.getElementById("verdict");'
            'return {vd:{t:e.textContent,c:e.className},cap:__NAV__.cap()};})()')
    vd, cap = rf['vd'], rf['cap']
    check('verdict-falsify', vd['c'] == 'bad' and '推翻' in vd['t'] and '推翻' in cap['text'], (vd, cap['text']))
    sleep(0.6)
    shot('falsify')
    ev('__NAV__.dir.bias = false;')

    pump()
    check('no-runtime-err-final', ev('__NAV__.err()') is None and not errors, (ev('__NAV__.err()'), errors[:3]))
    print('FAILS=%d' % len(fails))
    sys.exit(1 if fails else 0)
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    proc.terminate()