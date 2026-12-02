# -*- coding: utf-8 -*-
"""协议数字单一真值闸门（静态，不启动浏览器）。

动因：真机探针日志里抓到领航员的数法文案写「先暗适应 10 分钟」，而内核闸门
`M1.DARK_MIN = 20`——同一个协议在站点里有两份数字，文案那份是错的。
照着文案数完再回填，会被产品自己的内核判「条件不足」。这类缺陷不需要真实夜空就能判定，
也不该靠人眼在日志里撞见，所以写成门禁。

规则（纯函数、显式判定，不允许灰区）：
  R1 文案里凡出现「暗适应 … 分钟」这个口径，那份分钟数必须是拼接进来的内核常量
     （`M1.DARK_MIN` / `window.M1.DARK_MIN`），不许是字面数字。
  R2 文案里凡出现「±N 颗」「N 颗算吻合」「判定带」这类容差，N 同样必须是内核常量拼接。
  R3 内核自己（core/m1.js）是唯一允许写死这两个数字的地方。
     内核里这两个常量必须仍然是 2 与 20——判定带属赛前预注册，不许被这次修复顺手改动。
  R4 index.html 里静态写死的容差/暗适应数字，必须带一个由 app.js 用内核回填的 id
     （`m1TolNote` / `m1Dark` 的 placeholder），否则视为第二份真值。

命中即 exit 1。"""
import io
import os
import re
import sys

ROOT = os.environ.get('ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KERNEL = os.path.join(ROOT, 'core', 'm1.js')
SPECS = [('app.js', os.path.join(ROOT, 'app.js')),
         ('core/navigator.js', os.path.join(ROOT, 'core', 'navigator.js')),
         ('index.html', os.path.join(ROOT, 'index.html'))]

# 只在「会被用户读到」的文本里查：整行去掉注释后，取引号串与 HTML 可见文本
BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
LINE_COMMENT = re.compile(r"//[^\n]*")
# 口径短语：暗适应 + 数字 + 分钟
DARK_TXT = re.compile(r"暗适应[^0-9a-zA-Z]{0,4}(\d+)\s*分钟")
# 容差短语：±数字 颗 / 数字 颗算吻合
TOL_TXT = re.compile(r"±\s*(\d+)\s*颗|(\d+)\s*颗算吻合")
# 内核常量拼接的写法（这两种都算「来自内核」）
KERNEL_REF = re.compile(r"(?:window\.)?M1\.(DARK_MIN|TOL)")


def strip_comments(raw):
    """整块注释先摘掉（保持行数，好让行号仍然对得上代码）。"""
    return BLOCK_COMMENT.sub(lambda m: '\n' * m.group(0).count('\n'), raw)


def visible_texts(path):
    """返回 [(行号, 文本片段)] ——只看字符串字面量与 HTML 可见文本，不看代码逻辑。"""
    raw = strip_comments(io.open(path, encoding='utf-8').read())
    out = []
    for no, line in enumerate(raw.splitlines(), 1):
        body = LINE_COMMENT.sub('', line)
        if path.endswith('.html'):
            body = re.sub(r"<[^>]+>", ' ', body)
        for lit in re.findall(r"'([^'\n]*)'|\"([^\"\n]*)\"", body):
            t = lit[0] or lit[1] or ''
            if t:
                out.append((no, t))
        if path.endswith('.html'):
            for t in re.findall(r">([^<>]{4,})<", body):
                if t.strip():
                    out.append((no, t))
    return out


def check():
    fails = []
    # R3 内核常量值必须是 2 / 20（本次修复不得顺手改判定带）
    ks = io.open(KERNEL, encoding='utf-8').read()
    m_tol = re.search(r"var\s+TOL\s*=\s*(\d+)", ks)
    m_dark = re.search(r"var\s+DARK_MIN\s*=\s*(\d+)", ks)
    if not m_tol or int(m_tol.group(1)) != 2:
        fails.append('R3 core/m1.js 的 TOL 不再是 2（判定带属赛前预注册，不得改动）')
    if not m_dark or int(m_dark.group(1)) != 20:
        fails.append('R3 core/m1.js 的 DARK_MIN 不再是 20')

    for name, path in SPECS:
        if not os.path.exists(path):
            fails.append('缺文件 %s' % name)
            continue
        src = io.open(path, encoding='utf-8').read()
        for no, t in visible_texts(path):
            for m in DARK_TXT.finditer(t):
                seg = t[max(0, m.start() - 24):m.start()]
                if KERNEL_REF.search(seg) or 'M1.DARK_MIN' in t:
                    continue
                fails.append('R1 %s:%d 文案把暗适应写成字面 %s 分钟，未取自内核 M1.DARK_MIN :: %s'
                             % (name, no, m.group(1), t[:70]))
            for m in TOL_TXT.finditer(t):
                if KERNEL_REF.search(t) or 'M1.TOL' in t:
                    continue
                fails.append('R2 %s:%d 文案把判定带写成字面 ±%s 颗，未取自内核 M1.TOL :: %s'
                             % (name, no, m.group(1) or m.group(2), t[:70]))

    # R4 静态 HTML 的两个回填位必须存在且被 app.js 用内核赋值
    html = io.open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    app = io.open(os.path.join(ROOT, 'app.js'), encoding='utf-8').read()
    if 'id="m1TolNote"' not in html:
        fails.append('R4 index.html 的容差文案没有可回填位 id="m1TolNote"')
    if "elTol.textContent = '±' + M1.TOL" not in app and "textContent = '±' + window.M1.TOL" not in app:
        fails.append('R4 app.js 没有把 m1TolNote 用 M1.TOL 回填')
    if "elD.placeholder = '≥' + M1.DARK_MIN" not in app and "M1.DARK_MIN + '，别看手机'" not in app:
        fails.append('R4 app.js 没有把 #m1Dark 的 placeholder 用 M1.DARK_MIN 回填')
    return fails


fails = check()
print('扫描根目录：' + ROOT)
print('扫描文件：core/m1.js（唯一允许写死处）+ ' + ', '.join(n for n, _ in SPECS))
print('规则：R1 暗适应分钟数取自内核 · R2 判定带取自内核 · R3 内核仍为 ±2 / ≥20 · R4 静态文案由内核回填')
for f in fails:
    print('HIT ' + f)
print('VERDICT: ' + ('ALL PASS' if not fails else 'FAIL x%d' % len(fails)))
sys.exit(0 if not fails else 1)
