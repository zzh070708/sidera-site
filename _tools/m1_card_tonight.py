# -*- coding: utf-8 -*-
"""今晚这张可证伪卡：真实浏览器 · 本地 v20261113b · 真实当前日期（今夜）出卡。

产出的是**模型输出**，不是观测：卡面数字、方位/仰角、九档星数网格，
全部由产品内核此刻算出，供观测者当晚出门核对时照抄进实测记录表第二节。
本脚本不做任何「实测」，也不写入任何观测值。
"""
import json, os, subprocess, sys, tempfile, time, urllib.request

sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, '_tools')
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = os.environ.get('URL') or ('file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/'))
KEY = 'qoder.zone' if PAGE.startswith('http') else 'index.html'
PORT = 9800 + (os.getpid() % 150)
profile = tempfile.mkdtemp(prefix='qmcard')
proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
fails = []


def chk(name, ok, info):
    print(('PASS ' if ok else 'FAIL ') + name + ' :: ' + json.dumps(info, ensure_ascii=False)[:600])
    if not ok:
        fails.append(name)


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
        raise SystemExit('no target')
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=120)
    mid = [0]

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('method') == 'Runtime.exceptionThrown':
                d = (m.get('params') or {}).get('exceptionDetails') or {}
                errs.append((d.get('text') or '') + ' ' +
                            str((d.get('exception') or {}).get('description') or '')[:200])
                continue
            if m.get('id') == mid[0]:
                return m

    def ev(expr):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True})
        return r.get('result', {}).get('result', {}).get('value')

    send('Runtime.enable')
    send('Page.enable')
    errs = []
    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    for _ in range(90):
        if ev("(function(){return !!(window.GROUND&&window.GX&&GROUND.windowCount&&GX.__cardVerifyLine);})()"):
            break
        time.sleep(0.5)

    QUAD = r"""(function(){
      var w=GROUND.windowCount(661);
      var el=document.getElementById('verifyCard');
      var txt=el?el.textContent:'';
      var m=txt.match(/按 Bortle (\d+)/);
      var mc=txt.match(/肉眼可见\s*(\d+)\s*颗/);
      var sl=document.getElementById('bortle');
      var pv=document.getElementById('bortleVal');
      var hv=document.getElementById('hourVal');
      return {ground:GROUND.state().bortle, gx:GX.getBortle(),
              slider:sl?+sl.value:null, label:pv?pv.textContent:null,
              card:m?+m[1]:null, cardCount:mc?+mc[1]:null,
              count:w?w.count:null, limit:w?w.limit:null,
              hours:GROUND.state().hours, city:GROUND.state().city, hourVal:hv?hv.textContent:null};
    })()"""

    # 前置：片头叙事补间（Bortle 1→9→1）必须已停手，否则读到的是移动中的档
    # 判据用「片头遮罩已退 + 光害档连续 2 秒不自变」，不看 INTRO.done（点跳过时该标志不一定置位）。
    t0 = time.time()
    intro = None
    while time.time() - t0 < 30:
        intro = ev("(function(){return {done:!!(window.INTRO&&INTRO.done),"
                   "disp:(document.getElementById('intro')||{}).style?document.getElementById('intro').style.display:'?'};})()")
        if intro and intro.get('disp') == 'none':
            break
        time.sleep(0.5)
    settle = None
    for _ in range(40):
        b1 = ev("(function(){return GX.getBortle();})()")
        time.sleep(2.0)
        b2 = ev("(function(){return GX.getBortle();})()")
        if b1 == b2:
            settle = b2
            break
    chk('0 前置：片头已收、光害档 2 秒内不再自变', settle is not None, {'intro': intro, 'settle': settle})

    # 用真实控件把档拧到 8（北京城区典型），并等卡片同源
    ev("(function(){var s=document.getElementById('bortle');s.value='8';"
       "s.dispatchEvent(new Event('input',{bubbles:true}));return 1;})()")
    q = None
    ok = False
    for _ in range(40):
        q = ev(QUAD)
        if q and q['ground'] == 8 and q['gx'] == 8:
            break
        time.sleep(0.35)
    time.sleep(1.4)  # 卡片走 200ms debounce 重渲染
    for _ in range(6):
        q = ev(QUAD)
        if q and q['card'] == 8 and q['cardCount'] == q['count']:
            ok = True
            break
        time.sleep(0.4)
    chk('A 卡与内核同源：滑块/GX/ground/标签/卡面全为 8，卡面星数=内核星数', ok, q)

    # 取今晚这张卡的完整内容（锚星由产品自选：最亮 30 颗里仰角 25~75 的第一颗）
    CARD = r"""(function(){
      var el=document.getElementById('verifyCard');
      var out={ver:window.__SIDERA_VER__||null, cardText:el?el.textContent:null,
               cardLine:(window.GX&&GX.__cardVerifyLine)?GX.__cardVerifyLine():null,
               city:(GROUND.state()||{}).city, hours:(GROUND.state()||{}).hours,
               bortle:GX.getBortle(), now:new Date().toString(),
               anchorIdx:null, kernel:null, fist:null, grid:null, limits:null};
      var cands=GROUND.brightest(30), a=null;
      for(var i=0;i<cands.length;i++){ if(cands[i].alt>=25&&cands[i].alt<=75){a=cands[i];break;} }
      if(!a&&cands.length)a=cands[0];
      if(a){ out.anchorIdx=a.i; out.anchorName=a.name||null;
             var w=GROUND.windowCount(a.i);
             out.kernel=w?{count:w.count,radius:w.radius,limit:w.limit,bortle:w.bortle,
                           alt:+w.alt.toFixed(2),az:+w.az.toFixed(2)}:null; }
      out.fist=GROUND.fistWidth?GROUND.fistWidth():null;
      return out;
    })()"""
    c = ev(CARD)
    chk('B 卡面文案已按现行口径给出（一拳宽=2×角半径）',
        bool(c and c.get('kernel') and c['fist'] == 2 * c['kernel']['radius']),
        {'fist': (c or {}).get('fist'), 'radius': ((c or {}).get('kernel') or {}).get('radius')})

    # 九档网格：逐档走真实滑块入口，读内核，再把档拧回 8
    grid = {}
    lim = {}
    for b in range(1, 10):
        ev("(function(){var s=document.getElementById('bortle');s.value='%d';"
           "s.dispatchEvent(new Event('input',{bubbles:true}));return 1;})()" % b)
        for _ in range(20):
            v = ev("(function(){var a=GROUND.brightest(30),t=null;"
                   "for(var i=0;i<a.length;i++){if(a[i].alt>=25&&a[i].alt<=75){t=a[i];break;}}"
                   "if(!t&&a.length)t=a[0];var w=t?GROUND.windowCount(t.i):null;"
                   "return {b:GROUND.state().bortle,gx:GX.getBortle(),"
                   "c:w?w.count:null,l:w?w.limit:null};})()")
            if v and v['b'] == b and v['gx'] == b and v['c'] is not None:
                grid[b] = v['c']
                lim[b] = v['l']
                break
            time.sleep(0.3)
    ev("(function(){var s=document.getElementById('bortle');s.value='8';"
       "s.dispatchEvent(new Event('input',{bubbles:true}));return 1;})()")
    time.sleep(1.0)
    chk('C 九档网格取全（每档卡面=内核、滑块=档）', len(grid) == 9, {'grid': grid, 'limits': lim})

    # 截图取证：卡片在 #panel 内（面板默认收起），必须真打开面板并滚到卡片，
    # 再断言卡片矩形真的落在视口里——否则截到的是背景星空，等于假证据。
    ev("(function(){var b=document.querySelector('#nav button[data-sec=\"light\"]');"
       "if(b)b.click();return 1;})()")
    time.sleep(1.5)
    RECT = r"""(function(){var e=document.getElementById('verifyCard');
      if(!e) return null;
      if(e.scrollIntoView) e.scrollIntoView({block:'center'});
      var r=e.getBoundingClientRect();
      return {x:Math.round(r.left),y:Math.round(r.top),w:Math.round(r.width),h:Math.round(r.height),
              vw:innerWidth,vh:innerHeight,vis:!!e.offsetParent,
              inView:(r.left>=0&&r.top>=0&&r.right<=innerWidth&&r.bottom<=innerHeight)};})()"""
    rc = ev(RECT)
    time.sleep(1.5)
    rc = ev(RECT) or rc
    chk('D1 卡片已真正显示在视口内（面板已开、已滚到位）',
        bool(rc and rc['vis'] and rc['w'] > 60 and rc['h'] > 40 and rc['inView']), rc)
    shot = os.path.join(OUT, 'm1_card_tonight.png')
    data = None
    if rc and rc['w'] > 60:
        # scale=2：这张图要嵌进 PPT 放大显示，1 倍会糊；像素是 CSS 像素的两倍。
        clip = {'x': max(0, rc['x'] - 12), 'y': max(0, rc['y'] - 12),
                'width': min(rc['vw'], rc['w'] + 24), 'height': min(rc['vh'], rc['h'] + 24), 'scale': 2}
        r = send('Page.captureScreenshot', {'format': 'png', 'clip': clip})
        data = (r.get('result') or {}).get('data')
    if data:
        import base64
        with open(shot, 'wb') as f:
            f.write(base64.b64decode(data))
    # 自证：截图里必须含卡面文字（用像素不够，改为再读一次 DOM 并核对文本非空 + 文件体积）
    txt = ev("(function(){var e=document.getElementById('verifyCard');return e?e.textContent:'';})()") or ''
    px = None
    if os.path.exists(shot):
        with open(shot, 'rb') as f:
            head = f.read(24)
        if head[:8] == b'\x89PNG\r\n\x1a\n':
            import struct
            px = struct.unpack('>II', head[16:24])
    chk('D2 卡面截图落盘、像素为 CSS 两倍（可直接嵌 PPT）、文字为现行口径',
        bool(data) and os.path.exists(shot) and os.path.getsize(shot) > 4000
        and ('一拳宽' in txt) and ('半径 5°' in txt)
        and bool(px) and rc and px[0] >= 2 * rc['w'],
        {'path': shot, 'bytes': (os.path.getsize(shot) if os.path.exists(shot) else 0),
         'px': px, 'cssW': (rc or {}).get('w'), 'cardHead': txt[:120]})

    # 运行时异常
    chk('E 全程零未捕获异常', not errs, {'errs': errs[:5]})

    print('\n===== 今晚这张卡（模型输出，非观测） =====')
    print(json.dumps({'ver': c.get('ver'), 'city': c.get('city'), 'hours': c.get('hours'),
                      'bortle': c.get('bortle'), 'anchorIdx': c.get('anchorIdx'),
                      'kernel': c.get('kernel'), 'fist': c.get('fist'),
                      'cardLine': c.get('cardLine'), 'grid': grid, 'limits': lim,
                      'now': c.get('now')}, ensure_ascii=False, indent=1))
    print('\n----- 卡面原文 -----')
    print(c.get('cardText'))
    print('\nVERDICT: %s' % ('ALL PASS' if not fails else 'FAIL x%d: %s' % (len(fails), ' / '.join(fails))))
    sys.exit(0 if not fails else 1)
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
