"""
蓝圈到底指错了没有，指错多少 px——不靠肉眼截图猜，用两条独立通路互查。

  投影通路：GROUND.screenOf(i)  —— 星仔画圈用的就是它（navigator.js drawIndicators）
  拾取通路：GROUND.pick(x, y)   —— 用户点天、engine.js 点选用的就是它

两条路各自读一份星位数组：screenOf 用 ground.js 的 starGeoPos，pickStar 用引擎传进来的
cfg.pick.pos/mag/idx。同一个 i 落在两个数组的不同位置，圈就会画在「天上根本没有那颗星」的地方，
用户在截图里看到的就是「圈指的位置不对」。这一支把三件事量化：
  1) 拾取通路在这个场景里到底有没有输出（排除 pick 整条为 null 这种更根本的坏法）；
  2) 反方向往返：在屏幕上按网格取点，pick 到某颗星后再用 screenOf 那个索引投影回来，量两点距离；
  3) 正方向往返：拿被圈的索引，screenOf 出点后立刻 pick 回去，看是不是同一颗。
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
PAGE = 'file:///' + os.path.join(ROOT, 'index.html').replace('\\', '/')
PORT = 9100 + (os.getpid() % 60)
profile = tempfile.mkdtemp(prefix='qcbeam')

# 反方向往返：网格取样，统计「pick 命中的那颗星，screenOf 投回来离取样点多远」
RT = ("(function(){var W=innerWidth,H=innerHeight,hits=[],miss=0,pairs=[];"
      "for(var ry=0.18;ry<0.9;ry+=0.13)for(var rx=0.08;rx<0.94;rx+=0.08){"
      "var x=Math.round(W*rx),y=Math.round(H*ry);var j=GROUND.pick(x,y);"
      "if(!j){miss++;continue;}hits.push(j.i);"
      "var p=GROUND.screenOf(j.i);if(!p){pairs.push({i:j.i,noscreen:1});continue;}"
      "pairs.push({i:j.i,d:Math.round(Math.hypot(p.x-x,p.y-y)),alt:Math.round(p.alt),"
      "front:!!p.front});}"
      "var ds=pairs.filter(function(q){return typeof q.d==='number'}).map(function(q){return q.d});"
      "ds.sort(function(a,b){return a-b});"
      "return {hitCount:hits.length,miss:miss,distinct:Array.from(new Set(hits)).length,"
      "dmin:ds[0],dmed:ds[Math.floor(ds.length/2)],dmax:ds[ds.length-1],"
      "worst:pairs.slice().sort(function(a,b){return (b.d||0)-(a.d||0)}).slice(0,4)};})")

# 正方向往返：对若干已知索引，screenOf → pick 回来是不是同一颗
FWD = ("(function(idx){var out=[];for(var k=0;k<idx.length;k++){var i=idx[k];"
       "var p=GROUND.screenOf(i);if(!p){out.push({i:i,none:1});continue;}"
       "var j=GROUND.pick(p.x,p.y);"
       "out.push({i:i,x:Math.round(p.x),y:Math.round(p.y),front:!!p.front,z:+p.z.toFixed(3),"
       "alt:Math.round(p.alt),back:j?j.i:null});}return out;})")

FORWARD = """
(async function(){
  function waitBeam(n){return new Promise(function(res){var k=0;(function step(){
    var b=NAVIGATOR.state().beam;if(b>=0||k++>n)return res(b);
    requestAnimationFrame(step);})();});}
  var FWD=%s, RT=%s;
  var out={};
  // 3) 正方向：先拿「被圈的这颗」——按导演台的讲一颗星走真实用户路径
  var btn=document.querySelectorAll('#xzDir .btns button')[3];
  if(btn)btn.click();
  var beam=await waitBeam(240);
  out.beam=beam;
  out.fwd=FWD(beam>=0?[beam]:[]);
  // 再拿几颗「亮星子集」里的星做对照：这些一定在 pick 名单内
  var cand=[];try{var bs=GROUND.brightest?GROUND.brightest(6):null;}catch(e){}
  if(bs&&bs.length){for(var i=0;i<bs.length;i++)cand.push(typeof bs[i]==='number'?bs[i]:(bs[i].i));}
  if(cand.length)out.bright=FWD(cand.slice(0,6));
  // 1)+2) 反向往返
  out.rt=RT();
  // 命名星（含五车二）直接点名测一遍：命名星被强制塞进 pick 名单，最该指得准
  var named=[];
  for(var k=0;k<4000&&named.length<6;k++){try{if(GX.starInfo(k).name)named.push(k);}catch(e){break;}}
  out.namedKeys=named;
  if(named.length)out.named=FWD(named);
  return out;
}).call(null)
""" % (FWD, RT)


def run():
    proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--disable-gpu-sandbox',
                             '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
                             '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
                             '--window-size=1280,800', PAGE], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    target = None
    for _ in range(120):
        try:
            with urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2) as r:
                for t in json.load(r):
                    if t.get('type') == 'page' and 'index.html' in t.get('url', ''):
                        target = t
                        break
        except Exception:
            pass
        if target:
            break
        time.sleep(0.5)
    if not target:
        print('no page target on port', PORT, flush=True)
        return 3
    print('attached:', target.get('url', '')[:110], 'port', PORT, flush=True)
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=180)
    mid = [0]
    EXC = []

    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get('id') == mid[0]:
                return m.get('result', {})

    def ev(expr, await_p=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True,
                                      'awaitPromise': bool(await_p)})
        # Runtime.evaluate 的应答里，RemoteObject 和 exceptionDetails 都在 send() 返回的
        # 那一层【里面】（CDP 的 result 字段），所以要下钻一层取 value；
        # 在这一层直接找 'value' 会让每个读数都变成 None——连 document.readyState 都是 None
        # 就说明是探针自己接错了线，不是页面没就绪。
        ed = r.get('exceptionDetails')
        outer = r.get('result') or {}
        if not ed:
            ed = outer.get('exceptionDetails') if isinstance(outer, dict) else None
        if ed:
            return {'__evalerr__': str(ed)[:200]}
        return outer.get('value') if isinstance(outer, dict) else None

    def drain():
        try:
            ws.settimeout(0.2)
            while True:
                m = json.loads(ws.recv())
                if m.get('method') == 'Runtime.exceptionThrown':
                    d = m['params']['exceptionDetails']
                    EXC.append((d.get('text') or '')[:80] + ' | ' +
                               str((d.get('exception') or {}).get('description', ''))[:160])
                elif m.get('method') == 'Log.entryAdded':
                    e = m['params']['entry']
                    if e.get('level') == 'error':
                        EXC.append('LOG:' + (e.get('text') or '')[:160])
        except Exception:
            pass
        finally:
            ws.settimeout(180)

    send('Runtime.enable')
    send('Log.enable')
    # 自检：连 readyState 都读不到就是探针接线错，立刻退出，不再白烧 220 秒等待预算
    rs = None
    for _ in range(30):
        rs = ev("document.readyState")
        if isinstance(rs, str) and rs:
            break
        time.sleep(0.5)
    if not isinstance(rs, str) or not rs:
        print('HARNESS FAULT: Runtime.evaluate 取不到值（raw=%s）' %
              json.dumps(send('Runtime.evaluate', {'expression': '1+1', 'returnByValue': True})),
              flush=True)
        ws.close()
        return 4
    print('probe self-check ok readyState=%s' % rs, flush=True)
    t0 = time.time()
    alive = False
    last_report = 0
    # 与主探针同一预算（星仔要等片头放完 + 星表建完才在场，软件渲染下这一步很慢）
    while time.time() - t0 < 220:
        drain()
        if ev("(function(){try{return NAVIGATOR.state().alive?'1':''}catch(e){return ''}})()"):
            alive = True
            break
        if time.time() - t0 - last_report > 25:
            last_report = time.time() - t0
            print('  [%3ds] ready=%s nav=%s ver=%s intro=%s err=%s' % (
                time.time() - t0,
                ev("document.readyState"),
                ev("typeof NAVIGATOR"),
                ev("String(window.__SIDERA_VER__)"),
                ev("(function(){var i=document.getElementById('intro');"
                   "return i?(getComputedStyle(i).display+'/'+i.className):'none';})()"),
                ev("JSON.stringify((window.__NAV_ERR||'').toString().slice(0,80))")), flush=True)
        time.sleep(1)
    print('exceptions:', json.dumps(EXC[:8], ensure_ascii=False), flush=True)
    print('alive:', alive, flush=True)
    if not alive:
        return 2

    ev("var s=document.getElementById('bortle');s.value='5';s.dispatchEvent(new Event('input'));")
    ev("(function(){if(GX.mode()!=='ground')document.getElementById('modeBtn').click();})()")
    time.sleep(2.0)
    # 召唤导演台（讲一颗星按钮在里面）；走 send() 才能拿到应答，裸 send+recv 会读到别的事件
    KWS = {'key': 'D', 'code': 'KeyD', 'windowsVirtualKeyCode': 68,
           'nativeVirtualKeyCode': 68, 'modifiers': 9}      # Shift(8)+Alt(1)
    send('Input.dispatchKeyEvent', dict(KWS, type='keyDown'))
    send('Input.dispatchKeyEvent', dict(KWS, type='keyUp'))
    time.sleep(1.5)
    print('camera:', json.dumps(ev("GROUND.state()"), ensure_ascii=False), flush=True)
    print('has brightest:', ev("typeof GROUND.brightest"), 'has NAMED:', ev("!!GX.NAMED"), flush=True)
    out = ev(FORWARD, True)
    print(json.dumps(out, ensure_ascii=False, indent=1), flush=True)
    ws.close()
    return 0


sys.exit(run())
