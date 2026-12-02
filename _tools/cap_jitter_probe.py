#!/usr/bin/env python3
"""语泡「逐帧落位」取证显微镜（缺陷①复发专用，不是门禁）。

录像实测：语泡在两个离散位之间来回翻面，位移 +73/+13（录像像素），
远超上一轮迟滞闸 CAP_STICK=22 —— 说明抖的不是亚像素，而是两个候选位互换。
本脚本每帧抓一次摆放的全部输入与输出，用来回答唯一的问题：
翻面的那一刻，到底是哪一个输入变了（避让表 / 锚点 / 框尺寸 / 淡入态）。

用法：URL=https://sidera-ex97vduzzp1.qoder.zone python cap_jitter_probe.py [秒数]
不带 URL 时打本地 file:// 版。
"""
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
PAGE = os.environ.get('URL') or ('file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/'))
LIVE = bool(os.environ.get('URL'))
HOSTKEY = 'qoder.zone' if LIVE else 'index.html'
SECS = float(sys.argv[1]) if len(sys.argv) > 1 else 6.0
PORT = 9600 + (os.getpid() % 90)
profile = tempfile.mkdtemp(prefix='xzjit_')

SAMPLER = r"""(function(secs){
  window.__JIT = {rows: [], done: false};
  var t0 = performance.now();
  function one(){
    var st = window.NAVIGATOR && NAVIGATOR.state();
    if (st) {
      var c = document.getElementById('xzCap');
      var cs = c ? getComputedStyle(c) : null;
      var ov = (st.overlays || []).map(function(q){
        return [Math.round(q.left), Math.round(q.top), Math.round(q.right), Math.round(q.bottom)];
      });
      window.__JIT.rows.push({
        t: Math.round(performance.now() - t0),
        l: st.capBox.l, tp: st.capBox.t, w: st.capBox.w, h: st.capBox.h,
        x: Math.round(st.nav.x * 100) / 100, y: Math.round(st.nav.y * 100) / 100,
        tx: Math.round(st.nav.tx * 100) / 100, ty: Math.round(st.nav.ty * 100) / 100,
        sz: Math.round(st.nav.size * 100) / 100, sq: Math.round(st.nav.sq * 100) / 100,
        ft: [st.foot.l, st.foot.t, st.foot.r, st.foot.b].map(function(v){ return Math.round(v * 10) / 10; }),
        op: cs ? cs.opacity : '-', tf: cs ? cs.transform : '-', ds: cs ? cs.display : '-',
        fade: st.capT.fade, timer: st.capT.timer,
        cap: (st.cap || '').slice(0, 10), pin: st.dir.pin, alive: st.alive,
        /* 装饰层整帧 try/catch，异常只进 __NAV_ERR —— 摆放代码一旦抛了，
           字幕会停在 CSS 默认位（0,0）并显示成「全程 first」，看着像修好了其实全废。
           所以 err 和落位非零必须一起断言，否则本脚本会把事故读成通过。 */
        err: st.err,
        why: (st.capHold || {}).why || '-', follow: (st.capHold || {}).follow,
        hl: (st.capHold || {}).l, ht: (st.capHold || {}).t,
        hax: (st.capHold || {}).ax, hay: (st.capHold || {}).ay,
        n: ov.length, ov: ov, dpr: devicePixelRatio, vw: innerWidth, vh: innerHeight
      });
    }
    if (performance.now() - t0 < secs * 1000) requestAnimationFrame(one);
    else window.__JIT.done = true;
  }
  requestAnimationFrame(one);
  return 'armed';
})"""

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=2560,1528', PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
try:
    target = None
    for _ in range(120):
        try:
            lst = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2))
            target = next((t for t in lst if t.get('type') == 'page' and HOSTKEY in t.get('url', '')), None)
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

    send('Page.enable')
    send('Runtime.enable')
    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")

    t0 = time.time()
    st = None
    while time.time() - t0 < 150:
        st = ev("(function(){return window.NAVIGATOR?NAVIGATOR.state():null;})()")
        if st and st.get('alive') and st.get('cap'):
            break
        time.sleep(0.5)
    if not (st and st.get('cap')):
        print('FAIL 语泡没出现，取不到样本（alive=%s）' % (st or {}).get('alive'))
        raise SystemExit(1)
    print('READY after %.1fs  字幕=%s  capBox=%s  视口=%sx%s  err=%s' % (
        time.time() - t0, st.get('cap')[:24], st.get('capBox'), st.get('vw'), st.get('vh'), st.get('err')))

    ev(SAMPLER + '(%.1f)' % SECS)
    t1 = time.time()
    while time.time() - t1 < SECS + 40:
        if ev("(function(){return window.__JIT&&window.__JIT.done;})()"):
            break
        time.sleep(0.5)
    rows = ev("(function(){return window.__JIT.rows;})()") or []
    json.dump(rows, open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                      'cap_jitter_probe.out.json'), 'w'), ensure_ascii=False)
    print('SAMPLES %d 帧  dpr=%s 视口=%sx%s' % (len(rows), rows[0]['dpr'] if rows else '?',
                                               rows[0]['vw'] if rows else '?', rows[0]['vh'] if rows else '?'))

    # ---- 逐帧状态序列 ----
    def sig(r):
        return (r['l'], r['tp'], r['w'], r['h'])

    prev = None
    flips = []
    for i, r in enumerate(rows):
        s = sig(r)
        if s != prev:
            flips.append(i)
            print('f%03d t=%5dms  位=(%s,%s) 尺寸=(%s,%s)  锚=(%.2f,%.2f) 目标=(%.2f,%.2f) '
                  'foot=%s sq=%s  避让%d块  fade=%s op=%s  判定=%s' % (
                          i, r['t'], r['l'], r['tp'], r['w'], r['h'], r['x'], r['y'], r['tx'], r['ty'],
                          r['ft'], r['sq'], r['n'], r['fade'], r['op'], r['why']))
            prev = s
    print('\n落位变化次数 %d / 帧数 %d' % (len(flips), len(rows)))

    from collections import Counter
    print('逐帧判定分布：%s' % ', '.join('%s=%d' % (k, v)
                                   for k, v in Counter(r['why'] for r in rows).most_common()))
    print('换位帧判定：%s' % (', '.join('%s=%d' % (k, v)
                                   for k, v in Counter(rows[i]['why'] for i in flips[1:]).most_common())
                              or '（无换位）'))
    jumps = [round(((rows[i]['l'] - rows[i - 1]['l']) ** 2 +
                    (rows[i]['tp'] - rows[i - 1]['tp']) ** 2) ** 0.5, 1) for i in flips[1:]]
    print('换位幅度(px)：%s  >6px 翻面 %d 次' % (jumps or '无', len([d for d in jumps if d > 6])))

    # ---- 翻面时刻，逐个输入查谁变了 ----
    keys = {'锚点 x': lambda r: r['x'], '锚点 y': lambda r: r['y'],
            '目标 tx': lambda r: r['tx'], '目标 ty': lambda r: r['ty'],
            '框宽 w': lambda r: r['w'], '框高 h': lambda r: r['h'],
            '避让块数': lambda r: r['n'], '避让表': lambda r: json.dumps(r['ov']),
            'foot 包络': lambda r: json.dumps(r['ft']), 'size': lambda r: r['sz'], 'sq': lambda r: r['sq']}
    print('\n翻面帧上「哪个输入同时变了」：')
    cnt = {}
    for i in flips[1:]:
        for name, f in keys.items():
            if json.dumps(f(rows[i])) != json.dumps(f(rows[i - 1])):
                cnt[name] = cnt.get(name, 0) + 1
    tot = max(1, len(flips) - 1)
    for name, c in sorted(cnt.items(), key=lambda kv: -kv[1]):
        print('  %-10s 变了 %d/%d 次翻面' % (name, c, tot))
    for name in keys:
        if name not in cnt:
            print('  %-10s 全程未变  <== 可排除' % name)

    # ---- 两个主位之间的差 ----
    from collections import Counter
    cc = Counter(sig(r) for r in rows)
    top = cc.most_common(4)
    print('\n落位分布（前 4）：')
    for s, c in top:
        print('  (%s,%s) 尺寸(%s,%s)：%d 帧  %.0f%%' % (s[0], s[1], s[2], s[3], c, 100.0 * c / len(rows)))
    if len(top) > 1:
        a, b = top[0][0], top[1][0]
        print('  主位差：dx=%d dy=%d 距离=%.1f CSS px（CAP_FOLLOW=%d 是换位门槛，不是迟滞带）' % (
            b[0] - a[0], b[1] - a[1], ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5,
            rows[0].get('follow') or 24))

    # ---- 硬断言：防「把事故读成通过」 ----
    errs = sorted(set(r['err'] for r in rows if r['err']))
    # 「停稳」必须按**连续段**统计：两段停稳之间角色飞走过，落位本来就该变，
    # 把两段拼起来逐帧比会凭空多出几百 px 的假翻面。
    runs, cur = [], []
    for r in rows:
        if abs(r['x'] - r['tx']) < 0.5 and r['w'] > 40:
            cur.append(r)
        elif cur:
            runs.append(cur); cur = []
    if cur:
        runs.append(cur)
    pflip = []
    for run in runs:
        for i in range(1, len(run)):
            d = round(((run[i]['l'] - run[i - 1]['l']) ** 2 +
                       (run[i]['tp'] - run[i - 1]['tp']) ** 2) ** 0.5, 1)
            if d:
                pflip.append((len(run), d, run[i]['why']))
    big_p = [x for x in pflip if x[1] > 6]
    print('\n断言 1 摆放代码零异常：%s' % ('OK（无 __NAV_ERR）' if not errs else 'FAIL %s' % errs[:3]))
    print('断言 2 落位不是默认 (0,0)：%s' % ('OK' if any(r['l'] or r['tp'] for r in rows) else 'FAIL 全程 (0,0)＝摆放没跑'))
    print('断言 3 停稳段内无 >6px 翻面：%s（%d 个停稳段 / %d 帧，段内变化 %s）' % (
        'OK' if not big_p else 'FAIL', len(runs), sum(len(x) for x in runs), pflip or '无'))
    ok = (not errs) and any(r['l'] or r['tp'] for r in rows) and not big_p
    print('\n' + ('OK' if ok else 'FAIL'))
finally:
    try:
        if ws:
            ws.close()
    except Exception:
        pass
    proc.terminate()
