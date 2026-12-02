#!/usr/bin/env python3
"""用真实手掌照片合成一段 Y4M 假摄像头视频（手在画面里横向扫过）。

Chrome/Edge 的 --use-file-for-fake-video-capture 只吃 Y4M，本机没有 ffmpeg，
所以这里自己写：先在真实浏览器里把 JPG 解码成 RGBA（避免引第三方图像库），
再在 Python 里做 BT.601 的 RGBA→YUV420 与逐帧平移。

产出：_shots/hand.y4m （640x480, 30fps, 60 帧，循环播放时手会来回扫）
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9700 + (os.getpid() % 200)
SRC = '/_shots/hand4.jpg'
OUT = os.path.join(ROOT, '_shots', 'hand.y4m')

W, H = 640, 480
HW, HH = 300, 480            # 手图层尺寸（保持原图 1001x1600 的比例）
FRAMES = 60
FPS = 30

DECODE_JS = r"""
(async function(){
  var im = new Image();
  im.src = '/_shots/hand4.jpg';
  await im.decode();
  var c = document.createElement('canvas');
  c.width = 300; c.height = 480;
  var x = c.getContext('2d');
  x.fillStyle = '#4a4a4a';
  x.fillRect(0, 0, 300, 480);
  x.drawImage(im, 0, 0, 300, 480);
  var d = x.getImageData(0, 0, 300, 480).data;
  var s = '';
  for (var i = 0; i < d.length; i += 8192) {
    s += String.fromCharCode.apply(null, d.subarray(i, i + 8192));
  }
  return btoa(s);
})()
"""

profile = tempfile.mkdtemp(prefix='qcy4m')
proc = subprocess.Popen([
    EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--use-gl=angle', '--use-angle=swiftshader',
    '--window-size=800,600', '--disable-extensions', '--mute-audio',
    'http://127.0.0.1:8765/index.html?selftest=1'],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

ws = None
try:
    target = None
    for _ in range(100):
        time.sleep(0.25)
        try:
            data = json.loads(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2).read())
        except Exception:
            continue
        for t in data:
            if t.get('type') == 'page' and t.get('url', '').startswith('http'):
                target = t
                break
        if target:
            break
    if not target:
        print('NO_TARGET'); sys.exit(2)
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=120)
    ws.settimeout(120)
    mid = [0]

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == mid[0]:
                return m.get('result', {})

    send('Runtime.enable')
    time.sleep(1.5)
    r = send('Runtime.evaluate', {'expression': DECODE_JS, 'returnByValue': True, 'awaitPromise': True})
    b64 = r.get('result', {}).get('value')
    if not b64:
        print('DECODE_FAILED', json.dumps(r)[:400]); sys.exit(3)
    rgba = base64.b64decode(b64)
    if len(rgba) != HW * HH * 4:
        print('BAD_RGBA', len(rgba)); sys.exit(4)
finally:
    try:
        if ws:
            ws.close()
    except Exception:
        pass
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()

# ---- RGBA → YUV（BT.601，全范围），手图层只算一次 ----
hy = bytearray(HW * HH)
hu = bytearray((HW // 2) * (HH // 2))
hv = bytearray((HW // 2) * (HH // 2))
for yy in range(HH):
    for xx in range(HW):
        o = (yy * HW + xx) * 4
        r8, g8, b8 = rgba[o], rgba[o + 1], rgba[o + 2]
        hy[yy * HW + xx] = max(0, min(255, int(0.299 * r8 + 0.587 * g8 + 0.114 * b8)))
        if (yy & 1) == 0 and (xx & 1) == 0:
            u = int(-0.168736 * r8 - 0.331264 * g8 + 0.5 * b8 + 128)
            v = int(0.5 * r8 - 0.418688 * g8 - 0.081312 * b8 + 128)
            hu[(yy // 2) * (HW // 2) + xx // 2] = max(0, min(255, u))
            hv[(yy // 2) * (HW // 2) + xx // 2] = max(0, min(255, v))

BG = 74
head = ('YUV4MPEG2 W%d H%d F%d:1 Ip A1:1 C420jpeg\n' % (W, H, FPS)).encode('ascii')
bgrow = bytes([BG]) * W

with open(OUT, 'wb') as f:
    f.write(head)
    for fi in range(FRAMES):
        # 从左到右扫过整个画面，速度约 0.5 屏/秒——真人摆手差不多这个量级
        x0 = 20 + int((W - HW - 40) * (fi / float(FRAMES - 1)))
        x0 -= x0 % 2
        ybuf = bytearray(bgrow) * H
        for yy in range(H):
            ybuf[yy * W + x0: yy * W + x0 + HW] = hy[yy * HW:(yy + 1) * HW]
        ubuf = bytearray([128]) * ((W // 2) * (H // 2))
        vbuf = bytearray([128]) * ((W // 2) * (H // 2))
        hx = x0 // 2
        for yy in range(H // 2):
            ubuf[yy * (W // 2) + hx: yy * (W // 2) + hx + HW // 2] = hu[yy * (HW // 2):(yy + 1) * (HW // 2)]
            vbuf[yy * (W // 2) + hx: yy * (W // 2) + hx + HW // 2] = hv[yy * (HW // 2):(yy + 1) * (HW // 2)]
        f.write(b'FRAME\n')
        f.write(ybuf)
        f.write(ubuf)
        f.write(vbuf)

print('WROTE', OUT, os.path.getsize(OUT), 'frames', FRAMES)
