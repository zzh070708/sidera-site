# -*- coding: utf-8 -*-
"""M1 回传表单（13 字段协议）真浏览器门禁：file:// 直开本地站，走真实控件。

要证的不是「表单能填」，而是五件事：
  ① 13 个字段真存在、可写、被 app.js 读进 cond（缺一个就是哑字段）；
  ② 卡面钟点随卡冻结进隐藏字段——把时间滑走后回来补录，差值不会被抹平；
  ③ 七道可比性闸门逐条破坏都必须判 invalid_cond（数字完全吻合也不例外），
     复核字段（地点/经纬度/来源/NELM）缺失只标注、不改判定；
  ④ 判定带边界（30 分钟在带内 / 31 分钟出带）实测，不靠读代码推断；
  ⑤ 取证用例不留痕：跑完清空 sidera_m1_records，测试数据绝不冒充观测记录。
任何断言失败或出现未捕获异常即 exit 1。"""
import json, os, subprocess, sys, tempfile, time, urllib.request

sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = os.environ.get('URL') or ('file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/'))
# 线上验真与本地验真走同一套断言，只有「这页是不是我们的页」的识别键要跟着换
KEY = 'qoder.zone' if PAGE.startswith('http') else 'index.html'
PORT = 9600 + (os.getpid() % 170)
profile = tempfile.mkdtemp(prefix='qmform')
fails, errs = [], []

drv = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                        '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                        '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                        '--window-size=1280,800', PAGE],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None

FIELDS = ['m1Actual', 'm1CountAt', 'm1CardHours', 'm1Dark', 'm1Method', 'm1Window', 'm1Block',
          'm1Cloud', 'm1Moon', 'm1Place', 'm1Lat', 'm1Lon', 'm1CoordSrc', 'm1Nelm']

# 表单体：把 window.__O 里的覆盖项灌进 13 个真控件 → 点「记录并判定」→ 回读产品自己的记录与文字
BASE = r"""(function(){
  var o=window.__O||{};
  function s(id,v){document.getElementById(id).value=v;}
  var v=GX.verifyState(); if(!v) return {err:'no-card'};
  var ch=Number(document.getElementById('m1CardHours').value);
  var gap=o.hourGap===undefined?0:o.hourGap;
  var t=((Math.round(ch*60)+gap)%1440+1440)%1440;
  var hh=Math.floor(t/60),mm=t%60;
  function p(n){return (n<10?'0':'')+n;} var d=new Date();
  s('m1Actual',String(o.actual===undefined?v.count:o.actual));
  s('m1CountAt',o.countAt===undefined?d.getFullYear()+'-'+p(d.getMonth()+1)+'-'+p(d.getDate())+'T'+p(hh)+':'+p(mm):o.countAt);
  s('m1Dark',o.dark===undefined?'25':o.dark); s('m1Method',o.method===undefined?'point':o.method);
  s('m1Window',o.window===undefined?'fist':o.window); s('m1Block',o.block===undefined?'none':o.block);
  s('m1Cloud',o.cloud===undefined?'clear':o.cloud); s('m1Moon',o.moon===undefined?'none':o.moon);
  s('m1Place',o.place===undefined?'本机取证用例，非真实观测':o.place);
  s('m1Lat',o.lat===undefined?'39.9042':o.lat); s('m1Lon',o.lon===undefined?'116.4074':o.lon);
  s('m1CoordSrc',o.coordSrc===undefined?'gps':o.coordSrc);
  s('m1Nelm',o.nelm===undefined?'5.5':o.nelm);
  document.getElementById('m1Record').click();
  var r=GX.m1State().records, last=r[r.length-1]||{};
  var out={code:last.code,diff:last.diff,gaps:last.gaps||[],audit:last.audit||[],n:r.length,
           schema:last.schema,cls:document.getElementById('m1Verdict').className,
           text:document.getElementById('m1Verdict').textContent};
  ['cardHours','countAt','hourGap','darkMin','method','window','block','cloud','moon',
   'place','lat','lon','coordSrc','nelm','predicted','actual'].forEach(function(k){out[k]=last[k];});
  return out;
})()"""

try:
    target = None
    for _ in range(120):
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

    def chk(name, ok, info=''):
        print(('PASS ' if ok else 'FAIL ') + name +
              (' :: ' + json.dumps(info, ensure_ascii=False)[:700] if info != '' else ''))
        if not ok:
            fails.append(name)

    def set_hour(h, budget=24.0):
        """把时刻滑到 h，并等内核真的收下这个值，再回读隐藏字段。
        线上首屏比本地慢：`hourRange` 的 input 监听器要等数据装载完才挂上，
        挂上之前 dispatch 等于对着空气说话——上一轮 at21 读到 22 就是这么来的，
        不是产品把用户输入吃掉了。所以这里**反复补发同一次拖动**（等价于用户再拖一次），
        直到内核收下；补发次数如实回传，让「探针抢跑」与「产品不接输入」在日志里可分。"""
        js = ("(function(){var s=document.getElementById('hourRange');"
              "if(!s)return 0;s.value='%s';"
              "s.dispatchEvent(new Event('input',{bubbles:true}));return 1;})()" % h)
        t0 = time.time()
        got, tries = None, 0
        while time.time() - t0 < budget:
            tries += 1
            ev(js)
            stop = min(time.time() + 1.5, t0 + budget)
            while time.time() < stop:
                time.sleep(0.3)
                got = ev("(function(){var st=(window.GROUND&&GROUND.state)?GROUND.state():null;"
                         "return {h:st?st.hours:null,"
                         "ch:document.getElementById('m1CardHours').value};})()")
                if got and got.get('h') is not None and abs(float(got['h']) - float(h)) < 1e-9:
                    return True, got.get('ch'), tries
        return False, (got or {}).get('ch'), tries

    def ask(**o):
        ev('window.__O=%s;' % json.dumps(o, ensure_ascii=False))
        return ev(BASE)

    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    for _ in range(60):
        if ev("(function(){var e=document.getElementById('intro');return !e||e.style.display==='none';})()"):
            break
        time.sleep(0.5)
    ev("(function(){var b=document.querySelector('#nav button[data-sec=\"light\"]');if(b)b.click();return 1;})()")
    time.sleep(1.5)

    # ---------- ① 字段存在且可见 ----------
    present = ev("(function(){return {%s};})()" % ','.join(
        "'%s':!!document.getElementById('%s')" % (f, f) for f in FIELDS))
    chk('1 表单 14 个字段全部存在（13 可见 + 1 隐藏卡面钟点）',
        bool(present) and all(present.values()), present)
    invisible = ev("(function(){var a=%s;"
                   "return a.filter(function(i){var e=document.getElementById(i);return !e||!e.offsetParent;});})()"
                   % json.dumps([f for f in FIELDS if f != 'm1CardHours']))
    chk('1b 13 个可见字段在「光害」面板里真的看得见', invisible == [], invisible)
    hidden_ok = ev("(function(){var e=document.getElementById('m1CardHours');return e&&e.type==='hidden';})()")
    chk('1c 卡面钟点用隐藏字段：不占版面，也不给观测者改（改了就能抹平差值）', hidden_ok is True, hidden_ok)

    # ---------- ② 卡面钟点随卡冻结 ----------
    ok21, ch21, try21 = set_hour(21)
    ok23, ch23, try23 = set_hour(23.5)
    chk('2 卡面钟点跟着核对卡一起变（21 → 23.5）',
        ok21 and ok23 and ch21 == '21' and ch23 == '23.5',
        {'at21': ch21, 'at23.5': ch23, '内核已收敛': [ok21, ok23], '补发次数': [try21, try23]})

    # ---------- ③ 全绿：必须给判定，且字段全落进记录 ----------
    ok22, _, _ = set_hour(22)
    good = ask()
    chk('3 全条件达标 → 内核给 confirm（预测与实测都取自卡面）',
        bool(good) and good.get('code') == 'confirm' and good.get('diff') == 0 and
        good.get('predicted') == good.get('actual'), good)
    chk('3b 记录带 schema=2 与 16 项协议/复核字段，一个不缺',
        bool(good) and good.get('schema') == 2 and all(k in good for k in (
            'cardHours', 'countAt', 'hourGap', 'darkMin', 'method', 'window', 'block', 'cloud', 'moon',
            'place', 'lat', 'lon', 'coordSrc', 'nelm', 'gaps', 'audit', 'predicted', 'actual')),
        sorted((good or {}).keys()))
    chk('3c 卡面钟点=22、按钟点回填的计数时刻差为 0',
        bool(good) and ok22 and good.get('cardHours') == 22 and good.get('hourGap') == 0,
        {'cardHours': (good or {}).get('cardHours'), 'hourGap': (good or {}).get('hourGap'),
         '内核已收敛': ok22})
    chk('3d 复核字段齐 → audit 空，文字里不出现「待补」',
        bool(good) and good.get('audit') == [] and '复核字段待补' not in good.get('text', ''),
        (good or {}).get('text'))

    # ---------- ④ 七道闸门逐条破坏：数字照样吻合也必须作废 ----------
    BREAK = [
        ('云量', {'cloud': 'few'}), ('月相', {'moon': 'some'}),
        ('暗适应不足', {'dark': '8'}), ('暗适应空', {'dark': ''}),
        ('方法=扫一眼', {'method': 'sweep'}), ('方法空', {'method': ''}),
        ('窗口看了外面', {'window': 'wide'}), ('窗口未确认', {'window': ''}),
        ('有遮挡', {'block': 'built'}), ('遮挡未答', {'block': ''}),
        ('计数时刻填成乱串', {'countAt': 'not-a-time'}),
    ]
    for label, o in BREAK:
        r = ask(**o)
        chk('4 %s → invalid_cond（差 0 颗也不给判定）' % label,
            bool(r) and r.get('code') == 'invalid_cond' and r.get('diff') == 0 and r.get('gaps'),
            {'gaps': (r or {}).get('gaps')})
    r31 = ask(hourGap=31)
    chk('4b 计数时刻比卡面晚 31 分钟 → 作废（预测属于那一刻的天空）',
        bool(r31) and r31.get('code') == 'invalid_cond' and r31.get('hourGap') == 31 and
        any('31' in g for g in (r31 or {}).get('gaps', [])), r31)
    r30 = ask(hourGap=30)
    chk('4c 恰好相差 30 分钟 → 仍在带内（边界实测，不靠感觉）',
        bool(r30) and r30.get('code') == 'confirm' and r30.get('hourGap') == 30, r30)
    # 真·跨 0 点短弧：卡面 23:30，计数到 0:00 —— 直算差 1410 分钟，短弧只差 30
    TODAY = time.strftime('%Y-%m-%d')
    okmid, chmid, trymid = set_hour(23.5)
    rmid = ask(countAt=TODAY + 'T00:00')
    chk('4d 后半夜跨 0 点取短弧（23:30 卡面 vs 00:00 = 差 30 分钟，在带内）',
        bool(rmid) and rmid.get('cardHours') == 23.5 and rmid.get('hourGap') == 30 and
        rmid.get('code') == 'confirm',
        {'cardHours': (rmid or {}).get('cardHours'), 'countAt': (rmid or {}).get('countAt'),
         'hourGap': (rmid or {}).get('hourGap'), '内核已收敛': okmid, '补发次数': trymid})
    rmid1 = ask(countAt=TODAY + 'T00:01')   # 短弧 31 分钟 → 出带
    chk('4d2 同一路径 00:01 → 短弧 31 分钟出带（短弧不放宽协议）',
        bool(rmid1) and rmid1.get('hourGap') == 31 and rmid1.get('code') == 'invalid_cond',
        {'countAt': (rmid1 or {}).get('countAt'), 'hourGap': (rmid1 or {}).get('hourGap')})
    ok22b, _, try22b = set_hour(22)
    r1950 = ask(countAt='2099-01-01T19:50')  # 卡面 22:00 → 真差 130 分钟，必须出带
    chk('4e 计数比卡面早 130 分钟 → 作废（短弧只救跨 0 点，不救乱填）',
        bool(r1950) and ok22b and r1950.get('code') == 'invalid_cond' and r1950.get('hourGap') == 130,
        {'hourGap': (r1950 or {}).get('hourGap'), '内核已收敛': ok22b, '补发次数': try22b})

    # ---------- ⑤ 复核字段缺：只标注，不改判定 ----------
    audit_only = ask(place='', lat='', lon='', coordSrc='', nelm='')
    chk('5 复核字段全缺 → 判定不变（confirm），但 audit 逐条点名且文字标注待补',
        bool(audit_only) and audit_only.get('code') == 'confirm' and
        len(audit_only.get('audit', [])) == 4 and '复核字段待补' in audit_only.get('text', ''),
        {'audit': (audit_only or {}).get('audit'), 'text': (audit_only or {}).get('text')})
    site_src = ask(coordSrc='site')
    chk('5b 坐标来源勾「站点预设场地」→ 复核字段点名（不是观测点）',
        bool(site_src) and site_src.get('code') == 'confirm' and
        any('不是观测点' in g for g in site_src.get('audit', [])), (site_src or {}).get('audit'))
    bad_ne = ask(nelm='9')
    chk('5c NELM 越界（9）→ 复核字段点名，判定不受影响',
        bool(bad_ne) and bad_ne.get('code') == 'confirm' and
        any('NELM' in g for g in bad_ne.get('audit', [])), (bad_ne or {}).get('audit'))

    # ---------- ⑥ 差 > 2 → 推翻；非法输入 → invalid ----------
    pred = ev('(function(){var v=GX.verifyState();return v?v.count:null;})()')
    far = ask(actual=pred + 3)
    chk('6 条件齐 + 实测多 3 颗 → falsify（这条预测被这次观测证伪）',
        bool(far) and far.get('code') == 'falsify' and far.get('diff') == 3, far)
    # invalid 分支：产品正确地「只出文字、不落库」——所以断言看判定框，不看 records[-1]
    neg = ask(actual='-1')
    chk('6b 颗数为负 → 判定框 invalid 且不落库（内核不崩）',
        bool(neg) and neg.get('cls') == 'invalid' and '非负整数' in neg.get('text', '') and
        neg.get('n') == far.get('n'), {'cls': (neg or {}).get('cls'), 'n': (neg or {}).get('n'),
                                       'n_before': (far or {}).get('n')})
    nonum = ask(actual='2.5')
    chk('6c 颗数填小数 2.5 → 判定框 invalid 且不落库（计数只能是整数颗）',
        bool(nonum) and nonum.get('cls') == 'invalid' and nonum.get('n') == far.get('n'),
        {'cls': (nonum or {}).get('cls'), 'n': (nonum or {}).get('n')})
    blank = ask(actual='')
    chk('6d 颗数留空 → 判定框 invalid（不把「没填」当成 0 颗）',
        bool(blank) and blank.get('cls') == 'invalid' and blank.get('n') == far.get('n'),
        {'cls': (blank or {}).get('cls'), 'n': (blank or {}).get('n')})

    # ---------- ⑦ 「计数时间填此刻」按钮 ----------
    nowbtn = ev("(function(){document.getElementById('m1CountAt').value='';"
                "document.getElementById('m1Now').click();"
                "var v=document.getElementById('m1CountAt').value;"
                "return {v:v,len:v.length,ok:/^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}$/.test(v)};})()")
    chk('7 「计数时间填此刻」写出合法 datetime-local 串',
        bool(nowbtn) and nowbtn.get('ok') is True and nowbtn.get('len') == 16, nowbtn)

    # ---------- ⑧ 测试数据不留痕（重开页面验，不验当场 DOM 假象） ----------
    ev("(function(){localStorage.removeItem('sidera_m1_records');return 1;})()")
    send('Page.navigate', {'url': PAGE})
    ready = False
    for _ in range(80):
        ready = bool(ev("(function(){return !!(window.GX&&GX.m1State&&window.NAVIGATOR&&window.M1);})()"))
        if ready:
            break
        time.sleep(0.5)
    n = ev("(function(){return GX.m1State().records.length;})()")
    chk('8 重开页面后本机存储为空：取证用例不冒充观测记录', ready and n == 0, {'ready': ready, 'n': n})
    hist = ev("(function(){var h=document.getElementById('m1History');return h?h.textContent:null;})()")
    chk('8b 重开后历史区无残留假记录', hist == '', hist)

    chk('9 全程零未捕获异常', not errs, errs[:4])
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
