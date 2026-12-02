#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""live_probe 第 10 项 introWordmarkSolid 的反向对照（纯函数，不开浏览器）。
判据改成「与顶栏同源」后必须仍能判红，否则就是放宽。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from brand_criterion import wordmark_solid

CASES = [
    ('绿·现行站点（片头==顶栏，无旧名）', {'wordmark': '星阑归序', 'brand': '星阑归序'}, True),
    ('红·片头仍是旧名（顶栏已改，两处打架）', {'wordmark': 'SIDERA', 'brand': '星阑归序'}, False),
    ('红·片头与顶栏不同源', {'wordmark': '星阑归序', 'brand': '抬头数星'}, False),
    ('红·片头取不到字（节点缺失）', {'wordmark': None, 'brand': '星阑归序'}, False),
    ('红·整站未改名（同源但全是旧名）', {'wordmark': 'SIDERA', 'brand': 'SIDERA'}, False),
]

fail = 0
for name, intro, want in CASES:
    got = wordmark_solid(intro)
    tag = 'OK' if got == want else 'MISMATCH'
    if got != want:
        fail += 1
    print('%-40s want=%-5s got=%-5s %s' % (name, want, got, tag))
print('NEGCTL_RED_CASES', sum(1 for _, _, w in CASES if not w), 'CAUGHT',
      sum(1 for n, i, w in CASES if not w and wordmark_solid(i) is False))
print('VERDICT', 'PASS' if fail == 0 else 'FAIL')
sys.exit(0 if fail == 0 else 1)
