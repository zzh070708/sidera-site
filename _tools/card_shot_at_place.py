# -*- coding: utf-8 -*-
"""观测地当夜核对卡的截图取证：真实浏览器 + 真实控件 + 新鲜度闸门。

为什么单独一支脚本：card_at_place.py 只打印数字，PPT/方案书要的是**卡面本身**。
这张图必须满足三件事才算证据：
  1) 站点是观测者现场读到的经纬度（不是预设城市），时刻与光害档由真控件拧出；
  2) 卡面读数 == 内核此刻独立读数（wait_fresh 闸门，未收敛即判红）；
  3) 截图里真的含有那张卡（先断言卡片矩形落在视口内，再取帧；scale=2 可直接嵌 PPT）。
本脚本不做任何「实测」，也不写入任何观测值——图上的数字全是模型输出。

用法：
    python card_shot_at_place.py <lat> <lon> <hours> <bortle> [out.png]
    URL=https://sidera-... 则打线上，默认打本地产品仓。
"""
import base64
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request

sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = os.environ.get('URL') or ('file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/'))
KEY = 'qoder.zone' if PAGE.startswith('http') else 'index.html'
PORT = 9500 + (os.getpid() % 90)
profile = tempfile.mkdtemp(prefix='qmcshot')

LIVE = ("(function(){var G=window.GROUND,c=G.brightest(30),a=null,i;"
        "for(i=0;i<c.length;i++){if(c[i].alt>=25&&c[i].alt<=75){a=c[i];break;}}"
        "if(!a)a=c.length?c[0]:null;var w=a?G.windowCount(a.i):null;"
        "return w?{az:w.az,alt:w.alt,count:w.count,bortle:w.bortle,limit:w.limit,name:a.name}:null;})()")
RECT = r"""(function(){var e=document.getElementById('verifyCard');
  if(!e) return null;
  if(e.scrollIntoView) e.scrollIntoView({block:'center'});
  var r=e.getBoundingClientRect();
  return {x:Math.round(r.left),y:Math.round(r.top),w:Math.round(r.width),h:Math.round(r.height),
          vw:innerWidth,vh:innerHeight,vis:!!e.offsetParent,
          inView:(r.left>=0&&r.top>=0&&r.right<=innerWidth&&r.bottom<=innerHeight)};})()"""

fails = []


def chk(name, ok, info):
    print(('PASS ' if ok else 'FAIL ') + name + ' :: ' + json.dumps(info, ensure_ascii=False)[:600])
    if not ok:
        fails.append(name)


def jsstr(s):
    return json.dumps(s, ensure_ascii=False)


def main(argv):
    args = [a for a in argv[1:] if not a.startswith('URL=')]
    if len(args) < 4:
        print(__doc__)
        return 2
    lat, lon, hours, b = float(args[0]), float(args[1]), float(args[2]), int(args[3])
    out = args[4] if len(args) > 4 else os.path.join(ROOT, '_tools', 'card_shot_at_place.png')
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
            print('no page target')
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

        send('Runtime.enable')
        send('Page.enable')
        # 进场闸门：app.js 已执行 + 片头已退 + 光害档收束到内核 8（判据取内核状态，不取片头标记）
        for _ in range(180):
            r = ev("(function(){return {ver:window.__SIDERA_VER__||null,"
                   "intro:window.__SIDERA_INTRO__,b:(window.GROUND&&window.GROUND.state)?"
                   "window.GROUND.state().bortle:null};})()")
            if r and r.get('ver') and r.get('intro') is False and r.get('b') == 8:
                break
            if r and r.get('ver'):
                ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
            time.sleep(0.5)
        chk('0 站点版本与内核光害档就绪', bool(r and r.get('ver')), r)

        ev("(function(){var b=document.querySelector('#nav button[data-sec=\"light\"]');if(b)b.click();return 1;})()")
        time.sleep(0.8)
        ev("(function(){var b=document.getElementById('btnPlace');if(b&&document.getElementById('placeBox')"
           ".style.display==='none')b.click();return 1;})()")
        ev("(function(){var i=document.getElementById('placeIn');i.value=%s;"
           "document.getElementById('btnPlaceGo').click();return 1;})()" % jsstr('%.6f, %.6f' % (lat, lon)))
        time.sleep(0.5)
        ev("(function(){var s=document.getElementById('hourRange');s.value=%s;"
           "s.dispatchEvent(new Event('input',{bubbles:true}));return 1;})()" % json.dumps(str(hours)))
        ev("(function(){var s=document.getElementById('bortle');s.value=%s;"
           "s.dispatchEvent(new Event('input',{bubbles:true}));return 1;})()" % json.dumps(str(b)))

        st = live = None
        fresh = False
        t0 = time.time()
        while time.time() - t0 < 25.0:
            st = ev("(function(){var v=GX.verifyState();var s=GROUND.state();"
                    "return {lat:s.lat,lon:s.lon,hours:s.hours,bortle:s.bortle,"
                    "card:v?{name:v.name,az:v.az,alt:v.alt,count:v.count,bortle:v.bortle,limit:v.limit}:null};})()")
            live = ev(LIVE)
            c = (st or {}).get('card')
            if c and live and abs(c['az'] - live['az']) < 1.0 and abs(c['alt'] - live['alt']) < 1.0 \
               and c['count'] == live['count'] and st['bortle'] == c['bortle']:
                fresh = True
                break
            time.sleep(0.4)
        c = (st or {}).get('card') or {}
        chk('1 新鲜度闸门：卡面读数 == 内核此刻独立读数', fresh, {'card': c, 'kernel': live})
        chk('2 站点是观测地坐标（非预设城市）',
            bool(st and abs(st['lat'] - lat) < 0.01 and abs(st['lon'] - lon) < 0.01),
            {'want': [lat, lon], 'got': [round(st['lat'], 4), round(st['lon'], 4)] if st else None})
        chk('3 时刻与光害档按真控件落位',
            bool(st and abs(st['hours'] - hours) < 0.01 and st['bortle'] == b),
            {'hours': st and st['hours'], 'bortle': st and st['bortle']})

        rc = ev(RECT)
        time.sleep(1.2)
        rc = ev(RECT) or rc
        chk('4 卡片真的显示在视口内（面板已开、已滚到位）',
            bool(rc and rc['vis'] and rc['w'] > 60 and rc['h'] > 40 and rc['inView']), rc)
        txt = ev("(function(){var e=document.getElementById('verifyCard');return e?e.textContent:'';})()") or ''
        az_s = '%d' % round(c.get('az', -1))
        alt_s = '%d' % round(c.get('alt', -1))
        chk('5 卡面文字含观测地当夜的指向与预测（与内核同值）',
            (az_s + '°') in txt and (alt_s + '°') in txt and ('%d 颗' % c.get('count', -1)) in txt,
            {'want': [az_s + '°', alt_s + '°', '%d 颗' % c.get('count', -1)],
             'card_text': txt.replace('\n', ' ')[:260]})
        data = None
        if rc and rc['w'] > 60:
            clip = {'x': max(0, rc['x'] - 12), 'y': max(0, rc['y'] - 12),
                    'width': min(rc['vw'], rc['w'] + 24), 'height': min(rc['vh'], rc['h'] + 24), 'scale': 2}
            data = (send('Page.captureScreenshot', {'format': 'png', 'clip': clip})
                    .get('result') or {}).get('data')
        if data:
            with open(out, 'wb') as f:
                f.write(base64.b64decode(data))
        px = None
        if os.path.exists(out):
            with open(out, 'rb') as f:
                head = f.read(24)
            if head[:8] == b'\x89PNG\r\n\x1a\n':
                px = struct.unpack('>II', head[16:24])
        chk('6 截图落盘、像素为 CSS 两倍（可直接嵌 PPT）',
            bool(px and px[0] >= 2 * rc['w'] - 4 and px[1] >= 2 * rc['h'] - 4),
            {'png': out, 'px': px, 'css': rc and [rc['w'], rc['h']], 'bytes': os.path.getsize(out) if px else 0})
        print('VERDICT: %s' % ('ALL PASS' if not fails else 'FAIL -> ' + ' / '.join(fails)))
        return 0 if not fails else 1
    finally:
        try:
            if ws:
                ws.close()
        except Exception:
            pass
        drv.terminate()


if __name__ == '__main__':
    sys.exit(main(sys.argv))
