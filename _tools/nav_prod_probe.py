#!/usr/bin/env python3
"""领航员（生产组件 core/navigator.js）真浏览器取证。
所有驱动只走真实用户路径：点 #xzChip / #xzPlan / #xzHit / 真滑杆 / #m1Record。
语泡是瞬时的（hold 几秒后被下一句覆盖），而软件渲染下单次 CDP 往返就要几秒——
所以先在页内装一个 MutationObserver 语泡录制器，断言读录制结果，不靠轮询撞时机。
断言：装载、层叠与点击穿透、四站航线推进、判定缝、指哪讲哪、零运行时异常、零 CSP 违规。
截图存 _shots/navprod_*.png 供目检。任何断言失败或异常即 exit 1。"""
import base64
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
# 线上页的 target url 是 https://…qoder.zone/，不含 index.html——沿用本地过滤会直接「找不到页面」而假红
KEY = 'qoder.zone' if PAGE.startswith('http') else 'index.html'
SHOTS = os.path.join(ROOT, '_shots')
os.makedirs(SHOTS, exist_ok=True)
PORT = 9600 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcnavprod')

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
fails = []
errors = []
csp = []
try:
    target = None
    for _ in range(80):
        try:
            lst = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2))
            target = next((t for t in lst if t.get('type') == 'page' and KEY in t.get('url', '')), None)
            if target:
                break
        except Exception:
            pass
        time.sleep(0.5)
    if not target:
        raise SystemExit('FAIL no page target')
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=60)
    mid = [0]

    def send(method, params=None, budget=90):
        # 绝对时限：软件渲染下页面可能一直往 CDP 吐日志事件，逐次 recv 都「没超时」
        # 却永远等不到自己那条回复——只设 socket 超时拦不住，必须按墙钟算总预算。
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        t0 = time.time()
        try:
            while True:
                left = budget - (time.time() - t0)
                if left <= 0:
                    raise RuntimeError('CDP_NO_REPLY %s after %ds (page too busy)' % (method, budget))
                ws.settimeout(min(30.0, left))
                m = json.loads(ws.recv())
                if m.get('id') == mid[0]:
                    return m
        finally:
            ws.settimeout(0.2)

    def ev(expr, await_p=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': await_p})
        return r.get('result', {}).get('result', {}).get('value')

    send('Runtime.enable')
    send('Log.enable')
    send('Page.enable')
    ws.settimeout(0.2)

    def pump():
        try:
            while True:
                m = json.loads(ws.recv())
                if m.get('method') == 'Runtime.exceptionThrown':
                    errors.append('EXC ' + json.dumps(m['params'])[:300])
                elif m.get('method') == 'Log.entryAdded':
                    e = m['params']['entry']
                    txt = e.get('text', '')
                    if 'Content Security Policy' in txt or 'Executing inline script' in txt:
                        csp.append(txt[:220])
                    elif e.get('level') == 'error':
                        errors.append('LOG ' + txt[:200])
        except Exception:
            pass
    ws.settimeout(60)

    def check(name, ok, extra=''):
        print(('PASS ' if ok else 'FAIL ') + name + (' ' + str(extra)[:400] if extra != '' else ''))
        if not ok:
            fails.append(name)

    def state():
        return ev('(function(){return window.NAVIGATOR?NAVIGATOR.state():null;})()')

    def caps():
        return ev('(function(){return (window.__CAPLOG||[]).join("\\n");})()') or ''

    def wait_state(pred, timeout, label):
        t0 = time.time()
        last = None
        while time.time() - t0 < timeout:
            pump()
            last = state()
            if last and pred(last):
                return last
            time.sleep(0.25)
        check(label, False, 'timeout: %r' % (last,))
        return last

    def wait_caps(needle, timeout, label):
        t0 = time.time()
        while time.time() - t0 < timeout:
            pump()
            c = caps()
            if needle in c:
                return c
            time.sleep(0.25)
        check(label, False, 'no caption containing %r; log tail: %r' % (needle, caps()[-500:]))
        return caps()

    def shot(name):
        pump()
        ev('(async function(){NAVIGATOR.render();'
           'await new Promise(function(res){requestAnimationFrame(function(){requestAnimationFrame(res);});});return 1;})()', True)
        r = send('Page.captureScreenshot', {'format': 'png'})
        with open(os.path.join(SHOTS, 'navprod_%s.png' % name), 'wb') as f:
            f.write(base64.b64decode(r['result']['data']))

    # ---------- 装载 ----------
    # 语泡录制器必须在「第一次导航之前」注入。装在页面加载之后，自我介绍（保留 15 秒）
    # 常常已经被下一句自主话题顶掉了，'领航员' 就成了抽不中的运气断言——上一轮的红就是这么来的。
    # 注入的是探针自己的观察脚本，不进生产代码、不给产品开测试后门。
    REC_SRC = ("(function(){function ins(){if(window.__CAPLOG)return true;"
               "var sp=document.querySelector('#xzCap .box span');if(!sp)return false;"
               "window.__CAPLOG=[sp.textContent];"
               "new MutationObserver(function(){if(sp.textContent!==window.__CAPLOG[window.__CAPLOG.length-1])"
               "window.__CAPLOG.push(sp.textContent);})"
               ".observe(sp,{childList:true,characterData:true,subtree:true});return true;}"
               "try{new MutationObserver(ins).observe(document.documentElement,"
               "{childList:true,subtree:true});}catch(e){}ins();})();")
    send('Page.addScriptToEvaluateOnNewDocument', {'source': REC_SRC})
    send('Page.navigate', {'url': PAGE})
    time.sleep(2.0)
    del errors[:], csp[:]   # 重载前的噪声不算本轮证据，本轮从这一次导航起算
    ready = None
    for _ in range(80):
        pump()
        ready = ev('(function(){return {gx:!!window.GX, nv:!!window.NAVIGATOR,'
                   'intro:!!window.__SIDERA_INTRO__};})()')
        if ready and ready['gx'] and ready['nv']:
            break
        time.sleep(0.5)
    check('scripts-loaded', bool(ready) and ready['gx'] and ready['nv'], ready)
    if not ready or not ready['nv']:
        raise SystemExit('FAIL navigator not loaded')

    # 语泡录制器：只观测生产 DOM，不给生产代码开测试后门。
    # 首选「导航前注入」，此处只做兜底：万一 addScriptToEvaluateOnNewDocument 未生效，
    # 再就地装一次（会漏掉开场白，但后面的站点断言仍然可用），并把装在哪条路上打出来。
    rec = 'injected'
    for _ in range(60):
        pump()
        if ev('(window.__CAPLOG?1:0)') == 1:
            break
        rec = 'late-fallback'
        ev("(function(){var sp=document.querySelector('#xzCap .box span');if(!sp)return 0;"
           'window.__CAPLOG=[sp.textContent];'
           'new MutationObserver(function(){window.__CAPLOG.push(sp.textContent);})'
           '.observe(sp,{childList:true,characterData:true,subtree:true});return 1;})()')
        time.sleep(0.2)
    check('caption-recorder-installed', ev('(window.__CAPLOG?1:0)') == 1,
          {'via': rec, 'seeded': ev('(window.__CAPLOG||[]).length')})

    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    wait_state(lambda s: s['alive'] is True, 40, 'navigator-alive-after-intro')

    check('no-inline-csp-violation', not csp, csp[:2])
    check('no-runtime-errors', not errors, errors[:3])
    check('nav-frame-no-error', state()['err'] is None, state()['err'])

    ver = ev("(function(){return {app:window.__SIDERA_VER__, nav:!!window.NAVIGATOR,"
             "dock:!!document.getElementById('xzDock')};})()")
    # 版本断言不写死字面量：从磁盘上的 app.js 读常量再和页面运行时对表。
    # 写死的串每次 bump 必假红（上一轮就是这么红的），对表才真正在验「跑的就是这份代码」。
    with open(os.path.join(ROOT, 'app.js'), encoding='utf-8') as vf:
        vm = re.search(r"__SIDERA_VER__\s*=\s*'([^']+)'", vf.read())
    want_ver = vm.group(1) if vm else None
    check('version-matches-source', bool(want_ver) and ver['app'] == want_ver,
          {'page': ver['app'], 'app.js': want_ver})
    check('old-boxed-companion-gone', ver['dock'] is False, ver)

    # ---------- 层叠 / 点击穿透 ----------
    geo = ev('(function(){var c=document.getElementById("xzLayer");var cs=getComputedStyle(c);'
             'var p=document.getElementById("panel");'
             'return {w:c.width,dpr:Math.min(devicePixelRatio||1,1.5),iw:innerWidth,pe:cs.pointerEvents,'
             'z:cs.zIndex,pz:p?getComputedStyle(p).zIndex:null,d:getComputedStyle(c).display};})()')
    check('layer-full-viewport', abs(geo['w'] - geo['iw'] * geo['dpr']) < 2 and geo['d'] == 'block', geo)
    check('layer-click-through', geo['pe'] == 'none', geo)
    # 层叠契约在「互不遮挡」这轮翻了个面：以前角色层压在界面之上（于是会挡住面板），
    # 现在必须界面在上、角色在下（实测 layer z=14 < panel z=15），遮挡只剩「位置避让」一道题。
    check('layer-below-ui-not-covering', int(geo['z']) < int(geo['pz']), geo)
    pt = ev('(function(){var s=NAVIGATOR.state();var x=Math.max(80,s.nav.x-320),y=Math.max(90,s.nav.y);'
            'var e=document.elementFromPoint(x,y);return e?(e.id||e.tagName):null;})()')
    check('hit-sky-not-layer', pt != 'xzLayer', pt)

    # ---------- 打招呼 → 用真入口起飞 ----------
    # 开场白会轮换话题（自主开口可能先报星数），所以「自我介绍过没有」读产品台账 greeted，
    # 不靠抽那一句；起飞走「点角色 → 点它递出来的芯片」这条真实用户路径，不碰任何测试后门。
    check('greeting-in-ledger', bool(state()['greeted']), state()['greeted'])
    wait_caps('领航员', 25, 'greeting-cap')
    ev("(function(){var h=document.getElementById('xzHit');if(h)h.click();return 1;})()")
    st = wait_state(lambda s: s['chip'] == '带我飞一遍', 25, 'tour-entry-offered')
    check('hit-offers-tour-chip', bool(st) and st.get('chip') == '带我飞一遍',
          {'chip': (st or {}).get('chip'), 'chip2': (st or {}).get('chip2')})

    # ---------- 第一站：光害滑杆 ----------
    ev("document.getElementById('xzChip').click()")
    st = wait_state(lambda s: s['idx'] == 0 and s['chip'] in ('帮我拖到 2', '推回城市档 8'), 20, 'stop0-entered')
    check('stop0-anchors-real-slider', True, st['chip'])
    b_before = st['bortle']
    ev("document.getElementById('xzChip').click()")
    target_b = 2 if st['chip'] == '帮我拖到 2' else 8
    st = wait_state(lambda s: s['bortle'] == target_b and s['done'][0] is True, 30, 'stop0-slider-done')
    caps0 = caps()
    check('stop0-narrated-real-loss', ('Bortle %d：头顶可见' % target_b) in caps0 and '盖住' in caps0, caps0[-260:])
    real_b = ev("(function(){return +document.getElementById('bortle').value;})()")
    check('stop0-real-slider-synced', real_b == st['bortle'], (real_b, st['bortle']))
    kernel_visible = ev('(function(){var stt=GX.visStats();return GROUND.visibleStats(stt.bands[%d-1].limit).visible;})()' % real_b)
    # 卡面/语泡里的千位分隔符是产品写法（5,677），比对前先归一化，
    # 否则 B≥2 这类四位数一律假红（上一轮 B8=171 没逗号才侥幸绿过）。
    caps0_flat = re.sub(r'(?<=\d),(?=\d)', '', caps0)
    check('stop0-counts-from-kernel', st['visible'] == kernel_visible and str(kernel_visible) in caps0_flat,
          (st['visible'], kernel_visible))
    shot('stop0')

    # ---------- 第二站：今晚第一颗（真星、真坐标） ----------
    st = wait_state(lambda s: s['idx'] == 1, 30, 'stop1-auto-advance')
    wait_caps('今晚先找', 20, 'stop1-narration')
    # 取「本站自己那句」而不是「此刻屏幕上那句」：语泡会被下一句自主话题顶掉，
    # 读实时 cap 等于抽运气（上一轮红在别的城市文案上就是这么来的）。
    one = ev("(function(){var l=window.__CAPLOG||[],c=null;"
             "for(var i=l.length-1;i>=0;i--){if(String(l[i]).indexOf('今晚先找')>=0){c=l[i];break;}}"
             "if(!c)return{ok:false,cap:null};"
             "var G=window.GROUND;var list=G.brightest(30),hit=null,nm=null;"
             "for(var i=0;i<list.length;i++){var z=GX.__starZh(list[i].i);if(c.indexOf(z)>=0){hit=list[i];nm=z;break;}}"
             "if(!hit)return{ok:false,cap:c};var w=G.whereIs(hit.i);"
             "return{ok:true,nm:nm,az:Math.round(w.az),alt:Math.round(w.alt),"
             "azok:c.indexOf(Math.round(w.az)+'°')>=0,altok:c.indexOf(Math.round(w.alt)+'°')>=0};})()")
    check('stop1-names-real-star', one['ok'] is True, one)
    check('stop1-coords-match-kernel', one.get('azok') is True and one.get('altok') is True, one)
    shot('stop1')
    ev("document.getElementById('xzChip') && document.getElementById('xzChip').click()")

    # ---------- 第三站：两片天（真分界线） ----------
    st = wait_state(lambda s: s['idx'] == 2, 40, 'stop2-entered')
    wait_caps('缝的左边', 20, 'stop2-narration')
    si = ev('(function(){var s=GROUND.splitInfo();return {on:s.on,dark:s.dark,darkVisible:s.darkVisible,'
            'bortle:s.bortle,nowVisible:s.nowVisible};})()')
    check('stop2-split-really-on', si['on'] is True, si)
    check('stop2-numbers-are-kernel-numbers', ev(
              "(function(){var s=GROUND.splitInfo();var c=NAVIGATOR.state().cap;"
              "return c.indexOf(s.darkVisible.toLocaleString())>=0 && c.indexOf('Bortle '+s.bortle)>=0;})()") is True,
          (st['cap'][:120], si))
    shot('stop2')
    ev("(function(){var g=document.querySelector('#splitBar .grip');if(!g)return 0;"
       "var r=g.getBoundingClientRect();var y=r.top+r.height/2;"
       "g.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,clientX:r.left+r.width/2,clientY:y}));"
       "g.dispatchEvent(new PointerEvent('pointermove',{bubbles:true,clientX:r.left+r.width/2-40,clientY:y}));"
       "g.dispatchEvent(new PointerEvent('pointerup',{bubbles:true,clientX:r.left+r.width/2-40,clientY:y}));return 1;})()")
    ev("document.getElementById('xzChip') && document.getElementById('xzChip').click()")

    # ---------- 第四站：可证伪核对（同一套预测，不自建第二套） ----------
    st = wait_state(lambda s: s['idx'] == 3, 40, 'stop3-entered')
    wait_caps('模型预测此刻肉眼可见', 20, 'stop3-narration')
    pred = ev('(function(){var v=GX.verifyState();return v?v.count:null;})()')
    check('stop3-prediction-is-kernel-number', pred is not None and ('可见 ' + str(pred) + ' 颗') in caps(), (pred, caps()[-260:]))
    check('stop3-chip-goes-to-real-form', st['chip'] == '去填实测', st['chip'])
    # 数法口径必须与内核同值：曾因领航员写死「暗适应 10 分钟」而内核闸门是 20，
    # 照着解说的口径数完回来必被产品自己判「条件不足」。这条断言让那个缺陷再也回不来。
    cal = ev("(function(){var c=(window.__CAPLOG||[]).join('\\n');"
             "var d=c.match(/暗适应\\s*(\\d+)\\s*分钟/),t=c.match(/±\\s*(\\d+)\\s*颗/);"
             "return {dark:d?+d[1]:null,tol:t?+t[1]:null,"
             "kDark:window.M1?window.M1.DARK_MIN:null,kTol:window.M1?window.M1.TOL:null};})()")
    check('stop3-narrated-caliber-equals-kernel',
          cal and cal['dark'] == cal['kDark'] and cal['tol'] == cal['kTol'], cal)
    # 核对卡正文与表单占位符同一把尺：文案里的两个数不许来自第二处定义
    cardcal = ev("(function(){var t=(document.getElementById('verifyCard')||{}).textContent||'';"
                 "var d=t.match(/暗适应\\s*(\\d+)\\s*分钟/),s=t.match(/±\\s*(\\d+)\\s*颗/);"
                 "var ph=(document.getElementById('m1Dark')||{}).placeholder||'';"
                 "var p=ph.match(/≥\\s*(\\d+)/);var nt=(document.getElementById('m1TolNote')||{}).textContent||'';"
                 "var n=nt.match(/(\\d+)/);"
                 "return {cardDark:d?+d[1]:null,cardTol:s?+s[1]:null,phDark:p?+p[1]:null,"
                 "noteTol:n?+n[1]:null,kDark:window.M1&&window.M1.DARK_MIN,kTol:window.M1&&window.M1.TOL};})()")
    check('card-and-form-caliber-equals-kernel',
          cardcal and cardcal['cardDark'] == cardcal['kDark'] == cardcal['phDark'] and
          cardcal['cardTol'] == cardcal['kTol'] == cardcal['noteTol'], cardcal)
    shot('stop3')
    ev("document.getElementById('xzChip').click()")
    focused = ev("(function(){return document.activeElement?document.activeElement.id:null;})()")
    check('stop3-focuses-actual-input', focused == 'm1Actual', focused)

    # 真表单 + 真判定 → 领航员必须接住 confirm 事件（缝在 app.js）
    # v2 协议：判定要求「可比性闸门」全过（云/月/暗适应/方法/窗口/遮挡/计数时刻），
    # 所以这里必须把 13 个字段真填一遍——只填颗数就期望 confirm 是旧口径，测不到新闸门。
    filled = ev("(function(){var v=GX.verifyState();if(!v)return null;"
                "function s(id,val){var e=document.getElementById(id);e.value=val;}"
                "s('m1Actual',String(v.count));"
                "var ch=Number(document.getElementById('m1CardHours').value);"
                "if(!isFinite(ch))return {err:'no-card-hours-on-hidden-field'};"
                "var hh=Math.floor(ch),mm=Math.round((ch-hh)*60);"
                "if(mm===60){hh+=1;mm=0;}if(hh>23)hh-=24;"
                "function p(n){return (n<10?'0':'')+n;}"
                "var d=new Date();"
                "s('m1CountAt',d.getFullYear()+'-'+p(d.getMonth()+1)+'-'+p(d.getDate())+'T'+p(hh)+':'+p(mm));"
                "s('m1Dark','25');s('m1Method','point');s('m1Window','fist');s('m1Block','none');"
                "s('m1Cloud','clear');s('m1Moon','none');"
                "s('m1Place','\\u672c\\u673a\\u81ea\\u52a8\\u53d6\\u8bc1\\u7528\\u4f8b\\uff0c\\u975e\\u771f\\u5b9e\\u89c2\\u6d4b');"
                "s('m1Lat','39.9042');s('m1Lon','116.4074');s('m1CoordSrc','gps');s('m1Nelm','5.5');"
                "document.getElementById('m1Record').click();"
                "var r=GX.m1State().records;"
                "return {p:v.count,cardHours:ch,countAt:document.getElementById('m1CountAt').value,"
                "verdict:document.getElementById('m1Verdict').textContent,last:r[r.length-1]};})()")
    wait_caps('吻合（差 0 颗）', 25, 'verdict-seam-reached-navigator')
    check('verdict-text-from-m1', '相差 0 颗（≤2）' in (filled or {}).get('verdict', ''), filled)
    check('stop3-card-hours-frozen-on-hidden-field', (filled or {}).get('cardHours') is not None, filled)
    lastr = (filled or {}).get('last') or {}
    check('record-carries-all-protocol-fields', all(k in lastr for k in (
        'cardHours', 'countAt', 'hourGap', 'darkMin', 'method', 'window', 'block',
        'cloud', 'moon', 'place', 'lat', 'lon', 'coordSrc', 'nelm', 'gaps', 'audit')),
        sorted(lastr.keys()))
    check('record-countAt-stored-as-typed-and-in-band',
          (filled or {}).get('countAt') == lastr.get('countAt') and
          isinstance(lastr.get('hourGap'), (int, float)) and lastr['hourGap'] <= 30,
          (filled, lastr.get('countAt'), lastr.get('hourGap')))
    check('record-audit-empty-when-filled', lastr.get('audit') == [], lastr.get('audit'))
    check('record-code-confirm-with-full-gates', lastr.get('code') == 'confirm', lastr.get('code'))

    # 反向门禁：数字完全吻合，但方法=扫一眼 / 有月 → 必须判「条件不足」，
    # 否则等于把可证伪性从后门放掉（这条正是第一次实地读数暴露的缺陷）。
    neg = ev("(function(){var v=GX.verifyState();if(!v)return null;"
             "document.getElementById('m1Method').value='sweep';"
             "document.getElementById('m1Moon').value='some';"
             "document.getElementById('m1Record').click();"
             "var r=GX.m1State().records;"
             "return {code:r[r.length-1].code,gaps:r[r.length-1].gaps,"
             "verdict:document.getElementById('m1Verdict').textContent};})()")
    check('numbers-match-but-gates-fail-is-invalid-cond', (neg or {}).get('code') == 'invalid_cond', neg)
    check('invalid-cond-denies-both-ways',
          '既不构成佐证，也不构成推翻' in (neg or {}).get('verdict', ''), (neg or {}).get('verdict'))

    # 取证用例不得混进留痕：本机存储清干净，真实观测由 m1_record_observation.py 录
    ev("localStorage.removeItem('sidera_m1_records')")
    check('probe-leaves-no-test-records', ev('GX.m1State().records.length') == 0)
    st = wait_state(lambda s: s['done'][3] is True, 20, 'stop3-done')

    # ---------- 收束：自由领航 ----------
    ev("document.getElementById('xzPlanFree').click()")
    st = wait_state(lambda s: s['free'] is True, 20, 'free-mode-on')
    wait_caps('航线飞完', 20, 'finish-tour-caption')
    check('plan-strip-visible', ev("(function(){return document.getElementById('xzPlan').classList.contains('on');})()") is True)
    hitvis = ev("(function(){var h=document.getElementById('xzHit');var cs=getComputedStyle(h);"
                'return {d:cs.display,pe:cs.pointerEvents,w:parseFloat(cs.width)};})()')
    check('hit-disc-live', hitvis['d'] == 'block' and hitvis['w'] >= 44, hitvis)

    # 引擎的点击拾取要求真实按下（drag.armed），合成事件进不去；
    # 因此在缝上驱动：GX.onSelect 已被 navigator 包裹，调用它 = 走真实「指哪讲哪」分支。
    narr = ev("(function(){var G=window.GROUND;var list=G.brightest(20);"
              "for(var i=0;i<list.length;i++){var p=G.screenOf(list[i].i);"
              "if(p&&p.front&&p.x>40&&p.x<innerWidth*0.62&&p.y>60&&p.y<innerHeight-140)return list[i].i;}"
              "return -1;})()")
    if narr is not None and narr >= 0:
        ev("(function(){var g=GROUND.whereIs(%d);"
           "GX.onSelect({kind:'star',i:%d,alt:g.alt,az:g.az});return 1;})()" % (narr, narr))
        wait_caps('视星等', 20, 'free-narration-from-pick')
        c = ev('NAVIGATOR.state().cap')
        check('free-narration-names-picked-star', c.startswith(ev('GX.__starZh(%d)' % narr) + '：视星等'), (c[:90], narr))
        check('free-narration-cites-hyg', '光年' in c and 'HYG' in c, c[:140])
    else:
        check('free-narration-skippable', True, 'no on-screen bright star at this moment')
    shot('free')

    # ---------- 摸它（真实 #xzHit）；先唤醒可能的栖息态，再验宠物反馈 ----------
    before = len(caps())
    ev("document.getElementById('xzHit').click()")
    if '出发' in caps()[before:]:
        before = len(caps())
        ev("document.getElementById('xzHit').click()")
    wait_caps('蹭了蹭你', 20, 'pet-response')
    pet = ev("(function(){var l=window.__CAPLOG;for(var i=l.length-1;i>=0;i--){if(l[i].indexOf('蹭了蹭你')===0)return l[i];}return '';})()")
    # 「报的是真数」= 它说的那档，配上它说的那个星数，必须等于内核在那一档的可见星数。
    # 不能拿「此刻的 state().bortle」去比：光害档在漫游中会自己变，比的是两个时刻的两张卡。
    pm = re.search(r'Bortle (\d+)，头顶 ([\d,]+) 颗星', pet or '')
    pet_b = int(pm.group(1)) if pm else None
    pet_n = int(pm.group(2).replace(',', '')) if pm else None
    pet_k = ev('(function(){var stt=GX.visStats();var b=%s;'
               'return (b&&stt.bands[b-1])?GROUND.visibleStats(stt.bands[b-1].limit).visible:null;})()'
               % (pet_b if pm else 'null'))
    check('pet-reports-real-count', bool(pm) and pet_n is not None and pet_n == pet_k,
          {'cap': (pet or '')[:120], 'bortle': pet_b, 'said': pet_n, 'kernel': pet_k})

    # ---------- 手动跳站不被抢方向盘 ----------
    ev("document.getElementById('xzPlan').children[0].click()")
    st = wait_state(lambda s: s['idx'] == 0 and s['advancing'] is False, 25, 'manual-jump-holds')
    check('manual-jump-not-overridden', st['idx'] == 0, st['idx'])

    # ---------- 收尾：全程零异常 / 零 CSP / 装饰层未拖垮主应用 ----------
    pump()
    fin = state()
    check('zero-runtime-errors-final', not errors, errors[:4])
    check('zero-csp-violations', not csp, csp[:3])
    check('main-app-still-alive', ev("(function(){return !!window.GROUND&&!!window.GX&&GX.mode()==='ground';})()") is True)
    check('nav-frame-error-still-null', fin['err'] is None, fin['err'])
    check('captions-count-sane', ev('(window.__CAPLOG||[]).length') > 8, ev('(window.__CAPLOG||[]).length'))

    print('\n=== RESULT ===')
    print('errors:', json.dumps(errors[:6], ensure_ascii=False))
    print('csp:', json.dumps(csp[:6], ensure_ascii=False))
    print('caption log:')
    for line in caps().split('\n'):
        print('  · ' + line[:150])
    if fails:
        print('FAILS(%d): %s' % (len(fails), ', '.join(fails)))
        sys.exit(1)
    print('ALL PASS')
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
