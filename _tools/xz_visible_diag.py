#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「看不到 AI 助手」取证：把线上复现到截图那一幕（地面 · 此刻头顶面板开 · 导览第 1 站光害滑杆），
然后一次性摊开三件事：
  ① 角色此刻画在哪个屏幕坐标、画布上那里到底有没有像素（证明"画了"还是"没画"）；
  ② 该点上按绘制顺序压着哪些元素（谁把它盖住）；
  ③ 避让表 overlayRects() 到底管了哪些浮层——漏管的层级就是遮挡的来源。
只读页面状态并点击真按钮，不改任何产品代码。"""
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
HOSTKEY = 'qoder.zone' if os.environ.get('URL') else 'index.html'
PORT = 9300 + (os.getpid() % 120)
SHOT = os.path.join(ROOT, '_shots')
# 视口宽度是关键变量：面板 max-width:calc(100vw - 52px)，窗口一窄它就近乎铺满，
# 「角色停在浮层之外」可能变成几何上无解——那时避让表返回 null，角色就地被埋。
WIN = os.environ.get('WIN') or '1280,800'
profile = tempfile.mkdtemp(prefix='qcxz')
proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle',
                         '--use-angle=swiftshader', '--window-size=' + WIN, PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

# 探针：画出来的剪影（像素级）× 每一个压在角色层之上的浮层 → 双向相交面积
PROBE = r"""(function(){
  var s = window.NAVIGATOR && NAVIGATOR.state();
  if (!s) return {err:'no NAVIGATOR'};
  var out = {alive:s.alive, nav:{x:Math.round(s.nav.x), y:Math.round(s.nav.y),
             tx:Math.round(s.nav.tx), ty:Math.round(s.nav.ty), size:s.nav.size},
             cap:(s.cap||'').slice(0,44), chip:s.chip, chip2:s.chip2, idx:s.idx,
             vw:innerWidth, vh:innerHeight,
             mode:(window.GX&&GX.mode?GX.mode():null), free:s.free,
             advancing:s.advancing, spot:s.spot, err:s.err,
             keepout:(s.overlays||[]).map(function(q){
               return [Math.round(q.left),Math.round(q.top),Math.round(q.right),Math.round(q.bottom)];}),
             foot:(s.foot||null)};
  var Z = 14;                                   /* 角色层 #xzLayer 的层级 */
  function rectOfEl(el){var r=el.getBoundingClientRect();
    return {l:r.left,t:r.top,r:r.right,b:r.bottom,w:r.width,h:r.height};}
  /* ① 全部「有内容的浮层」：带数字 z-index、看得见、不是满屏背景、不是星仔自己的 DOM。
     z>14 是「层压住角色」，z<14 是「角色压住层」——互不遮挡要两头都算。 */
  var layers = [], kids = [];
  var all = document.body.children;
  for (var i=0;i<all.length;i++){ var e=all[i];
    var zz = parseInt(getComputedStyle(e).zIndex,10);
    kids.push((e.id||e.tagName)+(isNaN(zz)?'':'@'+zz)); }
  out.bodyKids = kids;
  all = document.body.querySelectorAll('*');
  for (var i=0;i<all.length;i++){
    var el = all[i], cs = getComputedStyle(el);
    if (/^xz/.test(el.id || '')) continue;      /* 星仔自己的 DOM 另算（语泡/航线条） */
    var z = parseInt(cs.zIndex,10); if (isNaN(z) || z === Z) continue;
    if (cs.display==='none'||cs.visibility==='hidden'||parseFloat(cs.opacity)<0.05) continue;
    var r = rectOfEl(el); if (r.w < 20 || r.h < 20) continue;
    if (r.w*r.h > 0.6*innerWidth*innerHeight) continue;   /* 满屏罩层无法避让，不算违例 */
    var known = false;
    for (var k=0;k<(s.overlays||[]).length;k++){ var q=s.overlays[k];
      if (q.left-20 <= r.l && q.top-20 <= r.t && q.right+20 >= r.r && q.bottom+20 >= r.b) { known = true; break; } }
    layers.push({el:(el.id || (el.className+'').slice(0,20) || el.tagName), z:z,
                 known:known, l:Math.round(r.l), t:Math.round(r.t),
                 rr:Math.round(r.r), b:Math.round(r.b)});
  }
  out.layers = layers.map(function(q){ return q.el+'@'+q.z+(q.known?'':'(不在避让表)'); });
  /* ② 画布像素：取角色周围 260×260，量出真实剪影外接框 */
  var cv = document.getElementById('xzLayer'), sil = null;
  if (cv) {
    var g = cv.getContext('2d'), dpr = cv.width / cv.clientWidth || 1;
    var R = 130;
    var px0 = Math.max(0, Math.round((s.nav.x - R) * dpr));
    var py0 = Math.max(0, Math.round((s.nav.y + 14 - R) * dpr));
    var w = Math.min(Math.round(2*R*dpr), cv.width - px0);
    var h = Math.min(Math.round(2*R*dpr), cv.height - py0);
    try {
      var im = g.getImageData(px0, py0, w, h).data;
      var x1=1e9, y1=1e9, x2=-1e9, y2=-1e9, lit=0;
      /* 两把尺：solid=不透明身体本体（alpha>200），glow=含光核与淡辉光（alpha>40）。
         用户说的「看不到助手」指的是本体被埋，所以遮挡/出框用 glow（从严），
         但「语泡压住人物」必须分辨压的是本体还是辉光——前者是硬伤，后者只是观感。 */
      var sx1=1e9, sy1=1e9, sx2=-1e9, sy2=-1e9, solidLit=0;
      for (var yy=0; yy<h; yy+=1) for (var xx=0; xx<w; xx+=1) {
        var i4=(yy*w+xx)*4, A=im[i4+3];
        if (A > 40 && im[i4]+im[i4+1]+im[i4+2] > 120) {
          lit++; if (xx<x1)x1=xx; if (xx>x2)x2=xx; if (yy<y1)y1=yy; if (yy>y2)y2=yy;
        }
        if (A > 200 && im[i4]+im[i4+1]+im[i4+2] > 150) {
          solidLit++; if (xx<sx1)sx1=xx; if (xx>sx2)sx2=xx; if (yy<sy1)sy1=yy; if (yy>sy2)sy2=yy;
        }
      }
      if (solidLit > 40) out.silhouetteSolid = {
            l:Math.round(px0/dpr + sx1/dpr), t:Math.round(py0/dpr + sy1/dpr),
            rr:Math.round(px0/dpr + sx2/dpr), b:Math.round(py0/dpr + sy2/dpr), lit:solidLit,
            w:sx2-sx1+1, h:sy2-sy1+1};
      else out.silhouetteSolid = {lit:solidLit, none:true};
      if (lit > 40) sil = {l:Math.round(px0/dpr + x1/dpr), t:Math.round(py0/dpr + y1/dpr),
                           rr:Math.round(px0/dpr + x2/dpr), b:Math.round(py0/dpr + y2/dpr), lit:lit};
      out.silhouette = sil ? {l:sil.l,t:sil.t,rr:sil.rr,b:sil.b,lit:sil.lit,
                              w:sil.rr-sil.l, h:sil.b-sil.t} : {lit:lit, none:true};
    } catch (e) { out.silhouette = {err:String(e && e.message || e)}; }
  }
  /* ③ 相交：剪影 × 每个有内容的浮层（这就是「互不遮挡」的判据，双向同一条几何式） */
  var hits = [];
  if (sil) {
    for (var j=0;j<layers.length;j++){
      var q2 = layers[j];
      var ow = Math.min(sil.rr, q2.rr) - Math.max(sil.l, q2.l);
      var oh = Math.min(sil.b, q2.b) - Math.max(sil.t, q2.t);
      if (ow > 1 && oh > 1) hits.push({layer:q2.el, z:q2.z, knownInKeepout:q2.known,
        dir:(q2.z > Z ? '层盖角色' : '角色盖层'), area:Math.round(ow*oh),
        silPct:Math.round(100*ow*oh/Math.max(1,(sil.rr-sil.l)*(sil.b-sil.t)))});
    }
    hits.sort(function(a,b){return b.area-a.area;});
    /* 出框：剪影落在视口之外的面积（「飞出页面」的直接量化） */
    var ox = Math.max(0, -sil.l) + Math.max(0, sil.rr - innerWidth);
    var oy = Math.max(0, -sil.t) + Math.max(0, sil.b - innerHeight);
    out.outside = {x:Math.round(ox), y:Math.round(oy),
                   pct:Math.round(100*(ox*(sil.b-sil.t) + oy*(sil.rr-sil.l))/
                        Math.max(1,(sil.rr-sil.l)*(sil.b-sil.t)))};
  }
  out.overlap = hits;                            /* 非空 = 有人被遮住，违例 */
  /* 语泡（z=23）压住浮层也算违例：它盖住的也是界面内容 */
  var capEl = document.getElementById('xzCap');
  if (capEl && getComputedStyle(capEl).display !== 'none') {
    var cr = rectOfEl(capEl), layHits = [];
    for (var m=0;m<layers.length;m++){ var q3 = layers[m];
      var a = Math.min(cr.r, q3.rr) - Math.max(cr.l, q3.l);
      var b2 = Math.min(cr.b, q3.b) - Math.max(cr.t, q3.t);
      if (a > 1 && b2 > 1) layHits.push({layer:q3.el, area:Math.round(a*b2)});
    }
    var ca = Math.max(0, -cr.l) + Math.max(0, cr.r - innerWidth) +
            Math.max(0, -cr.t) + Math.max(0, cr.b - innerHeight);
    var sa = 0, sga = 0, S2 = out.silhouetteSolid;
    if (sil) { var d1 = Math.min(cr.r, sil.rr) - Math.max(cr.l, sil.l),
                     d2 = Math.min(cr.b, sil.b) - Math.max(cr.t, sil.t);
               sga = (d1 > 1 && d2 > 1) ? Math.round(d1*d2) : 0; }
    if (S2 && !S2.none) { var e1 = Math.min(cr.r, S2.rr) - Math.max(cr.l, S2.l),
                                 e2 = Math.min(cr.b, S2.b) - Math.max(cr.t, S2.t);
                          sa = (e1 > 1 && e2 > 1) ? Math.round(e1*e2) : 0; }
    out.capVs = {silArea:sa, glowArea:sga, ui:layHits, outPx:Math.round(ca),
                 rect:[Math.round(cr.l),Math.round(cr.t),Math.round(cr.r),Math.round(cr.b)]};
  }
  return out;
})()"""


REACH = r"""(function(){
  /* 落到截图那一幕：地面 → 开「此刻头顶」→ 用招呼语的「带我飞一遍」起飞导览。
     招呼语会被自发话题顶掉，所以装一个页面内监视器：一旦出现这句就立刻点。 */
  var log = [];
  if (window.GX && GX.mode && GX.mode() !== 'ground') {
    var mb = document.getElementById('modeBtn'); if (mb) { mb.click(); log.push('modeBtn'); }
  }
  var lb = document.querySelector('#nav button[data-sec="light"]');
  var p = document.getElementById('panel');
  if (!(p && p.classList.contains('open')) || document.getElementById('sec-light').className.indexOf('on') < 0) {
    if (lb) { lb.click(); log.push('sec-light'); }
  }
  window.__XZT__ = window.__XZT__ || {clicked:false};
  if (!window.__XZT__.clicked) {
    window.__XZT__.timer = setInterval(function () {
      var c = document.getElementById('xzChip');
      if (c && getComputedStyle(c).display !== 'none' && c.textContent.indexOf('带我飞') >= 0) {
        clearInterval(window.__XZT__.timer); window.__XZT__.clicked = true; c.click();
      }
    }, 100);
    var c0 = document.getElementById('xzChip');
    if (c0 && getComputedStyle(c0).display !== 'none' && c0.textContent.indexOf('带我飞') >= 0) {
      clearInterval(window.__XZT__.timer); window.__XZT__.clicked = true; c0.click();
      log.push('chip-now');
    } else log.push('chip-waiting');
  } else log.push('already-clicked');
  return log.join(',');
})()"""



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
        raise SystemExit('FAIL no page target')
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
        res = (r.get('result') or {}).get('result') or {}
        return res.get('value')

    send('Runtime.enable')
    send('Page.enable')
    print('PAGE', PAGE)
    print('skip-intro:', ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()"))
    for _ in range(90):
        if ev("(function(){var s=window.NAVIGATOR&&NAVIGATOR.state();return s&&s.alive?1:0;})()"):
            break
        time.sleep(1.0)
    print('alive reached:', ev("(function(){var s=window.NAVIGATOR&&NAVIGATOR.state();"
                               "return s?JSON.stringify({alive:s.alive,cap:(s.cap||'').slice(0,24),"
                               "chip:s.chip,mode:GX.mode()}):'none';})()"))
    print('reach:', ev(REACH))
    for _ in range(60):
        txt = ev("(function(){var s=window.NAVIGATOR&&NAVIGATOR.state();"
                 "return s?(s.cap||''):'';})()") or ''
        if 'Bortle' in txt or '滑杆' in txt or '拖' in txt:
            break
        time.sleep(1.0)
    time.sleep(4.0)
    d = ev(PROBE)
    print('DIAG', json.dumps(d, ensure_ascii=False, indent=1))

    def shot(tag):
        import base64
        raw = (send('Page.captureScreenshot', {'format': 'png'}).get('result') or {}).get('data')
        if not raw:
            print('SHOT', tag, 'none')
            return
        fn = os.path.join(SHOT, 'xz_invisible_%s_%s.png' %
                          ('live' if os.environ.get('URL') else 'local', tag))
        with open(fn, 'wb') as f:
            f.write(base64.b64decode(raw))
        print('SHOT', fn, len(raw))

    shot('tour')

    def settle():
        for _ in range(30):
            s = ev("(function(){var s=NAVIGATOR.state();"
                   "return JSON.stringify([Math.round(s.nav.x),Math.round(s.nav.y),"
                   "Math.round(s.nav.tx),Math.round(s.nav.ty)]);})()")
            try:
                x, y, tx, ty = json.loads(s)
                if abs(tx - x) < 10 and abs(ty - y) < 10:
                    return (x, y)
            except Exception:
                pass
            time.sleep(1.0)
        return None

    # 站位扫描：这些点里有若干会落进面板/竖栏里，看生产避让到底能不能兜住
    print('SWEEP（每点：起飞→落稳→量剪影相交）')
    print('body 直系子元素:', json.dumps((d or {}).get('bodyKids'), ensure_ascii=False))
    ev("NAVIGATOR.freeze(true)")
    worst = None
    PTS = [(0.50, 0.40), (0.66, 0.30), (0.80, 0.25), (0.50, 0.72), (0.14, 0.50), (0.90, 0.80),
           (0.02, 0.50), (0.50, 0.02), (0.98, 0.50), (0.50, 0.98), (0.02, 0.02), (0.72, 0.10)]
    if os.environ.get('PTS'):          # 复测时只跑可疑站位，省掉每点 1s×N 的落稳等待
        PTS = [tuple(map(float, kv.split('/'))) for kv in os.environ['PTS'].split(',')]
    for fx, fy in PTS:
        ev("NAVIGATOR.park(%s,%s)" % (fx, fy))
        pos = settle()
        q = ev(PROBE) or {}
        ov = q.get('overlap') or []
        sil = q.get('silhouette') or {}
        silS = q.get('silhouetteSolid') or {}
        out = q.get('outside') or {}
        cap = q.get('capVs') or {}
        total = sum(o['area'] for o in ov)
        bad = (total + 1000 * (out.get('x', 0) or 0) + 1000 * (out.get('y', 0) or 0)
               + 3 * (cap.get('silArea') or 0) + (cap.get('glowArea') or 0))   # 泡压本体权重最高，压光晕只作选帧用
        print('  park %.2f/%.2f -> nav=%s foot=%s sil=%s%s silSolid=%s lit=%s outside=%s overlap=%s capVs=%s keepout=%s' % (
            fx, fy, pos, q.get('foot'),
            [sil.get('l'), sil.get('t'), sil.get('rr'), sil.get('b')],
            ' NONE' if sil.get('none') else '',
            [silS.get('l'), silS.get('t'), silS.get('rr'), silS.get('b')],
            silS.get('lit'),
            [out.get('x'), out.get('y'), str(out.get('pct')) + '%'],
            [(o['layer'], o['dir'], o['area'], o['knownInKeepout']) for o in ov] or 'clean',
            {'silArea': cap.get('silArea'), 'glowArea': cap.get('glowArea'),
             'ui': [(u['layer'], u['area']) for u in (cap.get('ui') or [])],
             'outPx': cap.get('outPx'), 'rect': cap.get('rect')},
            q.get('keepout')))
        if worst is None or bad > worst[0]:
            worst = (bad, fx, fy)
    if worst:
        ev("NAVIGATOR.park(%s,%s)" % (worst[1], worst[2]))
        settle()
        shot('worst')
    print('keepout 表（角色起飞时唯一的约束）:', json.dumps((d or {}).get('keepout'), ensure_ascii=False))
    print('全部有内容浮层:', json.dumps((d or {}).get('layers'), ensure_ascii=False))
finally:
    try:
        ws.close()
    except Exception:
        pass
    proc.terminate()
    try:
        proc.wait(timeout=15)
    except Exception:
        proc.kill()
