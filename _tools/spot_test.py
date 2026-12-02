#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""领航员站位避让（safeSpot / spotBlocked）纯几何单测。

把 core/navigator.js 里那段避让数学一比一复刻成 Python，离线穷举判定四件事：
  ① 原始位置本来就空 → 必须原样返回（不许无缘无故飘走）；
  ② 原始位置被浮层压住 → 返回位必须真的空、且在钳位边界内；
  ③ 返回位必须是「环形候选 ∪ 比例站位」里离原点最近的空位（并列取先出现的，与 JS 同）；
  ④ 一个空位都没有（极小视口 + 面板几乎铺满）→ 返回 None，由调用方保持原位
     （此时靠层级 z-index 14 < 面板 15 兜底，压不住任何界面文字）。
用法：python _tools/spot_test.py
"""
import math

MARGIN = (52, 68, -52, -100)          # flyTo 的钳位：x∈[52,W-52]，y∈[68,H-100]
SPOTS = [(0.42, 0.40), (0.50, 0.30), (0.34, 0.58), (0.50, 0.64),
         (0.62, 0.46), (0.26, 0.30), (0.14, 0.72)]
DIRS = [(1, 0), (-1, 0), (0, 1), (0, -1), (0.707, 0.707), (-0.707, 0.707),
        (0.707, -0.707), (-0.707, -0.707)]
RINGS = [130, 210, 300]
RING = [(dx * d, dy * d) for d in RINGS for (dx, dy) in DIRS]   # 与 JS 生成顺序一致


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def spot_blocked(x, y, r, rects):
    for q in rects:
        if x + r > q[0] and x - r < q[2] and y + r > q[1] and y - r < q[3]:
            return True
    return False


def free_cands(x, y, r, rects, W, H):
    """JS 里 safeSpot 的候选序列：先环（贴得近，讲解位靠它），后比例站位（兜底）。"""
    out = []
    for ox, oy in RING:
        q = (clamp(x + ox, MARGIN[0], W + MARGIN[2]), clamp(y + oy, MARGIN[1], H + MARGIN[3]))
        if not spot_blocked(q[0], q[1], r, rects):
            out.append(q)
    for sx, sy in SPOTS:
        q = (clamp(W * sx, MARGIN[0], W + MARGIN[2]), clamp(H * sy, MARGIN[1], H + MARGIN[3]))
        if not spot_blocked(q[0], q[1], r, rects):
            out.append(q)
    return out


def safe_spot(x, y, r, rects, W, H):
    if not spot_blocked(x, y, r, rects):
        return (x, y)
    best, bd = None, float('inf')
    for q in free_cands(x, y, r, rects, W, H):
        d = math.hypot(q[0] - x, q[1] - y)
        if d < bd:                      # 严格小于：并列时保留先出现的（与 JS 同）
            bd, best = d, q
    return best


def panel_rect(W, H, mobile=False):
    """桌面：top84 right26 bottom96 width392（+12 让路余量）。移动：左右 12、底部 88、高 46vh。"""
    if mobile:
        h = min(0.46 * H, H - 88 - 0)
        return (12 - 12, H - 88 - h - 12, W - 12 + 12, H - 88 + 12)
    w = min(392, W - 52)
    return (W - 26 - w - 12, 84 - 12, W - 26 + 12, H - 96 + 12)


def loc_rail(H):
    """太空幕左侧位置栏：left16，top50% 竖排 12 枚按钮（约 250px 高）。"""
    return (16 - 10, H * 0.5 - 125 - 10, 16 + 96 + 10, H * 0.5 + 125 + 10)


def bottom_nav(W, H):
    """底部节导航：居中，高约 54，bottom26。"""
    return (W * 0.5 - 260 - 8, H - 26 - 54 - 8, W * 0.5 + 260 + 8, H - 26 + 8)


VIEWPORTS = [(1920, 1080), (1600, 900), (1440, 900), (1280, 800), (1024, 768), (860, 600), (420, 800)]
SCENES = {
    '地面·面板关': lambda W, H: [],
    '地面·面板开': lambda W, H: [panel_rect(W, H)],
    '地面·面板+底栏': lambda W, H: [panel_rect(W, H), bottom_nav(W, H)],
    '太空·左栏+面板+底栏': lambda W, H: [loc_rail(H), panel_rect(W, H), bottom_nav(W, H)],
    '手机·面板铺满': lambda W, H: [panel_rect(W, H, mobile=True), bottom_nav(W, H)],
}

fails = []
stats = {'kept': 0, 'moved': 0, 'none': 0}
ring_hit = 0
max_move = 0.0

for (W, H) in VIEWPORTS:
    for name, mk in SCENES.items():
        rects = mk(W, H)
        for gx in range(8):
            for gy in range(8):
                x = 52 + (W - 104) * gx / 7.0
                y = 68 + (H - 168) * gy / 7.0
                r = 70
                got = safe_spot(x, y, r, rects, W, H)
                was_free = not spot_blocked(x, y, r, rects)
                if was_free:
                    stats['kept'] += 1
                    if got != (x, y):
                        fails.append('①%s %dx%d (%.0f,%.0f) 本来空位却被挪到 %s' % (name, W, H, x, y, got))
                    continue
                if got is None:
                    stats['none'] += 1
                    # 唯一合法理由：环候选与比例站位全被压住
                    if free_cands(x, y, r, rects, W, H):
                        fails.append('④%s %dx%d 明明还有空候选却返回 None' % (name, W, H))
                    continue
                stats['moved'] += 1
                mv = math.hypot(got[0] - x, got[1] - y)
                max_move = max(max_move, mv)
                if mv <= 301:
                    ring_hit += 1
                if spot_blocked(got[0], got[1], r, rects):
                    fails.append('②%s %dx%d 返回位仍被压住 (%.0f,%.0f)' % (name, W, H, got[0], got[1]))
                if not (MARGIN[0] <= got[0] <= W + MARGIN[2] and MARGIN[1] <= got[1] <= H + MARGIN[3]):
                    fails.append('②%s %dx%d 返回位出界 (%.0f,%.0f)' % (name, W, H, got[0], got[1]))
                # 必须是最近空候选
                free = free_cands(x, y, r, rects, W, H)
                best = min(free, key=lambda q: math.hypot(q[0] - x, q[1] - y))
                if got != best:
                    fails.append('③%s %dx%d 没取最近空位：给 (%.0f,%.0f) 应为 (%.0f,%.0f)'
                                 % (name, W, H, got[0], got[1], best[0], best[1]))

# 用户截图那一例：1280x800 太空幕开着星问面板，出生点 W*0.62=794 的保护圆已经压上面板左缘
W, H = 1280, 800
rects = SCENES['太空·左栏+面板+底栏'](W, H)
bx, by = round(W * 0.62), round(H * 0.3)
got = safe_spot(bx, by, 70, rects, W, H)
print('截图例（太空幕+星问面板，出生点 %d,%d）→ %s 位移 %.0fpx；面板左缘=%.0f 底栏=%.0f 左栏右缘=%.0f'
      % (bx, by, got, math.hypot(got[0] - bx, got[1] - by), rects[1][0], rects[2][1], rects[0][2]))
if spot_blocked(bx, by, 70, rects) and got == (bx, by):
    fails.append('截图例出生点被面板压住却没挪开')
if got and spot_blocked(got[0], got[1], 70, rects):
    fails.append('截图例返回位仍压住浮层')

# 讲解那一例：控件在面板里，aim 把角色送到面板外，标记框套住控件本身
W, H = 1280, 800
rects = SCENES['地面·面板开'](W, H)
aim_x, aim_y = 900, 196                 # r.cx-150, r.cy-104（滑杆在面板内）
got = safe_spot(aim_x, aim_y, 70, rects, W, H)
print('讲解例（面板内滑杆，原想停 %d,%d）→ %s 位移 %.0fpx；面板左缘=%.0f'
      % (aim_x, aim_y, got, math.hypot(got[0] - aim_x, got[1] - aim_y), rects[0][0]))
if got and spot_blocked(got[0], got[1], 70, rects):
    fails.append('讲解例返回位仍压住面板')

print('用例：保持原位 %d · 挪开 %d · 无空位(None) %d；挪开中由环内(≤300px)解决 %d · 最大位移 %.0fpx'
      % (stats['kept'], stats['moved'], stats['none'], ring_hit, max_move))
if fails:
    print('SPOT TEST: FAIL %d' % len(fails))
    for f in fails[:15]:
        print('  ' + f)
    raise SystemExit(1)
print('SPOT TEST: ALL PASS')
