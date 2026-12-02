# -*- coding: utf-8 -*-
"""自定义经纬度（设观测点）真浏览器门禁：file:// 直开本地站，走真实控件。

要证的不是「输入框能打字」，而是这五件事：
  ① 站上的天真的按你填的坐标重算——同一天，北京与锦州的卡面方位/仰角/预测颗数必须不同；
  ② 填进去的点进了城市下拉且能来回切（切走再切回，坐标不丢）；
     这一条抓的是真缺陷：登记 places 早于 cityExists 判定 → 选项永远加不进去 → sel.value 静默清空；
  ③ 「一拳宽＝直径 10°」的口径在换点后仍然是 2×内核角半径，卡面文字与字段自洽；
  ④ 非法/越界坐标一律拒收，且越界理由点名「中国范围」（内核按北京时间推算，出了国界这卡就是错的）；
     拒收后站上必须还停在原坐标，不能变成半个换站状态；
  ⑤ 「抄进记录」把站上这一点写进 m1Lat/m1Lon/m1Place，来源只标 site，不冒充现场定位。
测试用例只在内存里跑完就清场，绝不留进 sidera_m1_records。
任何断言失败或出现未捕获异常即 exit 1。

探针自己的坑（上一版就栽在这）：换站是同步生效的，核对卡却要经 queueStarList 的 200ms debounce
才重画。若只等「坐标变了」就读卡，抽到的永远是上一站的陈旧卡——锦州会读出北京的方位，
于是「换了点天没变」和「探针抢跑读到陈旧卡」两种事实在日志里长得一模一样。所以这里加了新鲜度闸门：
卡的读数必须等于此刻内核独立算出的读数，才算这张卡属于当前站点。

进场闸门（wait_ready）不是恒绿，同一版本里被真见过红两次：线上 __SIDERA_VER__=null（app.js 还没执行，
点「跳过开场」是一记空点，片头一直在播）、本地 card.bortle=1（只认 __SIDERA_INTRO__ 旗标，
比 GX.setBortle(8) 早放行约 0.95s）。这两次的判红就是这道闸门存在的理由。
"""
import json, os, subprocess, sys, tempfile, time, urllib.request

sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import site_ver  # noqa: E402  期望版本只有一个来源：磁盘上的 app.js，不是脚本里抄的字面量
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = os.environ.get('URL') or ('file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/'))
KEY = 'qoder.zone' if PAGE.startswith('http') else 'index.html'
PORT = 9600 + (os.getpid() % 170)
# 留痕必须自带环境：本地 file:// 与线上跑出来的断言文本几乎逐字相同，
# 日志里不留 URL，事后根本分不出哪份证据来自哪个环境（归档时两份都叫同一个名字）。
print('# place_probe :: PAGE=%s :: PORT=%d :: %s' % (PAGE, PORT, time.strftime('%Y-%m-%d %H:%M:%S')))
profile = tempfile.mkdtemp(prefix='qmplace')
fails, errs = [], []

drv = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                        '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                        '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                        '--window-size=1280,800', PAGE],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None

# 锦州观测点（用户实测地）
JZ_LAT, JZ_LON = 41.1042, 121.1069

STATE = ("(function(){var st=GROUND.state();var v=GX.verifyState();"
         "var sel=document.getElementById('citySel');"
         "var opts=[];for(var i=0;i<sel.options.length;i++)opts.push(sel.options[i].value);"
         "return {lat:st.lat,lon:st.lon,city:st.city,hours:st.hours,"
         "sel:sel.value,opts:opts,tag:document.getElementById('placeTag').textContent,"
         "msg:document.getElementById('placeMsg').textContent,"
         "cls:document.getElementById('placeMsg').className,"
         "card:v?{name:v.name,az:Math.round(v.az),alt:Math.round(v.alt),count:v.count,"
         "fist:v.fist,r:v.r,bortle:v.bortle,limit:+v.limit.toFixed(2)}:null};})()")

# 在页内把一串文本灌进 #placeIn 并点「定址并换天」
APPLY = r"""(function(){
  var inp=document.getElementById('placeIn');
  inp.value=%s;
  document.getElementById('btnPlaceGo').click();
  return 1;
})()"""


def jsstr(s):
    return json.dumps(s, ensure_ascii=False)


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
                d = (m.get('exception') or {}).get('description') or m.get('text') or ''
                errs.append(str(d)[:200])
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

    def state():
        return ev(STATE)

    # 与核对卡同一内核、同一时刻独立算一遍窗口读数，只拿来当「这张卡画新了没有」的判据
    LIVE = ("(function(){var G=window.GROUND,c=G.brightest(30),a=null,i;"
            "for(i=0;i<c.length;i++){if(c[i].alt>=25&&c[i].alt<=75){a=c[i];break;}}"
            "if(!a)a=c.length?c[0]:null;var w=a?G.windowCount(a.i):null;"
            "return w?{az:w.az,alt:w.alt,count:w.count,bortle:w.bortle}:null;})()")

    def wait_fresh(budget=20.0):
        """换站同步生效，核对卡却要等 200ms debounce 才重画：只等「坐标变了」就读卡，
        抽到的必然是上一站的陈旧卡（上一版探针就是这么把锦州读成北京的）。
        所以判据是卡面读数 == 内核此刻独立算出的读数，容 1° 整数化误差。"""
        t0, got, live = time.time(), None, None
        while time.time() - t0 < budget:
            got, live = state(), ev(LIVE)
            c = (got or {}).get('card')
            if c and live and abs(c['az'] - live['az']) < 1.0 and \
               abs(c['alt'] - live['alt']) < 1.0 and c['count'] == live['count']:
                return True, got, live
            time.sleep(0.4)
        return False, got, live

    # ---------- 0 进场闸门 + 版本自证 ----------
    def wait_ready(budget=90.0):
        """线上首屏要拉 three.js + 星表，app.js 可能比探针晚到十几秒：脚本还没跑起来时点
        #introSkip 是一记空点，片头会一直播下去。而片头自带叙事 Bortle（1→9→1，app.js 的
        introTick），卡面预测颗数跟着在 3 ↔ 50 之间漂——拿这种页面当被测页面，门禁红了都说不清
        是谁的错（上一版线上跑就是这么红的：整场 bortle 读数全在漂，本地却是稳的 8）。
        所以先等「app.js 已执行 + 片头已结束 + 光害停在片头收束的 8 档」，再开始断言；
        期间反复补点跳过直到它生效。注意 __SIDERA_INTRO__ 是在 endIntro 开头就翻false 的，
        而 GX.setBortle(8) 在其后嵌套 setTimeout 里（实测晚约 0.95s）——只认那个旗标会提前放行，
        抽到一张 Bortle 还在 1 的卡，后面每张卡的预测颗数都和 8 档那次差一个量级。
        判据因此钉在内核真正落定的读数上，不钉在「退场动画开始了吗」。"""
        t0, r = time.time(), None
        while time.time() - t0 < budget:
            r = ev("(function(){return {ver:window.__SIDERA_VER__||null,"
                   "intro:(window.__SIDERA_INTRO__===undefined?null:!!window.__SIDERA_INTRO__),"
                   "b:(window.GROUND&&window.GROUND.state)?window.GROUND.state().bortle:null,"
                   "m1:!!(window.M1&&window.M1.parsePlace),"
                   "gr:!!(window.GROUND&&window.GROUND.setPlace)};})()")
            if r and r.get('ver') and r.get('intro') is False and r.get('b') == 8:
                return True, r
            if r and r.get('ver'):
                ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
            time.sleep(0.5)
        return False, r

    ev("(function(){localStorage.clear();var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    ready, rd = wait_ready()
    EXPECT_VER = site_ver.from_disk(ROOT)
    chk('0 进场闸门：app.js 已执行、片头退完且光害落在 8 档，版本戳就是磁盘上的 %s' % EXPECT_VER,
        ready and (rd or {}).get('ver') == EXPECT_VER, rd)
    ev("(function(){var b=document.querySelector('#nav button[data-sec=\"light\"]');if(b)b.click();return 1;})()")
    mods = {'M1': (rd or {}).get('m1'), 'GR': (rd or {}).get('gr')}
    chk('0b 内核把 parsePlace / setPlace 都挂了出来（缺一个就是纯函数没接进产品）',
        mods.get('M1') is True and mods.get('GR') is True, mods)

    ok0, base, _ = wait_fresh()
    # 片头收束时产品把光害定在 8（城区默认）；这里必须是 8——又不是 1/9 才说明后面每张卡读的是
    # 一个停下来的天，而不是仍在放片头、Bortle 还在自己爬的那张卡。
    chk('1 默认预设站先出一张可核对的卡（且光害已停在片头收束的 8 档）',
        ok0 and (base or {}).get('card') and base['card'].get('bortle') == 8, base)

    # ---------- ② 控件存在 + 折叠开关 ----------
    ui = ev("(function(){var b=document.getElementById('btnPlace'),x=document.getElementById('placeBox');"
            "var vis=function(e){return !!e&&!!e.offsetParent;};"
            "return {btn:vis(b),boxOpen:vis(x)};})()")
    chk('2 「设观测点经纬度」按钮可见，展开框默认收起',
        ui and ui.get('btn') is True and ui.get('boxOpen') is False, ui)
    ev("(function(){document.getElementById('btnPlace').click();return 1;})()")
    opened = ev("(function(){var x=document.getElementById('placeBox');"
                "return !!x&&x.style.display!=='none'&&!!x.offsetParent;})()")
    chk('2b 点一下真的展开（用 inline display 切，hidden 会被作者 CSS 盖掉）', opened is True, opened)

    # ---------- ① 换点后站上的天按新坐标重算 ----------
    label = '%.2f°N %.2f°E' % (JZ_LAT, JZ_LON)
    ev(APPLY % jsstr('%.4f, %.4f' % (JZ_LAT, JZ_LON)))
    ok1, jz, live_jz = wait_fresh()
    ok1 = ok1 and abs(jz['lat'] - JZ_LAT) < 1e-6 and abs(jz['lon'] - JZ_LON) < 1e-6
    chk('3 填「41.1042, 121.1069」→ 内核站点坐标变成锦州，且卡面是这一点的新读数（不是陈旧卡）', ok1,
        {'state': [jz.get('lat') if jz else None, jz.get('lon') if jz else None], 'live': live_jz})
    chk('3b 好结果用 good 样式回执，不是静默换站',
        bool(jz) and 'good' in (jz.get('cls') or '') and '已换到' in (jz.get('msg') or ''),
        {'msg': (jz or {}).get('msg'), 'cls': (jz or {}).get('cls')})
    bc, jc = (base or {}).get('card') or {}, (jz or {}).get('card') or {}
    moved = jc and bc and (jc['az'] != bc['az'] or jc['alt'] != bc['alt'] or jc['count'] != bc['count'])
    chk('4 同一天的卡面按锦州重算（方位/仰角/预测颗数至少一项变了）', bool(moved),
        {'北京': bc, '锦州': jc})
    chk('4b 卡面上的锚定星仍然叫得出名字且给了预测颗数（换点没把卡算空）',
        bool(jc) and jc.get('count') is not None and bool(jc.get('name')), jc)
    chk('4c 极限星等随点/时刻自洽（同一 Bortle 下等级不变）',
        bool(bc) and bool(jc) and jc.get('bortle') == bc.get('bortle'),
        {'bortle': [bc.get('bortle'), jc.get('bortle')]})

    # ---------- ③ 一拳宽口径不漂移 ----------
    chk('5 「一拳宽」仍是内核角半径的 2 倍（直径 10°，换点后口径没漂）',
        bool(jc) and abs(jc['fist'] - 2 * jc['r']) < 1e-9 and jc['fist'] == 10, jc)
    card_txt = ev("(function(){var e=document.getElementById('verifyCard');"
                  "return e?e.textContent:'';})()")
    chk('5b 卡面文字里真的写了这一点算出的方位与颗数，且与字段一致',
        bool(jc) and ('%d°' % jc['az']) in card_txt and (str(jc['count']) + ' 颗') in card_txt,
        card_txt[:260])

    # ---------- ② 选项入列 + 来回切换 ----------
    chk('6 自定义点进了城市下拉并且是当前选中项（抓到「选项永远加不进去」那条缺陷）',
        bool(jz) and label in (jz.get('opts') or []) and jz.get('sel') == label,
        {'sel': (jz or {}).get('sel'), 'opts': (jz or {}).get('opts')})
    chk('6b 标签区说明这是自定义点，不假装是预设城市',
        bool(jz) and '自定义点' in (jz.get('tag') or ''), (jz or {}).get('tag'))
    # 切回预设北京
    ev("(function(){var s=document.getElementById('citySel');s.value='北京';"
       "s.dispatchEvent(new Event('change',{bubbles:true}));return 1;})()")
    ok2, bj, live_bj = wait_fresh()
    ok2 = ok2 and bj.get('city') == '北京' and abs(bj['lat'] - 39.9042) < 1e-3
    chk('7 从下拉切回预设「北京」→ 坐标与卡都回到北京', ok2,
        {'lat': (bj or {}).get('lat'), 'city': (bj or {}).get('city'),
         'card': (bj or {}).get('card'), 'live': live_bj})
    # 再切回锦州
    ev("(function(){var s=document.getElementById('citySel');s.value=%s;"
       "s.dispatchEvent(new Event('change',{bubbles:true}));return 1;})()" % jsstr(label))
    ok3, jz2, _ = wait_fresh()
    ok3 = ok3 and abs(jz2['lat'] - JZ_LAT) < 1e-6 and abs(jz2['lon'] - JZ_LON) < 1e-6
    chk('7b 自定义点切走还能切回来，坐标与卡面完全复现（选项不是摆设）',
        ok3 and (jz2 or {}).get('card') == jc, {'again': (jz2 or {}).get('card'), 'first': jc})

    # ---------- ④ 非法与越界一律拒收，且不破坏当前站点 ----------
    BAD = [
        ('经纬度粘连成 41.10.5', '41.10.5, 121', None),
        ('两个数都留 0（几内亚湾）', '0, 0', '中国范围'),
        ('纬度 91 不存在', '91, 121', None),
        ('只给一个数', '41.10', '两个'),
        ('整串没数字', '锦州', '两个'),
        ('越界到境外北边', '54.1, 121', '中国范围'),
        ('越界到境外东边', '41.1, 137.5', '中国范围'),
    ]
    for name, raw, need in BAD:
        ev(APPLY % jsstr(raw))
        time.sleep(0.5)
        s = state()
        ok = bool(s) and 'bad' in (s.get('cls') or '') and s.get('msg') and \
            abs(s['lat'] - JZ_LAT) < 1e-6 and abs(s['lon'] - JZ_LON) < 1e-6 and s.get('sel') == label
        if need:
            ok = ok and need in s.get('msg', '')
        chk('8 拒收「%s」：给 bad 回执 + 站仍停在锦州（不留半换站状态）%s'
            % (name, '，并点名中国范围' if need else ''), bool(ok),
            {'msg': (s or {}).get('msg'), 'lat': (s or {}).get('lat'), 'sel': (s or {}).get('sel')})
    # 中文全标记必须认得，且顺序颠倒也要认
    ev(APPLY % jsstr('东经 %.4f，北纬 %.4f' % (JZ_LON, JZ_LAT)))
    time.sleep(0.5)
    s_cn = state()
    chk('8b 「东经…，北纬…」（经在前 + 中文全标记 + 全角逗号）照样解析对',
        bool(s_cn) and abs(s_cn['lat'] - JZ_LAT) < 1e-6 and abs(s_cn['lon'] - JZ_LON) < 1e-6,
        {'lat': (s_cn or {}).get('lat'), 'lon': (s_cn or {}).get('lon'), 'city': (s_cn or {}).get('city')})

    # ---------- ⑤b 新鲜度闸门的反向对照：证明这道闸门真的能变红 ----------
    # 「换点后天没变」与「探针抢跑读到陈旧卡」在日志里长得一模一样，所以闸门本身必须验它能拦。
    # 造一个确定性的「卡片不刷新」故障：把 GX.verifyState 冻在锦州那张卡，再把站切回北京——
    # 内核读数会变、卡面读数不变，闸门必须判红；解冻后必须立刻判绿（不是永久红）。
    ev("(function(){window.__FROZEN__=GX.verifyState;"
       "window.__OLDCARD__=GX.verifyState();GX.verifyState=function(){return window.__OLDCARD__;};return 1;})()")
    ev("(function(){var s=document.getElementById('citySel');s.value='北京';"
       "s.dispatchEvent(new Event('change',{bubbles:true}));return 1;})()")
    time.sleep(2.0)                      # 给 debounce 与重算留足时间：此时卡面「本该」已经新了
    red_ok, red_s, red_l = wait_fresh(budget=4.0)
    chk('9a 反向对照：卡面冻在上一站、内核已回北京 → 闸门必须判红',
        red_ok is False and bool((red_s or {}).get('card')) and bool(red_l) and
        abs(red_s['card']['az'] - red_l['az']) >= 1.0,
        {'闸门判红': red_ok, '卡面(陈旧)': (red_s or {}).get('card'), '内核(此刻)': red_l})
    ev("(function(){if(window.__FROZEN__){GX.verifyState=window.__FROZEN__;"
       "delete window.__FROZEN__;delete window.__OLDCARD__;}return 1;})()")
    green_ok, green_s, green_l = wait_fresh(budget=10.0)
    chk('9b 解冻后同一判据立刻转绿（闸门不是恒红，判红确实是「卡面 ≠ 内核」触发的）',
        green_ok is True and green_s.get('city') == '北京',
        {'闸门判绿': green_ok, 'card': (green_s or {}).get('card'), 'live': green_l})

    # 反向对照把站留在了北京，下面要验「抄进记录」得先回锦州
    ev("(function(){var s=document.getElementById('citySel');s.value=%s;"
       "s.dispatchEvent(new Event('change',{bubbles:true}));return 1;})()" % jsstr(label))
    bk_ok, bk, _ = wait_fresh()
    chk('9c 对照做完还能干净地回到自定义点（对照不污染被测状态）',
        bk_ok and abs(bk['lat'] - JZ_LAT) < 1e-6 and abs(bk['lon'] - JZ_LON) < 1e-6,
        {'lat': (bk or {}).get('lat'), 'card': (bk or {}).get('card')})

    # ---------- ⑥ 抄进记录 ----------
    ev("(function(){var b=document.querySelector('#nav button[data-sec=\"light\"]');if(b)b.click();return 1;})()")
    time.sleep(0.8)
    ev("(function(){document.getElementById('m1FillPlace').click();return 1;})()")
    fill = ev("(function(){return {p:m1Place.value,lat:m1Lat.value,lon:m1Lon.value,"
              "cs:m1CoordSrc.value,msg:m1FillMsg.textContent,cls:m1FillMsg.className};})()")
    chk('10 「抄进记录」把站上锦州这一点写进地点/纬度/经度三格',
        bool(fill) and abs(float(fill['lat']) - JZ_LON) > 1 and
        abs(float(fill['lat']) - JZ_LAT) < 1e-4 and abs(float(fill['lon']) - JZ_LON) < 1e-4 and
        ('%.2f°N' % JZ_LAT) in fill['p'], fill)
    chk('10b 来源只标 site，并明说这不算现场定位（不拿「站上有的」冒充「实测到的」）',
        bool(fill) and fill['cs'] == 'site' and '现场定位' in fill['msg'] and 'good' in fill['cls'],
        fill)

    # ---------- ⑦ 假数据不留痕 ----------
    n = ev("(function(){var r=GX.m1State().records;return r.length;})()")
    chk('11 全程没往观测记录里写过一条（站点存储仍为空）', n == 0, {'records': n})
    chk('12 全程零未捕获异常', not errs, errs[:4])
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
