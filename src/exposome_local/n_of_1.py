"""Honest lagged association between a member's exposure and their own outcome series.

Not causal inference. Guards: minimum sample size, block bootstrap (keeps serial
dependence), autocorrelation-adjusted effective n, and Bonferroni across tested lags.
"""
from __future__ import annotations

import datetime as dt

import numpy as np

CAVEAT = ("Association in one person's data, not proof of cause. Confounders (season, workload, illness, "
          "travel) are not controlled.")


def _rank(a: np.ndarray) -> np.ndarray:
    order = np.argsort(a, kind="mergesort")
    r = np.empty(len(a))
    r[order] = np.arange(len(a))
    _, inv, counts = np.unique(a, return_inverse=True, return_counts=True)
    sums = np.zeros(len(counts))
    np.add.at(sums, inv, r)
    return (sums / counts)[inv]


def _spearman(x: np.ndarray, y: np.ndarray) -> float:
    rx, ry = _rank(x), _rank(y)
    if rx.std() == 0 or ry.std() == 0:
        return 0.0
    return float(np.corrcoef(rx, ry)[0, 1])


def _ac1(a: np.ndarray) -> float:
    if len(a) < 3 or a.std() == 0:
        return 0.0
    r = np.corrcoef(a[:-1], a[1:])[0, 1]
    return 0.0 if np.isnan(r) else float(r)


def _block_boot(x, y, n_boot, block, rng) -> np.ndarray:
    n = len(x)
    k = -(-n // block)
    out = np.empty(n_boot)
    for b in range(n_boot):
        starts = rng.integers(0, n - block + 1, size=k)
        idx = (starts[:, None] + np.arange(block)).ravel()[:n]
        out[b] = _spearman(x[idx], y[idx])
    return out


def lagged_association(exposure: dict[str, float], outcome: dict[str, float], max_lag: int = 3,
                       n_boot: int = 1000, seed: int = 0, min_n: int = 30) -> dict:
    """exposure/outcome: {"YYYY-MM-DD": value}. Pairs exposure(day-lag) with outcome(day)."""
    rng = np.random.default_rng(seed)
    alpha = 0.05 / (max_lag + 1)  # Bonferroni over lags 0..max_lag
    results = []
    for lag in range(max_lag + 1):
        xs, ys = [], []
        for d, y in outcome.items():
            e = (dt.date.fromisoformat(d) - dt.timedelta(days=lag)).isoformat()
            if e in exposure:
                xs.append(exposure[e])
                ys.append(y)
        n = len(xs)
        if n < min_n:
            results.append({"lag": lag, "n": n, "verdict": f"insufficient data (n={n} < {min_n})"})
            continue
        x, y = np.array(xs, float), np.array(ys, float)
        rho = _spearman(x, y)
        rx, ry = _ac1(x), _ac1(y)
        n_eff = float(np.clip(n * (1 - rx * ry) / (1 + rx * ry), 3, n))
        boots = _block_boot(x, y, n_boot, max(2, int(round(n ** (1 / 3)))), rng)
        lo, hi = np.percentile(boots, [100 * alpha / 2, 100 * (1 - alpha / 2)])
        results.append({"lag": lag, "n": n, "n_eff": round(n_eff, 1), "rho": round(rho, 3),
                        "ci_low": round(float(lo), 3), "ci_high": round(float(hi), 3),
                        "ci_level": round(1 - alpha, 4),
                        "verdict": "interval excludes 0" if lo > 0 or hi < 0 else "interval includes 0 (no clear association)"})
    return {"method": "Spearman, moving-block bootstrap CI, Bonferroni across lags", "lags_tested": max_lag + 1,
            "results": results, "caveat": CAVEAT}
