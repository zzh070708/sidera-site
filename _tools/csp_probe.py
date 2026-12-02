#!/usr/bin/env python3
"""CSP 上线加固取证：确认收紧后的内容安全策略【没有】打断真实链路。

浏览器会把每次 CSP 违规打成一条 console/Log 错误（"Refused to ..."）。本探针：
  1) 打开页面，断言加载期间零 CSP 违规、零运行时异常（贴图 jpg、three、星表、字体都在 'self' 内）。
  2) 真实触发手势模型：dynamic import vision_bundle.mjs + FilesetResolver(wasm) +
     HandLandmarker.createFromOptions —— 这一步同时考验 script-src 'self' +
     'wasm-unsafe-eval'(WASM) + worker/child-src blob:，只有全放行才会成功。
     不接摄像头（那要真机），只证明 CSP 允许模型装配。
  3) 校验 connect-src 白名单：首页含 https://api.deepseek.com，研究页不含；
  4) 主动注入内联脚本与 example-not-allowed.test 外联，必须同时观察到
     securitypolicyviolation 事件；任意 fetch 失败不能当作 CSP 阻断证据。
  页面类型由 PAGE_KIND=index/research 指定；研究页只验证脚本与 CSP，不触发摄像头。
"""
import json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = os.environ.get('URL') or 'http://127.0.0.1:8899/index.html?shot=1'
PORT = 9900 + (os.getpid() % 60)
profile = tempfile.mkdtemp(prefix='qccsp')

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--use-gl=angle', '--use-angle=swiftshader', '--allow-file-access-from-files',
    '--window-size=1240,820', '--hide-scrollbars', '--mute-audio', URL],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
rc = 1
violations, errors = [], []
try:
    target = None
    for _ in range(120):
        time.sleep(0.25)
        try:
            data = json.loads(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % PORT, timeout=2).read())
        except Exception:
            continue
        for t in data:
            if t.get('type') == 'page' and t.get('url', '').startswith('http'):
                target = t; break
        if target: break
    if not target:
        print('NO_TARGET'); sys.exit(2)
    ws = create_connection(target['webSocketDebuggerUrl'], timeout=120); ws.settimeout(120)
    mid = [0]

    def send(m, p=None):
        mid[0] += 1; ws.send(json.dumps({'id': mid[0], 'method': m, 'params': p or {}}))
        ws.settimeout(120)   # pump() 会把超时压到 0.5s，这里必须复位，否则长 eval 会假超时
        while True:
            msg = json.loads(ws.recv())
            if msg.get('id') == mid[0]:
                return msg.get('result', {})

    def pump(sec=1.0):
        end = time.time() + sec
        while time.time() < end:
            try:
                ws.settimeout(0.5); msg = json.loads(ws.recv())
            except Exception:
                continue
            meth = msg.get('method')
            if meth == 'Runtime.exceptionThrown':
                errors.append(json.dumps(msg.get('params', {}), ensure_ascii=False)[:240])
            elif meth == 'Log.entryAdded':
                e = msg.get('params', {}).get('entry', {})
                txt = str(e.get('text', ''))
                if e.get('level') == 'error':
                    if 'Content Security Policy' in txt or 'Refused to' in txt:
                        violations.append(txt[:200])
                    else:
                        errors.append('LOG:' + txt[:200])

    send('Runtime.enable'); send('Log.enable'); send('Page.enable')
    pump(2.5)   # 页面加载期：贴图/脚本/星表是否被 CSP 拦

    def ev(e, a=False):
        r = send('Runtime.evaluate', {'expression': e, 'returnByValue': True, 'awaitPromise': a})
        if 'exceptionDetails' in r:
            return {'EVAL_ERR': json.dumps(r['exceptionDetails'], ensure_ascii=False)[:300]}
        return r.get('result', {}).get('value')

    page_kind = ev("location.pathname.endsWith('/research.html') ? 'research' : 'index'")
    ready = False
    for _ in range(60):
        expr = "!!(window.GX&&window.renderer)" if page_kind == 'index' else "!!(window.RESEARCH&&window.PREDICT)"
        if ev(expr) is True:
            ready = True; break
        pump(0.5)
    print('APP_READY', ready, page_kind)

    # 首页验证真实渲染与手势装配；研究页没有 WebGL/手势，按页面类型跳过。
    rendered = 0
    if page_kind == 'index':
        rendered = ev(r"""(function(){var cv=window.renderer.domElement;var c2=document.createElement('canvas');
          c2.width=cv.width;c2.height=cv.height;var x=c2.getContext('2d');x.drawImage(cv,0,0);
          var d=x.getImageData(0,0,c2.width,c2.height).data,b=0;
          for(var i=0;i<d.length;i+=4){if((d[i]+d[i+1]+d[i+2])/3>40)b++;}return b;})()""")
        gesture = ev(r"""(async function(){
          try{
            var base=new URL('vendor/mediapipe/',location.href).href;
            var mk=(async function(){
              var mod=await import(base+'vision_bundle.mjs');
              var fs=await mod.FilesetResolver.forVisionTasks(base+'wasm');
              return await mod.HandLandmarker.createFromOptions(fs,{
                baseOptions:{modelAssetPath:base+'hand_landmarker.task',delegate:'CPU'},
                runningMode:'VIDEO',numHands:1});
            })();
            var to=new Promise(function(_,rej){setTimeout(function(){rej(new Error('assembly-timeout'));},45000);});
            var lm=await Promise.race([mk,to]);
            var ok=!!lm; try{lm.close();}catch(e){}
            return {imported:true, model:ok};
          }catch(e){ return {imported:false, err:String(e&&e.message||e)}; }
        })()""", True)
    else:
        gesture = {'skipped': True}

    # connect-src 白名单静态核验
    csp = ev("(function(){var m=document.querySelector(\"meta[http-equiv='Content-Security-Policy']\");"
             "return m?m.getAttribute('content'):null;})()")

    # 到此为止是「页面自然加载期」的取证；下面要主动注入违规来验 CSP 是否真在执行，
    # 会自己产生 "Refused to..." 记录 —— 必须先把加载期计数快照下来，否则自造假阳性。
    load_viol, load_err = list(violations), list(errors)

    # 功能性验证 CSP「真的在执行」而非只是写着：注入内联脚本 + 连外站，都应被拦。
    #   若 script-src 'self'（无 unsafe-inline）生效，__INLINE_PWN__ 不会置位；
    #   若 connect-src 白名单生效，fetch 外站会被 CSP 直接拒绝（而非 DNS/网络错）。
    enforced = ev(r"""(async function(){
      var events=[];
      function onViolation(e){
        events.push({directive:e.effectiveDirective||e.violatedDirective||'',blockedURI:String(e.blockedURI||'')});
      }
      document.addEventListener('securitypolicyviolation',onViolation);
      var r={};
      try{ var s=document.createElement('script');
        s.textContent='window.__INLINE_PWN__=1;'; document.head.appendChild(s); }catch(e){}
      r.inlineBlocked = (window.__INLINE_PWN__ === undefined);
      try{ await fetch('https://www.example-not-allowed.test/x.js'); r.connectBlocked=false; }
      catch(e){ r.connectBlocked=true; r.connectError=String(e&&e.message||e); }
      await new Promise(function(resolve){setTimeout(resolve,100);});
      r.inlineViolations=events.filter(function(v){return /^script-src(-elem)?$/.test(v.directive);});
      r.inlineViolationObserved=r.inlineViolations.length>0;
      r.connectViolations=events.filter(function(v){return v.directive==='connect-src' && v.blockedURI.indexOf('example-not-allowed.test')>=0;});
      r.connectViolationObserved=r.connectViolations.length>0;
      document.removeEventListener('securitypolicyviolation',onViolation);
      return r;
    })()""", True)

    pump(1.0)
    checks = {
        'appReady': ready,
        'noCspViolationsOnLoad': not load_viol,
        'sceneRendered': page_kind == 'research' or (bool(rendered) and (rendered or 0) > 2000),
        'gestureModelAssembled': page_kind == 'research' or (bool(gesture) and gesture.get('model') is True),
        'deepseekWhitelistMatchesPage': bool(csp) and (('https://api.deepseek.com' in csp) == (page_kind == 'index')),
        'inlineScriptBlocked': bool(enforced) and enforced.get('inlineBlocked') is True,
        'inlineViolationObserved': bool(enforced) and enforced.get('inlineViolationObserved') is True,
        'connectFetchBlocked': bool(enforced) and enforced.get('connectBlocked') is True,
        'connectViolationObserved': bool(enforced) and enforced.get('connectViolationObserved') is True,
        'frameAncestorsNotInMeta': bool(csp) and 'frame-ancestors' not in csp,
        'noRuntimeErrorsOnLoad': not load_err,
    }
    print('RENDER_BRIGHTPX', rendered)
    print('GESTURE', json.dumps(gesture, ensure_ascii=False))
    print('ENFORCED', json.dumps(enforced, ensure_ascii=False))
    print('CSP', csp)
    print('VIOLATIONS', json.dumps(violations, ensure_ascii=False)[:800])
    print('ERRORS', json.dumps(errors, ensure_ascii=False)[:800])
    print('CHECKS', json.dumps(checks, ensure_ascii=False))
    rc = 0 if all(checks.values()) else 1
    print('VERDICT', 'PASS' if rc == 0 else 'FAIL')
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    proc.terminate()
    try: proc.wait(timeout=5)
    except Exception: proc.kill()
sys.exit(rc)
