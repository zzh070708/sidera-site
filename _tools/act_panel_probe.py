#!/usr/bin/env python3
"""验证「今晚」面板重构（意识到→伤害→行动）在真实浏览器里成立：
   1) 退片头到地面，点底部导航「今晚」开面板；
   2) 标题 = 今晚 · 意识到，然后行动；
   3) ① 个人损失 lead(#actNow) 有 3 个金色数字，且「此刻」数与 G.visibleStats 实算一致；
   4) ② 三层伤害卡：3 张 .harm-item，首张 class=main，证据徽章 ev-mid/ev-solid/ev-soft 齐全；
   5) ③ 全球 bigstat 三格 80% / 1/3 / +9.6%；
   6) ④ 行动 4 档 .act-item，各带 .tier（个人/集体/政策），#actIf 推演非空；
   7) 拖 Bortle 滑块 9→1，lead 数字与银河文案随之更新（GX.onBortle 真接通）；
   8) 零运行时错误 + 截图。URL 环境变量可指向线上。"""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request
sys.path.insert(0, os.path.join(os.environ.get('TEMP', '.'), 'qc_ws'))
from websocket import create_connection

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = os.environ.get('URL') or 'http://127.0.0.1:8765/index.html?selftest=1'
OUTDIR = os.path.join(ROOT, '_shots')
W, H = '1280', '860'
PORT = 9750 + (os.getpid() % 150)
profile = tempfile.mkdtemp(prefix='qcact')

proc = subprocess.Popen([EDGE, '--headless=new', '--no-first-run', '--no-default-browser-check',
    '--user-data-dir=' + profile, '--remote-debugging-port=%d' % PORT,
    '--use-gl=angle', '--use-angle=swiftshader', '--allow-file-access-from-files',
    '--window-size=%s,%s' % (W, H), '--hide-scrollbars', '--disable-extensions', '--mute-audio', URL],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
ws = None
fails = []
def chk(name, ok, extra=''):
    print(('PASS ' if ok else 'FAIL ') + name + ('  ' + extra if extra else ''))
    if not ok: fails.append(name)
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
    ev("window.__ERRS=[];addEventListener('error',function(e){window.__ERRS.push(String(e.message||e));});")
    ready = False
    for _ in range(160):
        if ev("(document.readyState==='complete' && !!window.GX && !!window.GROUND && typeof window.__SIDERA_VER__!=='undefined')") is True:
            ready = True; break
        time.sleep(0.5)
    print('APP_READY', ready)
    if not ready: sys.exit(2)
    version_info = ev(r"""(function(){
      var s=[].slice.call(document.scripts).find(function(x){return /(?:^|\/)app\.js(?:\?|$)/.test(x.src||'');});
      var q=s?new URL(s.src).searchParams.get('v'):'';
      return {runtime:window.__SIDERA_VER__||'',script:q||'',url:location.href};
    })()""")
    chk('version_stamp_matches_script', bool(version_info) and bool(version_info.get('runtime'))
        and version_info.get('runtime') == version_info.get('script'), json.dumps(version_info, ensure_ascii=False))

    # 退片头到地面
    for _ in range(80):
        ev("(function(){var s=document.getElementById('introSkip');if(s)s.click();return 1;})()")
        time.sleep(0.3)
        if ev("(GX.mode()==='ground' && window.__SIDERA_INTRO__===false)") is True: break
    chk('intro_exited_ground', ev("(GX.mode()==='ground' && window.__SIDERA_INTRO__===false)") is True)

    # 点底部导航「今晚」开面板
    ev("(function(){var b=document.querySelector('#nav button[data-sec=\"act\"]');if(b)b.click();return 1;})()")
    opened = False
    for _ in range(30):
        time.sleep(0.3)
        if ev("!!(document.getElementById('panel').classList.contains('open') && document.getElementById('sec-act').classList.contains('on'))") is True:
            opened = True; break
    chk('act_panel_open', opened)
    chk('panel_title', ev("document.getElementById('panelTitle').textContent") == '今晚 · 意识到，然后行动',
        str(ev("document.getElementById('panelTitle').textContent")))

    # ① 个人损失 lead：3 个金色数字 + 与实算一致
    lead = ev(r"""(function(){
      var el=document.getElementById('actNow');
      var bs=[].slice.call(el.querySelectorAll('b')).map(function(b){return b.textContent;});
      var band=GX.visStats().bands[GX.getBortle()-1];
      var nowReal=GROUND.visibleStats(band.limit).visible;
      var darkReal=GROUND.visibleStats(7.6).visible;
      var nowShown=parseInt((bs[1]||'0').replace(/,/g,''),10);
      var darkShown=parseInt((bs[0]||'0').replace(/,/g,''),10);
      return {text:el.textContent, bs:bs, nowReal:nowReal, darkReal:darkReal,
              nowMatch:nowShown===nowReal, darkMatch:darkShown===darkReal,
              bortle:GX.getBortle(), limit:band.limit, city:GROUND.state().city};
    })()""")
    print('LEAD', json.dumps(lead, ensure_ascii=False))
    chk('lead_three_numbers', bool(lead) and len(lead.get('bs', [])) == 3, 'bs=%s' % json.dumps(lead.get('bs') if lead else None))
    chk('lead_matches_real_catalog', bool(lead) and lead.get('nowMatch') and lead.get('darkMatch'),
        'nowShown=%s nowReal=%s darkMatch=%s' % (lead.get('bs',[None,None])[1] if lead else None, lead.get('nowReal') if lead else None, lead.get('darkMatch') if lead else None))
    chk('lead_milkyway_gone_at_city', bool(lead) and lead.get('limit', 9) <= 5.6 and '银河' in lead.get('text', ''),
        'limit=%s' % (lead.get('limit') if lead else None))

    # ② 三层伤害卡 + 证据徽章
    harm = ev(r"""(function(){
      var sec=document.getElementById('sec-act');
      var items=[].slice.call(sec.querySelectorAll('.harm-item'));
      return {n:items.length, firstMain:items[0]?items[0].classList.contains('main'):false,
              titles:items.map(function(i){return i.querySelector('.t').textContent.trim().slice(0,12);}),
              mid:sec.querySelectorAll('.ev-mid').length, solid:sec.querySelectorAll('.ev-solid').length,
              soft:sec.querySelectorAll('.ev-soft').length,
              healthCorrelational:/相关|可能/.test(items[2]?items[2].querySelector('.d').textContent:'')};
    })()""")
    print('HARM', json.dumps(harm, ensure_ascii=False))
    chk('three_harm_cards', bool(harm) and harm.get('n') == 3 and harm.get('firstMain'))
    chk('evidence_badges_complete', bool(harm) and harm.get('mid',0)>=1 and harm.get('solid',0)>=1 and harm.get('soft',0)>=1)
    chk('health_not_causal', bool(harm) and harm.get('healthCorrelational'))

    # ③ 全球 bigstat
    big = ev(r"""(function(){
      var cells=[].slice.call(document.querySelectorAll('#sec-act .bigstat .cell .num')).map(function(n){return n.textContent;});
      return {cells:cells};
    })()""")
    print('BIGSTAT', json.dumps(big, ensure_ascii=False))
    chk('global_bigstat', bool(big) and big.get('cells') == ['80%', '1/3', '+9.6%'])

    # ④ 行动 4 档 + 推演
    acts = ev(r"""(function(){
      var items=[].slice.call(document.querySelectorAll('#actList .act-item'));
      return {n:items.length, tiers:items.map(function(i){var t=i.querySelector('.tier');return t?t.textContent.trim():null;}),
              allHaveTier:items.every(function(i){return !!i.querySelector('.tier');}),
              actIf:document.getElementById('actIf').textContent};
    })()""")
    print('ACTS', json.dumps(acts, ensure_ascii=False))
    tiers = acts.get('tiers', []) if acts else []
    chk('four_action_tiers', bool(acts) and acts.get('n') == 4 and acts.get('allHaveTier'))
    chk('tiers_personal_collective_policy',
        any('个人' in (t or '') for t in tiers) and any('集体' in (t or '') for t in tiers) and any('政策' in (t or '') for t in tiers),
        'tiers=%s' % json.dumps(tiers, ensure_ascii=False))
    chk('actIf_populated', bool(acts) and '推演' in acts.get('actIf', '') and len(acts.get('actIf',''))>20)

    # 拖 Bortle 滑块 9→1：lead 必须随之更新（GX.onBortle 真接通）
    before = ev("document.getElementById('actNow').textContent")
    ev("(function(){var s=document.getElementById('bortle');s.value='1';s.dispatchEvent(new Event('input',{bubbles:true}));return 1;})()")
    time.sleep(0.6)
    after1 = ev(r"""(function(){
      var el=document.getElementById('actNow');
      var bs=[].slice.call(el.querySelectorAll('b')).map(function(b){return b.textContent;});
      return {text:el.textContent, now:bs[1]||null, bortle:GX.getBortle(), hasMWgone:/银河也被洗白/.test(el.textContent)};
    })()""")
    print('AFTER_BORTLE_1', json.dumps(after1, ensure_ascii=False))
    chk('slider_updates_lead', bool(after1) and after1.get('bortle') == 1 and after1.get('text') != before,
        'bortle=%s changed=%s' % (after1.get('bortle') if after1 else None, (after1.get('text') != before) if after1 else None))
    chk('dark_sky_milkyway_back', bool(after1) and not after1.get('hasMWgone'), 'Bortle1 不该说银河被洗白')
    # 还原到 9
    ev("(function(){var s=document.getElementById('bortle');s.value='9';s.dispatchEvent(new Event('input',{bubbles:true}));return 1;})()")
    time.sleep(0.5)

    errs = ev("JSON.stringify(window.__ERRS||[])")
    errs = json.loads(errs) if errs else []
    chk('zero_runtime_errors', len(errs) == 0, json.dumps(errs, ensure_ascii=False)[:200])

    os.makedirs(OUTDIR, exist_ok=True)
    shot = send('Page.captureScreenshot', {'format': 'png'})
    png = base64.b64decode(shot['data'])
    open(os.path.join(OUTDIR, 'act_panel.png'), 'wb').write(png)
    print('SHOT _shots/act_panel.png bytes=%d' % len(png))
finally:
    try:
        if ws: ws.close()
    except Exception:
        pass
    proc.terminate()

print('RESULT', 'ALL_PASS' if not fails else ('FAILED:' + ','.join(fails)))
sys.exit(0 if not fails else 1)