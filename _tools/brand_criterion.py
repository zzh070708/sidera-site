#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""品牌判据单一来源：片头 wordmark 只与顶栏品牌对表，不写死现行名（改名必然假红）。
旧品牌名 OLDS 与 title_brand_gate.py 保持一致，只作反向判据。"""

OLDS = ['SIDERA', '抬头数星']


def wordmark_solid(intro):
    w = (intro or {}).get('wordmark')
    b = (intro or {}).get('brand')
    return bool(w) and bool(b) and w == b and not any(o in w for o in OLDS)
