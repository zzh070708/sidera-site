#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""反向对照：改判据不许只改到绿——先证明新判据在三种「假让位」下仍然会红。
nav_visual 的这条从「位移 >40px」改成「位移 ≥12px 且 事前真被压住 且 事后零重叠」，
三条并列的意义就在这里：单独看位移，原地不动也可能被读到 ov=0 蒙过去。
"""


def gate(moved, pre0_ov, ov_after):
    return moved >= 12 and pre0_ov > 0 and ov_after == 0


CASES = [
    ('真让位（线上 v20261115e 实测：位移 28px / 事前压 1026 / 事后 0）', 28, 1026, 0, True),
    ('假让位①：原地没动，但那一刻恰好读到零重叠', 0, 1026, 0, False),
    ('假让位②：挪了 50px，可事前根本没被压住（构造失败）', 50, 0, 0, False),
    ('假让位③：挪了 50px 却仍然压在面板上', 50, 1026, 700, False),
    ('噪声位移：呼吸级 1~2px 漂移不算让位', 2, 1026, 0, False),
]
bad = 0
for name, mv, p0, ov, want in CASES:
    got = gate(mv, p0, ov)
    ok = got is want
    bad += 0 if ok else 1
    print('%s %s（判定=%s 期望=%s）' % ('PASS' if ok else 'FAIL', name, got, want))
print('VERDICT:', 'ALL PASS（新判据仍能识破三类假让位）' if not bad else 'FAIL %d 例' % bad)
raise SystemExit(1 if bad else 0)
