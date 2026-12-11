"""Repeats and cycles: do history and markets have a rhythm beyond chance?

Idea: any series with "memory" (this year looks like last year) shows slow swings that LOOK like cycles. So a real cycle
must stand out above red noise - random series with the same memory (AR(1)) and the same length.
For each series:
  1. detrend (straight line), standardise;
  2. periodogram (how strong each period is);
  3. 2,000 red-noise copies -> for every period, how strong chance alone makes it (95th percentile);
  4. global test: is the STRONGEST peak in the band above what chance gives for its strongest peak? (we look at many
     periods at once, so the pointwise 95% line is crossed by luck about 1 time in 20 per period).
Series:
  - Seshat: population of the main polity in 30+ areas, century steps, pooled (Turchin's "secular cycles", 200-300 y)
  - Wikidata: wars started per year 1700-2019; states that ended per year 1700-2019 (recording grows -> detrended)
  - Shiller: real US stock prices 1871-2025 (Kondratiev "long waves", ~50 y) and CAPE (valuation swings)
Power check: plant a 30-year cycle in red noise and count how often the same test finds it.
Also: are falls of states regular, random or clustered? (coefficient of variation of the gaps between falls in an area)
Writes results/cycles/summary.json; the site keeps a copy in docs/stats.json.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
LAKE = ROOT / "data" / "whale" / "lake"
OUT = ROOT / "results" / "cycles" / "summary.json"
REPS = 2000
RNG = np.random.default_rng(7)


def prep(x: np.ndarray) -> np.ndarray:
    t = np.arange(len(x))
    x = x - np.polyval(np.polyfit(t, x, 1), t)
    return (x - x.mean()) / (x.std() or 1)


def ar1(x: np.ndarray) -> float:
    return float(np.clip(np.corrcoef(x[:-1], x[1:])[0, 1], 0, 0.98))


def pgram(x: np.ndarray, step: float) -> tuple[np.ndarray, np.ndarray]:
    n = len(x)
    p = np.abs(np.fft.rfft(x * np.hanning(n))) ** 2
    f = np.fft.rfftfreq(n, d=step)
    return f[1:], p[1:]


def red(n: int, phi: float, reps: int) -> np.ndarray:
    e = RNG.standard_normal((reps, n + 50))
    y = np.zeros_like(e)
    for i in range(1, n + 50):
        y[:, i] = phi * y[:, i - 1] + e[:, i]
    return y[:, 50:]


def spectrum(series: list[np.ndarray], step: float, band: tuple, grid: np.ndarray) -> dict:
    """Pooled spectrum of one or many series on a common period grid vs pooled red-noise copies."""
    obs = np.zeros(len(grid))
    null = np.zeros((REPS, len(grid)))
    for x in series:
        x = prep(x)
        phi = ar1(x)
        f, p = pgram(x, step)
        per = 1 / f
        o = np.interp(grid, per[::-1], p[::-1])
        obs += o / p.mean()
        for i, s in enumerate(red(len(x), phi, REPS)):
            f2, p2 = pgram(prep(s), step)
            null[i] += np.interp(grid, (1 / f2)[::-1], p2[::-1]) / p2.mean()
    m = (grid >= band[0]) & (grid <= band[1])
    mean_null = null.mean(0)
    ratio, ratio_null = obs / mean_null, null / mean_null
    q95 = np.percentile(ratio_null, 95, axis=0)
    best = int(np.argmax(np.where(m, ratio, -1)))
    p_global = float((ratio_null[:, m].max(1) >= ratio[best]).mean())
    return {"best_period": round(float(grid[best])), "ratio": round(float(ratio[best]), 2), "q95": round(float(q95[best]), 2),
            "p_global": round(p_global, 3), "pts": [[round(float(g)), round(float(r), 2), round(float(q), 2)]
                                                    for g, r, q in zip(grid[m], ratio[m], q95[m])]}


def power_check(n: int = 155, trials: int = 40) -> dict:
    """How often the test finds a planted 30-year cycle in a red-noise series of n years (phi 0.8)."""
    global REPS
    keep, REPS = REPS, 300
    rng = np.random.default_rng(1)
    out = {}
    for name, amp in [("third", 1.0), ("half", 1.5)]:  # cycle explains ~1/3 or ~1/2 of the variation
        hits = 0
        for _ in range(trials):
            e = rng.standard_normal(n)
            y = np.zeros(n)
            for i in range(1, n):
                y[i] = 0.8 * y[i - 1] + e[i]
            y = y / y.std() + amp * np.sin(2 * np.pi * np.arange(n) / 30 + rng.uniform(0, 2 * np.pi))
            r = spectrum([y], 1, (10, 80), np.arange(10, 81, 2))
            hits += r["p_global"] < 0.05 and abs(r["best_period"] - 30) <= 4
        out[name] = round(100 * hits / trials)
    REPS = keep
    return out


def main() -> None:
    res = {"reps": REPS, "series": []}
    # Seshat: secular cycles
    s = pd.read_parquet(LAKE / "seshat_series.parquet")
    pop = s[s["var"] == "Pop"].groupby(["nga", "time"]).value.mean().reset_index()
    areas = []
    for nga, g in pop.groupby("nga"):
        g = g.set_index("time").value.sort_index()
        g = g.reindex(range(int(g.index.min()), int(g.index.max()) + 1, 100)).interpolate(limit=2).dropna()
        if len(g) >= 20:
            areas.append(g.values)
    r = spectrum(areas, 100, (200, 1000), np.arange(200, 1001, 20))
    res["series"].append({"key": "seshat", "n": len(areas), "len": int(np.median([len(a) for a in areas])), "step": 100, **r})
    # Wikidata: wars and state ends per year
    w = pd.read_parquet(LAKE / "wikidata_events.parquet")
    years = np.arange(1700, 2020)
    for k in ["war", "state_ended"]:
        c = w[w.kind == k].year.value_counts().reindex(years, fill_value=0).values.astype(float)
        r = spectrum([np.log1p(c)], 1, (10, 100), np.arange(10, 101, 2))
        res["series"].append({"key": k, "n": int(c.sum()), "len": len(years), "step": 1, **r})
    # Shiller: real prices and CAPE, yearly (December)
    d = pd.read_parquet(LAKE / "shiller_monthly.parquet").set_index("date")
    dec = d[d.index.month == 12]
    real = np.log(dec.price / dec.cpi).loc["1871":"2025"].values
    r = spectrum([real], 1, (10, 80), np.arange(10, 81, 2))
    res["series"].append({"key": "stocks", "n": len(real), "len": len(real), "step": 1, **r})
    cape = np.log(dec.cape.dropna().loc[:"2025"]).values
    r = spectrum([cape], 1, (10, 80), np.arange(10, 81, 2))
    res["series"].append({"key": "cape", "n": len(cape), "len": len(cape), "step": 1, **r})
    # rhythm of falls: gaps between Seshat halvings in the same area
    soc = json.loads((ROOT / "results" / "societies" / "summary.json").read_text(encoding="utf-8"))
    big = pop[pop.value >= 5]
    gaps = []
    for nga, g in pop.groupby("nga"):
        g = g.sort_values("time")
        dd = g.value.diff()
        t = g.time[(dd <= -0.3) & (g.value.shift(1) >= 5)].values
        gaps += list(np.diff(t))
    gaps = np.array(gaps, float)
    res["falls"] = {"gaps": len(gaps), "median": int(np.median(gaps)) if len(gaps) else None,
                    "cv": round(float(gaps.std() / gaps.mean()), 2) if len(gaps) > 2 else None,
                    "min": int(gaps.min()) if len(gaps) else None, "max": int(gaps.max()) if len(gaps) else None,
                    "total": soc["falls"]["n"], "big_areas": int(big.nga.nunique())}
    res["power"] = power_check()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for x in res["series"]:
        print(f"  {x['key']:12s} n={x['n']:5d} best period {x['best_period']:5d}  power x{x['ratio']:.2f} of red noise "
              f"(95%: x{x['q95']:.2f})  global p={x['p_global']:.3f}")
    print("  falls:", res["falls"])
    print("  power (planted 30-year cycle, 155 years):", res["power"])


if __name__ == "__main__":
    main()
