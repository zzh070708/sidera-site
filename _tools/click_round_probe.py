#!/usr/bin/env python3
"""「换一局核对窗口」真换局回归门禁：连点四次，逐次量卡面文本、局数徽章与卡片几何。

判定问题只有一个（2026-11-19 用户报「点了没反应」）：点击之后，用户眼睛能看到的地方到底变了没有。
所以这条门禁同时盯三件事，缺一件都算坏：
  ① 卡面真换——四次点击的文本与锚点互不相同，局数徽章逐次 +1；
  ② 换的东西在视野里——卡首行不得被 #panelBody 上缘裁掉（#panel 是 overflow:hidden，
     卡在裁切区里改动就等于「没动静」，这正是当初用户读作空点的第二半原因）；
  ③ 有即时反馈——卡框闪一下（cardflash 类挂上）。

另有一条不能松的口：卡面钟点仍是当前时刻（换局只换锚星，不换时间），
所以点完之后再去填「实际计数时刻」，30 分钟容差不受影响。

用法：
  py -3.15 click_round_probe.py                     # 打本地 file://
  URL=https://sidera-...qoder.zone py -3.15 click_round_probe.py   # 打线上
"""
import base64
import json
import os
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

ROOT = os.environ.get('ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = os.environ.get('URL') or ('file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/'))
LIVE = bool(os.environ.get('URL'))
HOSTKEY = 'qoder.zone' if LIVE else 'index.html'
PORT = int(os.environ.get('PORT') or 9733)
OUTDIR = os.environ.get('OUT') or os.path.join(ROOT, '_shots')
profile = os.path.join(os.environ.get('TEMP', '.'), 'xzclickprof')
os.makedirs(OUTDIR, exist_ok=True)

SNAP = r"""(function(){
  var pb=document.getElementById('panelBody');
  var card=document.getElementById('verifyCard');
  var btn=document.getElementById('btnVerify');
  var pr=pb.getBoundingClientRect(), cr=card.getBoundingClientRect(), br=btn.getBoundingClientRect();
  return {
    scroll:{top:Math.round(pb.scrollTop), height:pb.scrollHeight, client:pb.clientHeight,
            overflowY:getComputedStyle(pb).overflowY},
    cardInPanel:{top:Math.round(cr.top-pr.top), bottom:Math.round(cr.bottom-pr.top),
                 visibleRows:Math.round(Math.min(cr.bottom,pr.bottom)-Math.max(cr.top,pr.top))},
    btnInPanel:{top:Math.round(br.top-pr.top), bottom:Math.round(br.bottom-pr.top)},
    cardText:card.textContent.replace(/\s+/g,' ').trim(),
    chip:(card.querySelector('.vround')||{textContent:'(无局数徽章)'}).textContent,
    flash:card.className,
    ver:(window.GX&&GX.verifyState)?(function(){var v=GX.verifyState();
        return v?{round:v.round,rounds:v.rounds,anchor:v.anchor,count:v.count,name:v.name}:null;})():'no GX',
    cardLen:card.textContent.trim().length,
    cardHours:document.getElementById('m1CardHours').value
  };})()"""

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
errs = []
rc = 1
try:
    target = None
    for _ in range(160):
        try:
            lst = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2))
            target = next((t for t in lst if t.get('type') == 'page' and HOSTKEY in t.get('url', '')), None)
            if target:
                break
        except Exception:
            pass
        time.sleep(0.5)
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=180)
    mid = [0]

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == mid[0]:
                return m

    def ev(expr):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True})
        if 'exceptionDetails' in r.get('result', {}):
            errs.append(json.dumps(r['result']['exceptionDetails'])[:300])
            return None
        return r.get('result', {}).get('result', {}).get('value')

    print('TARGET', PAGE)
    send('Runtime.enable')
    send('Page.enable')
    ws.settimeout(0.2)
    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    t0 = time.time()
    while time.time() - t0 < 150:
        ws.settimeout(6)
        if ev("(function(){return window.NAVIGATOR&&NAVIGATOR.state().alive?1:0;})()") == 1:
            break
        time.sleep(0.5)
    ev("(function(){return 1})()")
    ws.settimeout(180)
    ev("if(window.NAVIGATOR&&NAVIGATOR.freeze)NAVIGATOR.freeze(true)")
    ev("(function(){var b=document.querySelector('#nav button[data-sec=\"light\"]');if(b)b.click();return 1;})()")
    time.sleep(1.5)
    # 只把按钮滚进可视区（模拟用户真的看得见这颗键），卡片留给点击自己滚
    ev("(function(){var b=document.getElementById('btnVerify');b.scrollIntoView({block:'center'});return 1;})()")
    time.sleep(0.6)
    before = ev(SNAP)
    print('BEFORE', json.dumps(before, ensure_ascii=False))

    hist = []
    for i in range(4):
        ev("(function(){document.getElementById('btnVerify').click();return 1;})()")
        time.sleep(0.7)
        s = ev(SNAP)
        hist.append(s)
        same = (s['cardText'] == (hist[-2]['cardText'] if len(hist) > 1 else before['cardText']))
        print('CLICK_%d same_text_as_prev=%s chip=%s ver=%s cardInPanel=%s hours=%s class=%s' %
              (i + 1, same, s['chip'], json.dumps(s['ver'], ensure_ascii=False),
               s['cardInPanel'], s['cardHours'], s['flash']))
        print('   text:', s['cardText'][:150])

    texts = [before['cardText']] + [h['cardText'] for h in hist]
    anchors = [before['ver'] and before['ver']['anchor']] + [h['ver'] and h['ver']['anchor'] for h in hist]
    rounds = [before['ver'] and before['ver']['round']] + [h['ver'] and h['ver']['round'] for h in hist]
    hours = [before['cardHours']] + [h['cardHours'] for h in hist]
    verdict = {
        '四次点击文本全不同': len(set(texts)) == 5,
        '锚点逐次前移': len(set(anchors)) == 5,
        '局数 1→2→3→4→5': rounds == [1, 2, 3, 4, 5],
        '卡首行不再被面板上缘裁掉(top>=0)': all(h['cardInPanel']['top'] >= 0 for h in hist),
        '局数徽章渲染': all(str(h['chip']).startswith('第 ') for h in hist),
        '闪类挂上': all('cardflash' in h['flash'] for h in hist),
        '换局不换钟点': len(set(hours)) == 1,
        '无运行时异常': not errs,
    }
    print('VERDICT', json.dumps(verdict, ensure_ascii=False))
    ok = all(verdict.values())
    print('ALL PASS' if ok else 'FAIL: ' + ','.join(k for k, v in verdict.items() if not v))
    rc = 0 if ok else 1

    img = send('Page.captureScreenshot', {'format': 'png'})['result']['data']
    p = os.path.join(OUTDIR, 'click_round_%s.png' % ('live' if LIVE else 'local'))
    open(p, 'wb').write(base64.b64decode(img))
    print('SHOT', p)
    print('EVAL_EXCEPTIONS', json.dumps(errs, ensure_ascii=False)[:600])
finally:
    if ws:
        ws.close()
    proc.kill()
sys.exit(rc)
