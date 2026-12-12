"""Moods: do feelings lead the economy and markets, or follow them?

1. Consumer sentiment (University of Michigan; quarterly 1952-77, monthly since 1978) and economic policy uncertainty
   (EPU: share of US newspaper articles about economic uncertainty, monthly since 1985): today vs history.
2. Lead or follow, monthly since 1978, 12-month horizons, standardised regression with a block bootstrap
   (24-month blocks, because 12-month windows overlap):
   A  sentiment change over the next 12 months ~ stock return of the last 12 months + sentiment change of the last 12
   B  stock return over the next 12 months     ~ sentiment change of the last 12 months + stock return of the last 12
   C  industrial production growth, next 12 m   ~ sentiment change of the last 12 months + IP growth of the last 12
   Also: next 12-month real stock return by sentiment level (fifths) - "buy when people are gloomy"?
3. News tone (GDELT, daily since 2017) by week vs S&P 500: does a gloomier week come before a falling market, or after?
Writes results/moods/summary.json; the site keeps a copy in docs/stats.json.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
LAKE = ROOT / "data" / "whale" / "lake"
OUT = ROOT / "results" / "moods" / "summary.json"
RNG = np.random.default_rng(7)


def ols(d: pd.DataFrame, y: str, xs: list[str]) -> float:
    z = (d - d.mean()) / d.std()
    beta, *_ = np.linalg.lstsq(z[xs].values, z[y].values, rcond=None)
    return float(beta[0])


def block_test(d: pd.DataFrame, y: str, xs: list[str], block: int, reps: int = 1000) -> dict:
    d = d[[y] + xs].dropna()
    b = ols(d, y, xs)
    n = len(d)
    starts = np.arange(0, n - block + 1)
    boot = []
    for _ in range(reps):
        idx = np.concatenate([np.arange(s, s + block) for s in RNG.choice(starts, n // block + 1)])[:n]
        boot.append(ols(d.iloc[idx], y, xs))
    lo, hi = np.percentile(boot, [2.5, 97.5])
    return {"beta": round(b, 2), "lo": round(float(lo), 2), "hi": round(float(hi), 2), "sig": bool(lo > 0 or hi < 0), "n": n}


def main() -> None:
    f = pd.read_parquet(LAKE / "macro_fred.parquet")
    ser = lambda k: f[f.series == k].set_index("date").value.sort_index()
    sent, epu, ip = ser("UMCSENT"), ser("USEPUINDXM"), ser("INDPRO").resample("MS").last()
    s = pd.read_parquet(LAKE / "shiller_monthly.parquet").sort_values("date").set_index("date")
    div = s.dividend.ffill()
    tr = ((s.price + div / 12) / s.price.shift(1)).fillna(1).cumprod() / s.cpi  # real total return index
    res = {}
    for k, x in [("sent", sent), ("epu", epu)]:
        res[k] = {"now": round(float(x.iloc[-1]), 1), "asof": f"{x.index[-1]:%Y-%m}", "pct": round(100 * float((x < x.iloc[-1]).mean())),
                  "median": round(float(x.median()), 1), "min": round(float(x.min()), 1), "min_date": f"{x.idxmin():%Y-%m}",
                  "max": round(float(x.max()), 1), "max_date": f"{x.idxmax():%Y-%m}",
                  "series": [[f"{t:%Y-%m}", round(float(v), 1)] for t, v in x.items()]}
    # lows of sentiment / highs of uncertainty (separate episodes, 24 months apart)
    for k, x, asc in [("sent", sent["1978":], True), ("epu", epu, False)]:
        picks = []
        for t, v in x.sort_values(ascending=asc).items():
            if all(abs((t - pd.Timestamp(p[0] + "-01")).days) > 730 for p in picks):
                picks.append([f"{t:%Y-%m}", round(float(v), 1)])
            if len(picks) == 5:
                break
        res[k]["extremes"] = picks
    # 2. lead or follow (monthly since 1978)
    m = pd.DataFrame({"sent": sent, "tr": tr, "ip": ip}).loc["1978":].dropna()
    m["ret_past"] = np.log(m.tr / m.tr.shift(12))
    m["ret_next"] = np.log(m.tr.shift(-12) / m.tr)
    m["s_past"] = m.sent - m.sent.shift(12)
    m["s_next"] = m.sent.shift(-12) - m.sent
    m["ip_past"] = np.log(m.ip / m.ip.shift(12))
    m["ip_next"] = np.log(m.ip.shift(-12) / m.ip)
    res["tests"] = {"stocks_lead": block_test(m, "s_next", ["ret_past", "s_past"], 24),
                    "sent_leads_stocks": block_test(m, "ret_next", ["s_past", "ret_past"], 24),
                    "sent_leads_economy": block_test(m, "ip_next", ["s_past", "ip_past"], 24),
                    "economy_leads_sent": block_test(m, "s_next", ["ip_past", "s_past"], 24)}
    q = m.dropna(subset=["ret_next"])
    q = q.assign(fifth=pd.qcut(q.sent, 5, labels=False))
    rows = []
    for k, g in q.groupby("fifth"):
        r = np.exp(g.ret_next) - 1
        rows.append({"lo": round(float(g.sent.min()), 1), "hi": round(float(g.sent.max()), 1), "months": len(g),
                     "median": round(100 * float(r.median()), 1), "neg": round(100 * float((r < 0).mean())),
                     "episodes": int(g.index.year.map(lambda y: y // 5).nunique())})
    res["fifths"] = rows
    res["fifths_to"] = f"{q.index[-1]:%Y-%m}"
    # 3. GDELT weekly vs S&P 500
    gd = pd.read_parquet(LAKE / "gdelt_daily.parquet").pivot(index="date", columns="key", values="value")
    mk = pd.read_parquet(LAKE / "market_daily.parquet")
    spx = mk[mk.symbol == "^GSPC"].set_index("date").close.sort_index()
    spx.index = pd.to_datetime(spx.index).tz_localize(None) if getattr(spx.index, "tz", None) else pd.to_datetime(spx.index)
    wk = pd.DataFrame({"tone": gd.economy_tone.resample("W-FRI").mean(), "rec": gd.recession_vol.resample("W-FRI").mean(),
                       "spx": spx.resample("W-FRI").last()}).dropna()
    wk["ret"] = np.log(wk.spx / wk.spx.shift(1))
    wk["dtone"] = wk.tone.diff()
    wk["ret_next"], wk["dtone_next"] = wk.ret.shift(-1), wk.dtone.shift(-1)
    res["gdelt"] = {"from": f"{wk.index[0]:%Y-%m-%d}", "to": f"{wk.index[-1]:%Y-%m-%d}", "weeks": len(wk),
                    "same_week": round(float(wk[["ret", "dtone"]].corr().iloc[0, 1]), 2),
                    "market_leads": block_test(wk, "dtone_next", ["ret", "dtone"], 8),
                    "tone_leads": block_test(wk, "ret_next", ["dtone", "ret"], 8),
                    "tone": [[f"{t:%Y-%m-%d}", round(float(v), 2)] for t, v in wk.tone.items()],
                    "rec": [[f"{t:%Y-%m-%d}", round(float(v), 3)] for t, v in wk.rec.items()],
                    "inf": [[f"{t:%Y-%m-%d}", round(float(v), 3)] for t, v in gd.inflation_vol.resample("W-FRI").mean().dropna().items()],
                    "tone_now": round(float(wk.tone.iloc[-4:].mean()), 2), "tone_median": round(float(wk.tone.median()), 2),
                    "tone_pct": round(100 * float((wk.tone < wk.tone.iloc[-4:].mean()).mean())),
                    "tone_low": f"{wk.tone.idxmin():%Y-%m-%d}", "rec_peak": f"{wk.rec.idxmax():%Y-%m-%d}"}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for k in ["sent", "epu"]:
        print(f"  {k}: now {res[k]['now']} ({res[k]['asof']}), pct {res[k]['pct']}, median {res[k]['median']}, "
              f"min {res[k]['min']} {res[k]['min_date']}, max {res[k]['max']} {res[k]['max_date']}; extremes {res[k]['extremes']}")
    for k, v in res["tests"].items():
        print(f"  {k:20s} {v}")
    for r in rows:
        print("  fifth", r)
    g = res["gdelt"]
    print(f"  gdelt {g['from']}..{g['to']} weeks {g['weeks']}: same-week corr {g['same_week']}; market->tone {g['market_leads']}; "
          f"tone->market {g['tone_leads']}; tone now {g['tone_now']} (median {g['tone_median']}, pct {g['tone_pct']}), "
          f"low {g['tone_low']}, recession peak {g['rec_peak']}")


if __name__ == "__main__":
    main()
