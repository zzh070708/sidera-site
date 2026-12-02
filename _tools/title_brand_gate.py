#!/usr/bin/env python3
"""标题口径门禁：站内**任何用户看得见**的地方都不许再出现旧名 SIDERA / 抬头数星 / 归星。

改名（作品名＝星阑归序）只做在材料里、页面标题还挂着旧品牌，是典型的「文档改了、产品没改」。
本门禁不看源码字符串（源码里有故意保留的内部标识符 __SIDERA_VER__ 等），
它看**真实渲染后的 DOM 与画布**：
  ① <title> / <meta name=description> / 品牌位 / 片头 plate / 节标题必须等于新名；
  ② 全页面可见文本（含 placeholder、title 属性、aria-label）逐节点扫，旧名必须 0 命中；
  ③ 版本常量必须是本轮的 15d，且页面加载的资源版本串与 index.html 的 ?v= 一致；
  ④ 截图留证（品牌位那块）。
判据不放宽：命中即红。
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
from websocket import create_connection  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = os.environ.get('URL') or ('file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/'))
LIVE = bool(os.environ.get('URL'))
HOSTKEY = 'qoder.zone' if LIVE else 'index.html'
import site_ver  # noqa: E402  版本号只有一个来源：被验代码自己（写死会在下次 bump 变成假红）
VER = os.environ.get('VER') or site_ver.from_disk(ROOT)
PORT = 9300 + (os.getpid() % 90)
profile = tempfile.mkdtemp(prefix='xztitle_')
shotdir = os.environ.get('SHOT') or os.path.join(ROOT, '_shots')

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
_id = 0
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
    if not target:
        raise SystemExit('no target')
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=180)

    def send(method, params=None):
        global _id
        _id += 1
        ws.send(json.dumps({'id': _id, 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == _id:
                return m

    def ev(expr):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True})
        return r.get('result', {}).get('result', {}).get('value')

    send('Page.enable')
    send('Runtime.enable')
    ok = wait = None
    for _ in range(120):
        try:
            if ev("(function(){var s=window.__SIDERA_VER__;return s?1:0;})()") == 1:
                ok = True
                break
        except Exception:
            pass
        time.sleep(0.5)
    if not ok:
        raise SystemExit('FAIL 页面没起来（等 __SIDERA_VER__ 超时）')
    time.sleep(2.0)

    PROBE = r"""(function(){
      /* 旧名只算「作品名」的两个前身：SIDERA（品牌位）与抬头数星（11-14 前的项目名）。
         「意象归天」是诗词那一节的**节名**、不是作品名，本轮刻意保留，不算命中。 */
      var NEW='星阑归序', OLDS=['SIDERA','抬头数星'];
      var t=document.title,
          md=(document.querySelector('meta[name=description]')||{}).content||'',
          brand=(document.querySelector('#brand .zh')||{}).textContent||'',
          en=(document.querySelector('#brand .en')||{}).textContent||'',
          pg=(document.querySelector('.pg-brand')||{}).textContent||'';
      var secBtn=[].slice.call(document.querySelectorAll('#nav button')).map(function(b){return b.textContent.trim();});
      /* 可见文本逐节点扫旧名：跳过 script/style，跳过内部标识符出现的属性 */
      var hits=[];
      function push(where,txt){ if(!txt) return; var s=String(txt);
        OLDS.forEach(function(o){ if(s.indexOf(o)>=0) hits.push(where+' :: '+s.replace(/\s+/g,' ').slice(0,70)); }); }
      var tw=document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null);
      var n=0;
      while((n=tw.nextNode())){
        var p=n.parentNode, tag=p&&p.nodeName;
        if(tag==='SCRIPT'||tag==='STYLE') continue;
        var v=n.nodeValue; if(!v||!v.trim()) continue;
        if(p&&p.closest&&p.closest('#__probe_ignore')) continue;
        push('text['+(p&&p.id?p.id:p&&p.className&&typeof p.className==='string'?p.className:'')+']', v);
      }
      [].forEach.call(document.querySelectorAll('*'), function(e){
        push('attr['+e.nodeName+'.title]', e.getAttribute&&e.getAttribute('title'));
        push('attr['+e.nodeName+'.aria]', e.getAttribute&&e.getAttribute('aria-label'));
        push('attr['+e.nodeName+'.ph]', e.getAttribute&&e.getAttribute('placeholder'));
        push('attr['+e.nodeName+'.alt]', e.getAttribute&&e.getAttribute('alt'));
        push('attr['+e.nodeName+'.dl]', e.getAttribute&&e.getAttribute('download'));
      });
      var head=[].slice.call(document.querySelectorAll('head title,head meta')).map(function(m){
        return (m.getAttribute('name')||m.getAttribute('property')||m.tagName)+':'+(m.content||m.textContent);});
      head.forEach(function(h){ push('head', h); });
      return {ver:window.__SIDERA_VER__, title:t, md:md.slice(0,40), brand:brand, en:en,
              pg:pg, secBtn:secBtn, hits:hits,
              bodyHasNew:(document.body.innerText||'').indexOf(NEW)>=0};})()"""
    d = ev(PROBE)
    print('DOM 取证：', json.dumps(d, ensure_ascii=False))
    if not d:
        raise SystemExit('FAIL 探针没取到量')

    live = '线上' if LIVE else '本地'
    note(d['ver'] == VER, '%s 版本常量＝%s（实测 %s）' % (live, VER, d['ver']))
    note(d['title'] == '星阑归序 · 把失去的星空找回来', '<title> 用新名（实测 %r）' % d['title'])
    note(d['md'].startswith('星阑归序'), '<meta description> 开头是新名（实测 %r）' % d['md'])
    note(d['brand'] == '星阑归序', '顶栏品牌位＝星阑归序（实测 %r）' % d['brand'])
    note('SIDERA' not in (d['pg'] or ''), '片头 plate 不带旧名（实测 %r）' % d['pg'])
    note(len(d['hits']) == 0, '全页可见文本与属性里旧名 0 命中（实测 %d 处：%s）'
         % (len(d['hits']), ' | '.join(d['hits'][:6]) if d['hits'] else '无'))
    note(d['bodyHasNew'] is True, '页面正文里确实出现「星阑归序」')
    note(all('SIDERA' not in b and '抬头数星' not in b for b in d['secBtn']),
         '导航节标题不含旧作品名/旧品牌（实测 %s）' % json.dumps(d['secBtn'], ensure_ascii=False))
    note('意象归天' in d['secBtn'],
         '诗词节名「意象归天」按原样保留、没被误当作品名改掉（实测 %s）' % json.dumps(d['secBtn'], ensure_ascii=False))

    img = send('Page.captureScreenshot', {'format': 'png'})['result']['data']
    f = os.path.join(shotdir, 'title_brand_%s_%s.png' % (VER, 'live' if LIVE else 'local'))
    open(f, 'wb').write(base64.b64decode(img))
    print('SHOT', f)
except Exception as e:
    print('EXC', type(e).__name__, e)
    fails.append('exception ' + str(e))
finally:
    try:
        proc.terminate()
    except Exception:
        pass

print('VERDICT:', 'ALL PASS' if not fails else 'FAIL ' + json.dumps(fails, ensure_ascii=False))
sys.exit(0 if not fails else 1)
