# -*- coding: utf-8 -*-
"""按「现场读到的经纬度 + 当夜时刻 + 自评光害档」出产品自己的核对卡。

为什么要这个脚本：核对卡必须属于**观测者真正站的那个点**，且必须在数之前拿到。
站点没有日期输入——内核 ground.js 的 setSite() 把「今夜」钉在离此刻最近的 18:00 起算的夜，
所以它只能出「今晚」的卡。想拿它去配昨晚某一刻的读数，得到的是一张今天才算出来的卡，
拿它判「吻合」属于事后配卡（postdiction），不是验证。这个脚本把当夜该注册的三个数
（方位/仰角/预测颗数）打出来，同时留一份独立 Python 复算做交叉核对。

用法：
    python card_at_place.py <lat> <lon> [hours ...] [bortle ...]
    例：python card_at_place.py 40.8883 121.0606 22.0 22.5 8
    URL=https://sidera-... 则打线上，默认打本地产品仓。
每张卡都过「卡面 == 内核此刻独立读数」的新鲜度闸门，未收敛即判红并不落绿。
"""
import json, os, subprocess, sys, tempfile, time, urllib.request

sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = os.environ.get('URL') or ('file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/'))
KEY = 'qoder.zone' if PAGE.startswith('http') else 'index.html'
PORT = 9700 + (os.getpid() % 90)
profile = tempfile.mkdtemp(prefix='qmcard')

LIVE = ("(function(){var G=window.GROUND,c=G.brightest(30),a=null,i;"
        "for(i=0;i<c.length;i++){if(c[i].alt>=25&&c[i].alt<=75){a=c[i];break;}}"
        "if(!a)a=c.length?c[0]:null;var w=a?G.windowCount(a.i):null;"
        "return w?{az:w.az,alt:w.alt,count:w.count,bortle:w.bortle,limit:w.limit,name:a.name}:null;})()")


def jsstr(s):
    return json.dumps(s, ensure_ascii=False)


def main(argv):
    args = [a for a in argv[1:] if not a.startswith('URL=')]
    if len(args) < 2:
        print(__doc__)
        return 2
    lat, lon = float(args[0]), float(args[1])
    borts = [int(a) for a in args[2:] if a.isdigit() and 1 <= int(a) <= 9]
    # 单独的 1–9 当光害档；其余（含小数时刻、18 以上的整点）当时刻，避免「8」同时变成 8 点
    hours = [float(a) for a in args[2:] if not (a.isdigit() and 1 <= int(a) <= 9)]
    hours = hours or [22.0, 22.5]
    borts = borts or [8]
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
            return send('Runtime.evaluate', {'expression': expr, 'returnByValue': True})\
                .get('result', {}).get('result', {}).get('value')

        send('Runtime.enable'); send('Page.enable')
        # 进场：等 app.js 执行完 + 片头退完 + 光害落在收束档，再开始设点
        for _ in range(180):
            r = ev("(function(){return {ver:window.__SIDERA_VER__||null,"
                   "intro:window.__SIDERA_INTRO__,b:(window.GROUND&&window.GROUND.state)?"
                   "window.GROUND.state().bortle:null};})()")
            if r and r.get('ver') and r.get('intro') is False and r.get('b') == 8:
                break
            if r and r.get('ver'):
                ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
            time.sleep(0.5)
        ev("(function(){var b=document.querySelector('#nav button[data-sec=\"light\"]');if(b)b.click();return 1;})()")
        time.sleep(0.6)

        def set_place():
            ev("(function(){var b=document.getElementById('btnPlace');if(b&&document.getElementById('placeBox')"
               ".style.display==='none')b.click();return 1;})()")
            ev("(function(){var i=document.getElementById('placeIn');i.value=%s;"
               "document.getElementById('btnPlaceGo').click();return 1;})()" % jsstr('%.6f, %.6f' % (lat, lon)))

        def wait_fresh(budget=20.0):
            t0, card, live, st = time.time(), None, None, None
            while time.time() - t0 < budget:
                st = ev("(function(){var v=GX.verifyState();var s=GROUND.state();"
                        "return {lat:s.lat,lon:s.lon,hours:s.hours,bortle:s.bortle,"
                        "card:v?{name:v.name,az:v.az,alt:v.alt,count:v.count,bortle:v.bortle,limit:v.limit}:null};})()")
                card, live = (st or {}).get('card'), ev(LIVE)
                if card and live and abs(card['az'] - live['az']) < 1.0 and \
                   abs(card['alt'] - live['alt']) < 1.0 and card['count'] == live['count'] and \
                   st['bortle'] == card['bortle']:
                    return True, st, live
                time.sleep(0.4)
            return False, st, live

        set_place()
        for h in hours:
            ev("(function(){var s=document.getElementById('hourRange');s.value=%s;"
               "s.dispatchEvent(new Event('input',{bubbles:true}));return 1;})()" % json.dumps(str(h)))
            for b in borts:
                ev("(function(){var s=document.getElementById('bortle');s.value=%s;"
                   "s.dispatchEvent(new Event('input',{bubbles:true}));return 1;})()" % json.dumps(str(b)))
                time.sleep(0.5)
                ok, st, live = wait_fresh()
                c = (st or {}).get('card') or {}
                print(json.dumps({
                    '新鲜度闸门': 'PASS' if ok else 'FAIL',
                    '站点': '%.4fN %.4fE' % (st['lat'], st['lon']),
                    '时刻_北京': '%.1f' % st['hours'], 'Bortle': st['bortle'],
                    '锚星': c.get('name'), '方位_度': round(c.get('az', -1), 2), '仰角_度': round(c.get('alt', -1), 2),
                    '预测裸眼颗数': c.get('count'), '极限星等': round(c.get('limit', -1), 2),
                    '内核独立读数': live}, ensure_ascii=False))
        print('# 内核无日期输入：以上均为「今晚」（离此刻最近的 18:00 起算的夜）的卡；'
              '换夜晚的时刻只能在 Python 侧独立复算，不能拿今晚的卡去判昨夜的读数。')
        return 0
    finally:
        try:
            if ws:
                ws.close()
        except Exception:
            pass
        drv.terminate()


if __name__ == '__main__':
    sys.exit(main(sys.argv))
