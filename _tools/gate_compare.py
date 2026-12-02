# -*- coding: utf-8 -*-
"""对照闸门：用与 js_static_gate 完全相同的粗扫描跑线上旧版（v20261111c），
证明 planets3d/app.js 的命中是既有行为而非本轮编辑引入；并演示粗扫描对
字符串内 https:// 的误剥（app.js 括号失衡的来源）。最终语法裁判是真实浏览器。"""
import re, ssl, urllib.request

CTX = ssl.create_default_context()
BASE = "https://sidera-ex97vduzzp1.qoder.zone"

def scan(s):
    code = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    code = re.sub(r"//[^\n]*", "", code)
    code = re.sub(r"'(?:\\.|[^'\\])*'", "''", code)
    code = re.sub(r'"(?:\\.|[^"\\])*"', '""', code)
    bal = {p: (code.count(a), code.count(b)) for p, a, b in [("{}","{","}"), ("[]","[","]"), ("()","(",")")]}
    forb = {
        "innerHTML=": len(re.findall(r"\.innerHTML\s*=", s)),
        "remote-http": len(re.findall(r"(?:fetch|XMLHttpRequest|importScripts)\s*\(\s*['\"]https?://", s)),
        "ls-set": len(re.findall(r"localStorage\.setItem", s)),
    }
    return bal, forb

for path in ["/app.js?v=20261111c", "/core/planets3d.js?v=20261111c"]:
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "Mozilla/5.0 sidera-gate"})
    with urllib.request.urlopen(req, timeout=30, context=CTX) as r:
        s = r.read().decode("utf-8", "replace")
    bal, forb = scan(s)
    print("LIVE", path, "len", len(s))
    print("  bal:", bal, "BALANCED" if all(a == b for a, b in bal.values()) else "UNBALANCED")
    print("  forb:", forb)

line = "    fetch('https://api.deepseek.com/chat/completions', {"
print("STRIP-ARTIFACT:", repr(re.sub(r"//[^\n]*", "", line)))