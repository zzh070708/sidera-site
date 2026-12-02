#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线复演 navigator.js 的 placeBox 候选枚举，用 nav_visual 实测打印的避让表 + 实测 foot，
回答一个问题：aim 请求 (876,250) 在「界面静置后」的避让表下，最近的干净位到底是哪儿。
这一步不碰浏览器，是为了给「退让量不稳定」找一个与运行时无关的判据：
如果离线算出来是 ~774（dist≈303），那 602 只可能是「解算时刻避让表更脏」造成的，
修法的方向（界面松开后朝锚点重解）就是对的；如果离线也算不出干净位，那说明真的没地方站。
"""
import math

W, H, EDGE_M = 1280.0, 800.0, 16.0
# nav_visual 实测：stop3 落定帧的 foot 象限（body=[390,197,474,295], nav=[434,248]）
FL, FR, FT, FB = 44.0, 40.0, 51.0, 47.0
PAD = 6.0
w, h = FL + FR + 2 * PAD, FT + FB + 2 * PAD

AVOID = [(-10, -10, 1260, 92), (347, 574, 903, 642), (822, 74, 1234, 572),
         (1135, 273, 1260, 386), (385, 537, 865, 582)]
AVOID_TRANSIENT = AVOID + [(500, 150, 822, 330)]   # 反向对照：假设转场期多一块压在中间的临时矩形

RING_DIRS = [(1, 0), (-1, 0), (0, 1), (0, -1), (0.707, 0.707), (-0.707, 0.707),
             (0.707, -0.707), (-0.707, -0.707)]
RING = [(dx * ds, dy * ds) for ds in (130, 210, 300) for (dx, dy) in RING_DIRS]


def score(l, t, avoid):
    vis = max(0.0, min(l + w, W - EDGE_M) - max(l, EDGE_M)) * \
          max(0.0, min(t + h, H - EDGE_M) - max(t, EDGE_M))
    ov = 0.0
    for (ql, qt, qr, qb) in avoid:
        ow, oh = min(l + w, qr) - max(l, ql), min(t + h, qb) - max(t, qt)
        if ow > 0 and oh > 0:
            ov += ow * oh
    return w * h - vis, ov


def place(al, at, avoid, label):
    cands = [(al, at)] + [(al + rx, at + ry) for rx, ry in RING]
    step = 64
    gy = 0.0
    while gy <= max(0.0, H - h):
        gx = 0.0
        while gx <= max(0.0, W - w):
            cands.append((gx, gy))
            gx += step
        gy += step
    xs, ys = [al], [at]
    for (ql, qt, qr, qb) in avoid:
        xs += [ql - w, qr]
        ys += [qt - h, qb]
    for a in xs:
        for b in ys:
            cands.append((a, b))
    clean, cd, alt, ac = None, float('inf'), None, float('inf')
    for (cl, ct) in cands:
        l = min(max(cl, -w * 0.5), W - w + w * 0.5)
        t = min(max(ct, -h * 0.5), H - h + h * 0.5)
        out, ov = score(l, t, avoid)
        d = math.hypot(l - al, t - at)
        if out == 0 and ov == 0 and d < cd:
            cd, clean = d, (l, t)
        cost = out * 12 + ov + d * 0.02
        if cost < ac:
            ac, alt = cost, (l, t, out, ov)
    got = clean or alt
    x, y = got[0] + FL + PAD, got[1] + FT + PAD
    print('%s：请求=%s → 解算落点=(%.0f, %.0f)  %s  距卡片中心=%.0f px'
          % (label, (al + FL + PAD, at + FT + PAD), x, y,
             '干净位' if clean else '退让解(out=%s ov=%s)' % (got[2], got[3]),
             math.hypot(1026 - x, 354 - y)))
    return x, y


print('box=%.0fx%.0f  foot=[%.0f,%.0f,%.0f,%.0f]' % (w, h, FL, FR, FT, FB))
place(876 - FL - PAD, 250 - FT - PAD, AVOID, '落定后避让表（nav_visual 实测 5 块）')
place(876 - FL - PAD, 250 - FT - PAD, AVOID_TRANSIENT, '反向对照：转场期多一块中间临时矩形')
