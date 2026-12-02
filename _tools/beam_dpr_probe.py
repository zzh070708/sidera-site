#!/usr/bin/env python3
"""蓝圈指星在高分屏（dpr≠1）下错位的取证（用户报「点北河二、圈住别处」）。

★ 方法要点（这条决定本脚本有没有取证能力）：
  缺陷是「画布的 **CSS 显示盒** 比视口大 DPR 倍」，而 canvas 的 **位图** 本身按 CSS
  像素坐标绘制、完全正确。所以 getImageData 反查圈心 **看不见这个缺陷**——它量的是
  位图，不是屏幕。必须两道：
    门禁 A：直接量 #xzLayer 的 getBoundingClientRect() / innerWidth，比值 ≠ 1 即整层被拉伸。
    门禁 B：真截图（CDP 抓合成后的屏幕像素），在「应有位」与「DPR 错展位」各取环形邻域
            统计蓝圈像素做**配对**比较——同图同星野，只有中心假设不同，误检两边对称。
  前提：候选星必须让「错展位」也落在画面内，否则 B 退化成「错展位本来啥也没有」的假绿。

用法：python beam_dpr_probe.py [URL]   不带参数 = 本地 file://
"""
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
from websocket import create_connection  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
DSF = 1.5
PAGE = sys.argv[1] if len(sys.argv) > 1 else (
    'file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/'))
PORT = 9700 + (os.getpid() % 70)
profile = tempfile.mkdtemp(prefix='xzbeam_')
tmpdir = tempfile.mkdtemp(prefix='xzshot_')
proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--force-device-scale-factor=' + str(DSF), '--window-size=2560,1528', PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
fails = []


def note(ok, msg):
    print(('  PASS ' if ok else '  FAIL ') + msg)
    if not ok:
        fails.append(msg)


def ffmpeg():
    try:
        import imageio_ffmpeg
        p = imageio_ffmpeg.get_ffmpeg_exe()
        if p and os.path.exists(p):
            return p
    except Exception:
        pass
    for cand in (os.path.join(os.path.dirname(os.path.abspath(sys.executable)), 'ffmpeg.exe'), 'ffmpeg'):
        try:
            subprocess.run([cand, '-version'], capture_output=True, check=True)
            return cand
        except Exception:
            continue
    return None


try:
    key = 'qoder.zone' if PAGE.startswith('http') else 'index.html'
    target = None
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
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=240)
    mid = [0]

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == mid[0]:
                if 'error' in m:
                    raise SystemExit('CDP %s -> %s' % (method, json.dumps(m['error'])[:200]))
                return m

    def ev(expr, aw=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': aw})
        return r.get('result', {}).get('result', {}).get('value')

    def wait(fn, secs, label):
        t0 = time.time()
        while time.time() - t0 < secs:
            try:
                if fn():
                    return True
            except Exception:
                pass
            time.sleep(0.4)
        print('  超时：%s' % label)
        return False

    send('Page.enable')
    send('Runtime.enable')
    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    if not wait(lambda: ev("(function(){var n=window.NAVIGATOR;return n&&n.state().alive?1:0;})()") == 1,
                150, 'NAVIGATOR alive'):
        raise SystemExit('FAIL 领航员没起来')

    # ---------- 门禁 A：覆盖层显示盒 ----------
    geo = ev("""(function(){
      var l=document.getElementById('xzLayer'); var r=l.getBoundingClientRect();
      return {dpr:devicePixelRatio, iw:innerWidth, ih:innerHeight,
              attrW:l.width, attrH:l.height, cssW:+r.width.toFixed(1), cssH:+r.height.toFixed(1),
              ratioW:+(r.width/innerWidth).toFixed(4), ratioH:+(r.height/innerHeight).toFixed(4)};})()""")
    print('画布几何：', json.dumps(geo, ensure_ascii=False))
    note(geo['dpr'] > 1.01, '本次确实在缩放屏上取证（devicePixelRatio=%s；dpr=1 取证无效）' % geo['dpr'])
    note(abs(geo['ratioW'] - 1) < 0.002 and abs(geo['ratioH'] - 1) < 0.002,
         '门禁A：#xzLayer 显示盒 = 视口（实测 %.4f / %.4f，>1 即整层被拉伸）' % (geo['ratioW'], geo['ratioH']))

    # ---------- 进入自由领航（narrate 只在 free 下接话）----------
    ev("document.getElementById('xzPlanFree').click()")
    wait(lambda: ev("(function(){return NAVIGATOR.state().free?1:0;})()") == 1, 25, 'free')
    # 光 free 还不够：领航员进场时要先在宇宙幕飞一段，GX.mode() 这时仍是 'space'。
    # 而「点空白天区」那条链路第一道门就是 isGround()——空间幕里点什么都不应答，
    # 于是 beam 恒为 -1，测出来的是「时机没到」而不是「圈指错了」。必须等落到地面幕。
    if not wait(lambda: ev("(function(){return GX.mode()==='ground'?1:0;})()") == 1, 60, 'GX.mode()===ground'):
        raise SystemExit('FAIL 60s 内没落到地面幕（%s），指星链路此时不会被点击触发' % ev('GX.mode()'))
    # narrate 前先看 pickInfo 的脸色，而 pickInfo 会把「落在侧面板那一条竖带里」的星判为不可讲，
    # 所以先把面板关掉再筛候选。（更正：本探针最初那次「北落师门 这会儿在地平线下或画面外」
    # 并不是被面板挤掉的 0.1px，而是那颗星根本不在视野里——见下面 GROUND.pick 反证那一段。）
    ev("(function(){var p=document.getElementById('panel');"
       "if(p&&p.classList.contains('open')){var c=document.getElementById('panelClose');if(c)c.click();}return 1;})()")
    time.sleep(1.2)

    # ---------- 先按用户的原话复现一次：点名「北河二」（双子座），转过去点它 ----------
    # 泛筛亮星只能证明「某颗星圈对了」；用户报的是具体那一颗，能点名就照点名打。
    named = ev("""(function(){
      var want=['北河二','北河三','五车二','织女一','参宿四'], bl=GROUND.brightest(220);
      for(var w=0;w<want.length;w++){
        for(var k=0;k<bl.length;k++){
          var nm=''; try{ nm=GX.__starZh(bl[k].i); }catch(e){}
          if(nm===want[w]) return {i:bl[k].i, name:want[w], alt:bl[k].alt, az:bl[k].az};
        }
      }
      return null;})()""")
    tg = None
    if named:
        aim = ev("""(function(i){
          var w=GROUND.whereIs(i); if(!w||!w.up) return {why:'不在地平线上'};
          GROUND.setYaw(w.az);                                  /* 绝对水平朝向（度）落位 */
          GROUND.look(0, (w.alt - GROUND.state().pitch) * 5.133); /* 0.0034rad/px → 度差换算成 dy */
          return {alt:+w.alt.toFixed(1), az:+w.az.toFixed(1)};})(%d)""" % named['i'])
        settled = wait(lambda: ev("""(function(){var p=GROUND.screenOf(%d);
            if(!p||!p.front) return 0;
            var q=window.__lastPos; window.__lastPos={x:p.x,y:p.y};
            return q&&Math.abs(q.x-p.x)<0.5&&Math.abs(q.y-p.y)<0.5?1:0;})()""" % named['i']), 20, '相机落位')
        ok = ev("""(function(i,dpr){var p=GROUND.screenOf(i);
            if(!p||!p.front) return null;
            if(p.x<120||p.y<160||p.x>innerWidth-120||p.y>innerHeight-180) return null;
            if(p.x*dpr>innerWidth-80||p.y*dpr>innerHeight-90) return null;
            var el=document.elementFromPoint(p.x,p.y); if(!el||el.id!=='c') return null;
            var pk=GROUND.pick(p.x,p.y); if(!pk) return null;
            if(pk.i!==i){var q=GROUND.screenOf(pk.i); if(!q||Math.hypot(q.x-p.x,q.y-p.y)>4) return null;}
            var w=GROUND.whereIs(i);
            return {i:i, mag:+w.mag.toFixed(2), alt:Math.round(w.alt), az:Math.round(w.az),
                    x:+p.x.toFixed(1), y:+p.y.toFixed(1)};}) (%d,%s)""" % (named['i'], geo['dpr'])) if settled else None
        print('点名复现：「%s」idx=%d 转过去 alt=%s az=%s → %s'
              % (named['name'], named['i'], (aim or {}).get('alt'), (aim or {}).get('az'),
                 '已就位可点' if ok else '不可点（%s），退回泛筛' % json.dumps(aim, ensure_ascii=False)))
        if ok:
            tg = ok
            tg['name'] = named['name']

    # ---------- 选一颗「正确位与错展位都在画面里、且过 pickInfo 口径」的真实亮星 ----------
    pick = ev("""(function(dpr){
      var bl=GROUND.brightest(40), out=[];
      var pn=document.getElementById('panel');
      var pr=(pn&&pn.classList.contains('open'))?pn.getBoundingClientRect():null;
      for(var k=0;k<bl.length;k++){
        var i=bl[k].i, p=GROUND.screenOf(i);
        if(!p||!p.front) continue;
        /* pickInfo 的边距：x∈(28,W-28)、y∈(62,H-96)，这里各留 40px 余量防抖 */
        if(p.x<120||p.y<160||p.x>innerWidth-120||p.y>innerHeight-180) continue;
        if(pr&&p.x>pr.left-24&&p.y>pr.top-10&&p.y<pr.bottom+10) continue;
        /* 必须真的能点到星：命中测试拿到的元素要是画布本体，
           否则 CDP 点击会被 HUD/浮签吞掉，测不到用户那条真实链路 */
        var el=document.elementFromPoint(p.x,p.y);
        if(!el||el.id!=='c') continue;
        /* 决定性的一道：用产品自己的拾取口径 GROUND.pick 反证这个投影位是真的。
           screenOf 的 front 只是 q.z<1，相机背后的点经透视除法后照样能落进边距里
           （实测 idx168：front=true、CSS(665.9,441.7) 完全在框内，却根本不在视野里，
           点下去内核报「没点中」——上一版门禁就是这么红的，红的是选星，不是指星）。
           pick 拿不到星的候选一律不要。同一天区常有两条几乎重合的条目（661/639 差 0.1px），
           所以只要求「点中得到」并且落点距本星 ≤4px，不要求 idx 全等。*/
        var pk=GROUND.pick(p.x,p.y);
        if(!pk) continue;
        if(pk.i!==i){ var q=GROUND.screenOf(pk.i);
          if(!q||Math.hypot(q.x-p.x,q.y-p.y)>4) continue; }
        /* 错展位 = 正确位 × dpr。两个都必须在画面内，否则门禁B 的配对比较不成立 */
        if(p.x*dpr>innerWidth-80||p.y*dpr>innerHeight-90) continue;
        out.push({i:i, mag:bl[k].mag, alt:Math.round(bl[k].alt), az:Math.round(bl[k].az),
                  x:+p.x.toFixed(1), y:+p.y.toFixed(1)});
        if(out.length>=5) break;
      }
      return out;})(%s)""" % geo['dpr'])
    print('可点候选：', json.dumps(pick, ensure_ascii=False))
    if tg is None:
        if not pick:
            raise SystemExit('FAIL 内核没交出「双位都在画面内」的可见亮星（换观测地/换 Bortle 再试）')
        tg = pick[0]
    print('目标星 idx=%d 视星等 %.2f 方位 %d° 高度 %d° CSS(%.1f,%.1f)%s'
          % (tg['i'], tg['mag'], tg['az'], tg['alt'], tg['x'], tg['y'],
             '（点名复现：「%s」）' % tg['name'] if tg.get('name') else ''))

    # ---------- 真实点击：CDP 可信事件，走 engine.js 的 click→GROUND.pick→GX.onSelect ----------
    # 点击前就地重读一次投影并让内核自己反证「这个点还点不点得中」。
    # 这一条同时是根因判据，不是放宽断言：就位校验与点击之间隔着一次泛筛求值，
    # 软件渲染下单帧好几秒、天球一直在转，星会挪。
    #   挪了（pick 到新位能点中）→ 是「时机」问题，用最新位点打，判定照旧；
    #   没挪却点不中 → 才是「拾取口径」问题，那才需要改产品代码。
    # 点击前必须证明「天球在这一刻是停的」，而不是只证明「两次取样差得小」。
    # 上一版只重读一次就落点，线上实测栽了：重读打印 drift=0（相邻取样只差 0.0px）
    # 但同一颗星在 0.6 秒里走了 61px——相邻差小 ≠ 不动，天球还在转时点下去必然落在身后。
    # 判据因此改成「同一颗星在 0.6 秒内的真实位移 <1.5px」才允许落点，
    # 并且整条（重读→点击→收束）最多试三次；判据本身一个字没放宽（仍是 beam 距点击位 ≤30px）。
    READ = """(function(i){var p=GROUND.screenOf(i);
      if(!p||!p.front) return {why:'投影不可用'};
      var pk=GROUND.pick(p.x,p.y), el=document.elementFromPoint(p.x,p.y);
      return {x:+p.x.toFixed(1), y:+p.y.toFixed(1), pick:pk?pk.i:-1, el:el?el.id:'(null)',
              hit:(pk&&pk.i===i&&el&&el.id==='c')?1:0};})(%d)""" % tg['i']

    def mouse(typ, x, y):
        send('Input.dispatchMouseEvent', {'type': typ, 'x': x, 'y': y, 'button': 'left',
                                          'clickCount': 1, 'buttons': 1 if typ == 'mousePressed' else 0})

    def beam_now():
        return ev("(function(){var s=NAVIGATOR.state();var b=s.beam;"
                  "var p=(b>=0&&GROUND.screenOf(b))?GROUND.screenOf(b):null;"
                  "return {b:b, x:p&&p.x, y:p&&p.y, cap:(s.cap||'').slice(0,26)};})()")

    # 点中的必须是「被点的那颗星」——星表里同一天区可能有两条几乎重合的条目
    # （实测 661/639 五车二 A/B 差 0.1px），所以断言的是**距离**而不是 idx 全等。
    hit = None
    for attempt in range(1, 4):
        a0 = ev(READ)
        time.sleep(0.6)
        b0 = ev(READ)
        step = None
        if a0 and b0 and 'x' in a0 and 'x' in b0:
            step = ((b0['x'] - a0['x']) ** 2 + (b0['y'] - a0['y']) ** 2) ** 0.5
        print('第 %d 次落点前：最新位=%s 内核反证 pick=%s 顶层元素=%s；0.6 秒内自转位移=%s px'
              % (attempt, json.dumps([b0.get('x'), b0.get('y')] if b0 else None),
                 b0.get('pick') if b0 else None, b0.get('el') if b0 else None,
                 None if step is None else round(step, 1)))
        if not (b0 and b0.get('hit') == 1):
            note(False, '第 %d 次：内核自己都说这个点取不到本星（pick=%s），先等天球转到位'
                 % (attempt, b0.get('pick') if b0 else None))
            time.sleep(2.5)
            continue
        if step is None or step > 1.5:
            print('  天球还在转（0.6 秒走了 %s px），带着过期坐标点下去只会量到「时机」——等它停'
                  % (None if step is None else round(step, 1)))
            time.sleep(2.0)
            continue
        tg['x'], tg['y'] = b0['x'], b0['y']
        mouse('mouseMoved', tg['x'], tg['y'])
        mouse('mousePressed', tg['x'], tg['y'])
        mouse('mouseReleased', tg['x'], tg['y'])
        t0 = time.time()
        while time.time() - t0 < 20:
            bn = beam_now()
            if bn and bn.get('b') is not None and bn['b'] >= 0:
                d = ((bn['x'] - tg['x']) ** 2 + (bn['y'] - tg['y']) ** 2) ** 0.5
                if d <= 30:
                    hit = bn
                    break
            time.sleep(0.4)
        if hit is not None:
            break
        last = beam_now()
        print('  第 %d 次点击没收束（beam=%s 语泡=「%s」）' % (attempt, last.get('b'), last.get('cap')))

    how = '真实点击'
    if hit is None:
        last = beam_now()
        note(False, '真实点击没束住星（beam=%s 语泡=「%s」），改用 GX.onSelect 兜底把几何验完'
             % (last.get('b'), last.get('cap')))
        how = 'GX.onSelect 兜底'
        ev("(function(){if(GX&&GX.onSelect)GX.onSelect({kind:'star',i:%d});return 1;})()" % tg['i'])
        t0 = time.time()
        while time.time() - t0 < 12 and hit is None:
            bn = beam_now()
            if bn and bn['b'] >= 0 and ((bn['x'] - tg['x']) ** 2 + (bn['y'] - tg['y']) ** 2) ** 0.5 <= 30:
                hit = bn
            else:
                time.sleep(0.4)
    note(hit is not None, '%s：蓝圈束住了点击位 30px 内的那颗星（beam=%s）'
         % (how, hit and hit['b']))
    if hit is None:
        raise SystemExit('FAIL 无论如何都没能束星，几何比对无法进行')
    time.sleep(2.0)

    exp = ev("(function(){var s=NAVIGATOR.state();var p=GROUND.screenOf(s.beam);var z='';"
             "try{z=GX.__starZh(s.beam);}catch(e){}"
             "return {beam:s.beam, zh:z, x:p&&p.x, y:p&&p.y, front:p&&p.front,"
             "cap:(s.cap||'').slice(0,30), err:s.err};})()")
    print('指星状态：', json.dumps(exp, ensure_ascii=False))
    note(not exp.get('err'), 'navigator 本帧无异常（__NAV_ERR=%s）' % exp.get('err'))
    if tg.get('name'):
        note(exp.get('zh') == tg['name'],
             '点名一致：转过去点的是「%s」，圈住并讲到的是「%s」'
             '（语泡只报最近条目，星表同位重复会念成 HYG #xxxx，那也是「指不准」）'
             % (tg['name'], exp.get('zh')))
    if not (exp.get('x') and exp.get('front')):
        raise SystemExit('FAIL 该星此刻投影不可用，无法比对')

    # ---------- 门禁 B：真截图上找蓝圈像素 ----------
    shot = send('Page.captureScreenshot', {'format': 'png'})['result']['data']
    png = os.path.join(tmpdir, 'beam.png')
    with open(png, 'wb') as f:
        f.write(base64.b64decode(shot))
    ff = ffmpeg()
    if not ff:
        raise SystemExit('FAIL 找不到 ffmpeg，无法解码截图（门禁B 不允许跳过）')
    raw = os.path.join(tmpdir, 'beam.raw')
    subprocess.run([ff, '-y', '-loglevel', 'error', '-i', png,
                    '-f', 'rawvideo', '-pix_fmt', 'rgb24', raw], check=True)
    info = subprocess.run([ff, '-hide_banner', '-i', png], capture_output=True, text=True)
    m = re.search(r'Video:.*?(\d{3,5})x(\d{3,5})', info.stderr)
    IW, IH = int(m.group(1)), int(m.group(2))
    data = open(raw, 'rb').read()
    print('截图：%dx%d  raw=%d 期望=%d' % (IW, IH, len(data), IW * IH * 3))
    if len(data) < IW * IH * 3:
        raise SystemExit('FAIL 解码尺寸不符，比对无效')
    scale = IW / float(geo['iw'])

    def probe(cx, cy, half=58):
        """环形邻域内的蓝圈像素统计（cx/cy 用图像像素）。"""
        x0, x1 = max(0, int(cx - half)), min(IW, int(cx + half))
        y0, y1 = max(0, int(cy - half)), min(IH, int(cy + half))
        n = sx = sy = 0
        for y in range(y0, y1):
            row = (y * IW) * 3
            for x in range(x0, x1):
                o = row + x * 3
                R, G, B = data[o], data[o + 1], data[o + 2]
                if B >= 170 and B - R >= 25 and B - G >= 18 and G >= R + 8 and R <= 215:
                    n += 1
                    sx += x
                    sy += y
        if not n:
            return {'n': 0}
        return {'n': n, 'x': round(sx / n, 1), 'y': round(sy / n, 1)}

    a = probe(exp['x'] * scale, exp['y'] * scale)
    # 软件渲染下一帧好几秒，星会跟着天球转：截图前后各读一次投影，取更强的那个邻域，
    # 免得把「抓帧期间星挪了」误判成「圈指错了」。
    post = ev("(function(){var p=GROUND.screenOf(NAVIGATOR.state().beam);return p&&{x:p.x,y:p.y};})()")
    if post:
        pa = probe(post['x'] * scale, post['y'] * scale)
        print('截图前应有位邻域：', json.dumps(a), ' 截图后应有位邻域：', json.dumps(pa))
        if pa.get('n', 0) > a.get('n', 0):
            a, exp_now = pa, post
        else:
            exp_now = exp
    else:
        exp_now = exp
    bx, by = exp['x'] * geo['dpr'] * scale, exp['y'] * geo['dpr'] * scale
    b = probe(bx, by)
    print('应有位 (CSS %.1f,%.1f) 邻域蓝圈像素：' % (exp_now['x'], exp_now['y']), json.dumps(a))
    print('错展位 (×dpr 图像 %.0f,%.0f) 邻域蓝圈像素：' % (bx, by), json.dumps(b))
    note(a.get('n', 0) >= 50, '门禁B-1：蓝圈确实画在 screenOf 给出的应有位附近（%d px，阈值 50）' % a.get('n', 0))
    ratio = ('%.1f' % (a.get('n', 0) / float(b['n']))) if b.get('n') else 'inf'
    note(a.get('n', 0) >= 4 * b.get('n', 0),
         '门禁B-2：应有位命中数是 DPR 错展位的 %s 倍（≥4 才算配对有效；错展位 n=%d）'
         % (ratio, b.get('n', 0)))
    if a.get('n'):
        d = ((a['x'] - exp_now['x'] * scale) ** 2 + (a['y'] - exp_now['y'] * scale) ** 2) ** 0.5
        note(d <= 30, '门禁B-3：圈心与应有位偏差 %.1f 图像 px（=%.1f CSS px，阈值 30/20）' % (d, d / scale))

    # ---------- 门禁 C：同位重复条目的拾取口径 ----------
    # 用户点的是「北河二」，而 HYG 在它 0.003°（屏幕 0.1px）外还挂了一条无名条目 1064；
    # 五车二同样有 639。旧口径纯按像素最近取胜，谁先遍历到谁赢——同一颗星连点几次，
    # 语泡会在「北河二」和「HYG #1064」之间跳，这仍然是用户口中的「定位不准」。
    # 所以这里对着真星连点七个偏移位，要求全部回到它自己。
    PAIRS = [(1024, '北河二', 1064), (661, '五车二', 639)]
    tested = 0
    for star_i, star_name, dup_i in PAIRS:
        aimed = ev("(function(i){var w=GROUND.whereIs(i); if(!w||!w.up) return null;"
                   "GROUND.setYaw(w.az); GROUND.look(0,(w.alt-GROUND.state().pitch)*5.133); return 1;})(%d)" % star_i)
        if aimed is None:
            print('  跳过「%s」：此刻在地平线下（换时刻再验，本门禁要求至少实验一组）' % star_name)
            continue
        wait(lambda si=star_i: ev("""(function(){var p=GROUND.screenOf(%d);
            if(!p||!p.front) return 0;
            var q=window.__tiePos; window.__tiePos={x:p.x,y:p.y};
            return q&&Math.abs(q.x-p.x)<0.5&&Math.abs(q.y-p.y)<0.5?1:0;})()""" % si), 20, '相机落位')
        res = ev("""(function(i,dup){
          var p=GROUND.screenOf(i), bad=[], offs=[[0,0],[1,0],[-1,0],[0,1],[0,-1],[2,1],[-2,-1]];
          for(var k=0;k<offs.length;k++){
            var pk=GROUND.pick(p.x+offs[k][0],p.y+offs[k][1]);
            if(!pk){ bad.push(offs[k].join(',')+'→空'); continue; }
            if(pk.i!==i) bad.push(offs[k].join(',')+'→'+pk.i);
          }
          var q=GROUND.screenOf(dup);
          return {bad:bad, dupPx:q?+Math.hypot(q.x-p.x,q.y-p.y).toFixed(2):null};})(%d,%d)""" % (star_i, dup_i))
        tested += 1
        note(not res['bad'], '门禁C：点「%s」±2px 的七个位全部回到它自己'
             '（同位重复条目 %d 距它 %s px；坏样本=%s）'
             % (star_name, dup_i, res['dupPx'], json.dumps(res['bad'], ensure_ascii=False)))
    note(tested > 0, '门禁C 实验组数：%d（两组都在地平线下时本门禁无法判定，判红）' % tested)

    keep = os.path.join(ROOT, '_scratch', 'beam')
    try:
        os.makedirs(keep, exist_ok=True)
        with open(png, 'rb') as src, open(os.path.join(keep, 'dpr_probe_latest.png'), 'wb') as dst:
            dst.write(src.read())
        print('截图存证：', os.path.join(keep, 'dpr_probe_latest.png'))
    except Exception as e:
        print('截图存证失败（不影响判定）：', e)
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

print('\n' + ('OK 蓝圈落在真星上' if not fails else 'FAIL %d 项：%s' % (len(fails), ' / '.join(fails))))
sys.exit(0 if not fails else 1)
