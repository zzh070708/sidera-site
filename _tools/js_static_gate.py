# -*- coding: utf-8 -*-
"""静态闸门：对 navigator.js 做语法粗检 + CSP/安全红线扫描（不启动浏览器）。"""
import io, os, re, sys

# 默认验本站自己的 core/navigator.js：站点根由本文件位置推导，随包到哪都能跑；
# 要验别的副本用第一个参数。此前默认值是一台机器的绝对路径，换机器直接 FileNotFoundError。
SITE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(SITE, "core", "navigator.js")
if not os.path.isfile(SRC):
    raise SystemExit("找不到被验文件：%s（用第一个参数指定 navigator.js 的位置）" % SRC)
s = io.open(SRC, encoding="utf-8").read()

# 1) 括号/引号平衡（剔除字符串、注释、正则后计数）
code = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
code = re.sub(r"//[^\n]*", "", code)
code = re.sub(r"'(?:\\.|[^'\\])*'", "''", code)
code = re.sub(r'"(?:\\.|[^"\\])*"', '""', code)
bal = {p: (code.count(a), code.count(b)) for p, a, b in [("{}", "{", "}"), ("[]", "[", "]"), ("()", "(", ")")]}
ok_bal = all(a == b for a, b in bal.values())
print("braces/brackets/parens:", bal, "BALANCED" if ok_bal else "UNBALANCED")

# 2) CSP / 安全红线：内联脚本注入类 API 一律禁止
forbidden = {
    "innerHTML=": r"\.innerHTML\s*=",
    "document.write": r"document\.write",
    "eval(": r"\beval\s*\(",
    "new Function": r"new\s+Function\s*\(",
    "insertAdjacentHTML": r"insertAdjacentHTML",
    "inline style script href": r"<script",
    "remote src/http(s) load": r"(?:fetch|XMLHttpRequest|importScripts)\s*\(\s*['\"]https?://",
    "localStorage write": r"localStorage\.setItem",
    "postMessage wildcard": r"postMessage\s*\([^)]*['\"]\*['\"]",
}
hits = {k: len(re.findall(v, s)) for k, v in forbidden.items()}
bad = {k: n for k, n in hits.items() if n}
print("forbidden-scan:", hits)
print("RESULT:", "CLEAN" if ok_bal and not bad else "HIT " + str(bad))

# 3) 契约存在性
need = ["window.NAVIGATOR", "onVerdict", "GX.verifyState", "GROUND.screenOf", "GROUND.splitInfo",
        "prefers-reduced-motion", "scrollIntoView", "__starZh", "__azName", "__altBand"]
miss = [n for n in need if n not in s]
print("contract-presence:", "ALL PRESENT" if not miss else "MISSING " + str(miss))

# 4) 挂到 DOM 上的 canvas 必须显式钉住 CSS 尺寸（v20261115a 蓝圈偏 1.5 倍的缺陷类别）
#    canvas 是「替换元素」：CSS 尺寸缺省时不跟随定位盒，而是退回**固有尺寸**
#    = width/height 属性。属性按 W*DPR 写、CSS 不钉，整层就被放大 DPR 倍显示，
#    而所有坐标按 CSS 像素绘制 → 覆盖层与 DOM/点击全部错位。dpr=1 时正好为 1，
#    所以这条只在静态层拦，不能指望运行时探针发现。
#    离屏 canvas（只 drawImage，不进文档）不受影响，故只对 appendChild 过的变量判定。
bad_cv = []
for m in re.finditer(r"(?:var|let|const)\s+(\w+)\s*=\s*document\.createElement\(\s*['\"]canvas['\"]", s):
    v = m.group(1)
    attached = (re.search(r"appendChild\(\s*" + v + r"\s*[,)]", s)
                or re.search(r"\.append\([^)]*\b" + v + r"\b", s))
    if not attached:
        continue
    if not (re.search(r"\b" + v + r"\.style\.width\s*=", s) and re.search(r"\b" + v + r"\.style\.height\s*=", s)):
        bad_cv.append(v)
print("canvas-css-box:", "OK（挂载型 canvas 全部钉住 CSS 盒）" if not bad_cv else "HIT " + str(bad_cv))

sys.exit(0 if (ok_bal and not bad and not miss and not bad_cv) else 1)
