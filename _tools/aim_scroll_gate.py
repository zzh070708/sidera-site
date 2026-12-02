#!/usr/bin/env python3
"""aim() 的 scrollIntoView 会不会把讲解目标横向推出屏幕——同一帧内实测两种写法。

背景：nav_visual 门禁「讲解位离目标够近（<480px）」在 1250 CSS px 窗口下量到 616。
角色并不是「不想站近」，是它要站的那个中心已经不在画面里了。
根因怀疑在 aim() 的前置滚动：`scrollIntoView({block:'center'})` 没写 inline，
规范里 inline 缺省是 'start'，于是横向也跟着对齐——面板是横向可滚的容器，
卡片被推到视口右边外面（html,body 又是 overflow:hidden，用户滚不回去）。

本脚本在同一个页面上分别量三种写法对「卡片左缘」的影响，判据只看事实：
  甲：改前写法 {block:'center'}          → 横向位移必须 =0 才算无害
  乙：改后写法 {block:'center',inline:'nearest'} → 纵向仍要居中（这条不能因为修横向而失效）
  丙：不滚动（基线）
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
WIN = os.environ.get('WIN') or '1280,800'
PORT = 9600 + (os.getpid() % 90)
profile = tempfile.mkdtemp(prefix='xzscr_')

TEST = r"""(function(){
  function rect(){var e=document.getElementById('verifyCard');var r=e.getBoundingClientRect();
    return {l:Math.round(r.left),t:Math.round(r.top),rt:Math.round(r.right),b:Math.round(r.bottom),
            inView:(r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight)};}
  function reset(){ /* 把面板滚回卡片原本的位置，保证三种写法从同一基线出发 */
    var e=document.getElementById('verifyCard'), n=e;
    while(n&&n!==document.body){n.scrollLeft=0;n.scrollTop=0;n=n.parentNode;}
    window.scrollTo(0,0);return rect();}
  var out={vw:innerWidth,vh:innerHeight,overflow:getComputedStyle(document.body).overflow};
  reset();
  out.baseline=rect();
  reset(); document.getElementById('verifyCard').scrollIntoView({block:'center'});
  out.old=rect();
  reset(); document.getElementById('verifyCard').scrollIntoView({block:'center',inline:'nearest'});
  out.fixed=rect();
  reset();
  out.containerChain=(function(){var e=document.getElementById('verifyCard'),arr=[],n=e.parentNode;
    while(n&&n!==document.body){var cs=getComputedStyle(n);
      if(cs.overflowX!=='hidden'||cs.overflowY!=='hidden')
        arr.push({id:n.id||n.className,ox:cs.overflowX,oy:cs.overflowY,sw:n.scrollWidth,cw:n.clientWidth});
      n=n.parentNode;}return arr;})();
  return out;})()"""

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=' + WIN, PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
fails = []


def note(ok, msg):
    print(('  PASS ' if ok else '  FAIL ') + msg)
    if not ok:
        fails.append(msg)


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
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=120)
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
        return r.get('result', {}).get('result', {}).get('value')

    send('Page.enable')
    send('Runtime.enable')
    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    t0 = time.time()
    while time.time() - t0 < 150:
        if ev("(function(){return window.NAVIGATOR&&NAVIGATOR.state().alive?1:0;})()") == 1:
            break
        time.sleep(0.5)
    ev("(function(){var b=document.querySelector('#nav button[data-sec=\"light\"]');if(b)b.click();return 1;})()")
    time.sleep(1.2)
    ev("(function(){var b=document.getElementById('btnVerify');if(b)b.click();return 1;})()")
    time.sleep(1.5)

    d = ev(TEST)
    print(json.dumps(d, ensure_ascii=False, indent=1))
    base, old, fix = d['baseline'], d['old'], d['fixed']
    print('基线左缘=%d｜改前写法左缘=%d（横向动 %d px，卡片在屏内=%s）' %
          (base['l'], old['l'], old['l'] - base['l'], old['inView']))
    print('改后写法左缘=%d（横向动 %d px，卡片在屏内=%s，纵向 t=%d vs 基线 %d vs 改前 %d）' %
          (fix['l'], fix['l'] - base['l'], fix['inView'], fix['t'], base['t'], old['t']))
    note(old['l'] != base['l'] or not old['inView'],
         '反向对照：改前写法确实会横向挪动卡片或把它挪出屏（若这条判红，说明本缺陷在当前窗口不发生，结论要改）')
    note(fix['l'] == base['l'], '改后写法横向零位移（inline:nearest 不跟着对齐）')
    note(fix['inView'], '改后写法卡片仍完整落在视口内')
    note(abs(fix['t'] - old['t']) < 8 or fix['t'] != base['t'],
         '改后写法纵向居中没失效（t 从基线 %d 变成 %d）' % (base['t'], fix['t']))
    print('可滚容器链：', json.dumps(d['containerChain'], ensure_ascii=False))
    if fails:
        print('\nFAIL %d 项：%s' % (len(fails), ' / '.join(fails)))
        raise SystemExit(1)
    print('\nOK 横向出界已判定并给出修法')
finally:
    if ws:
        ws.close()
    proc.kill()
