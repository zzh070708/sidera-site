# -*- coding: utf-8 -*-
"""把一次真实裸眼计数交回产品自己的判定内核（真实浏览器 · 线上站 · 走真实表单控件）。

做的事：把「今夜时刻」拧到实际计数的钟点 → 读卡面预测 → 在「出门核对」表单里
填入实测颗数与协议要求的观测条件 → 点「记录并判定」→ 读回产品自己的判定文字与
localStorage 记录，并截图取证。

纪律①：判定完全由 core/m1.js 的纯函数给出，脚本不改写结论、不放宽容差。
纪律②：闸门字段（暗适应/方法/窗口/遮挡/计数时刻）默认留空——观测者本人没报的，
脚本不替他填。缺项就让内核判「条件不足」，这是诚实结果，不是待修的失败。
纪律③：记录里 cardHours/bortle/az/alt 必须与计数当时一致，否则这条记录本身就不诚实。

用法（观测者口述了什么就只传什么）：
  HOUR=22 ACTUAL=5 CLOUD=clear MOON=none DARK=25 METHOD=point WINDOW=fist \
  BLOCK=none COUNT_AT=2026-11-13T22:05 PLACE=... LAT=... LON=... COORDSRC=gps NELM=5.5 \
  python m1_record_observation.py
"""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request

sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = os.environ.get('URL') or 'https://sidera-ex97vduzzp1.qoder.zone'
PORT = 9600 + (os.getpid() % 150)
profile = tempfile.mkdtemp(prefix='qmrec')

HOUR = float(os.environ.get('HOUR') or 19.5)      # 实际计数钟点
BORTLE = int(os.environ.get('BORTLE') or 8)       # 卡面所用光害档
ACTUAL = int(os.environ.get('ACTUAL') or 5)       # 裸眼实测颗数（用户口头报告）
CLOUD = os.environ.get('CLOUD') or 'clear'        # 由天文学计算 + 用户描述共同定
MOON = os.environ.get('MOON') or 'some'           # 19:30 月亮仍在地平上（算出，非感觉）
RESTORE = float(os.environ.get('RESTORE') or 22)  # 复位到卡面默认钟点，把有效测试窗口留给用户
EVID = os.environ.get('EVID') or os.path.join(ROOT, '_tools', 'm1_record_observation')
# ---- 协议闸门字段：观测者未报的一律留空（空值→内核判「条件不足」，脚本不代填） ----
DARK = os.environ.get('DARK') or ''               # 暗适应分钟
METHOD = os.environ.get('METHOD') or ''           # point / photo / sweep
WINDOW = os.environ.get('WINDOW') or ''           # fist / wide / unsure
BLOCK = os.environ.get('BLOCK') or ''             # none / built / light
COUNT_AT = os.environ.get('COUNT_AT') or ''       # 'YYYY-MM-DDTHH:MM' 实际开始数的当地时刻
# ---- 复核字段（不影响判定，只影响能否被第三方复核） ----
PLACE = os.environ.get('PLACE') or ''
LAT = os.environ.get('LAT') or ''
LON = os.environ.get('LON') or ''
COORDSRC = os.environ.get('COORDSRC') or ''
NELM = os.environ.get('NELM') or ''
fails = []


def jsq(s):
    """塞进 JS 单引号字面量：只允许安全字符，其余整串拒收（防注入，也防误传）。"""
    s = str(s)
    if len(s) > 120 or any(c in s for c in ("'", '\\', '<', '>', '{', '}', ';')):
        raise SystemExit('字段含不允许的字符，请改用简洁写法：%r' % s[:40])
    return s


def chk(name, ok, info):
    print(('PASS ' if ok else 'FAIL ') + name + ' :: ' + json.dumps(info, ensure_ascii=False)[:900])
    if not ok:
        fails.append(name)


drv = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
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

    def ev(expr):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True})
        return r.get('result', {}).get('result', {}).get('value')

    send('Runtime.enable')
    send('Page.enable')

    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    intro = None
    for _ in range(60):
        intro = ev("(function(){var e=document.getElementById('intro');"
                   "return {done:!!(window.INTRO&&INTRO.done),disp:e?e.style.display:'?'};})()")
        if intro and intro.get('disp') == 'none':
            break
        time.sleep(0.5)
    chk('0 片头已退场', bool(intro and intro.get('disp') == 'none'), intro)

    def set_slider(sid, val):
        ev("(function(){var s=document.getElementById('%s');s.value='%s';"
           "s.dispatchEvent(new Event('input',{bubbles:true}));return 1;})()" % (sid, val))

    READ = r"""(function(){
      var txt=(document.getElementById('verifyCard')||{}).textContent||'';
      var mc=txt.match(/肉眼可见\s*(\d+)\s*颗/), mb=txt.match(/按 Bortle (\d+)/);
      var vs=GX.verifyState?GX.verifyState():null;
      var a=GROUND.brightest(30), t=null;
      for(var i=0;i<a.length;i++){ if(a[i].alt>=25&&a[i].alt<=75){t=a[i];break;} }
      if(!t&&a.length)t=a[0];
      var w=t?GROUND.windowCount(t.i):null;
      return {h:GROUND.state().hours, b:GROUND.state().bortle, gx:GX.getBortle(),
              hourLabel:(document.getElementById('hourVal')||{}).textContent,
              anchor:t?(t.name||('#'+t.i)):null, count:w?w.count:null,
              az:w?+w.az.toFixed(2):null, alt:w?+w.alt.toFixed(2):null,
              cardCount:mc?+mc[1]:null, cardBortle:mb?+mb[1]:null,
              vsCount:vs?vs.count:null, vsBortle:vs?vs.bortle:null};
    })()"""

    set_slider('bortle', BORTLE)
    set_slider('hourRange', HOUR)
    q = None
    for _ in range(30):
        q = ev(READ)
        if q and abs(q['h'] - HOUR) < 1e-9 and q['b'] == BORTLE and q['gx'] == BORTLE:
            break
        time.sleep(0.35)
    time.sleep(1.4)
    for _ in range(8):
        q = ev(READ)
        if q and q['cardCount'] == q['count'] and q['vsCount'] == q['count'] and q['cardBortle'] == BORTLE:
            break
        time.sleep(0.4)
    chk('A 计数钟点的卡已同源（卡面=内核=verifyState，档=滑块）',
        bool(q and q['cardCount'] == q['count'] == q['vsCount'] and q['cardBortle'] == q['b'] == BORTLE), q)

    # 表单在 #panel 的「光害」节里，必须真打开面板才算「用户看得见的那张卡」，截图才不是假证据
    ev("(function(){var b=document.querySelector('#nav button[data-sec=\"light\"]');"
       "if(b)b.click();return 1;})()")
    time.sleep(1.5)
    chk('A2 面板已打开且核对表单可见',
        ev("(function(){var a=document.getElementById('m1Actual');return !!(a&&a.offsetParent);})()") is True, {})

    FORM = r"""(function(){
      function s(id,v){var e=document.getElementById(id);if(!e)return false;e.value=v;
        e.dispatchEvent(new Event('input',{bubbles:true}));
        e.dispatchEvent(new Event('change',{bubbles:true}));return true;}
      var ids=['m1Actual','m1CountAt','m1Dark','m1Method','m1Window','m1Block','m1Cloud','m1Moon',
               'm1Place','m1Lat','m1Lon','m1CoordSrc','m1Nelm'];
      var want={'m1Actual':'%d','m1CountAt':'%s','m1Dark':'%s','m1Method':'%s','m1Window':'%s',
                'm1Block':'%s','m1Cloud':'%s','m1Moon':'%s','m1Place':'%s','m1Lat':'%s',
                'm1Lon':'%s','m1CoordSrc':'%s','m1Nelm':'%s'};
      var miss=ids.filter(function(i){return !s(i,want[i]);});
      var got={}; ids.forEach(function(i){var e=document.getElementById(i);got[i]=e?e.value:null;});
      return {miss:miss, got:got, cardHours:document.getElementById('m1CardHours').value};
    })()""" % (ACTUAL, jsq(COUNT_AT), jsq(DARK), jsq(METHOD), jsq(WINDOW), jsq(BLOCK),
               jsq(CLOUD), jsq(MOON), jsq(PLACE), jsq(LAT), jsq(LON), jsq(COORDSRC), jsq(NELM))
    f = ev(FORM)
    chk('B 表单已按真实控件写入全部协议字段（13 项）',
        bool(f and f.get('miss') == [] and (f.get('got') or {}).get('m1Actual') == str(ACTUAL)
             and (f.get('got') or {}).get('m1Cloud') == CLOUD
             and (f.get('got') or {}).get('m1Moon') == MOON
             and (f.get('got') or {}).get('m1CountAt') == COUNT_AT
             and (f.get('got') or {}).get('m1Dark') == DARK
             and (f.get('got') or {}).get('m1Method') == METHOD
             and (f.get('got') or {}).get('m1Window') == WINDOW
             and (f.get('got') or {}).get('m1Block') == BLOCK), f)
    chk('B2 卡面钟点已随卡冻结进隐藏字段',
        bool(f) and abs(float((f or {}).get('cardHours') or 'nan') - HOUR) < 1e-9, f)

    # 观测者没报的闸门项，内核必须判「条件不足」——脚本不许代填，也不许据此宣称佐证
    gates_missing = [k for k, v in (('暗适应', DARK), ('计数方法', METHOD), ('窗口', WINDOW),
                                    ('遮挡', BLOCK), ('计数时刻', COUNT_AT)) if v == ''] \
        + ([] if CLOUD == 'clear' else ['云量']) + ([] if MOON == 'none' else ['月相'])

    before = ev("(function(){try{return (JSON.parse(localStorage.getItem('sidera_m1_records')||'[]')).length;}catch(e){return -1;}})()")
    ev("(function(){var b=document.getElementById('m1Now');if(b)b.click();return 1;})()")
    nowFilled = ev("(function(){var e=document.getElementById('m1CountAt');return e?e.value:null;})()")
    chk('B3 「计数时间填此刻」确实写进输入框',
        bool(nowFilled and len(nowFilled) == 16 and nowFilled[:4] == time.strftime('%Y')),
        {'countAt': nowFilled})
    if COUNT_AT == '':
        ev("(function(){document.getElementById('m1CountAt').value='';return 1;})()")
    else:
        ev("(function(){document.getElementById('m1CountAt').value='%s';"
           "document.getElementById('m1CountAt').dispatchEvent(new Event('change',{bubbles:true}));return 1;})()" % jsq(COUNT_AT))
    ev("(function(){var b=document.getElementById('m1Record');if(b)b.click();return 1;})()")
    time.sleep(1.2)
    VERD = r"""(function(){
      var v=document.getElementById('m1Verdict'), h=document.getElementById('m1History');
      var arr=[]; try{arr=JSON.parse(localStorage.getItem('sidera_m1_records')||'[]');}catch(e){}
      return {cls:v?v.className:null, text:v?v.textContent:null,
              history:h?h.textContent:null, n:arr.length, last:arr[arr.length-1]||null,
              tol:window.M1?M1.TOL:null, dark:M1.DARK_MIN, hourTol:M1.HOUR_TOL};
    })()"""
    d = ev(VERD)
    last = (d or {}).get('last') or {}
    chk('C 产品内核给出的判定（不由脚本改写）',
        bool(d and d.get('n') == (before or 0) + 1 and last.get('actual') == ACTUAL), d)
    chk('C2 闸门缺项时内核只判「条件不足」，且缺项逐条点名',
        (not gates_missing) or (last.get('code') == 'invalid_cond' and
                                len(last.get('gaps') or []) >= len(gates_missing)),
        {'gates_missing': gates_missing, 'code': last.get('code'), 'gaps': last.get('gaps')})
    chk('C3 闸门齐备时才允许给出佐证/推翻，且文案不混入条件不足',
        bool(gates_missing) or (last.get('code') in ('confirm', 'falsify') and
                                '条件不足' not in (d or {}).get('text', '')),
        {'code': last.get('code')})
    chk('D 记录里的前提字段与计数当时一致（cardHours/bortle/predicted 全对）',
        bool(last.get('cardHours') == HOUR and last.get('bortle') == BORTLE
             and last.get('predicted') == (q or {}).get('count')),
        {'rec_cardHours': last.get('cardHours'), 'rec_bortle': last.get('bortle'),
         'rec_countAt': last.get('countAt'), 'rec_hourGap': last.get('hourGap'),
         'rec_az': last.get('az'), 'rec_alt': last.get('alt'),
         'rec_predicted': last.get('predicted'), 'card_az': (q or {}).get('az')})
    chk('D2 协议字段与复核字段各自留痕（不缺键）',
        all(k in last for k in ('darkMin', 'method', 'window', 'block', 'countAt', 'cardHours',
                                'hourGap', 'gaps', 'audit', 'place', 'lat', 'lon', 'coordSrc', 'nelm')),
        sorted(last.keys()))
    chk('E 容差未被放宽（内核 TOL 仍为 2）', d and d.get('tol') == 2, {'tol': d.get('tol')})

    # 取证截图：判定框 + 历史，clip 到 #panel 内可见区
    RECT = r"""(function(){var e=document.getElementById('m1Verdict');
      if(!e||!e.offsetParent) return null;
      e.scrollIntoView({block:'center'});
      var r=e.getBoundingClientRect();
      var hr=document.getElementById('m1History').getBoundingClientRect();
      var top=Math.min(r.top,hr.top), bot=Math.max(r.bottom,hr.bottom);
      return {x:Math.round(r.left-10),y:Math.round(top-46),w:Math.round(r.width+20),
              h:Math.round(bot-top+56),vw:innerWidth,vh:innerHeight};})()"""
    rc = ev(RECT)
    time.sleep(1.2)
    rc = ev(RECT) or rc
    if rc and rc['w'] > 60:
        clip = {'x': max(0, rc['x']), 'y': max(0, rc['y']), 'width': min(rc['vw'], rc['w']),
                'height': min(rc['vh'] - max(0, rc['y']), rc['h']), 'scale': 2}
        r = send('Page.captureScreenshot', {'format': 'png', 'clip': clip})
        data = (r.get('result') or {}).get('data')
        if data:
            with open(EVID + '.png', 'wb') as fh:
                fh.write(base64.b64decode(data))
            print('SHOT', EVID + '.png', os.path.getsize(EVID + '.png'))
    chk('F 判定截图已落盘', os.path.exists(EVID + '.png'), {'path': EVID + '.png'})

    # 复位到卡面默认钟点/档，把「今晚 22:00 的有效测试」留给观测者本人
    set_slider('hourRange', RESTORE)
    time.sleep(1.6)
    q2 = ev(READ)
    chk('G 已把站点复位到 %s:00 / B%d（卡面预测 %s）' % (RESTORE, BORTLE, (q2 or {}).get('cardCount')),
        bool(q2 and abs(q2['h'] - RESTORE) < 1e-9 and q2['cardCount'] == q2['count']), q2)

    payload = {'exportedAt': time.strftime('%Y-%m-%dT%H:%M:%S'),
               'url': URL,
               'protocol': 'M1 可证伪预测核对（无月晴夜 · 裸眼 · 一拳宽＝直径 10°（角半径 5°）窗口内逐颗点数 · '
                           '暗适应≥%s 分钟 · 计数时刻与卡面钟点相差≤%s 分钟 · ±%s 颗算吻合）'
                           % ((d or {}).get('dark'), (d or {}).get('hourTol'), (d or {}).get('tol')),
               'tolerance': (d or {}).get('tol'),
               'gatesMissingFromReporter': gates_missing,
               'record': last, 'card_at_observation_instant': q, 'verdict_dom': d,
               'note': '本条为模型输出与真实裸眼计数的对照记录；判定由 core/m1.js 纯函数给出，未作人工改写。'
                       '闸门缺项非空即说明观测者本人未报该条件，脚本未代填，内核据此判「条件不足」。'}
    with open(EVID + '.json', 'w', encoding='utf-8') as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
    print('\n===== 判定原文（产品自己的话） =====')
    print((d or {}).get('text'))
    print('\n===== 记录 =====')
    print(json.dumps(last, ensure_ascii=False, indent=1))
    chk('H 全程零未捕获异常', not errs, {'errs': errs[:5]})
    print('\nVERDICT: %s' % ('ALL PASS' if not fails else 'FAIL x%d: %s' % (len(fails), ' / '.join(fails))))
    sys.exit(0 if not fails else 1)
finally:
    try:
        if ws:
            ws.close()
    except Exception:
        pass
    try:
        drv.terminate()
    except Exception:
        pass
