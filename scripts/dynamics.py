"""Phase 6 - what comes first? A decade-by-decade lead/lag test between the economy and the human layer.

For every country and decade d (1970, 1980, ... 2010) and every indicator X:
  A  "X leads":   growth of real income per person over [d, d+10]  ~  change of X over [d-10, d]
                  + own past growth over [d-10, d] + log income at d + decade effects
  B  "money leads": change of X over [d, d+10]  ~  income growth over [d-10, d]
                  + own past change of X + level of X at d + log income at d + decade effects
This is a Granger-style test: does one side's past add information about the other side's future beyond that
side's own past and the starting level of wealth? Coefficients are standardised (in standard deviations);
95% intervals come from 500 bootstrap resamples of whole countries. Countries only; association, not proof.

Writes results/dynamics/summary.json (read by scripts/build_site.py).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
LAKE = ROOT / "data" / "whale" / "lake"
OUT = ROOT / "results" / "dynamics"
DECADES = [1970, 1980, 1990, 2000, 2010]
RNG = np.random.default_rng(7)


def series() -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    en = pd.read_parquet(LAKE / "energy_yearly.parquet")
    en = en[en.iso3.notna()]
    en = en[~en.iso3.astype(str).str.startswith("OWID")]
    inc = (en.set_index(["iso3", "year"]).gdp / en.set_index(["iso3", "year"]).population).unstack()  # real, PPP
    pe = pd.read_parquet(LAKE / "people_yearly.parquet")
    wb = pd.read_parquet(LAKE / "wb_indicators.parquet")
    xs = {k: pe[pe.indicator == k].pivot_table(index="iso3", columns="year", values="value")
          for k in ["schooling", "life_expectancy", "fertility", "democracy"]}
    xs["investment"] = wb[wb.indicator == "NE.GDI.TOTL.ZS"].pivot_table(index="iso3", columns="year", values="value")
    xs["manufacturing"] = wb[wb.indicator == "NV.IND.MANF.ZS"].pivot_table(index="iso3", columns="year", values="value")
    e = en.set_index(["iso3", "year"]).energy_per_capita.unstack()
    xs["energy"] = np.log(e.where(e > 0))  # log, so a change = % growth
    return inc, xs


def at(df: pd.DataFrame, y: int, window: int = 2) -> pd.Series:
    """Value in year y, or the nearest year within +-window (5-yearly series like schooling)."""
    cols = sorted((c for c in df.columns if abs(c - y) <= window), key=lambda c: abs(c - y))
    return df[cols].bfill(axis=1).iloc[:, 0] if cols else pd.Series(dtype=float)


def panel(inc: pd.DataFrame, x: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for d in DECADES:
        g_past = (np.log(at(inc, d)) - np.log(at(inc, d - 10))) / 10 * 100
        g_next = (np.log(at(inc, d + 10)) - np.log(at(inc, d))) / 10 * 100
        dx_past, dx_next, x_now = at(x, d) - at(x, d - 10), at(x, d + 10) - at(x, d), at(x, d)
        df = pd.DataFrame({"g_past": g_past, "g_next": g_next, "dx_past": dx_past, "dx_next": dx_next,
                           "x_now": x_now, "logy": np.log(at(inc, d))}).dropna()
        df["decade"], df["iso3"] = d, df.index
        rows.append(df)
    return pd.concat(rows, ignore_index=True)


def ols_coef(df: pd.DataFrame, y: str, xs: list[str], key: str) -> float:
    z = df[[y] + xs].copy()
    z = (z - z.groupby(df.decade).transform("mean"))  # decade effects
    z = z / z.std()
    beta, *_ = np.linalg.lstsq(z[xs].values, z[y].values, rcond=None)
    return float(beta[xs.index(key)])


def test(df: pd.DataFrame, y: str, xs: list[str], key: str, reps: int = 500) -> dict:
    est = ols_coef(df, y, xs, key)
    countries = df.iso3.unique()
    groups = {c: g for c, g in df.groupby("iso3")}
    boots = []
    for _ in range(reps):
        pick = RNG.choice(countries, len(countries))
        boots.append(ols_coef(pd.concat([groups[c] for c in pick], ignore_index=True), y, xs, key))
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {"beta": round(est, 3), "lo": round(float(lo), 3), "hi": round(float(hi), 3), "sig": bool(lo > 0 or hi < 0)}


def main() -> int:
    inc, xs = series()
    out = []
    for name, x in xs.items():
        df = panel(inc, x)
        a = test(df, "g_next", ["dx_past", "g_past", "logy"], "dx_past")
        b = test(df, "dx_next", ["g_past", "dx_past", "x_now", "logy"], "g_past")
        out.append({"x": name, "n": len(df), "countries": int(df.iso3.nunique()), "x_leads": a, "money_leads": b})
        print(f"{name:15s} n={len(df):4d}  X->growth {a['beta']:+.2f} [{a['lo']:+.2f},{a['hi']:+.2f}]{'*' if a['sig'] else ' '}"
              f"   growth->X {b['beta']:+.2f} [{b['lo']:+.2f},{b['hi']:+.2f}]{'*' if b['sig'] else ' '}")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps({"decades": DECADES, "tests": out}, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
