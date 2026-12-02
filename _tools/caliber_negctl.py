# -*- coding: utf-8 -*-
"""反向对照：证明 m1_caliber_single_source.py 真的抓得到「文案自己抄了一份协议数字」。

门禁说自己 ALL PASS 不算数——得证明它在缺陷版本上会红。这里把部署包里的单一真值写法
逐处「退回」成 13c 那版的字面量形态（每处要求恰好命中一次，缺一处即报错，
防止对照悄悄退化成空操作），拿退回后的样张跑同一条门禁：必须 FAIL；
再拿真部署包跑一遍：必须 ALL PASS。两条同时成立才 exit 0。

不修改任何真实文件：退回来的样张只写在临时目录里。
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(os.path.dirname(HERE))
# 对照对象按「谁在外面就用谁」排序：解包后的提交包 → 桌面材料树里的站点源码目录 → SITE_ROOT。
# 此前这里硬写过一台机器的绝对路径，换台机器 SITE 就解析成 None，下一步 os.path.join(None, …)
# 直接 TypeError——那是大声失败不是假绿，但「反向对照可复跑」这句话在包外落空了（2026-11-19 遗留清单 C2）。
import glob as _glob


def _site_cands():
    out = []
    for base in (SRC, os.path.dirname(SRC), os.environ.get('SITE_ROOT')):
        if not base:
            continue
        out.append(base)
        out += sorted(_glob.glob(os.path.join(base, '3_站点源码_*')))
        out.append(os.path.join(base, 'SIDERA_site'))
    seen, uniq = set(), []
    for b in out:
        if b not in seen:
            seen.add(b)
            uniq.append(b)
    return uniq


CANDS = _site_cands()
SITE = next((c for c in CANDS if c and os.path.isdir(os.path.join(c, 'core'))), None)
if SITE is None:
    raise SystemExit('VERDICT: FAIL 找不到站点源码（其下无 core/ 目录）；试过 %d 个候选：%s'
                     % (len(CANDS), ' | '.join(CANDS)))
GATE = os.path.join(HERE, 'm1_caliber_single_source.py')

FILES = ['app.js', 'core/m1.js', 'core/navigator.js', 'index.html']

# (文件, 现行单一真值写法, 13c 的字面量写法)
REVERT = [
    ('core/navigator.js', "先暗适应 ' + M1.DARK_MIN + ' 分钟", "先暗适应 10 分钟"),
    ('core/navigator.js', "±' + M1.TOL + ' 颗算吻合", "±2 颗算吻合"),
    ('app.js', "先暗适应 ' + window.M1.DARK_MIN + ' 分钟", "先暗适应 10 分钟"),
    ("app.js", "' 颗（±' + window.M1.TOL + ' 颗算吻合）'", "' 颗（±2 颗算吻合）'"),
    ("app.js", "elD.placeholder = '≥' + M1.DARK_MIN + '，别看手机';", "elD.placeholder = '≥20，别看手机';"),
    ("app.js", "elTol.textContent = '±' + M1.TOL;", "elTol.textContent = '±2';"),
    ('index.html', '站点按 <span id="m1TolNote">±2</span> 颗协议自动判定', '站点按 ±2 颗协议自动判定'),
]


def read(p):
    return io.open(p, encoding='utf-8').read()


def build_fixture(dst):
    for rel in FILES:
        s = os.path.join(SITE, rel)
        d = os.path.join(dst, rel)
        os.makedirs(os.path.dirname(d), exist_ok=True)
        shutil.copyfile(s, d)
    for rel, old, new in REVERT:
        p = os.path.join(dst, rel)
        t = read(p)
        n = t.count(old)
        if n != 1:
            raise SystemExit('对照样品构造失败：%s 里 %r 出现 %d 次（应为 1 次）——'
                             '源码形态已变，这条反向对照不能再照原样退回了' % (rel, old[:40], n))
        io.open(p, 'w', encoding='utf-8', newline='\n').write(t.replace(old, new))


def run_gate(root):
    r = subprocess.run([sys.executable, '-u', GATE], env=dict(os.environ, ROOT=root),
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    hits = [l for l in (r.stdout or '').splitlines() if l.startswith('HIT ')]
    return r.returncode, hits, (r.stdout or '').strip().splitlines()[-1:]


def main():
    if not SITE:
        raise SystemExit('找不到部署包，也找不到源码树（试过：%s）' % [c for c in CANDS if c])
    print('对照对象：%s' % SITE)
    tmp = tempfile.mkdtemp(prefix='calibneg')
    try:
        build_fixture(os.path.join(tmp, 'pkg'))
        code_f, hits_f, last_f = run_gate(os.path.join(tmp, 'pkg'))
        code_r, hits_r, last_r = run_gate(SITE)
        print('反向对照（退回 13c 字面量形态的样张）：exit=%d HIT=%d %s'
              % (code_f, len(hits_f), last_f[0] if last_f else ''))
        for h in hits_f:
            print('   ' + h)
        print('真部署包（单一真值版）：exit=%d HIT=%d %s'
              % (code_r, len(hits_r), last_r[0] if last_r else ''))
        for h in hits_r:
            print('   ' + h)
        bad = []
        if code_f == 0 or not hits_f:
            bad.append('门禁在明知有缺陷的样张上没有判红——这条门禁是走过场')
        if code_r != 0:
            bad.append('真部署包判红，修复本身没落地')
        if bad:
            print('\nVERDICT: FAIL')
            for b in bad:
                print('  - ' + b)
            return 1
        print('\nVERDICT: ALL PASS（缺陷样张 %d 处判红 · 真包 0 处判红，门禁确实抓得到这类抄本）'
              % len(hits_f))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


sys.exit(main())
