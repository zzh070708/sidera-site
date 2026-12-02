# -*- coding: utf-8 -*-
"""光害档单一真值契约：GX / GROUND / #bortle 滑块 / 预测卡，四者必须永远说同一个档。

起因：口径复核脚本直接 GROUND.setBortle(8) 后动时刻滑块，1 秒内核又弹回 Bortle 1，
说明「光害档」在项目里存在两份拷贝（GX 侧一份、ground.js 内部一份）。
手工写其中一份会被另一份覆盖——这本身是探针用法问题，但也暴露真风险：
星仔的「把灯拧回 2」这类**非滑块入口**如果只写其中一份，用户看到的滑块、
面板数字和预测卡就会各说各话，而预测卡的可证伪性正建立在「卡上的 Bortle 就是你选的 Bortle」。

本脚本只走真实控件路径，逐条核对四端是否一致：
  A 滑块设 7 → 四端同判
  B 动时刻滑块 → 光害档不得被改动
  C 星仔「把灯拧回 2」芯片（导航器入口，非滑块）→ 四端同判
  D 换城市 → 光害档不得被改动
"""
import json, os, subprocess, sys, tempfile, time, urllib.request

sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = 'file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/')
PORT = 9800 + (os.getpid() % 150)
profile = tempfile.mkdtemp(prefix='qmconverge')
proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
results = []


def chk(name, ok, info):
    results.append((name, bool(ok)))
    print(('PASS ' if ok else 'FAIL ') + name + ' :: ' + json.dumps(info, ensure_ascii=False)[:520])


try:
    target = None
    for _ in range(80):
        try:
            lst = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2))
            target = next((t for t in lst if t.get('type') == 'page' and 'index.html' in t.get('url', '')), None)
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
            if m.get('id') == mid[0]:
                return m

    def ev(expr):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True})
        return r.get('result', {}).get('result', {}).get('value')

    send('Runtime.enable')
    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    for _ in range(90):
        if ev("(function(){return !!(window.GROUND&&window.GX&&GROUND.windowCount);})()"):
            break
        time.sleep(0.5)

    # 四端读数：内核 / GX / 滑块 DOM / 预测卡文本里的 Bortle
    QUAD = r"""(function(){
      var w=GROUND.windowCount(661);
      var txt=(document.getElementById('verifyCard')||{}).textContent||'';
      var m=txt.match(/按 Bortle (\d+)/);
      var mc=txt.match(/肉眼可见\s*(\d+)\s*颗/);
      var sl=document.getElementById('bortle');
      var pv=document.getElementById('bortleVal');
      return {ground:GROUND.state().bortle, gx:GX.getBortle(),
              slider:sl?+sl.value:null, label:pv?pv.textContent:null,
              card:m?+m[1]:null, cardCount:mc?+mc[1]:null,
              count:w?w.count:null, limit:w?w.limit:null,
              hours:GROUND.state().hours, city:GROUND.state().city};
    })()"""

    def wait_quad(pred, timeout, label):
        t0 = time.time(); last = None
        while time.time() - t0 < timeout:
            last = ev(QUAD)
            try:
                if last and pred(last):
                    break
            except Exception:
                pass
            time.sleep(0.35)
        else:
            return last, False
        # 卡片文案走 200ms debounce 重渲染：条件成立后必须静置再复读，
        # 否则读到的是上一档的旧文案——那是探针抢跑，不是产品缺陷。
        time.sleep(1.2)
        for _ in range(6):
            q = ev(QUAD)
            if q and pred(q):
                return q, True
            time.sleep(0.4)
        return q if q else last, False

    print('起始四端读数：', json.dumps(ev(QUAD), ensure_ascii=False))

    # ---------- 前置：片头必须真走完 ----------
    # 片头旁白自带「Bortle 1→9→1」的叙事补间（app.js introTick），它每帧都可能覆盖光害档。
    # 上一版探针在片头还剩 6 秒时就去动滑块，于是「换时刻把档改成 9」——那是探针抢跑，不是产品缺陷。
    # 这里等 INTRO.done 且 #intro 已从流程里退掉，再等光害档连续 2 秒不变，才开始测。
    t0 = time.time()
    while time.time() - t0 < 60:
        intro = ev("(function(){return {done:!!(window.INTRO&&INTRO.done),"
                   "disp:(document.getElementById('intro')||{}).style?document.getElementById('intro').style.display:'?',"
                   "b:GX.getBortle()};})()")
        if intro and intro.get('done') and intro.get('disp') == 'none':
            break
        time.sleep(0.5)
    settle_b = None
    for _ in range(40):
        b1 = ev("(function(){return GX.getBortle();})()")
        time.sleep(2.0)
        b2 = ev("(function(){return GX.getBortle();})()")
        if b1 == b2:
            settle_b = b2
            break
    print('片头已收（done=%s display=%s），光害档静置 2s 后 = %s' % (
        (intro or {}).get('done'), (intro or {}).get('disp'), settle_b))
    chk('0 前置：片头叙事补间已停手（光害档 2 秒内不再自变）', settle_b is not None, intro)

    # ---------- A 滑块设 7（真实用户入口） ----------
    ev("(function(){var s=document.getElementById('bortle');s.value='7';"
       "s.dispatchEvent(new Event('input',{bubbles:true}));return 1;})()")
    q, okA = wait_quad(lambda x: x['ground'] == 7 and x['gx'] == 7, 12, 'slider7')
    agree = okA and q['slider'] == 7 and q['card'] == 7 and 'Bortle 7' in (q['label'] or '')         and q['cardCount'] == q['count']
    chk('A 滑块设 7：五处同档 且 卡片星数=内核星数（文案不滞后）', agree, q)

    # ---------- B 动时刻滑块：光害档不许被顺手改掉 ----------
    b4 = q['ground']
    ev("(function(){var h=document.getElementById('hourRange');h.value='23';"
       "h.dispatchEvent(new Event('input',{bubbles:true}));return 1;})()")
    time.sleep(2.5)
    q2 = ev(QUAD)
    chk('B 动时刻（22→23）：光害档保持 ' + str(b4) + ' 不变 且卡片同源',
        q2 and q2['ground'] == b4 and q2['card'] == b4 and q2['cardCount'] == q2['count'], q2)
    chk('B2 动时刻确实生效（hours 23）', q2 and q2['hours'] == 23, q2 and q2['hours'])

    # ---------- C 非滑块入口：#btnCounter「把灯拧到 4」补间（与星仔芯片同一 tween 机制） ----------
    clicked = ev("(function(){var b=document.getElementById('btnCounter');if(!b)return null;"
                 "b.click();return {t:(b.textContent||'').trim()};})()")
    if not clicked:
        chk('C 非滑块入口（#btnCounter）按钮不存在', False, clicked)
    else:
        q3, okC = wait_quad(lambda x: x['ground'] == 4 and x['gx'] == 4, 25, 'tween4')
        agreeC = okC and q3['slider'] == 4 and q3['card'] == 4 and 'Bortle 4' in (q3['label'] or '')             and q3['cardCount'] == q3['count']
        chk('C 非滑块补间入口设 4：五处同档 且 卡片星数=内核星数', agreeC, {'btn': clicked, 'q': q3})

    # ---------- D 换城市：光害档不许被顺手改掉 ----------
    b5 = ev("(function(){return GX.getBortle();})()")
    city = ev(r"""(function(){var s=document.getElementById('citySel');if(!s||s.options.length<2)return null;
      var cur=(GROUND.state()||{}).city, i=-1, j;
      for(j=0;j<s.options.length;j++){ if(s.options[j].text!==cur){i=j;break;} }
      if(i<0) return null;
      s.selectedIndex=i; s.dispatchEvent(new Event('change',{bubbles:true}));
      return s.options[i].text;})()""")
    time.sleep(2.5)
    q4 = ev(QUAD)
    chk('D 换城市（→%s）：光害档保持 %s 不变' % (city, b5), q4 and q4['city'] == city and q4['ground'] == b5, q4)

    # ---------- E 内核默认角半径与文案拳宽恒等 2 倍 ----------
    cal = ev("(function(){var w=GROUND.windowCount(661);return {r:w.radius,fist:GROUND.fistWidth()};})()")
    chk('E 文案拳宽 = 2×内核角半径（一拳宽即直径）',
        cal and abs(cal['fist'] - 2 * cal['r']) < 1e-9, cal)

    errs = ev("window.__QERR__||null")
    print('\n结论：', 'ALL PASS' if all(v for _, v in results) else 'FAIL (%d)' % sum(1 for _, v in results if not v))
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
