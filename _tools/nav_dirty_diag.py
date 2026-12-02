#!/usr/bin/env python3
"""领航员「落定仍被压」取证诊断（不是门禁，是找根因的显微镜）。

nav_visual 两轮在同一处讲解位给出不同结果（stop3 的 nav_ov_panel 一次 0、一次 355；
stop0 的语泡 ui 一次 0、一次 13）——间歇性 = 时序相关，不能靠改阈值压住。
本脚本把角色钉在 stop3，之后每帧读一次：
  ① 真实剪影与各浮层的交集（以及压的是第几块、那块矩形）；
  ② 与「正在讲的控件」的交集（aimchk 那条量）；
  ③ 此刻屏幕上到底存不存在「零重叠 + 不出框」的干净位（按摆放同一套数学独立重算），
     以及最近的干净位离当前站位多远；
  ④ 是否「停稳」（d=|t−pos|）——生产里的 0.5s 自查只在停稳时跑。
判定只看一件事：脏位存在时，干净位是否也存在。
  干净位存在 → 是让位闸门没跑（parked 判据 / 间隔 / 飞行中点），产品 bug，改产品；
  干净位不存在 → 是几何事实，得改让步策略（缩位或换指法），不能假装是闸门的问题。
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
PORT = 9700 + (os.getpid() % 90)
profile = tempfile.mkdtemp(prefix='xzdiag_')

# 与生产同一套摆放数学（scoreAt/inFrame 的口径）：EDGE_M=16、foot 四象限、±0 余量。
# 独立重算「有没有干净位」，不用产品的答案自证。
DIAG = ("(function(){var st=NAVIGATOR.state();var f=st.foot,M=16;"
        "var W=innerWidth,H=innerHeight;"
        "var L=st.nav.x-f.l,T=st.nav.y-f.t,R=st.nav.x+f.r,B=st.nav.y+f.b;"
        "var av=st.overlays||[];var worst=0,wi=-1;"
        "for(var i=0;i<av.length;i++){var q=av[i];"
        "var w=Math.min(R,q.right)-Math.max(L,q.left),h=Math.min(B,q.bottom)-Math.max(T,q.top);"
        "var a=(w>0&&h>0)?w*h:0;if(a>worst){worst=a;wi=i;}}"
        "var out=Math.round(Math.max(0,M-L)+Math.max(0,R-W+M)+Math.max(0,M-T)+Math.max(0,B-H+M));"
        "var c=document.getElementById('verifyCard');var cr=c?c.getBoundingClientRect():null;"
        "var cov=0;if(cr){var w2=Math.min(R,cr.right)-Math.max(L,cr.left),h2=Math.min(B,cr.bottom)-Math.max(T,cr.top);"
        "cov=(w2>0&&h2>0)?Math.round(w2*h2):0;}"
        # 干净位穷举：40px 网格 + 每个浮层四边贴缝（比 placeBox 的 64px 候选更密，不会漏解）
        "var bw=R-L,bh=B-T,xs=[M],ys=[M],clean=0,cdist=1e9;"
        "for(var i=0;i<av.length;i++){xs.push(av[i].right,M);ys.push(av[i].bottom,M);}"
        "for(var g=0;g<=W-bw;g+=40)xs.push(g);"
        "for(var g2=0;g2<=H-bh;g2+=40)ys.push(g2);"
        "function ok(l,t){if(l<M||t<M||l+bw>W-M||t+bh>H-M)return false;"
        "for(var i=0;i<av.length;i++){var q=av[i];"
        "if(l<q.right&&l+bw>q.left&&t<q.bottom&&t+bh>q.top)return false;}return true;}"
        "for(var a=0;a<xs.length;a++)for(var b=0;b<ys.length;b++){"
        "if(ok(xs[a],ys[b])){clean++;var d=Math.hypot(xs[a]-(st.nav.x-bw/2),ys[b]-(st.nav.y-bh/2));"
        "if(d<cdist)cdist=d;}}"
        "var cb=st.capBox;var capUi=0;"
        # 语泡「在场」才算遮挡：淡出中的泡 display 仍是 block、坐标还留着，
        # 但它已经透明了——把不可见的框算成遮挡，是探针在给自己造红牌。
        "var capNode=document.getElementById('xzCap'),kcs=capNode?getComputedStyle(capNode):null;"
        "var capOp=kcs?parseFloat(kcs.opacity):0;"
        "var capVis=!!(kcs&&kcs.display!=='none'&&kcs.visibility!=='hidden'&&capOp>0.05);"
        "if(cb){for(var i=0;i<av.length;i++){var q=av[i];"
        "var w3=Math.min(cb.l+cb.w,q.right)-Math.max(cb.l,q.left),h3=Math.min(cb.t+cb.h,q.bottom)-Math.max(cb.t,q.top);"
        "if(w3>0&&h3>0)capUi+=w3*h3;}}"
        # ★ 独立现量一份避让表（绕开产品的 200ms 缓存），再和产品那份对差：
        #   「语泡压面板」若真是缓存脏读，就有若干帧 freshMiss>0 且 capUi>0 ——
        #   分不清「解算器没解出来」还是「清单里根本没这一块」时，这个差值就是判决书。
        "var fz=[];var all=document.body.querySelectorAll('*');"
        "for(var i=0;i<all.length;i++){var el=all[i];"
        "if(el.closest&&el.closest('#xzLayer,#xzCap,#xzPlan,#xzSpot,#xzHit'))continue;"
        "if(el.id==='labels'||el.id==='skyglow')continue;"
        "var gcs=getComputedStyle(el);if(gcs.position==='static')continue;"
        "var zz=parseInt(gcs.zIndex,10);if(!(zz>14))continue;"
        "if(gcs.display==='none'||gcs.visibility==='hidden'||parseFloat(gcs.opacity)<0.05)continue;"
        "var fr=el.getBoundingClientRect();if(fr.width<24||fr.height<24)continue;"
        "if(fr.width*fr.height>W*H*0.6)continue;"
        "if(fr.right<0||fr.bottom<0||fr.left>W||fr.top>H)continue;"
        "fz.push({left:fr.left-10,top:fr.top-10,right:fr.right+10,bottom:fr.bottom+10});}"
        "function covx(b,L){var s=0;for(var i=0;i<L.length;i++){var q=L[i];"
        "var w=Math.min(b.l+b.w,q.right)-Math.max(b.l,q.left),h=Math.min(b.t+b.h,q.bottom)-Math.max(b.t,q.top);"
        "if(w>0&&h>0)s+=w*h;}return Math.round(s);}"
        "function missx(L1,L2){var o=0;for(var i=0;i<L1.length;i++){var q=L1[i],f=false;"
        "for(var k=0;k<L2.length;k++){var p=L2[k];"
        "if(p.left-20<=q.left&&p.top-20<=q.top&&p.right+20>=q.right&&p.bottom+20>=q.bottom){f=true;break;}}"
        "if(!f)o++;}return o;}"
        "var capUiF=cb?covx(cb,fz):0,freshMiss=missx(fz,av),avMiss=missx(av,fz),bodyUiF=0;"
        "for(var i=0;i<fz.length;i++){var q=fz[i];"
        "var w4=Math.min(R,q.right)-Math.max(L,q.left),h4=Math.min(B,q.bottom)-Math.max(T,q.top);"
        "if(w4>0&&h4>0)bodyUiF+=w4*h4;}"
        "var capUiAny=capUi;if(!capVis)capUi=0;"
        # ★ 语泡尺寸的干净位穷举（与产品 placeBox 同一族候选：64px 网格 + 贴缝 + 中心锚点）。
        #   分不清「解算器没解出来」还是「几何上就没有位」时，加多少 sleep 都白搭。
        "var capClean=0,capCd=1e9;"
        "if(cb){var cwl=cb.w,chh=cb.h,cxs=[16],cys=[16];"
        "for(var g=0;g<=W-cwl;g+=64)cxs.push(g);"
        "for(var g2=0;g2<=H-chh;g2+=64)cys.push(g2);"
        "for(var i=0;i<av.length;i++){cxs.push(av[i].right,av[i].left-cwl);"
        "cys.push(av[i].bottom,av[i].top-chh);}"
        "function cok(l,t){if(l<M||t<M||l+cwl>W-M||t+chh>H-M)return false;"
        "for(var i=0;i<av.length;i++){var q=av[i];"
        "if(l<q.right&&l+cwl>q.left&&t<q.bottom&&t+chh>q.top)return false;}return true;}"
        "for(var a=0;a<cxs.length;a++)for(var b=0;b<cys.length;b++){"
        "if(cok(cxs[a],cys[b])){capClean++;var d2=Math.hypot(cxs[a]-cb.l,cys[b]-cb.t);"
        "if(d2<capCd)capCd=d2;}}}"
        "return{t:Math.round(performance.now()),pos:[Math.round(st.nav.x),Math.round(st.nav.y)],"
        "tgt:[Math.round(st.nav.tx),Math.round(st.nav.ty)],d:Math.round(Math.hypot(st.nav.tx-st.nav.x,st.nav.ty-st.nav.y)),"
        "body:[Math.round(L),Math.round(T),Math.round(R),Math.round(B)],foot:[f.l,f.t,f.r,f.b],"
        "size:Math.round(st.nav.size*100)/100,sq:Math.round(st.nav.sq*100)/100,"
        "ov:Math.round(worst),wi:wi,wnull:wi<0?null:[Math.round(av[wi].left),Math.round(av[wi].top),"
        "Math.round(av[wi].right),Math.round(av[wi].bottom)],"
        "out:out,card:cov,n:av.length,clean:clean,cdist:cdist>1e8?-1:Math.round(cdist),"
        "adv:st.advancing,free:st.free,idx:st.idx,spot:st.spot,"
        "capBox:cb,capUi:Math.round(capUi),capClean:capClean,"
        "capUiAny:Math.round(capUiAny),capVis:capVis,capOp:Math.round(capOp*100)/100,"
        "capUiF:Math.round(capUiF),freshMiss:freshMiss,avMiss:avMiss,bodyUiF:Math.round(bodyUiF),"
        "nFresh:fz.length,"
        "capCd:capCd>1e8?-1:Math.round(capCd),vw:W,vh:H};})()")

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                         '--user-data-dir=' + profile, '--remote-debugging-port=' + str(PORT),
                         '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                         '--window-size=1280,800', PAGE],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
errors = []
try:
    target = None
    for _ in range(80):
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
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=60)
    mid = [0]

    def handle(m):
        if m.get('method') == 'Runtime.exceptionThrown':
            errors.append('EXC ' + json.dumps(m['params'])[:200])
        elif m.get('method') == 'Log.entryAdded':
            e = m['params']['entry']
            if e.get('level') == 'error' and 'favicon' not in (e.get('url') or ''):
                errors.append('LOG ' + e.get('text', '')[:150])

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == mid[0]:
                return m
            handle(m)

    def ev(expr, await_p=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True,
                                      'awaitPromise': await_p})
        # CDP 回执是双层信封：message.result 里再套 evaluate 的 result。只剥一层会恒得 None，
        # 表现是「所有探针静默返回空、却一个错也不报」（本轮就栽在这儿）。
        res = (r.get('result') or {}).get('result') or {}
        ex = (r.get('result') or {}).get('exceptionDetails')
        if r.get('error') or ex or ('value' not in res):
            print('EVAL-ERR ' + json.dumps(r)[-320:])
        return res.get('value')

    send('Runtime.enable')
    send('Log.enable', {'enable': True})
    send('Page.enable')

    def pump(n=3):
        for _ in range(n):
            ev("(async function(){await new Promise(function(r){requestAnimationFrame(r);});"
               "if(window.NAVIGATOR)NAVIGATOR.render();return 1;})()", True)

    def wait(fn, tries, name):
        for _ in range(tries):
            pump()
            v = ev(DIAG)
            if v and fn(v):
                return v
            time.sleep(0.4)
        print('TIMEOUT waiting for ' + name)
        return v

    for _ in range(120):
        if ev("(function(){return !!(window.NAVIGATOR&&window.GROUND&&NAVIGATOR.state().alive);})()") is True:
            break
        time.sleep(0.5)
    ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
    wait(lambda v: True, 5, 'warm')
    ev("NAVIGATOR.freeze(true)")

    stats = []

    def sample(tag, n):
        """逐帧读「脏位」与「干净位」是否同时存在，并留住最脏那一帧用于归因。"""
        rec = {'tag': tag, 'frames': 0, 'dirty': 0, 'dirty_room': 0, 'cap': 0, 'cap_room': 0,
               'cap_invis': 0, 'capF': 0, 'stale': 0, 'nFresh': None,
               'worst': None, 'cap_worst': None, 'vw': None, 'vh': None, 'n': None, 'nulls': 0}
        stats.append(rec)
        for i in range(n):
            pump(1)
            v = ev(DIAG)
            if not v:
                rec['nulls'] += 1
                continue
            rec['frames'] += 1
            rec['vw'], rec['vh'], rec['n'] = v['vw'], v['vh'], v['n']
            rec['nFresh'] = v['nFresh']
            if v['ov'] > 0 or v['card'] > 0:
                rec['dirty'] += 1
                if v['clean'] > 0:
                    rec['dirty_room'] += 1
                if not rec['worst'] or max(v['ov'], v['card']) > max(rec['worst']['ov'], rec['worst']['card']):
                    rec['worst'] = v
            if v['capUiAny'] > 0:
                if v['capVis']:
                    rec['cap'] += 1
                    if v['capClean'] > 0:
                        rec['cap_room'] += 1
                else:
                    rec['cap_invis'] += 1
                if v['capUiF'] > 0:
                    rec['capF'] += 1
                if v['freshMiss'] > 0 or v['avMiss'] > 0:
                    rec['stale'] += 1
                if not rec['cap_worst'] or v['capUiAny'] > rec['cap_worst']['capUiAny']:
                    rec['cap_worst'] = v
            if i % 7 == 0 or v['ov'] > 0 or v['card'] > 0 or v['capUiAny'] > 0:
                print('  #%02d d=%-4s 角色ov=%-6s压第%s块%s 卡=%-5s 出框=%-4s 角色干净位=%-4s最近%4spx'
                      ' 语泡ui=%-6s可见=%s(α%s) 现量=%-6s 干净位=%-4s最近%4spx'
                      ' 清单差(现量缺/产品缺)=%s/%s 角色现量ov=%s sq=%s adv=%s spot=%s'
                      % (i, v['d'], v['ov'], v['wi'], v['wnull'], v['card'], v['out'], v['clean'], v['cdist'],
                         v['capUiAny'], v['capVis'], v['capOp'], v['capUiF'], v['capClean'], v['capCd'],
                         v['freshMiss'], v['avMiss'], v['bodyUiF'], v['sq'], v['adv'], v['spot']))
            time.sleep(0.25)
        print('---- %s：帧=%s 角色脏=%s(有干净位=%s) 语泡脏=%s(有干净位=%s;透明帧=%s)'
              ' 语泡现量脏=%s 清单脏读帧=%s 浮层=%s/%s 视口=%sx%s 探针空读=%s'
              % (tag, rec['frames'], rec['dirty'], rec['dirty_room'], rec['cap'], rec['cap_room'],
                 rec['cap_invis'], rec['capF'], rec['stale'], rec['n'], rec['nFresh'],
                 rec['vw'], rec['vh'], rec['nulls']))
        return rec

    # 场景 A：宽视口 + 到站 stop3（门禁里 nav_ov_panel=355 那一处）
    ev("(function(){var b=document.getElementById('xzChip');"
       "if(b&&b.style.display!=='none')b.click();return 1;})()")
    wait(lambda v: v['idx'] == 0, 60, 'stop0（航线条已出现）')
    ev("(function(){var p=document.getElementById('xzPlan');"
       "if(p&&p.children.length>3)p.children[3].click();return 1;})()")
    v = wait(lambda v: v['idx'] == 3, 90, 'stop3')
    print('到站 stop3： ' + json.dumps(v, ensure_ascii=False))
    sample('A 宽视口·到站stop3', 45)

    # 场景 B：把视口收窄到与门禁同宽（面板与角色抢位，正是 355px² 的发生条件）
    send('Emulation.setDeviceMetricsOverride',
         {'width': 1033, 'height': 800, 'deviceScaleFactor': 1, 'mobile': False})
    time.sleep(1.5)
    sample('B 窄视口1033·面板抢位', 45)

    # 场景 C：放开主动性（不冻结）——自发起念 + 在飞的语泡，门禁「语泡不盖界面（全帧）」红的那条路径
    send('Emulation.clearDeviceMetricsOverride')
    time.sleep(0.8)
    ev("NAVIGATOR.freeze(false)")
    sample('C 自由飞行·语泡', 70)

    def blame(rec, key, label):
        dirty, room = rec[key], rec[key + '_room']
        if not dirty:
            print('  归因 %s：全程不脏（本轮未复现）' % label)
        elif room:
            print('  归因 %s：%s 帧脏，其中 %s 帧明明有干净位 → 让位闸门没跑（产品 bug，改产品）'
                  % (label, dirty, room))
            print('    最脏一帧：' + json.dumps(rec['worst'] if key == 'dirty' else rec['cap_worst'],
                                                ensure_ascii=False))
        else:
            print('  归因 %s：%s 帧脏且全部无干净位 → 几何事实，得改让步策略（缩位/换指法），不是闸门问题'
                  % (label, dirty))
        if key == 'cap':
            print('    其中透明帧(α≤0.05，泡已淡出)= %s / 现量清单也判脏= %s / 产品清单与现量清单有差= %s'
                  % (rec['cap_invis'], rec['capF'], rec['stale']))

    for rec in stats:
        blame(rec, 'dirty', rec['tag'] + '·角色')
        blame(rec, 'cap', rec['tag'] + '·语泡')
    print('errors:', json.dumps(errors[:4], ensure_ascii=False))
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
