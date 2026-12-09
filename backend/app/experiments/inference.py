"""v2 统计推断：95% 置信区间、配对 t 检验、Wilcoxon 符号秩检验、Holm 多重比较校正。

只用标准库（仓库锁定依赖里没有 scipy）。配对设计：同一种子下各方法面对完全相同的借车请求，
所以比较的是“同一种子上的差值”，能扣除种子之间需求波动带来的噪声。
"""
from __future__ import annotations

import math
import statistics
from typing import Sequence


# ---------------------------------------------------------------- t 分布

def _betacf(a: float, b: float, x: float) -> float:
    """不完全 beta 函数的连分式（Lentz 法）。"""
    tiny, qab, qap, qam = 1e-300, a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-15:
            break
    return h


def _betainc(a: float, b: float, x: float) -> float:
    """正则化不完全 beta 函数 I_x(a, b)。"""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1) / (a + b + 2):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1 - x) / b


def t_sf_two_sided(t: float, df: int) -> float:
    """双侧 p 值 P(|T| ≥ |t|)。"""
    return _betainc(df / 2.0, 0.5, df / (df + t * t))


def t_critical(df: int, level: float = 0.95) -> float:
    """双侧临界值：P(|T| ≥ c) = 1 - level，二分求解。"""
    alpha = 1.0 - level
    lo, hi = 0.0, 1000.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if t_sf_two_sided(mid, df) > alpha:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def normal_sf_two_sided(z: float) -> float:
    return math.erfc(abs(z) / math.sqrt(2))


# ---------------------------------------------------------------- 区间与检验

def mean_ci(values: Sequence[float], level: float = 0.95) -> dict:
    """均值与 t 置信区间；n<2 时区间为 None。"""
    n = len(values)
    if n == 0:
        return {"n": 0, "mean": None, "low": None, "high": None, "stddev": None}
    mean = statistics.fmean(values)
    if n < 2:
        return {"n": 1, "mean": mean, "low": None, "high": None, "stddev": None}
    sd = statistics.stdev(values)
    half = t_critical(n - 1, level) * sd / math.sqrt(n)
    return {"n": n, "mean": mean, "low": mean - half, "high": mean + half, "stddev": sd}


def paired_t(a: Sequence[float], b: Sequence[float], level: float = 0.95) -> dict:
    """a - b 的配对 t 检验：差值均值、置信区间、t 统计量、双侧 p 值。"""
    if len(a) != len(b):
        raise ValueError("配对样本长度不同")
    diff = [x - y for x, y in zip(a, b)]
    ci = mean_ci(diff, level)
    n = len(diff)
    if n < 2:
        return ci | {"t": None, "p": None}
    if ci["stddev"] == 0:
        return ci | {"t": None, "p": 1.0 if ci["mean"] == 0 else 0.0}
    t = ci["mean"] / (ci["stddev"] / math.sqrt(n))
    return ci | {"t": t, "p": t_sf_two_sided(t, n - 1)}


def wilcoxon_signed_rank(a: Sequence[float], b: Sequence[float]) -> dict:
    """a - b 的 Wilcoxon 符号秩检验（正态近似，平均秩处理并列、校正方差，去掉零差值，连续性校正）。"""
    if len(a) != len(b):
        raise ValueError("配对样本长度不同")
    diff = [x - y for x, y in zip(a, b) if x != y]
    n = len(diff)
    if n == 0:
        return {"n": 0, "w_plus": 0.0, "z": 0.0, "p": 1.0}
    order = sorted(range(n), key=lambda i: abs(diff[i]))
    ranks = [0.0] * n
    ties = 0.0
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(diff[order[j + 1]]) == abs(diff[order[i]]):
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        size = j - i + 1
        ties += size ** 3 - size
        i = j + 1
    w_plus = sum(r for r, d in zip(ranks, diff) if d > 0)
    mean = n * (n + 1) / 4
    var = n * (n + 1) * (2 * n + 1) / 24 - ties / 48
    if var <= 0:
        return {"n": n, "w_plus": w_plus, "z": 0.0, "p": 1.0}
    z = (w_plus - mean - math.copysign(0.5, w_plus - mean)) / math.sqrt(var) if w_plus != mean else 0.0
    return {"n": n, "w_plus": w_plus, "z": z, "p": normal_sf_two_sided(z)}


def holm(pvalues: Sequence[float]) -> list[float]:
    """Holm-Bonferroni 校正后的 p 值（保持输入顺序）。"""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvalues[i]))
        adjusted[i] = running
    return adjusted
