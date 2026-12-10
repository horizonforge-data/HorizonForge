"""Then & Now #2 - inflation: the 1970s and the 2020s (Shiller monthly data since 1871).

1. US consumer-price inflation, year over year, month by month since 1872.
2. Waves side by side, x = years since the first peak: after WWII (1947), the 1970s (first peak 1969-70) and today (2022).
   The post-war wave faded after a second, smaller bump (Korea, 1951); the 1970s wave came back twice, each time higher.
3. What different inflation levels did to savers: real return a year of stocks (S&P 500, dividends reinvested) and of
   10-year Treasury bonds, grouped by the inflation rate of the same year (calendar years, 1872 onwards).
   Bond return is rebuilt from the yield (GS10): a 10-year par bond bought each month and sold a month later.
4. Real 10-year yield (GS10 minus inflation over the past year) - what lenders were paid after inflation.
Context, not a forecast. Writes results/then_now/inflation.json; the site keeps a copy in docs/stats.json.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
LAKE = ROOT / "data" / "whale" / "lake"
OUT = ROOT / "results" / "then_now" / "inflation.json"
WAVES = {"1947": ("1946", "1948"), "1970": ("1969", "1970"), "2022": ("2021", "2023")}  # windows holding the first peak
BUCKETS = [(-99, 0, "deflation"), (0, 3, "0-3%"), (3, 6, "3-6%"), (6, 99, "6%+")]


def bond_price(y: float, c: float, n: int = 120) -> float:
    """Price of a bond paying monthly coupon c/12 for n months, at annual yield y (decimals); par = 1."""
    r = y / 12
    return c / 12 * (1 - (1 + r) ** -n) / r + (1 + r) ** -n if r else c / 12 * n + 1


def main() -> None:
    d = pd.read_parquet(LAKE / "shiller_monthly.parquet").sort_values("date").set_index("date")
    infl = (d.cpi / d.cpi.shift(12) - 1) * 100
    # monthly total returns, nominal
    div = d.dividend.ffill()
    stock = (d.price + div / 12) / d.price.shift(1) - 1
    y = d.gs10 / 100
    bond = pd.Series([np.nan] + [bond_price(y.iloc[i], y.iloc[i - 1], 119) + y.iloc[i - 1] / 12 - 1 for i in range(1, len(y))], index=d.index)
    cpi_m = d.cpi / d.cpi.shift(1) - 1
    real = pd.DataFrame({"stock": (1 + stock) / (1 + cpi_m) - 1, "bond": (1 + bond) / (1 + cpi_m) - 1}).dropna()
    c = infl.dropna()
    now = c.index[-1]
    res = {"asof": f"{now:%Y-%m}", "infl_now": round(float(c.iloc[-1]), 1), "median": round(float(c.median()), 1)}
    res["infl"] = [[f"{t:%Y-%m}", round(float(v), 1)] for t, v in c.items()]
    # peaks of the two waves
    res["peak70"] = {"date": f"{c['1965':'1985'].idxmax():%Y-%m}", "v": round(float(c['1965':'1985'].max()), 1)}
    res["peak20"] = {"date": f"{c['2020':].idxmax():%Y-%m}", "v": round(float(c['2020':].max()), 1)}
    # 2. waves aligned
    waves = []
    for k, (a, b) in WAVES.items():
        t0 = c[a:b].idxmax()
        s = c[t0 - pd.DateOffset(years=3):t0 + pd.DateOffset(years=12)]
        later = c[t0 + pd.DateOffset(years=1):t0 + pd.DateOffset(years=4)]
        lo = later.idxmin()
        after = c[lo:t0 + pd.DateOffset(years=12)]
        waves.append({"label": k, "peak": f"{t0:%Y-%m}", "v": round(float(c[t0]), 1), "low": f"{lo:%Y-%m}", "low_v": round(float(c[lo]), 1),
                      "next": f"{after.idxmax():%Y-%m}", "next_v": round(float(after.max()), 1),
                      "pts": [[round((t - t0).days / 365.25, 2), round(float(v), 1)] for t, v in s.items()]})
    res["waves"] = waves
    # years above 5% in each wave
    res["above5_70"] = round(float((c["1965":"1985"] > 5).sum() / 12), 1)
    res["above5_20"] = round(float((c["2020":] > 5).sum() / 12), 1)
    res["below3_since"] = None
    tail = c["2022":]
    above = tail[tail >= 3]
    res["last_above3"] = f"{above.index[-1]:%Y-%m}" if len(above) else None
    # 3. calendar-year real returns by inflation of that year
    yr = real.groupby(real.index.year).apply(lambda g: (1 + g).prod() - 1)
    yr = yr[real.groupby(real.index.year).size() == 12]
    yi = (d.cpi.resample("YE").last().pct_change() * 100)
    yi.index = yi.index.year
    t = pd.DataFrame({"stock": yr.stock * 100, "bond": yr.bond * 100, "infl": yi}).dropna()
    rows = []
    for lo, hi, name in BUCKETS:
        x = t[(t.infl >= lo) & (t.infl < hi)]
        rows.append({"name": name, "lo": lo, "hi": hi, "years": len(x),
                     "stock": round(float(x.stock.median()), 1), "bond": round(float(x.bond.median()), 1),
                     "stock_neg": round(100 * float((x.stock < 0).mean())), "bond_neg": round(100 * float((x.bond < 0).mean())),
                     "examples": ", ".join(str(v) for v in x.infl.sort_values(ascending=lo < 0).index[:4])})
    res["buckets"] = rows
    res["years_from"], res["years_to"] = int(t.index.min()), int(t.index.max())
    # whole decades: what a saver got
    dec = []
    for a, b in [("1966", "1981"), ("2020", None)]:
        r = real[a:b] if b else real[a:]
        n = len(r) / 12
        dec.append({"from": a, "to": b or f"{now:%Y-%m}", "years": round(n, 1),
                    "stock": round(100 * (float((1 + r.stock).prod()) ** (1 / n) - 1), 1),
                    "bond": round(100 * (float((1 + r.bond).prod()) ** (1 / n) - 1), 1),
                    "cash_cpi": round(100 * (float(d.cpi[r.index[-1]] / d.cpi[r.index[0] - pd.DateOffset(months=1)]) ** (1 / n) - 1), 1)})
    res["periods"] = dec
    # 4. real 10-year yield
    ry = (d.gs10 - infl).dropna()
    res["ry_now"] = round(float(ry.iloc[-1]), 1)
    res["ry_min70"] = {"date": f"{ry['1965':'1985'].idxmin():%Y-%m}", "v": round(float(ry['1965':'1985'].min()), 1)}
    res["ry_min20"] = {"date": f"{ry['2020':].idxmin():%Y-%m}", "v": round(float(ry['2020':].min()), 1)}
    res["gs10"] = [[f"{t:%Y-%m}", round(float(v), 2)] for t, v in d.gs10.dropna().items()]
    res["gs10_now"] = round(float(d.gs10.iloc[-1]), 2)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  inflation {res['infl_now']}% at {res['asof']} (median since 1872 {res['median']}%)")
    print(f"  peaks: 1970s {res['peak70']}, 2020s {res['peak20']}; years above 5%: {res['above5_70']} vs {res['above5_20']}; last >=3%: {res['last_above3']}")
    for w in waves:
        print("  wave", {k: v for k, v in w.items() if k != "pts"})
    for r in rows:
        print("  bucket", r)
    for p in dec:
        print("  period", p)
    print(f"  real 10y yield now {res['ry_now']} (GS10 {res['gs10_now']}); lows {res['ry_min70']} {res['ry_min20']}")


if __name__ == "__main__":
    main()
