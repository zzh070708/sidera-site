# -*- coding: utf-8 -*-
"""观测时刻扫描：把「今夜时刻」滑块拧到实际计数的钟点，读产品内核在该时刻的窗口预测。

背景：可证伪卡的预测绑定「今夜 22:00」（内核默认 hours=22）。若观测者在别的钟点数星星，
拿 22:00 的预测去比就是时刻错配——同一套星表在不同恒星时下落到窗口里的星不一样。
本脚本用真实控件（#hourRange 的 input 事件）逐时刻取内核 + 卡面，卡面必须等于内核才算数。

只产出**模型输出**，不写任何观测值。URL= 支持打线上站。
"""
import json, os, subprocess, sys, tempfile, time, urllib.request

sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = os.environ.get('URL') or ('file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/'))
PORT = 9700 + (os.getpid() % 150)
profile = tempfile.mkdtemp(prefix='qmsweep')
HOURS = [float(x) for x in (os.environ.get('HOURS') or '19,19.5,20,20.5,21,21.5,22').split(',')]
BORTLES = [int(x) for x in (os.environ.get('BORTLES') or '8,7').split(',')]
fails = []


def chk(name, ok, info):
    print(('PASS ' if ok else 'FAIL ') + name + ' :: ' + json.dumps(info, ensure_ascii=False)[:700])
    if not ok:
        fails.append(name)


probe = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                          '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                          '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                          '--window-size=1280,800', URL],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
errs = []
try:
    target = None
    key = 'qoder.zone' if URL.startswith('http') else 'index.html'
    for _ in range(120):
        try:
            lst = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2))
            target = next((t for t in lst if t.get('type') == 'page' and key in t.get('url', '')), None)
            if target:
                break
        except Exception:
            pass
        time.sleep(0.5)
    if not target:
        raise SystemExit('no target')
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=200)
    mid = [0]

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('method') == 'Runtime.exceptionThrown':
                d = (m.get('params') or {}).get('exceptionDetails') or {}
                errs.append(str((d.get('exception') or {}).get('description') or d.get('text') or '')[:200])
                continue
            if m.get('id') == mid[0]:
                return m

    def ev(expr, awaitP=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': awaitP})
        if 'exceptionDetails' in r.get('result', {}):
            errs.append('EVAL ' + json.dumps(r['result']['exceptionDetails'], ensure_ascii=False)[:200])
            return None
        return r.get('result', {}).get('result', {}).get('value')

    send('Runtime.enable')
    send('Page.enable')

    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    for _ in range(120):
        if ev("(function(){return !!(window.GROUND&&window.GX&&GROUND.windowCount&&GX.__cardVerifyLine);})()"):
            break
        time.sleep(0.5)
    # 片头叙事按 rAF 把 Bortle 演成 1→9→1（平台期分别恒定 2.5s/4s+），只看「2 秒不自变」会把
    # 平台期误判成静止。故：必须等 #intro 真正 display:none（退场链已跑完并落到 8），
    # 再要求连续三次、每次间隔 1s 读数全等，才开始扫描。
    intro = None
    for _ in range(60):
        intro = ev("(function(){var e=document.getElementById('intro');"
                   "return {done:!!(window.INTRO&&INTRO.done),disp:e?e.style.display:'?'};})()")
        if intro and intro.get('disp') == 'none':
            break
        time.sleep(0.5)
    settle = None
    for _ in range(40):
        seq = [ev("(function(){return GX.getBortle();})()")]
        for _ in range(2):
            time.sleep(1.0)
            seq.append(ev("(function(){return GX.getBortle();})()"))
        if len(set(seq)) == 1 and seq[0] is not None:
            settle = seq[0]
            break
        time.sleep(1.0)
    chk('0 前置：片头已退场（非平台期）、光害档连续 3 次读数全等',
        bool(intro and intro.get('disp') == 'none' and settle is not None),
        {'intro': intro, 'settle': settle, 'url': URL[:60]})

    READ = r"""(function(){
      var a=GROUND.brightest(30), t=null;
      for(var i=0;i<a.length;i++){ if(a[i].alt>=25&&a[i].alt<=75){t=a[i];break;} }
      if(!t&&a.length)t=a[0];
      var w=t?GROUND.windowCount(t.i):null;
      var txt=(document.getElementById('verifyCard')||{}).textContent||'';
      var mc=txt.match(/肉眼可见\s*(\d+)\s*颗/), mb=txt.match(/按 Bortle (\d+)/);
      return {h:GROUND.state().hours, lst:+GROUND.state().lst.toFixed(4), b:GROUND.state().bortle,
              gx:GX.getBortle(), hourLabel:(document.getElementById('hourVal')||{}).textContent,
              anchor:t?(t.name||('#'+t.i)):null, count:w?w.count:null, radius:w?w.radius:null,
              limit:w?w.limit:null, az:w?+w.az.toFixed(2):null, alt:w?+w.alt.toFixed(2):null,
              cardCount:mc?+mc[1]:null, cardBortle:mb?+mb[1]:null,
              cardLine:GX.__cardVerifyLine?GX.__cardVerifyLine():null,
              fist:GROUND.fistWidth?GROUND.fistWidth():null};
    })()"""

    def set_slider(sid, val):
        ev("(function(){var s=document.getElementById('%s');s.value='%s';"
           "s.dispatchEvent(new Event('input',{bubbles:true}));return 1;})()" % (sid, val))

    rows = []
    for b in BORTLES:
        for h in HOURS:
            set_slider('bortle', b)
            set_slider('hourRange', h)
            got = None
            for _ in range(40):
                got = ev(READ)
                if got and abs(got['h'] - h) < 1e-9 and got['b'] == b and got['gx'] == b:
                    break
                time.sleep(0.3)
            time.sleep(1.4)          # 卡片 200ms debounce + 软件渲染余量
            for _ in range(6):
                got = ev(READ)
                if got and got['cardCount'] == got['count'] and got['cardBortle'] == b:
                    break
                time.sleep(0.4)
            rows.append(got)
            chk('B%d @ %.1f 卡面==内核 且拳宽==2×角半径' % (b, h),
                bool(got and got['cardCount'] == got['count'] and got['cardBortle'] == b
                     and got['fist'] == 2 * (got['radius'] or 0)), got)

    print('\n===== 逐时刻预测（模型输出，非观测） =====')
    print('%-4s %-6s %-9s %-6s %-6s %-6s %-8s %-8s %s' %
          ('B', 'h', 'LST', 'anchor', 'count', 'limit', 'az', 'alt', 'hourLabel'))
    for r in rows:
        if not r:
            continue
        print('B%-3d %-6.1f %-9.4f %-6s %-6s %-6s %-8s %-8s %s' %
              (r['b'], r['h'], r['lst'], str(r['anchor']), str(r['count']), str(r['limit']),
               str(r['az']), str(r['alt']), str(r['hourLabel'])))
    with open(os.path.join(os.environ.get('TEMP', '.'), 'hour_sweep_rows.json'), 'w', encoding='utf-8') as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)

    chk('C 全程零未捕获异常', not errs, {'errs': errs[:5]})
    print('\nVERDICT: %s' % ('ALL PASS' if not fails else 'FAIL x%d: %s' % (len(fails), ' / '.join(fails[:8]))))
    sys.exit(0 if not fails else 1)
finally:
    try:
        if ws:
            ws.close()
    except Exception:
        pass
    try:
        probe.terminate()
    except Exception:
        pass
