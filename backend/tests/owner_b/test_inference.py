"""统计推断：与教科书 / scipy 已知数值对照（scipy 不在依赖里，数值为公开表值）。"""
import pytest

from app.experiments.inference import (holm, mean_ci, paired_t, t_critical, t_sf_two_sided,
                                       wilcoxon_signed_rank)


@pytest.mark.parametrize("df,crit", [(1, 12.7062), (5, 2.5706), (29, 2.0452), (100, 1.9840)])
def test_t_critical_matches_table(df, crit):
    assert t_critical(df) == pytest.approx(crit, abs=1e-4)


def test_t_p_values():
    assert t_sf_two_sided(0.0, 10) == pytest.approx(1.0)
    assert t_sf_two_sided(2.228, 10) == pytest.approx(0.05, abs=2e-4)     # t(10) 双侧 5% 临界值 2.228
    assert t_sf_two_sided(-2.228, 10) == t_sf_two_sided(2.228, 10)


def test_mean_ci_hand_calculation():
    """1..5：均值 3，标准差 √2.5，半宽 2.7764·√2.5/√5 = 1.9632。"""
    ci = mean_ci([1, 2, 3, 4, 5])
    assert ci["mean"] == 3 and ci["low"] == pytest.approx(1.0368, abs=1e-4)
    assert ci["high"] == pytest.approx(4.9632, abs=1e-4)
    assert mean_ci([7])["low"] is None and mean_ci([])["mean"] is None


def test_paired_t_hand_calculation():
    """差值 1,2,3,4,5 → t = 3/(√2.5/√5) = 4.2426，df=4 双侧 p = 0.01324（scipy.stats.ttest_rel）。"""
    r = paired_t([2, 4, 6, 8, 10], [1, 2, 3, 4, 5])
    assert r["t"] == pytest.approx(4.2426, abs=1e-4) and r["p"] == pytest.approx(0.01324, abs=1e-4)
    assert paired_t([1, 2], [1, 2])["p"] == 1.0
    with pytest.raises(ValueError):
        paired_t([1], [1, 2])


def test_wilcoxon_hand_calculation():
    """差值 1..10 全为正：W+ = 55，均值 27.5，方差 96.25，z = (55-27.5-0.5)/9.8107 = 2.7521，p = 0.00592。"""
    r = wilcoxon_signed_rank(list(range(2, 12)), [1] * 10)
    assert r["w_plus"] == 55 and r["z"] == pytest.approx(2.7521, abs=1e-4)
    assert r["p"] == pytest.approx(0.00592, abs=1e-4)
    assert wilcoxon_signed_rank([1, 2], [1, 2])["p"] == 1.0


def test_wilcoxon_ties_use_average_ranks():
    """|差值| = 1,1,2，两个并列得平均秩 1.5；正差值 1 与 2 → W+ = 1.5 + 3 = 4.5。"""
    assert wilcoxon_signed_rank([2, 0, 3], [1, 1, 1])["w_plus"] == 4.5


def test_holm():
    assert holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert holm([0.5, 0.9]) == pytest.approx([1.0, 1.0])     # 0.5×2 截断到 1，单调性使第二个也为 1
