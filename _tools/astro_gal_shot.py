#!/usr/bin/env python3
"""抓《星穹智探》(AstroVerse) 银河系尺度的真实画面：置 logD>0.5 + 打开结构示意，泵帧后截图。
只为取证「那一套宇宙模型」长什么样，不改 AstroVerse 任何文件。"""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

# AstroVerse 是本机另一套历史工程，不随本包外发：位置由环境变量 ASTRO_HOME 给，
# 缺件时大声报错——这个探针只为取证旧宇宙模型的观感，跑不通不影响本站任何判据。
ASTRO = os.environ.get("ASTRO_HOME") or "" 
if not os.path.isfile(ASTRO):
    raise SystemExit("找不到 AstroVerse 首页：%s；设环境变量 ASTRO_HOME 指向本地副本。" % ASTRO)
PAGE = 'file:///' + ASTRO.replace('\\', '/')
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTDIR = os.path.join(ROOT, '_shots')
W, H = '1280', '800'
PORT = 9600 + (os.getpid() % 200)
profile = tempfile.mkdtemp(prefix='qcgal')

SETUP = r"""
(function(){
  try{
    // 关掉片头遮罩：优先走官方 dismiss，再兜底直接隐藏
    try{ if(window.__SPLASH__ && __SPLASH__.enter) __SPLASH__.enter(); }catch(e){}
    var sp=document.getElementById('splash'); if(sp) sp.style.display='none';
    if(typeof logD!=='undefined') logD=3.6;
    if(window.__GAL__ && __GAL__.structure) __GAL__.structure(true);
    if(window.__GAL__ && __GAL__.update) __GAL__.update();
    var s=window.__GAL__ && __GAL__.spr ? __GAL__.spr() : null;
    return {gal:!!s, vis:s?s.visible:null, ld:(typeof logD!=='undefined'?logD:null),
            splash:(sp?sp.style.display:'gone')};
  }catch(e){ return {err:String(e&&e.message||e)}; }
})()
"""

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--allow-file-access-from-files', '--use-gl=angle', '--use-angle=swiftshader',
    '--window-size=%s,%s' % (W, H), '--hide-scrollbars', '--disable-extensions', '--mute-audio', PAGE],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
try:
    target = None
    for _ in range(120):
        time.sleep(0.25)
        try:
            data = json.loads(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2).read())
        except Exception:
            continue
        for t in data:
            if t.get('type') == 'page' and 'index.html' in t.get('url', ''):
                target = t; break
        if target: break
    if not target:
        print('NO_TARGET'); sys.exit(2)
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=120); ws.settimeout(120)
    mid = [0]
    def send(method, params=None):
        mid[0] += 1
        ws.send(json.dumps({'id': mid[0], 'method': method, 'params': params or {}}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get('id') == mid[0]: return msg.get('result', {})
    def ev(expr, awaitp=False):
        r = send('Runtime.evaluate', {'expression': expr, 'returnByValue': True, 'awaitPromise': awaitp})
        if 'exceptionDetails' in r:
            print('EVAL_ERR', json.dumps(r['exceptionDetails'], ensure_ascii=False)[:400]); return None
        return r.get('result', {}).get('value')
    send('Runtime.enable'); send('Page.enable')
    ready = False
    for _ in range(120):
        if ev("!!(window.__GAL__ && document.querySelector('canvas'))") is True: ready = True; break
        time.sleep(0.5)
    print('READY', ready)
    if not ready: sys.exit(2)
    print('SETUP', json.dumps(ev(SETUP), ensure_ascii=False))
    # 泵帧让 updateGalaxy 落到渲染
    ev("(function(){try{for(var i=0;i<60;i++){if(window.__GAL__&&__GAL__.update)__GAL__.update();}}catch(e){return String(e);}return 'pumped';})()")
    time.sleep(1.2)
    print('SETUP2', json.dumps(ev(SETUP), ensure_ascii=False))
    for tag in ['galaxy', 'galaxy2']:
        shot = send('Page.captureScreenshot', {'format': 'png'})
        if shot.get('data'):
            p = os.path.join(OUTDIR, 'astro_%s.png' % tag)
            with open(p, 'wb') as f: f.write(base64.b64decode(shot['data']))
            print('SHOT', p, len(shot['data']))
        time.sleep(1.0)
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    proc.terminate()
    try: proc.wait(timeout=5)
    except Exception: proc.kill()
