#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""线上验真：每个被改资源取样 10 次，统计新/旧/错误，必须 10/10 新。
缓存键是完整 URL，故 ?v=20261108p 是浏览器实际请求的新键；同时取裸 URL 查旧副本。"""
import os, ssl, sys, time, urllib.request

BASE = "https://sidera-ex97vduzzp1.qoder.zone"
CTX = ssl.create_default_context()

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import site_ver  # noqa: E402  版本号只有一个来源：被验代码自己

# NEW 不再手抄：曾因这里写死旧版本号，线上明明是新版却报红（探针自己的债，见方案书「门禁首轮假红」）。
NEW = os.environ.get("NEW_VER") or site_ver.from_disk(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# 上一版：缓存混跳时最可能抽到的就是它，必须当成「旧」判红。
OLD = os.environ.get("OLD_VER", "20261115b")

def fetch(path):
    url = BASE + path
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 sidera-verify", "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=30, context=CTX) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except Exception as e:
        return None, "ERR:" + str(e)


def fetch_retry(path, tries=3):
    """传输层失败（超时/连接重置）不是关于内容的证据，重试到拿到真实响应为止。
    只对 I/O 异常重试；一旦拿到 HTTP 响应，新旧判定就按那一次算，绝不靠重取凑绿。"""
    for i in range(tries):
        status, body = fetch(path)
        if status is not None and not body.startswith("ERR:"):
            return status, body
        time.sleep(1.0)
    return status, body

# (path, label, new_markers_all, old_markers_absent)
TARGETS = [
    ("/", "entry /", ["?v=" + NEW, "core/navigator.js?v=" + NEW, 'rel="icon"', "verifyCard", "huntKernel",
                      # 13c：M1 回传升到 13 字段协议，卡面钟点用隐藏字段冻结
                      'id="m1CardHours"', 'id="m1Nelm"', "计数时间填此刻",
                      # 13d：判定带改由内核回填，静态文案里不再留第二个 ±2
                      'id="m1TolNote"',
                      # 14a：站上能自己填经纬度（出得了锦州当夜卡）——入口页没有这三个控件就是旧版
                      'id="btnPlace"', 'id="placeBox"', 'id="m1FillPlace"',
                      # 15d：作品名进站内标题——入口页的 <title> 与品牌位必须是新名，
                      #        旧品牌还挂在标题上就说明发到线上的是没改名的那版
                      '<title>星阑归序', '<span class="zh">星阑归序</span>',
                      # 15e+：核对卡局数徽章与换局闪烁的样式必须随入口页一起上线，
                      #        否则线上是「旧入口页 + 新 app.js」的混版，徽章会裸奔成无样式文本
                      '.vround{', '.cardflash{'],
     ["?v=" + OLD,
      '<title>SIDERA',
      'placeholder="如 6"',                       # 旧表单只有一个裸颗数框
      "数完回来，把实际颗数和当晚条件填进去"]),
    ("/index.html", "entry /index.html", ["?v=" + NEW, "core/navigator.js?v=" + NEW, 'rel="icon"', "verifyCard", "btnVerify",
                                          'id="m1CardHours"', 'id="m1CoordSrc"', 'for="m1CountAt"',
                                          'id="btnPlace"', 'id="m1FillPlace"', '<title>星阑归序'],
     ["?v=" + OLD, 'placeholder="如 6"', '<title>SIDERA']),
    ("/app.js?v=" + NEW, "app.js (versioned)", ["__SIDERA_VER__ = '" + NEW + "'", "NAVIGATOR.onVerdict", "GX.__starZh", "function buildCard",
     # 口径修正的调用侧证据：不再把 10 当角半径传进去，拳宽与半径都从内核取
     "G.windowCount(anchor.i)", "G.fistWidth", "' + w.radius + '",
     # 13c：回传链路真的读隐藏卡面钟点 + 复核字段，而不是只读云/月
     "'m1CardHours'", "window.M1.auditGaps", "window.M1.hourGapMin", "gatesRequired",
     # 13d：页面上写给用户看的两个协议数字也从内核取，不留第二份抄本
     "elD.placeholder = '≥' + M1.DARK_MIN", "$('m1TolNote')", "先暗适应 ' + window.M1.DARK_MIN",
     # 14a：换站走内核纯函数校验，且「先问认不认得、再登记」——后者是那条静默缺陷被修掉的直接证据
     "window.M1.parsePlace(inp.value)", "G.setPlace(p.label, p.lat, p.lon)",
     "var known = cityExists(p.label)", "$('m1FillPlace')",
     # 15e+：「换一局」真换局的证据——候选池 + 条件签名游标，且点击带 advance
     "function verifyPool", "verifyCursor", "renderVerify(true)", "round: round + 1"],
     ["__SIDERA_VER__ = '" + OLD + "'", "COMPANION.onVerdict", "windowCount(anchor.i, 10)",
      # 2026-11-19 缺陷形态：点击只是原地重画同一颗锚点，同参数下卡面一字不差（用户读作「点了没反应」）
      "function () { renderVerify(); }",
      "var cond = { cloud: elC.value, moon: elM.value };",   # 旧版只交两项，闸门形同虚设
      "conditionsRequired: { cloud: 'clear', moon: 'none' }",
      # 14a 修复前的缺陷形态：先登记 places 再判 cityExists → 恒真 → 自定义点选项永远加不进下拉
      "if (!cityExists(p.label)) {"]),
    ("/core/m1.js?v=" + NEW, "m1.js (versioned)",
     ["var TOL = 2", "var DARK_MIN = 20", "var HOUR_TOL = 30",
      "var METHOD_OK = { point: 1, photo: 1 }", "var WINDOW_OK = { fist: 1 }",
      "function hourGapMin", "function conditionGaps", "function auditGaps",
      # 14a：任意经纬度的校验/半球识别是纯函数，出不了单测的能力不算能力
      "function parsePlace", "var CN_LAT = [3, 54], CN_LON = [73, 136]", "parsePlace: parsePlace"],
     ["cond.cloud === 'clear' && cond.moon === 'none'",   # 旧版 conditionsValid 只看云/月
      "return !!cond && cond.cloud === 'clear'"]),
    ("/core/m1.js", "m1.js (bare)", ["var DARK_MIN = 20"], []),
    ("/core/navigator.js?v=" + NEW, "navigator.js (versioned)",
     ["window.NAVIGATOR", "xzLayer", "带我飞一遍", "STOP_NAMES", "rgba(216,178,92,.85)", "xzSpot",
      "function startTour", "z-index:14", "var ROAM", "function roamTarget", "xzChip2", "var TOPICS",
      # 本轮「互不遮挡＋永不出框」特有的表达式：清单来自 DOM 实量，不再靠人记全
      "function chromeRects", "function placeBody", "function footNowRect", "var EDGE_M",
      "overlays: uiAvoid()",
      # 13b 三件新事，逐件留可 grep 的串：只验版本戳会漏判「戳换了代码没换」
      "var SQ_MIN = 0.62", "function refit", "function regrow",   # 小窗无干净位→自己缩着让开
      "#xzDir{position:fixed", "toggleDir",                       # 隐秘导演台（长按星仔 / Shift+Alt+D）
      "function chromeTouch", "transitionstart",                  # 转场进行中绕开 200ms 避让缓存
      "greeted: greeted",                                         # 开场白已说的账（探针判据不再靠抽话题）
      # 13d：领航员教的口径改成从内核取——这行就是那个缺陷被修掉的直接证据
      "先暗适应 ' + M1.DARK_MIN",
      # 15a：语泡抖动复发。录像实测两个离散位差 49 CSS px，是「两个候选位互换」，
      # 不是亚像素抖——所以旧版的 22px 迟滞带压根没进入判据。新版的三条真身必须都在：
      # ① 语义槽优先（否则 64px 网格点会抢位）② 承诺式换位 ③ 净距 26（余量够剪影呼吸）
      "if (slotClean) return slotClean;",
      "var capHold = null, CAP_FOLLOW = 24, capWhy = '';",
      "capWhy === 'dirty' ? capHold.l : slots[0][0]",
      "var g = 26, fr = footNowRect(nav.x, nav.y);",
      # 15a-2：蓝圈指星在 dpr≠1 的机器上整体偏 1.5 倍（用户「点北河二、圈在别处」）。
      # 真身只有一行：钉住 #xzLayer 的 CSS 显示盒。canvas 是替换元素，缺省 CSS 尺寸
      # 会退回固有尺寸 W*DPR → 整层覆盖绘制被放大显示。没有这行就是带病版本。
      "layer.style.width = W + 'px'; layer.style.height = H + 'px';",
      # 15c：幕切换的接话不再被 10.8 秒等待预算到期静默丢掉（软件渲染实测转场能超它）。
      # 判据本身没动，动的是「等不到就不说」这条兜底。
      "return !sceneBusy(); }, reactMode, 0, 200);",
      # 15e：讲解位退让后不回头。真身两行——aim() 记下带元素身份的讲解锚点，
      # 0.5 秒自查在界面松开后朝锚点重解（40px 死区防临界来回）。
      "perchAim = { el: node, x: r.cx + (r.cx > W * 0.5 ? -150 : 150), y: r.cy - 104 };",
      "if (perchAim && perchAim.el === spotEl) {"],
     ["window.COMPANION", "xzDock", "89,212,255", "z-index:22", "perched",
      # 15e 的旧缺陷形态：自查只以「当前目标点」为基准重解，永远走不回讲解锚点
      "var av = uiAvoid(), r = refit(nav.tx, nav.ty, av);",
      # 上一版的三处缺陷形态本身也当旧标记：只验新串会漏判「上线了但带的是未修复版」
      "function overlayRects",        # 写死的浮层清单
      "RAIL_SEL",                     # 清单里漏了 topbar/nav 的直接证据
      "function safeSpot",            # 解算不出就返回 null，调用方照原样起飞
      "clamp(x, 52, W - 52)",         # 钳位边距 52 < 实测剪影半宽 77 → 贴边被切
      "70 * (nav.size || 1)",         # 拍脑袋的保护圆，不是真实剪影
      # 13a 的转场脏读本体：缓存无条件吃 200ms → 面板滑入途中避让表偏出上百像素
      "if (chromeCache && now - chromeCacheT < 200) return chromeCache;",
      # 13c 的口径缺陷本体：解说教「暗适应 10 分钟」，内核却按 ≥20 判——上线了带这个串的版本等于没修
      "先暗适应 10 分钟",
      # 14b 的抖动修复本体：22px 迟滞带 + 净距 14。命中任一条即「上线了带的是治不好的那一版」
      "var capHold = null, CAP_STICK = 22;",
      "var keep = capHold && capHold.w === cw && capHold.h === ch &&",
      "var g = 14, fr = footNowRect(nav.x, nav.y);",
      # 15c 修复前的形态：等待预算 10.8 秒到期就把这条反应整个丢掉，慢环境里拨了控件没回话
      "return !sceneBusy(); }, reactMode, 0, 90);"]),
    ("/core/planets3d.js?v=" + NEW, "planets3d.js (versioned)", ["introGone", "texQueued", "texArmed", "window.__SIDERA_INTRO__, now = performance.now()"], ["if (inSpace || (!window.__SIDERA_INTRO__"]),
    # 口径修正的真身在 core/ground.js：不采这个文件的话，「版本戳全命中」也会漏判卡面数字仍是 4 倍放大
    ("/core/ground.js?v=" + NEW, "ground.js (versioned)",
     ["var FIST_W = 10", "var WINDOW_R = FIST_W / 2", "fistWidth: function () { return FIST_W; }",
      # 14a：换点必须同时换默认朝向，否则银带跑到画面外——这两行是一起写的
      "function setPlace", "setPlace: setPlace",
      # 14b：观测地进预设表，且用的是现场 GPS 现读值而不是市中心代表点
      "{ name: '锦州', lat: 40.8883, lon: 121.0606 }",
      # 15b：几乎同位的重复条目按亮度取胜，不再抛硬币（点北河二报 HYG #1064 那类）
      "var TIE_PX = 1.5", "if (best !== null && d - bd <= TIE_PX && mEff < bm)"],
     ["var WINDOW_R = 10;", "var WINDOW_R = 10 ",
      # 旧版 CITIES 表以三亚结尾——命中它即「版本戳是新的、预设表还是 8 城」，正是混跳要拦的形态
      "{ name: '三亚', lat: 18.2528, lon: 109.5119 }\n  ];",
      # 15b 修复前的缺陷形态：纯按像素最近取胜，同位重复条目谁先遍历到谁赢
      "if (dd < bd) { bd = dd; best = pick.idx[j]; }"]),
    ("/core/ground.js", "ground.js (bare)",
     ["var WINDOW_R = FIST_W / 2", "{ name: '锦州', lat: 40.8883, lon: 121.0606 }", "var TIE_PX = 1.5"], []),
    ("/app.js", "app.js (bare)", ["__SIDERA_VER__ = '" + NEW + "'"], []),
    ("/core/navigator.js", "navigator.js (bare)",
     ["window.NAVIGATOR", "layer.style.width = W + 'px'; layer.style.height = H + 'px';",
      "return !sceneBusy(); }, reactMode, 0, 200);"], []),
    ("/core/planets3d.js", "planets3d.js (bare)", ["introGone"], []),
]

N = 10
all_ok = True
for path, label, new_markers, old_markers in TARGETS:
    new_ct = old_ct = err_ct = 0
    last_err = ""
    tag_counts = []
    for i in range(N):
        status, body = fetch_retry(path)
        if status is None or body.startswith("ERR:"):
            err_ct += 1; last_err = body[:120]; continue
        has_new = all(m in body for m in new_markers)
        has_old = any(m in body for m in old_markers)
        if has_new and not has_old:
            new_ct += 1
        elif has_old:
            old_ct += 1
        else:
            err_ct += 1; last_err = "markers-missing new=%s old=%s" % (has_new, has_old)
        if path in ("/", "/index.html"):
            tag_counts.append(body.count("?v=" + NEW))
        time.sleep(0.15)
    ok = (new_ct == N and old_ct == 0 and err_ct == 0)
    # 入口/版本资源必须 10/10 新；裸 URL 仅报告（浏览器走 ?v= 新键，裸副本旧不影响）
    required = path in ("/", "/index.html", "/app.js?v=" + NEW, "/core/navigator.js?v=" + NEW,
                        "/core/planets3d.js?v=" + NEW, "/core/ground.js?v=" + NEW,
                        "/core/m1.js?v=" + NEW)
    if required and not ok:
        all_ok = False
    extra = ""
    if tag_counts:
        extra = " tag15=%s" % ("OK" if all(c == 15 for c in tag_counts) else ("BAD:%s" % tag_counts))
        if required and not all(c == 15 for c in tag_counts):
            all_ok = False
    print("%-26s new=%2d old=%2d err=%2d %s%s %s" % (label, new_ct, old_ct, err_ct, "PASS" if ok else ("REPORT" if not required else "FAIL"), extra, last_err))

print("VERDICT", "PASS" if all_ok else "FAIL")
sys.exit(0 if all_ok else 1)