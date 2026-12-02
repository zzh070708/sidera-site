# -*- coding: utf-8 -*-
"""card_preset_jinzhou.py 的反向对照：把两种「真实会犯的错」注入内核，门禁必须判红。

门禁只跑绿不跑红等于没测。这里用故障注入复现两个最可能的错法：
  A 用锦州市中心坐标（41.0980/121.1250）替代观测者现场 GPS 现读值
    —— 这是「加个预设城市」最自然的错法：抄百科上的城市中心点。
  B 根本没把锦州加进 CITIES（改动丢失/只改了镜像没改内核）
两种注入都必须让 card_preset_jinzhou.py 退出码非 0，否则说明那条断言是摆设。

全程只临时改 core/ground.js，结束时从备份原样还原并核验 sha256，
还原失败即整体判红（宁可乐死不留下被污染的产物）。
"""
import hashlib, os, re, shutil, subprocess, sys, tempfile

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GJ = os.path.join(ROOT, 'core', 'ground.js')
PROBE = os.path.join(ROOT, '_tools', 'card_preset_jinzhou.py')

GOOD_RE = re.compile(r"\{ name: '锦州', lat: 40\.8883, lon: 121\.0606 \}")
JINZHOU_LINE = "    { name: '锦州', lat: 40.8883, lon: 121.0606 }"


def sha(path):
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()


def run_probe():
    p = subprocess.run([sys.executable, PROBE], capture_output=True, text=True,
                       encoding='utf-8', errors='replace', cwd=ROOT,
                       env=dict(os.environ, PYTHONIOENCODING='utf-8'))
    tail = [l for l in p.stdout.splitlines() if l.startswith('  [FAIL]') or l.startswith('FAILURES')]
    return p.returncode, tail


def main():
    orig = open(GJ, encoding='utf-8').read()
    assert GOOD_RE.search(orig), '内核对锦州预设行的写法与本脚本假设不符，先改本脚本'
    digest = sha(GJ)
    bak = os.path.join(tempfile.mkdtemp(prefix='jpnc'), 'ground.js.bak')
    shutil.copy2(GJ, bak)
    results = []
    try:
        # ---- 注入 A：市中心坐标替代现场 GPS 现读值 ----
        a = orig.replace(JINZHOU_LINE, "    { name: '锦州', lat: 41.0980, lon: 121.1250 }")
        assert a != orig
        open(GJ, 'w', encoding='utf-8').write(a)
        rc, tail = run_probe()
        results.append(('A 市中心坐标冒充观测点', rc, tail))
        print('[注入 A] 退出码 =', rc)
        for t in tail:
            print('   ', t)

        # ---- 注入 B：CITIES 里没有锦州 ----
        b = re.sub(r",?\n\s*\{ name: '锦州'[^\n]*\n", "\n", orig, count=1)
        b = re.sub(r"[ \t]*\{ name: '三亚',[^\n]*,\n[ \t]*\}", "{ name: '三亚', lat: 18.2528, lon: 109.5119 }", b)
        assert "'锦州'" not in b.split('/* 观测者站在预设城市之外')[0].split('var CITIES')[1], '注入 B 没把锦州从表里删干净'
        open(GJ, 'w', encoding='utf-8').write(b)
        rc2, tail2 = run_probe()
        results.append(('B 预设表里没有锦州', rc2, tail2))
        print('[注入 B] 退出码 =', rc2)
        for t in tail2:
            print('   ', t)
    finally:
        shutil.copy2(bak, GJ)
        restored = sha(GJ) == digest
        print('还原 core/ground.js sha256 =', sha(GJ), '== 原始' if restored else '!! 与原文件不一致')

    bad = []
    for label, rc, tail in results:
        if rc == 0:
            bad.append(label + '：门禁没判红（退出码 0），该断言是摆设')
        if not any('锦州' in t or '坐标' in t or '方位' in t for t in tail):
            bad.append(label + '：判红了但没抓到预期项，请核对断言覆盖')
    if not restored:
        bad.append('ground.js 未能还原到原始摘要')
    print('反向对照结论：', 'ALL RED AS EXPECTED + 原件已还原' if not bad else 'PROBLEM')
    for x in bad:
        print('  !', x)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
