# -*- coding: utf-8 -*-
"""H3 口径审查：用产品自己的内核（GROUND.windowCount）扫「天区半径 × Bortle 档」网格。

起因：站点「出门核对」表单在联调阶段被填入一条 predicted=126 / actual=4 的记录。
      **那条 actual 是测试数据，不是实地观测**；本脚本只用它当触发器去复算内核输出，
      结论全部落在模型自身的一致性上，不引入任何观测含义。
两个嫌疑变量一次扫完：
  · 天区半径 rDeg（产品卡口径写「一拳宽≈10°」，内核却按 10° 当半径 → 面积差 4 倍）
  · Bortle 档（自评 2 → 极限星等 7.1）
输出：每个 (半径, Bortle) 组合下、以五车二(661) 为心的窗口内可见星数，
      并列出哪些组合会给出个位数（用于挑一张当夜数得完的卡）。数字全部来自内核，不做手算估计。
"""
import json, os, subprocess, sys, tempfile, time, urllib.request

PY = sys.executable
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = 'file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/')
PORT = 9800 + (os.getpid() % 150)
profile = tempfile.mkdtemp(prefix='qcm1')
proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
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

    def ev(expr, aw=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': aw})
        return r.get('result', {}).get('result', {}).get('value')

    send('Runtime.enable')
    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")

    ok = False
    for _ in range(90):
        r = ev("(function(){return !!(window.GROUND&&GROUND.windowCount&&GROUND.state().done===undefined"
               ")||!!(window.GROUND&&GROUND.windowCount);})()")
        if r:
            ok = True
            break
        time.sleep(0.5)
    print('GROUND ready:', ok)
    if not ok:
        raise SystemExit(2)

    # 复现记录现场：北京 · 今夜 22:00 · Bortle 2
    setup = ev(r"""(function(){
      var cs=GROUND.cities, k=-1;
      for(var i=0;i<cs.length;i++){ if(cs[i].name==='北京'){k=i;break;} }
      if(k<0) return {err:'no-beijing', names:cs.map(function(c){return c.name;})};
      GROUND.setSite(cs[k]); GROUND.setSite(null, 22);
      GROUND.setBortle(2);
      var w=GROUND.windowCount(661,10);
      return {city:cs[k].name, st:GROUND.state(), w:w};
    })()""")
    print('SETUP 北京/22:00/Bortle2 →', json.dumps(setup, ensure_ascii=False))

    grid = ev(r"""(function(){
      var out=[];
      [10,5,2.5].forEach(function(rad){
        for(var b=1;b<=9;b++){
          GROUND.setBortle(b);
          var w=GROUND.windowCount(661,rad);
          out.push({radius:rad, bortle:b, limit:w?w.limit:null, count:w?w.count:null,
                    alt:w?Math.round(w.alt):null, az:w?Math.round(w.az):null});
        }
      });
      GROUND.setBortle(2);
      return out;
    })()""")
    print('\n半径\\Bortle  1     2     3     4     5     6     7     8     9')
    for rad in (10, 5, 2.5):
        row = [g['count'] for g in grid if g['radius'] == rad]
        print('r=%-5s %s' % (rad, ' '.join('%-5s' % c for c in row)))
    print('极限星等     ' + ' '.join('%-5s' % g['limit'] for g in grid if g['radius'] == 10))
    print('\nGRID ' + json.dumps(grid, ensure_ascii=False))

    near = [g for g in grid if g['count'] is not None and abs(g['count'] - 4) <= 2]
    exact = [g for g in grid if g['count'] == 4]
    print('\n能复现「实测 4 颗」的组合（±2）：%d 组 → %s' % (
        len(near), json.dumps(near, ensure_ascii=False)))
    print('精确命中 4 颗：%s' % json.dumps(exact, ensure_ascii=False))

    # ---------- 口径对齐闸门：卡片文案的角度必须等于内核实算的角度 ----------
    # 2026-11-13 那次 126 vs 4 的推翻，根因是「文案写一拳宽 10°、内核按 10° 当半径」。
    # 这里不重算数字，而是从真实 DOM 文本里把两个角度抠出来，跟内核逐一对照。
    import re as _re
    card = ev(r"""(function(){
      var s=GROUND.cities, k=-1;
      for(var i=0;i<s.length;i++){ if(s[i].name==='北京'){k=i;break;} }
      GROUND.setSite(s[k]); GROUND.setSite(null,22); GROUND.setBortle(8);
      var h=document.getElementById('hourRange');
      if(h){ h.value='22'; h.dispatchEvent(new Event('input',{bubbles:true})); }
      var w=GROUND.windowCount(661);
      return {card:(document.getElementById('verifyCard')||{}).textContent||'',
              defw:w, fist:GROUND.fistWidth()};
    })()""")
    # 让 debounce 有机会真的把卡片刷出来，再抓 DOM
    ev("(function(){return (document.getElementById('verifyCard')||{}).textContent||'';})()")
    time.sleep(0.6)
    for _ in range(40):
        c = ev("(function(){return (document.getElementById('verifyCard')||{}).textContent||'';})()")
        if '半径' in (c or ''):
            break
        time.sleep(0.25)
    card = ev(r"""(function(){var w=GROUND.windowCount(661);
      return {count:w.count, radius:w.radius, bortle:w.bortle, limit:w.limit,
              card:(document.getElementById('verifyCard')||{}).textContent||''};})()""")
    txt = (card or {}).get('card', '')
    nums = [float(x) for x in _re.findall(r'一拳宽≈\s*([0-9.]+)°', txt)]
    radii = [float(x) for x in _re.findall(r'半径\s*([0-9.]+)°', txt)]
    stated = _re.search(r'此刻肉眼可见\s*(\d+)\s*颗', txt)
    ok_fist = bool(nums) and nums[0] == (ev("GROUND.fistWidth()"))
    ok_r = bool(radii) and radii[0] == card.get('radius') * 1.0
    ok_n = bool(stated) and int(stated.group(1)) == card.get('count')
    print('\nCARD 内核默认口径 %s' % json.dumps(
        {k: card[k] for k in ('count', 'radius', 'bortle', 'limit')}, ensure_ascii=False))
    print('CARD 文案：拳宽 %s° / 半径 %s° / 星数 %s' % (
        nums or '-', radii or '-', stated.group(1) if stated else '-'))
    print('GATE-1 文案拳宽 == GROUND.fistWidth()（直径口径同源）: %s' % ok_fist)
    print('GATE-2 文案半径   == 内核 windowCount 默认角半径: %s' % ok_r)
    print('GATE-3 文案星数   == 内核 windowCount 默认返回值: %s' % ok_n)
    print('GATE-4 拳宽 = 2×半径（不再是把拳宽当半径）: %s' % bool(nums and radii and abs(nums[0] - 2 * radii[0]) < 1e-9))
    cal = bool(ok_fist and ok_r and ok_n and nums and radii and abs(nums[0] - 2 * radii[0]) < 1e-9)
    print('CARD 文本片段: %s' % txt[:220])
    print('\nVERDICT:', 'CALIBER ALIGNED' if cal else 'CALIBER MISMATCH')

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
