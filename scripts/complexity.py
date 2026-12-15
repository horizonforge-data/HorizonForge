"""Economic complexity: what countries know how to make - and did Harvard's growth projections come true?

Atlas of Economic Complexity (Harvard Growth Lab): the Economic Complexity Index (ECI, HS92 trade) measures how many
and how rare the products a country exports competitively are. Their claim: a country whose know-how is ahead of its
income will grow faster. Each year since 2004 they give a projection of GDP per person growth for the next 10 years.

1. Today: ranking (2024), biggest climbers and fallers since 2000, Switzerland and Ukraine.
2. Honest test: projection made for start year Y (2004..2015) vs what really happened in Y+1..Y+10
   (real GDP per person growth, World Bank). Compared with two simple rules that need no complexity at all:
     - catch-up: poorer countries grow faster (rank of -income per person in year Y),
     - momentum: the next 10 years look like the last 10.
   Rank correlation (Spearman) per start year; average over start years; country-block bootstrap for the 95% range.
   Also the mean absolute error of the projection in percentage points a year.
   Limit: projections for past years are recomputed with today's method on data known at the time - not the numbers
   published back then. So this is a test of the method, a bit flattering, not of the published forecasts.
Writes results/complexity/summary.json; the site keeps a copy in docs/stats.json.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
LAKE = ROOT / "data" / "whale" / "lake"
OUT = ROOT / "results" / "complexity" / "summary.json"
RNG = np.random.default_rng(7)
H = 10


def main() -> None:
    e = pd.read_parquet(LAKE / "complexity_eci.parquet")
    wb = pd.read_parquet(LAKE / "wb_indicators.parquet")
    g = wb[wb.indicator == "NY.GDP.MKTP.KD.ZG"].pivot(index="year", columns="iso3", values="value") / 100
    p = wb[wb.indicator == "SP.POP.GROW"].pivot(index="year", columns="iso3", values="value") / 100
    pc = wb[wb.indicator == "NY.GDP.PCAP.PP.CD"].pivot(index="year", columns="iso3", values="value")
    gpc = ((1 + g) / (1 + p) - 1).reindex(columns=g.columns.intersection(p.columns))
    idx = (1 + gpc).cumprod()  # real GDP per person index (NaN gaps break it -> require full windows below)

    def ann(c, y0, y1):  # annual real growth per person over (y0, y1]
        s = gpc[c].loc[y0 + 1:y1] if c in gpc else pd.Series(dtype=float)
        return float(np.prod(1 + s) ** (1 / len(s)) - 1) * 100 if len(s) == y1 - y0 and s.notna().all() else np.nan

    last_wb = int(gpc.dropna(how="all").index.max())
    rows = []
    for y in range(2004, 2016):
        if y + H > last_wb:
            break
        d = e[(e.year == y) & e.growth_proj.notna()].set_index("iso3")
        for c in d.index:
            act = ann(c, y, y + H)
            past = ann(c, y - H, y)
            inc = pc.at[y, c] if c in pc and y in pc.index else np.nan
            if np.isnan(act):
                continue
            rows.append({"y": y, "iso3": c, "proj": float(d.at[c, "growth_proj"]), "act": act, "past": past,
                         "inc": inc, "eci": float(d.at[c, "eci_hs92"]) if pd.notna(d.at[c, "eci_hs92"]) else np.nan})
    t = pd.DataFrame(rows)

    def scores(tt: pd.DataFrame) -> dict:
        out = {}
        for k, col, sign in [("projection", "proj", 1), ("catch_up", "inc", -1), ("momentum", "past", 1), ("eci", "eci", 1)]:
            rs = [(sign * x[col]).corr(x.act, method="spearman") for _, x in tt.groupby("y") if x[col].notna().sum() > 20]
            out[k] = float(np.mean(rs))
        return out

    base = scores(t)
    cs = t.iso3.unique()
    boot = []
    for _ in range(500):
        pick = RNG.choice(cs, len(cs))
        bt = pd.concat([t[t.iso3 == c] for c in pick])
        boot.append(scores(bt))
    ci = {k: [round(float(np.percentile([b[k] for b in boot], 2.5)), 2), round(float(np.percentile([b[k] for b in boot], 97.5)), 2)] for k in base}
    diff = [b["projection"] - b["catch_up"] for b in boot]
    per_year = [{"y": int(y), "n": len(x), "rho": round(float(x.proj.corr(x.act, method="spearman")), 2),
                 "mae": round(float((x.proj - x.act).abs().mean()), 1), "bias": round(float((x.proj - x.act).mean()), 1)}
                for y, x in t.groupby("y")]
    # the last full window, for the scatter
    ly = int(t.y.max())
    sc = t[t.y == ly]
    hits = sc.assign(err=sc.act - sc.proj)
    res = {"start_years": [int(t.y.min()), ly], "window": H, "n": int(len(t)), "countries": int(t.iso3.nunique()),
           "score": {k: round(v, 2) for k, v in base.items()}, "ci": ci,
           "proj_minus_catchup": [round(float(np.percentile(diff, 2.5)), 2), round(float(np.percentile(diff, 97.5)), 2)],
           "per_year": per_year,
           "mae": round(float((t.proj - t.act).abs().mean()), 1), "bias": round(float((t.proj - t.act).mean()), 1),
           "scatter": {"y": ly, "pts": [[r.iso3, round(r.proj, 2), round(r.act, 2)] for r in sc.itertuples()],
                       "beat": [[r.iso3, round(r.proj, 1), round(r.act, 1)] for r in hits.nlargest(5, "err").itertuples()],
                       "miss": [[r.iso3, round(r.proj, 1), round(r.act, 1)] for r in hits.nsmallest(5, "err").itertuples()]}}
    # today
    ey = int(e.year.max())
    now = e[e.year == ey].dropna(subset=["eci_hs92"]).sort_values("eci_hs92", ascending=False)
    old = e[e.year == 2000].set_index("iso3").eci_rank_hs92
    now = now.assign(rank=now.eci_rank_hs92.astype(int), rank0=now.iso3.map(old))
    now = now.assign(move=now.rank0 - now["rank"])
    res["now"] = {"year": ey, "n": int(len(now)),
                  "top": [[r.iso3, r.rank, round(r.eci_hs92, 2)] for r in now.head(12).itertuples()],
                  "bottom": [[r.iso3, r.rank, round(r.eci_hs92, 2)] for r in now.tail(5).itertuples()],
                  "climb": [[r.iso3, int(r.rank0), r.rank] for r in now.dropna(subset=["move"]).nlargest(6, "move").itertuples()],
                  "fall": [[r.iso3, int(r.rank0), r.rank] for r in now.dropna(subset=["move"]).nsmallest(6, "move").itertuples()],
                  "proj": [[r.iso3, round(r.growth_proj, 1)] for r in now.dropna(subset=["growth_proj"]).nlargest(6, "growth_proj").itertuples()],
                  "proj_low": [[r.iso3, round(r.growth_proj, 1)] for r in now.dropna(subset=["growth_proj"]).nsmallest(5, "growth_proj").itertuples()],
                  "home": {c: {"rank": int(x.eci_rank_hs92), "eci": round(float(x.eci_hs92), 2), "proj": None if pd.isna(x.growth_proj) else round(float(x.growth_proj), 1),
                               "rank2000": None if pd.isna(old.get(c)) else int(old.get(c)),
                               "series": [[int(a), int(b)] for a, b in e[e.iso3 == c].dropna(subset=["eci_rank_hs92"])[["year", "eci_rank_hs92"]].values]}
                           for c, x in now.set_index("iso3").loc[["CHE", "UKR", "USA", "CHN", "DEU", "RUS"]].iterrows()}}
    # income vs complexity today (who is "ahead of its income")
    inc = pc.loc[min(ey, int(pc.dropna(how='all').index.max()))]
    z = now.set_index("iso3").join(inc.rename("inc")).dropna(subset=["inc"])
    fit = np.polyfit(z.eci_hs92, np.log(z.inc), 1)
    z = z.assign(gap=np.log(z.inc) - np.polyval(fit, z.eci_hs92))
    res["ahead"] = [[c, round(float(v), 2)] for c, v in z.gap.nsmallest(8).items()]  # know-how ahead of income
    res["behind"] = [[c, round(float(v), 2)] for c, v in z.gap.nlargest(8).items()]  # income ahead of know-how (often oil)
    res["income_fit"] = {"slope": round(float(fit[0]), 2), "r": round(float(np.corrcoef(z.eci_hs92, np.log(z.inc))[0, 1]), 2), "n": int(len(z))}
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    from country_pages import EN, RU  # noqa: E402
    wbn = pd.read_parquet(LAKE / "wb_countries.parquet").set_index("iso3").name
    used = set(json.dumps(res).replace('"', " ").split()) & set(e.iso3)
    res["names"] = {c: [EN.get(c) or wbn.get(c, c), RU.get(c) or EN.get(c) or wbn.get(c, c)] for c in sorted(used)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  test {res['start_years']} -> +{H}y, {res['n']} country-windows, {res['countries']} countries")
    print(f"  spearman: {res['score']}  ci {res['ci']}  proj-catchup {res['proj_minus_catchup']}")
    print(f"  mae {res['mae']} pp/y, bias {res['bias']}; per year {[(r['y'], r['rho'], r['mae'], r['bias']) for r in per_year]}")
    print(f"  last window {ly}: beat {res['scatter']['beat']} miss {res['scatter']['miss']}")
    print(f"  now {ey}: top {res['now']['top'][:6]}; climb {res['now']['climb']}; fall {res['now']['fall']}")
    print(f"  proj high {res['now']['proj']}, low {res['now']['proj_low']}")
    print(f"  home {[(k, v['rank'], v['rank2000'], v['proj']) for k, v in res['now']['home'].items()]}")
    print(f"  income~eci r={res['income_fit']}; ahead {res['ahead']}; behind {res['behind']}")


if __name__ == "__main__":
    main()
