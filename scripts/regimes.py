"""Regimes of the economy: recovery / overheating / stagflation / slowdown ("investment clock").

Regime = direction of growth and of inflation:
  growth: US industrial production, change over 12 months (3-month average); rising = higher than 6 months earlier
  inflation: US consumer prices, change over 12 months (3-month average); rising = higher than 6 months earlier
  recovery = growth up, inflation down;  overheating = growth up, inflation up
  stagflation = growth down, inflation up;  slowdown = growth down, inflation down
1. US, monthly since 1935: how often each regime happens, how long it lasts, what stocks, bonds and cash earned
   (after inflation) in the month AFTER the regime became KNOWN (data come out ~1 month late -> 2-month gap), and the
   same with hindsight (no gap) to show what the delay costs.
2. Honest test: each month, hold the asset that did best in the current regime IN THE PAST ONLY (walk-forward,
   from 1960) vs simply holding stocks or 60/40.
3. Countries, yearly (IMF WEO incl. forecasts): each economy's regime by year; share of world GDP in each regime.
Limit: FRED gives today's revised data, not what was known at the time (ALFRED vintages would fix this).
Writes results/regimes/summary.json; the site keeps a copy in docs/stats.json.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
LAKE = ROOT / "data" / "whale" / "lake"
OUT = ROOT / "results" / "regimes" / "summary.json"
REG = ["recovery", "overheating", "stagflation", "slowdown"]
BIG = ["USA", "CHN", "DEU", "JPN", "IND", "GBR", "FRA", "ITA", "CAN", "BRA", "RUS", "KOR", "AUS", "MEX", "ESP", "IDN",
       "TUR", "NLD", "SAU", "POL", "CHE", "UKR"]


def regime(g_up: pd.Series, i_up: pd.Series) -> pd.Series:
    r = np.where(g_up & ~i_up, "recovery", np.where(g_up & i_up, "overheating", np.where(~g_up & i_up, "stagflation", "slowdown")))
    return pd.Series(r, index=g_up.index)


def bond_price(y: float, c: float, n: int = 119) -> float:
    r = y / 12
    return c / 12 * (1 - (1 + r) ** -n) / r + (1 + r) ** -n if r else c / 12 * n + 1


def stats(r: pd.Series) -> dict:
    cum = (1 + r).cumprod()
    n = len(r) / 12
    return {"cagr": round(100 * (float(cum.iloc[-1]) ** (1 / n) - 1), 1), "maxdd": round(100 * float((cum / cum.cummax()).min() - 1))}


def us() -> dict:
    s = pd.read_parquet(LAKE / "shiller_monthly.parquet").sort_values("date").set_index("date")
    f = pd.read_parquet(LAKE / "macro_fred.parquet")
    ip = f[f.series == "INDPRO"].set_index("date").value.resample("MS").last()
    tb = f[f.series == "TB3MS"].set_index("date").value.resample("MS").last()
    g = (ip / ip.shift(12) - 1).rolling(3).mean()
    i = (s.cpi / s.cpi.shift(12) - 1).rolling(3).mean()
    d = pd.DataFrame({"g": g, "i": i}).dropna()
    d["reg"] = regime(d.g > d.g.shift(6), d.i > d.i.shift(6))
    d = d.iloc[6:]
    # monthly real returns
    cpi_m = s.cpi / s.cpi.shift(1) - 1
    div = s.dividend.ffill()
    stock = (s.price + div / 12) / s.price.shift(1) - 1
    y = s.gs10 / 100
    bond = pd.Series([np.nan] + [bond_price(y.iloc[k], y.iloc[k - 1]) + y.iloc[k - 1] / 12 - 1 for k in range(1, len(y))], index=s.index)
    cash = (tb / 1200).shift(1)
    R = pd.DataFrame({"stocks": (1 + stock) / (1 + cpi_m) - 1, "bonds": (1 + bond) / (1 + cpi_m) - 1,
                      "cash": (1 + cash) / (1 + cpi_m) - 1}).dropna()
    R = R[R.index >= "1935-01-01"]
    out = {"from": f"{d.index[0]:%Y-%m}", "to": f"{d.index[-1]:%Y-%m}", "now": d.reg.iloc[-1],
           "now_g": round(100 * float(d.g.iloc[-1]), 1), "now_i": round(100 * float(d.i.iloc[-1]), 1),
           "now_g6": round(100 * float(d.g.shift(6).iloc[-1]), 1), "now_i6": round(100 * float(d.i.shift(6).iloc[-1]), 1),
           "now_since": None, "regimes": {}}
    run = d.reg.ne(d.reg.shift()).cumsum()
    out["now_since"] = f"{d.index[run == run.iloc[-1]][0]:%Y-%m}"
    spells = d.groupby(run).agg(reg=("reg", "first"), n=("reg", "size"))
    for lag_name, lag in [("known", 2), ("hindsight", 0)]:
        lab = d.reg.shift(lag).reindex(R.index)
        for k in REG:
            x = R[lab == k]
            e = out["regimes"].setdefault(k, {"share": round(100 * float((d.reg == k).mean())),
                                              "median_months": int(spells[spells.reg == k].n.median())})
            e[lag_name] = {a: round(100 * float((1 + x[a]).prod() ** (12 / len(x)) - 1), 1) for a in R} | {"months": len(x)}
    # strip for the site: one cell per month since 1935
    out["strip"] = [[f"{t:%Y-%m}", r] for t, r in d.reg.items()]
    # walk-forward: hold the asset with the best past real return in the current (known) regime
    lab = d.reg.shift(2).reindex(R.index)
    picks, rets = [], []
    for t in R.index[R.index >= "1960-01-01"]:
        past = R[(R.index < t) & (lab == lab[t])] if pd.notna(lab[t]) else R.iloc[:0]
        best = (np.log1p(past).mean().idxmax()) if len(past) > 24 else "stocks"
        picks.append(best)
        rets.append(R.at[t, best])
    wf = pd.Series(rets, index=R.index[R.index >= "1960-01-01"])
    R60 = R[R.index >= "1960-01-01"]
    mix = 0.6 * R60.stocks + 0.4 * R60.bonds
    out["test"] = {"from": "1960-01", "regime": stats(wf), "stocks": stats(R60.stocks), "mix": stats(mix),
                   "bonds": stats(R60.bonds), "cash": stats(R60.cash),
                   "picks": {a: round(100 * picks.count(a) / len(picks)) for a in R}}
    return out


def countries() -> dict:
    w = pd.read_parquet(LAKE / "imf_weo.parquet")
    g = w[w.indicator == "NGDP_RPCH"].pivot(index="iso3", columns="year", values="value")
    i = w[w.indicator == "PCPIPCH"].pivot(index="iso3", columns="year", values="value")
    gdp = w[w.indicator == "NGDPD"].pivot(index="iso3", columns="year", values="value")
    fc = w[w.indicator == "NGDP_RPCH"].groupby("year").forecast.mean()
    first_fc = int(fc[fc > 0.5].index.min())
    years = [y for y in g.columns if y - 1 in g.columns]
    reg = {}
    for y in years:
        ok = g[y].notna() & g[y - 1].notna() & i[y].notna() & i[y - 1].notna()
        reg[y] = regime(g[y][ok] > g[y - 1][ok], i[y][ok] > i[y - 1][ok])
    share = []
    for y in years:
        r = reg[y]
        wgt = gdp[y].reindex(r.index).fillna(0)
        tot = float(wgt.sum())
        share.append({"year": int(y), "forecast": bool(y >= first_fc),
                      **{k: round(100 * float(wgt[r == k].sum()) / tot, 1) if tot else 0 for k in REG}})
    last = first_fc - 1
    show = [last - 2, last - 1, last, first_fc]
    rows = []
    for c in BIG:
        if c not in g.index:
            continue
        rows.append({"iso3": c, "regs": [reg[y].get(c) for y in show],
                     "g": [None if pd.isna(g.at[c, y]) else round(float(g.at[c, y]), 1) for y in show],
                     "i": [None if pd.isna(i.at[c, y]) else round(float(i.at[c, y]), 1) for y in show]})
    return {"share": share, "first_forecast": first_fc, "show": [int(y) for y in show], "rows": rows,
            "n_now": int(len(reg[last]))}


def main() -> None:
    res = {"us": us(), "world": countries()}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    u = res["us"]
    print(f"  US {u['from']}..{u['to']}: now {u['now']} since {u['now_since']} (growth {u['now_g6']}->{u['now_g']}%, "
          f"inflation {u['now_i6']}->{u['now_i']}%)")
    for k, v in u["regimes"].items():
        print(f"  {k:12s} {v['share']:3d}% of months, median spell {v['median_months']}m | known: {v['known']} | hindsight: {v['hindsight']}")
    print("  test:", u["test"])
    wd = res["world"]
    for s in wd["share"][-8:]:
        print("  world", s)


if __name__ == "__main__":
    main()
