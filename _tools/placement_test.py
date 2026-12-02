# -*- coding: utf-8 -*-
"""摆放算法单测：与 navigator.js 新逻辑逐行同构（clamp/候选/评分），
对角色位置网格 × 面板开关 × 泡尺寸组合断言：遮人物面积=0 且 泡完整在屏内。
这是「人物优先」令的确定性证明，不依赖浏览器时序。"""

def clamp(v, lo, hi):
    return max(lo, min(hi, v))

def ov(q, cw, ch, a1, a2, b1, b2):
    w = min(q[0] + cw, a2) - max(q[0], a1)
    h = min(q[1] + ch, b2) - max(q[1], b1)
    return w * h if (w > 0 and h > 0) else 0

def place(nx, ny, size, W, H, cw, ch, pr):
    R = 90 * size
    cands = [
        (nx + R + 12, ny - ch / 2),
        (nx - cw - R - 12, ny - ch / 2),
        (nx - cw / 2, ny - ch - R - 12),
        (nx - cw / 2, ny + R + 12),
        (nx + R + 12, ny - ch - 24),
        (nx - cw - R - 12, ny - ch - 24),
        (nx + R + 12, ny + 24),
        (nx - cw - R - 12, ny + 24),
    ]
    best, score_best = None, float('inf')
    for (qx, qy) in cands:
        q = (clamp(qx, 8, W - cw - 8), clamp(qy, 62, H - ch - 96))
        s_star = ov(q, cw, ch, nx - R, nx + R, ny - R, ny + R)
        s_panel = ov(q, cw, ch, pr[0], pr[1], pr[2], pr[3]) if pr else 0
        score = s_star * 1000 + s_panel + (400000 if s_star > 0 else 0)
        if score < score_best:
            score_best, best = score, q
    star_ov = ov(best, cw, ch, nx - R, nx + R, ny - R, ny + R)
    on_screen = best[0] >= 0 and best[1] >= 0 and best[0] + cw <= W and best[1] + ch <= H
    return best, star_ov, on_screen

W, H = 1250, 658
PANEL = (910, 1242, 118, 640)
cases = 0
bad = []
for pr in (None, PANEL):
    for cw, ch in ((243, 96), (330, 150), (280, 96)):
        for nx in (60, 200, 625, 1000, W - 60):
            for ny in (70, 200, 329, 500, H - 70):
                for size in (1.0, 0.62):
                    q, so, scr = place(nx, ny, size, W, H, cw, ch, pr)
                    cases += 1
                    if so > 0 or not scr:
                        bad.append((nx, ny, size, cw, ch, bool(pr), q, so, scr))
print("cases=%d  star-overlap-or-offscreen=%d" % (cases, len(bad)))
for b in bad[:12]:
    print("BAD", b)

# 截图场景复现：人物右上 (826,157)，面板开，泡 243×96
q, so, scr = place(826, 157, 1.0, W, H, 243, 96, PANEL)
print("screenshot-case q=%s star_ov=%d on_screen=%s" % (q, so, scr))
assert so == 0 and scr, "截图场景必须人物无遮挡且泡在屏内"
assert not bad, "存在遮挡或出界用例"
print("PLACEMENT TEST: ALL PASS")