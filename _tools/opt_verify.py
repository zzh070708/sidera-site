#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v20261113a 整体优化本地验真（真实浏览器，软件渲染）——确定性版。
首轮探针在软件渲染下主线程拥塞（__AV_P3D__ 84s 才可采样），5s 闲时窗在探针自身
往返延迟内就耗尽，boot 序断言竞态失败。本版用 Page.addScriptToEvaluateOnNewDocument
注入 __SIDERA_INTRO__ 属性锁（getter 强制 true 直到 __RELEASE_INTRO__），把竞态变成受控：
A) 片头锁闭 + ground：无论经过多久，必须未 arm / 队列已登记 / 零纹理请求（启动关键路径保护）；
   释放锁后闲时 arm 必须生效（不进 space），13 请求全发出且解码就绪。
B) 重新加载，片头锁闭时强制 GX.setMode('space')：必须仍未 arm、仍零纹理请求
   （engine 的 MODE 默认 'space'，旧判据只看 mode() 会在 boot 误放行）；释放锁后 space 分支才生效。
C) favicon data-URI / who 标签金色 / 版本常量 / 零异常 / 零 CSP / 零意外网络错误。
纹理通道：file:// 走 assets/textures/gen/tex_*.js，https 走 4k —— 两前缀都监控。
在源目录（含 gen/）跑；staging 四文件已 md5 同源。"""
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
PORT = 9700 + (os.getpid() % 100)
profile = tempfile.mkdtemp(prefix='qcopt')
TEXRE = 'assets/textures/(4k|gen)/'


def _src_ver():
    """版本判据从源码现读：写死的字面量每 bump 一次就变成一条和产品无关的假红。
    打线上时它同样成立——对的就是「线上应当等于本地源码」。"""
    try:
        with open(os.path.join(ROOT, 'app.js'), encoding='utf-8') as f:
            m = re.search(r"__SIDERA_VER__\s*=\s*'([^']+)'", f.read())
        return m.group(1) if m else None
    except Exception:
        return None


SRC_VER = os.environ.get('VER') or _src_ver()

HOOK = ("(function(){var locked=true;var real=false;"
        "Object.defineProperty(window,'__SIDERA_INTRO__',{configurable:true,"
        "get:function(){return locked?true:!!real;},"
        "set:function(v){real=v;}});"
        "window.__RELEASE_INTRO__=function(){locked=false;};})()")

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', 'about:blank'],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
errors, csp, warns, netbad = [], [], [], []
urls = []
fail = []

def check(name, cond, detail=''):
    print(('PASS ' if cond else 'FAIL ') + name + (' :: ' + str(detail) if detail else ''), flush=True)
    if not cond:
        fail.append(name)

try:
    target = None
    for _ in range(80):
        try:
            lst = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2))
            target = next((t for t in lst if t.get('type') == 'page'), None)
            if target:
                break
        except Exception:
            pass
        time.sleep(0.5)
    if not target:
        raise SystemExit('FAIL no page target')
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=90)
    mid = [0]
    t_nav = [time.time()]

    def handle(m):
        meth = m.get('method')
        if meth == 'Runtime.exceptionThrown':
            errors.append('EXC ' + json.dumps(m['params'])[:200])
        elif meth == 'Network.requestWillBeSent':
            urls.append((time.time() - t_nav[0], m['params']['request']['url']))
        elif meth == 'Network.responseReceived':
            r = m['params']['response']
            if r.get('status', 0) >= 400:
                netbad.append((r['status'], r['url']))
        elif meth == 'Log.entryAdded':
            e = m['params']['entry']
            if e.get('level') == 'error':
                txt = e.get('text', '')
                url = e.get('url', '') or ''
                if 'Content Security Policy' in txt or e.get('source') == 'security':
                    csp.append(txt[:200])
                elif url.rstrip('/').endswith('favicon.ico'):
                    warns.append('favicon 404: ' + url)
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

    def ev(expr, await_p=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': await_p})
        return r.get('result', {}).get('result', {}).get('value')

    send('Runtime.enable')
    send('Page.enable')
    send('Log.enable')
    send('Network.enable')
    send('Page.addScriptToEvaluateOnNewDocument', {'source': HOOK})
    ws.settimeout(0.2)

    def pump():
        """排空事件队列：pump 期间必须用 0.2 秒短超时，否则一次 pump 会阻塞 90 秒，
        所有「在 N 秒内轮询到某状态」的断言实际都在 90 秒后才读——轮询形同虚设。"""
        ws.settimeout(0.2)
        try:
            while True:
                handle(json.loads(ws.recv()))
        except Exception:
            pass
        ws.settimeout(90)

    def tex_urls():
        return [u for _, u in urls if re.search(TEXRE, u)]

    def poll(expr, timeout, label):
        t0 = time.time()
        last = None
        while time.time() - t0 < timeout:
            pump()
            last = ev(expr)
            if last:
                return last
            time.sleep(0.25)
        print('TIMEOUT ' + label + ' last=' + str(last), flush=True)
        return last

    P3D = '(function(){var P=window.__AV_P3D__;return P&&typeof P.texArmed==="function"?{armed:P.texArmed(),queued:P.texQueued(),tex:Object.keys(P.TEX).length}:null;})()'
    READY = '(function(){return window.GX&&GX.mode?{mode:GX.mode(),intro:!!window.__SIDERA_INTRO__,ver:window.__SIDERA_VER__||null}:null;})()'
    GROUNDED = ('(function(){return (window.GX&&GX.mode&&GX.mode()==="ground")?'
                '{mode:GX.mode(),intro:!!window.__SIDERA_INTRO__,ver:window.__SIDERA_VER__||null}:null;})()')
    ARMED = '(function(){var P=window.__AV_P3D__;return P&&P.texArmed()?1:0;})()'

    # ---------- 场景 A：片头锁闭下的启动关键路径 + 释放后闲时 arm ----------
    t_nav[0] = time.time()
    send('Page.navigate', {'url': PAGE})
    p3d = poll(P3D, 150, 'p3d-ready')
    check('A1 __AV_P3D__ 就绪', bool(p3d), 't=%.1fs' % (time.time() - t_nav[0]))
    check('A2 boot 零纹理请求', len(tex_urls()) == 0, tex_urls()[:3])
    check('A3 未 arm 且队列已登记', p3d and p3d['armed'] is False and p3d['queued'] >= 10, p3d)
    # 落地 ground 是 app.js 片头收束（16.6s 内 rAF / 19.5s 手表兜底）之后才发生的动作，
    # 旧判据「GX 一存在就读 mode」在 t=1.4s 就命中（engine 的 MODE 默认 space），
    # 于是这条断言其实从未验过「落地」；改为轮询到真的落到 ground 再读。
    ready = poll(GROUNDED, 150, 'gx-ground')
    check('A4 GX 就绪且片头收束后落地 ground', ready and ready['mode'] == 'ground', 't=%.1fs %s' % (time.time() - t_nav[0], ready))
    # 判据从 app.js 现读，不写死字面量：写死的版本号每 bump 一次就变成一条与产品无关的假红。
    check('A5 版本常量与源码一致', ready and ready['ver'] == SRC_VER, {'page': ready and ready['ver'], 'app.js': SRC_VER})
    check('A6 片头锁闭时未 arm（5s 窗早已耗尽）', ev(P3D)['armed'] is False and len(tex_urls()) == 0, ev(P3D))
    time.sleep(8)
    pump()
    check('A6b 再等 8s 仍不 arm（仅时间流逝不触发）', ev(P3D)['armed'] is False and len(tex_urls()) == 0, ev(P3D))
    ev("(function(){window.__RELEASE_INTRO__();var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    armed = poll(ARMED, 30, 'idle-arm')
    check('A7 释放片头后闲时 arm 生效（未进 space）', armed == 1)
    check('A8 闲时 arm 后模式仍 ground', ev(READY)['mode'] == 'ground')
    t0 = time.time()
    while time.time() - t0 < 60:
        pump()
        if len(set(tex_urls())) >= 13:
            break
        time.sleep(0.5)
    tu = sorted(set(tex_urls()))
    check('A9 13 个纹理请求全部发出', len(tu) >= 13, '%d/13' % len(tu))
    t0 = time.time()
    texn = 0
    while time.time() - t0 < 90:
        pump()
        texn = ev(P3D)['tex']
        if texn >= 13:
            break
        time.sleep(1.0)
    check('A10 纹理解码就绪（%s 通道）' % ('https 4k' if LIVE else 'file:// gen'), texn >= 13, '%d/13' % texn)
    dom = ev("(function(){var i=document.querySelector('link[rel=\"icon\"]');"
             "var w=document.querySelector('#xzCap .who');"
             "return{icon:i?i.href.slice(0,22):null,"
             "who:w?getComputedStyle(w).color:null,"
             "dock:!!document.getElementById('xzDock')};})()")
    check('A11 favicon data-URI', dom and dom['icon'] == 'data:image/svg+xml,%3C', dom and dom['icon'])
    check('A12 领航员 who 标签金色', dom and dom['who'] == 'rgb(216, 178, 92)', dom and dom['who'])
    check('A13 旧组件 xzDock 不存在', dom and dom['dock'] is False)

    # ---------- 场景 B：片头未退时即使在 space 也不放行 ----------
    # engine 的 MODE 默认就是 'space'（落地地面幕要等 app.js 片头退场才 setMode('ground')），
    # 旧判据只看 mode() 会在 boot 期把 space 分支判成真、15MB 贴图重新挤进启动关键路径。
    # 本场景直接复现该误判：锁闭片头 + 强制 space，必须仍然未 arm、零纹理请求。
    urls.clear()
    t_nav[0] = time.time()
    send('Page.navigate', {'url': PAGE})
    p3dB = poll(P3D, 150, 'B p3d-ready')
    check('B1 二次 boot 零纹理请求且未 arm',
          p3dB and p3dB['armed'] is False and len(tex_urls()) == 0, '%s %s' % (p3dB, tex_urls()[:3]))
    ev("(function(){GX.setMode('space');return 1;})()")
    time.sleep(8)
    pump()
    bstate = ev("(function(){return {mode:GX.mode(),intro:!!window.__SIDERA_INTRO__};})()")
    bchk = ev(P3D)
    check('B2 片头未退+space 幕仍不放行（MODE 默认 space 的误判已闭）',
          bstate and bstate['mode'] == 'space' and bstate['intro'] is True
          and bchk and bchk['armed'] is False and len(tex_urls()) == 0,
          '%s %s tex=%d' % (bstate, bchk, len(set(tex_urls()))))
    ev("(function(){window.__RELEASE_INTRO__();var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    armedB = poll(ARMED, 15, 'space-arm')
    check('B3 片头退场且身处 space 立即 arm', armedB == 1, 'pre=%s' % bchk)
    t0 = time.time()
    while time.time() - t0 < 60:
        pump()
        if len(set(tex_urls())) >= 13:
            break
        time.sleep(0.5)
    check('B4 space 纹理请求发出', len(set(tex_urls())) >= 13, '%d/13' % len(set(tex_urls())))
    t0 = time.time()
    texb = 0
    while time.time() - t0 < 90:
        pump()
        texb = ev(P3D)['tex']
        if texb >= 13:
            break
        time.sleep(1.0)
    # 释放在场的片头时，若 app.js 自己的 endIntro 还没跑完，它会合法地把幕落回 ground
    #（观众按「跳过」本来就该回到地面，这不是缺陷）。B5 要验的是「空间幕稳定」，
    # 所以这里显式再进 space——片头已退、endIntro 已 done，不会再被回收——然后才读稳定性。
    ev("(function(){GX.setMode('space');return 1;})()")
    STS = ("(function(){var f=document.getElementById('fatal');var m=GX.mode();"
           "return (m==='space')?{mode:m,fatal:f?getComputedStyle(f).display:'absent',"
           "tex:window.__AV_P3D__.texArmed(),intro:!!window.__SIDERA_INTRO__}:null;})()")
    st = poll(STS, 30, 'B space-stable')
    check('B5 空间幕稳定无 fatal 且纹理全解码',
          st and st['fatal'] in ('none', 'absent') and st['tex'] is True
          and st['intro'] is False and texb >= 13, '%s %d/13' % (st, texb))

    pump()
    for stt, u in netbad:
        if u.rstrip('/').endswith('favicon.ico'):
            warns.append('favicon %d: %s' % (stt, u))
        else:
            errors.append('HTTP %d %s' % (stt, u))
    check('C1 零运行时异常', not errors, errors[:4])
    check('C2 零 CSP 违规', not csp, csp[:4])
    check('C3 零意外网络错误', not [e for e in errors if e.startswith('HTTP')], netbad[:4])
    print('warns:', json.dumps(warns[:4], ensure_ascii=False), flush=True)
    print('VERDICT:', 'ALL PASS' if not fail else 'FAIL ' + str(fail), flush=True)
    sys.exit(0 if not fail else 1)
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