"""基于生灭过程的站点最优库存（参考 Raviv & Kolka 2013, IIE Transactions）。

模型：站点库存 X(t) ∈ {0..C}。借车以速率 λ_k 使 X−1（X=0 时借车失败），还车以速率 μ_k 使 X+1（X=C 时
还车失败）。窗口按仿真步长切成 n 段，第 k 段速率取常数，λ_k、μ_k 由 fluid 推演给出（本段潜在借车数、
计划还车数，单位：辆/段）。

不满意度 F(x)：从初始库存 x 出发，窗口内的期望借车失败数 + 期望还车失败数。

数值方法（精确到截断误差 1e-12）：从窗口末尾往前做价值迭代 V_n = 0，
    V_k = Σ_j Pu^j (c_j g_k + p_j V_{k+1})
其中 Pu 为均匀化（速率 q = λ_k + μ_k）后的单步转移，p_j = Poisson(q) 概率，
c_j = P(Poisson(q) ≥ j+1) / q（段内停留在第 j 次跳跃后的期望时长），
g_k(x) = λ_k·[x=0] + μ_k·[x=C] 为失败速率。Pu 是三对角的，每次作用 O(C)，整窗 O(n·C·J)。

可接受区间：{x : F(x) ≤ F(x*) + tolerance}，x* 为最小点（并列取最接近当前库存者）。
低于区间下限为缺口，高于上限为盈余。
"""
from __future__ import annotations

import math
from typing import Sequence

TAIL = 1e-12


def _apply(f: list[float], lam: float, mu: float, q: float) -> list[float]:
    """(Pu f)(x) = λ/q·f(max(x−1, 0)) + μ/q·f(min(x+1, C))；边界处被阻止的跳跃停在原地。"""
    c = len(f) - 1
    a, b = lam / q, mu / q
    return [a * f[max(x - 1, 0)] + b * f[min(x + 1, c)] for x in range(c + 1)]


def unsatisfaction(capacity: int, flows: Sequence[tuple[float, float]]) -> list[float]:
    """F(x)，x = 0..capacity。flows[k] = (第 k 段期望借车数, 第 k 段期望还车数)，段长取 1。"""
    if capacity < 0:
        raise ValueError("容量不能为负")
    value = [0.0] * (capacity + 1)
    for lam, mu in reversed(list(flows)):
        if lam < 0 or mu < 0:
            raise ValueError("借还车流量不能为负")
        q = lam + mu
        if q <= 0:
            continue
        g = [0.0] * (capacity + 1)
        g[0] += lam
        g[capacity] += mu
        pmf = math.exp(-q)
        cdf = pmf
        new = [0.0] * (capacity + 1)
        h, m = g, value
        j = 0
        while True:
            c_j = (1.0 - cdf) / q            # ∫0^1 P(N(t)=j) dt
            for x in range(capacity + 1):
                new[x] += c_j * h[x] + pmf * m[x]
            if 1.0 - cdf < TAIL and j > q:
                break
            j += 1
            pmf *= q / j
            cdf += pmf
            h, m = _apply(h, lam, mu, q), _apply(m, lam, mu, q)
        value = new
    return value


def optimal_interval(f: Sequence[float], current: int, tolerance: float) -> tuple[int, int, int]:
    """返回 (x*, 下限, 上限)。区间从 x* 向两侧连续扩展，只要 F ≤ F(x*) + tolerance。"""
    best = min(f)
    candidates = [x for x, v in enumerate(f) if v <= best + 1e-12]
    star = min(candidates, key=lambda x: (abs(x - current), x))
    low = high = star
    while low > 0 and f[low - 1] <= best + tolerance:
        low -= 1
    while high < len(f) - 1 and f[high + 1] <= best + tolerance:
        high += 1
    return star, low, high
