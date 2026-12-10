"""Then & Now #1 - bubbles: where US stock valuations stand today against 150 years of history (Shiller data).

1. CAPE (price / 10-year average real earnings) month by month since 1881; today's value and its percentile.
2. Real total return (dividends reinvested, after inflation) over the NEXT 10 years, grouped by the CAPE at the start.
   Months overlap, so the number of independent episodes is small - shown as "episodes" (distinct decades).
3. Paths: the real total-return index around the big valuation peaks (1929, 1966, 2000, 2021), 100 = the peak month,
   from 5 years before to 10 years after - and the last 5 years up to today, 100 = today.
Context, not a signal: our own zone test (scripts/zone_backtest.py) found no edge in timing by valuation.
Writes results/then_now/bubbles.json; the site keeps a copy in docs/stats.json.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
LAKE = ROOT / "data" / "whale" / "lake"
OUT = ROOT / "results" / "then_now" / "bubbles.json"
PEAKS = {"1929": ("1929-01", "1929-12"), "1966": ("1965-06", "1966-12"), "2000": ("1999-06", "2000-06"), "2021": ("2021-06", "2022-01")}
BUCKETS = [(0, 10), (10, 15), (15, 20), (20, 25), (25, 30), (30, 99)]


def main() -> None:
    d = pd.read_parquet(LAKE / "shiller_monthly.parquet").sort_values("date").set_index("date")
    div = d.dividend.ffill()  # dividends lag a few months behind prices: carry the last known forward
    tr = ((d.price.shift(-1) + div / 12) / d.price).shift(1).fillna(1).cumprod()  # nominal total return index
    d["real_tr"] = tr / d.cpi * d.cpi.iloc[-1]
    c = d.cape.dropna()
    now = c.index[-1]
    res = {"asof": f"{now:%Y-%m}", "cape_now": round(float(c.iloc[-1]), 1),
           "pct_now": round(100 * float((c < c.iloc[-1]).mean()), 1), "mean": round(float(c.mean()), 1),
           "median": round(float(c.median()), 1)}
    # 1. history (monthly, rounded)
    res["cape"] = [[f"{t:%Y-%m}", round(float(v), 1)] for t, v in c.items()]
    peaks = []
    for k, (a, b) in PEAKS.items():
        s = c[a:b]
        peaks.append({"label": k, "date": f"{s.idxmax():%Y-%m}", "cape": round(float(s.max()), 1)})
    res["peaks"] = peaks
    recent = c[now - pd.DateOffset(years=2):]
    res["high"] = {"label": f"{recent.idxmax():%Y}", "date": f"{recent.idxmax():%Y-%m}", "cape": round(float(recent.max()), 1)}
    res["above30"] = round(100 * float((c["2017-12":] > 30).mean()))
    # 2. forward 10-year real returns by starting CAPE
    fwd = (d.real_tr.shift(-120) / d.real_tr) ** (1 / 10) - 1
    f = pd.DataFrame({"cape": d.cape, "r": fwd}).dropna()
    rows = []
    for lo, hi in BUCKETS:
        x = f[(f.cape >= lo) & (f.cape < hi)]
        if x.empty:
            continue
        rows.append({"lo": lo, "hi": hi, "months": len(x), "episodes": int(x.index.year.map(lambda y: y // 10).nunique()),
                     "median": round(100 * float(x.r.median()), 1), "p10": round(100 * float(x.r.quantile(.1)), 1),
                     "p90": round(100 * float(x.r.quantile(.9)), 1), "worst": round(100 * float(x.r.min()), 1),
                     "best": round(100 * float(x.r.max()), 1), "neg": round(100 * float((x.r < 0).mean()), 0)})
    res["buckets"] = rows
    res["corr"] = round(float(np.corrcoef(np.log(f.cape), f.r)[0, 1]), 2)
    res["fwd_last"] = f"{f.index[-1]:%Y-%m}"
    # 3. paths around peaks and the last 5 years
    paths = []
    for p in peaks:
        t0 = pd.Timestamp(p["date"])
        s = d.real_tr[t0 - pd.DateOffset(years=5): t0 + pd.DateOffset(years=10)]
        base = d.real_tr[t0]
        pts = [[round((t - t0).days / 365.25, 2), round(float(100 * v / base), 1)] for t, v in s.items()]
        after = d.real_tr[t0:t0 + pd.DateOffset(years=10)] / base
        dd = float(after.min()) - 1
        rec = after[after.index > after.idxmin()]
        back = rec[rec >= 1]
        years_back = round((back.index[0] - t0).days / 365.25, 1) if len(back) else None
        paths.append({**p, "pts": pts, "drawdown": round(100 * dd), "trough": f"{after.idxmin():%Y-%m}",
                      "back_years": years_back, "ten_y": round(100 * (float(after.iloc[-1]) ** (1 / 10) - 1), 1)
                      if len(after) >= 120 else None})
    s = d.real_tr[now - pd.DateOffset(years=5):now]
    paths.append({"label": "now", "date": f"{now:%Y-%m}", "cape": res["cape_now"],
                  "pts": [[round((t - now).days / 365.25, 2), round(float(100 * v / d.real_tr[now]), 1)] for t, v in s.items()]})
    res["paths"] = paths
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  CAPE {res['cape_now']} at {res['asof']} - higher than {res['pct_now']}% of months since 1881 (median {res['median']})")
    for p in peaks:
        print("  peak", p)
    for r in rows:
        print("  bucket", r)
    for p in paths[:-1]:
        print(f"  {p['label']}: drawdown {p['drawdown']}% (trough {p['trough']}), back in {p['back_years']}y, 10y real {p['ten_y']}%/y")
    print(f"  corr(log CAPE, next-10y real return) = {res['corr']}; last full 10y window starts {res['fwd_last']}")


if __name__ == "__main__":
    main()
