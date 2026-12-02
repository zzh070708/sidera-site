# -*- coding: utf-8 -*-
"""验「锦州进了预设城市表」之后，走真实下拉控件出的卡 == 20261114 17:16 预注册卡。

card_at_place.py 走的是自定义坐标框（parsePlace 那条路），它证明坐标对；
本脚本走的是 #citySel 下拉里新出现的「锦州」那一项，证明**预设这一条本身**能用、
且送进内核的经纬度就是现场 GPS 现读值 40.8883/121.0606，不是城市中心近似。

断言三件事，缺一即红：
  1. 下拉里确有「锦州」，且选中后 GROUND.state() 的 lat/lon 逐项等于注册值（|Δ|<1e-4）
  2. 每张卡过新鲜度闸门（卡面 DOM 与内核独立读数 |Δaz|<1°、|Δalt|<1°、颗数与光害全等）
  3. 四张卡的 方位/仰角/预测颗数/极限星等 与预注册逐字段全等

用法：python card_preset_jinzhou.py                          # 默认打本地产品仓
      URL=https://sidera-... python card_preset_jinzhou.py   # 打线上
"""
import json, os, subprocess, sys, tempfile, time, urllib.request

sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = os.environ.get('URL') or ('file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/'))
KEY = 'qoder.zone' if PAGE.startswith('http') else 'index.html'
PORT = 9700 + (os.getpid() % 90)
profile = tempfile.mkdtemp(prefix='qmjp')

LAT, LON = 40.8883, 121.0606
# 2026-11-14 17:16 登记的预注册卡（观测地锦州 · Bortle 8 · 锚星五车二 · 预测一律 3 颗）
REGISTERED = [
    (21.5, '21:30', 61.71, 45.88, 3, 4.1),
    (22.0, '22:00', 63.70, 50.93, 3, 4.1),
    (22.5, '22:30', 65.32, 56.06, 3, 4.1),
    (23.0, '23:00', 66.43, 61.25, 3, 4.1),
]

LIVE = ("(function(){var G=window.GROUND,c=G.brightest(30),a=null,i;"
        "for(i=0;i<c.length;i++){if(c[i].alt>=25&&c[i].alt<=75){a=c[i];break;}}"
        "if(!a)a=c.length?c[0]:null;var w=a?G.windowCount(a.i):null;"
        "return w?{az:w.az,alt:w.alt,count:w.count,bortle:w.bortle,limit:w.limit,name:a.name}:null;})()")

fail = []


def chk(cond, label, detail=''):
    print(('  [PASS] ' if cond else '  [FAIL] ') + label + (' :: ' + str(detail) if detail else ''))
    if not cond:
        fail.append(label)


def main():
    drv = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                            '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                            '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                            '--window-size=1280,800', PAGE],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ws = None
    try:
        target = None
        for _ in range(160):
            try:
                lst = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2))
                target = next((t for t in lst if t.get('type') == 'page' and KEY in t.get('url', '')), None)
                if target:
                    break
            except Exception:
                pass
            time.sleep(0.5)
        if not target:
            print('no target')
            return 1
        ws = create_connection(target['webSocketDebuggerUrl'], timeout=200)
        mid = [0]

        def send(method, params=None):
            mid[0] += 1
            ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
            while True:
                m = json.loads(ws.recv())
                if m.get('method') == 'Runtime.exceptionThrown':
                    print('EXC', json.dumps(m)[:300])
                    continue
                if m.get('id') == mid[0]:
                    return m

        def ev(expr):
            return send('Runtime.evaluate', {'expression': expr, 'returnByValue': True}) \
                .get('result', {}).get('result', {}).get('value')

        send('Runtime.enable'); send('Page.enable')
        for _ in range(180):
            r = ev("(function(){return {ver:window.__SIDERA_VER__||null,"
                   "intro:window.__SIDERA_INTRO__,b:(window.GROUND&&window.GROUND.state)?"
                   "window.GROUND.state().bortle:null};})()")
            if r and r.get('ver') and r.get('intro') is False and r.get('b') == 8:
                break
            if r and r.get('ver'):
                ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
            time.sleep(0.5)
        ver = ev("(function(){return window.__SIDERA_VER__||null;})()")
        print('站点页面 =', PAGE)
        print('版本常量 __SIDERA_VER__ =', ver)
        ev("(function(){var b=document.querySelector('#nav button[data-sec=\"light\"]');if(b)b.click();return 1;})()")
        time.sleep(0.6)

        # ---- 闸门 1：预设表里确有锦州，下拉里确有这一项 ----
        table = ev("(function(){var G=window.GROUND,n=G.cities.length,i,hit=null;"
                   "for(i=0;i<n;i++){if(G.cities[i].name==='锦州')hit=G.cities[i];}"
                   "return {n:n, hit:hit,"
                   " opts:Array.prototype.slice.call(document.getElementById('citySel').options)"
                   ".map(function(o){return o.value;})};})()")
        print('预设城市表 =', json.dumps(table, ensure_ascii=False))
        chk(table and table.get('hit') is not None, '内核 CITIES 表含「锦州」')
        chk(table and '锦州' in (table.get('opts') or []), '#citySel 下拉含「锦州」这一项')
        chk(table and table.get('hit') and abs(table['hit']['lat'] - LAT) < 1e-4
            and abs(table['hit']['lon'] - LON) < 1e-4,
            '预设坐标 == 现场 GPS 现读值 40.8883/121.0606',
            table.get('hit') if table else None)

        # ---- 走真实控件：选下拉项，而不是直接调 GROUND.setSite ----
        ev("(function(){var s=document.getElementById('citySel');s.value='锦州';"
           "s.dispatchEvent(new Event('change',{bubbles:true}));return 1;})()")
        time.sleep(0.8)
        st0 = ev("(function(){var s=GROUND.state();return {city:s.city,lat:s.lat,lon:s.lon,hours:s.hours,bortle:s.bortle};})()")
        print('选下拉后内核状态 =', json.dumps(st0, ensure_ascii=False))
        chk(st0 and st0.get('city') == '锦州', '内核当前站点名 == 锦州', st0)
        chk(st0 and abs(st0['lat'] - LAT) < 1e-4 and abs(st0['lon'] - LON) < 1e-4,
            '内核读数经纬度 == 注册坐标', st0)
        # 预设站不应被标成「自定义点」（那是 parsePlace 那条路的标签）
        tag = ev("(function(){var t=document.getElementById('placeTag');return t?t.textContent:'';})()")
        chk('自定义' not in (tag or ''), '锦州走的是预设路，placeTag 不显示「自定义点」', repr(tag))

        def wait_fresh(budget=20.0):
            t0, st, live = time.time(), None, None
            while time.time() - t0 < budget:
                st = ev("(function(){var v=GX.verifyState();var s=GROUND.state();"
                        "return {lat:s.lat,lon:s.lon,hours:s.hours,bortle:s.bortle,city:s.city,"
                        "card:v?{name:v.name,az:v.az,alt:v.alt,count:v.count,bortle:v.bortle,limit:v.limit}:null};})()")
                live = ev(LIVE)
                card = (st or {}).get('card')
                if card and live and abs(card['az'] - live['az']) < 1.0 \
                   and abs(card['alt'] - live['alt']) < 1.0 and card['count'] == live['count'] \
                   and st['bortle'] == card['bortle']:
                    return True, st, live
                time.sleep(0.4)
            return False, st, live

        # ---- 闸门 2+3：四张卡逐张过新鲜度闸门并逐字段对表预注册 ----
        for h, hh, az, alt, cnt, lim in REGISTERED:
            ev("(function(){var s=document.getElementById('hourRange');s.value=%s;"
               "s.dispatchEvent(new Event('input',{bubbles:true}));return 1;})()" % json.dumps(str(h)))
            for _ in range(10):
                b = ev("(function(){var s=document.getElementById('bortle');return s?+s.value:null;})()")
                if b == 8:
                    break
                ev("(function(){var s=document.getElementById('bortle');if(s){s.value='8';"
                   "s.dispatchEvent(new Event('input',{bubbles:true}));}return 1;})()")
                time.sleep(0.4)
            time.sleep(0.5)
            ok, st, live = wait_fresh()
            c = (st or {}).get('card') or {}
            print('卡 %s =' % hh, json.dumps({'新鲜度': 'PASS' if ok else 'FAIL', '站点': st and st.get('city'),
                                              '读数': c, '内核独立读数': live}, ensure_ascii=False))
            chk(ok, '%s 卡面过新鲜度闸门（卡 DOM 与内核读数全等）' % hh)
            chk(abs(c.get('az', -99) - az) < 0.005, '%s 方位 == 注册 %s°' % (hh, az), c.get('az'))
            chk(abs(c.get('alt', -99) - alt) < 0.005, '%s 仰角 == 注册 %s°' % (hh, alt), c.get('alt'))
            chk(c.get('count') == cnt, '%s 预测颗数 == 注册 %d 颗' % (hh, cnt), c.get('count'))
            chk(abs(c.get('limit', -99) - lim) < 0.005, '%s 极限星等 == 注册 %s' % (hh, lim), c.get('limit'))
            chk(st and st.get('city') == '锦州' and st.get('bortle') == 8, '%s 出卡时站点=锦州·光害=8' % hh,
                {'city': st and st.get('city'), 'bortle': st and st.get('bortle')})

        print('# 内核无日期输入：以上均为「今晚」（离此刻最近的 18:00 起算的夜）的卡。')
        print('FAILURES', len(fail))
        for f in fail:
            print('  -', f)
        return 1 if fail else 0
    finally:
        try:
            if ws:
                ws.close()
        except Exception:
            pass
        drv.terminate()


if __name__ == '__main__':
    sys.exit(main())
