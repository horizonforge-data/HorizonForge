"""Societies over 10,000 years (Seshat Equinox-2020): how long states last, how often they fall, and what comes first.

1. Lifespan: how many years a polity lasts (Seshat's own start/end dates).
2. Falls: a century in which an area's polity population drops to half or less (log10 Pop falls by >= 0.3)
   compared with the century before - collapse, conquest or fragmentation.
3. Lead/lag, the same idea as scripts/dynamics.py but on 300-year steps:
   A  scale growth over the next 300 years  ~ X now + scale now + scale growth over the last 300 years
   B  growth of X over the next 300 years  ~ scale now + X now + growth of X over the last 300 years
   Scale = log10 polity population. Time-period (millennium) fixed effects, everything standardised,
   95% range from 500 resamples of whole areas.
Seshat values here are the imputed set (ImpSCDat): gaps are filled from neighbours, so treat results as indicative.
Writes results/societies/summary.json; the site keeps a copy in docs/stats.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
LAKE = ROOT / "data" / "whale" / "lake"
OUT = ROOT / "results" / "societies" / "summary.json"
STEP = 300
TESTS = ["Hier", "Gov", "Infra", "Info", "Money", "Agri", "MilTech"]


def load() -> tuple[pd.DataFrame, pd.DataFrame]:
    s = pd.read_parquet(LAKE / "seshat_series.parquet")
    p = pd.read_parquet(LAKE / "seshat_polities.parquet")
    w = s.pivot_table(index=["nga", "time"], columns="var", values="value", aggfunc="mean").reset_index()
    pol = s.drop_duplicates(["nga", "time"]).set_index(["nga", "time"]).pol_id
    w["pol_id"] = [pol.get((a, t)) for a, t in zip(w.nga, w.time)]
    return w.sort_values(["nga", "time"]), p


def lifespans(p: pd.DataFrame) -> dict:
    p = p.assign(dur=p.end - p.start + 1)
    states = p[p.complexity.isin(["Medium", "High", "Late"])] if "complexity" in p else p
    big = p[p.pol_id.isin(STATES)] if STATES else states
    return {"all": {"n": len(p), "median": float(p.dur.median()), "q1": float(p.dur.quantile(.25)), "q3": float(p.dur.quantile(.75))},
            "states": {"n": len(big), "median": float(big.dur.median()), "q1": float(big.dur.quantile(.25)),
                       "q3": float(big.dur.quantile(.75))}}


STATES: set = set()


def falls(w: pd.DataFrame, p: pd.DataFrame) -> dict:
    names = p.set_index("pol_id").name
    rows = []
    for nga, g in w.groupby("nga"):
        g = g.dropna(subset=["Pop"]).sort_values("time")
        d = g.Pop.diff()
        prev = g.shift(1)
        for i in np.where((d <= -0.3) & (g.Pop.shift(1) >= 5))[0]:  # a state of 100,000+ lost half its people
            r, q = g.iloc[i], prev.iloc[i]
            rows.append({"nga": nga, "time": int(r.time), "drop": round(float(-d.iloc[i]), 2),
                         "from": names.get(q.pol_id, q.pol_id), "to": names.get(r.pol_id, r.pol_id)})
    f = pd.DataFrame(rows)
    big = w[w.Pop >= 5]  # areas x centuries with a polity of 100,000+ people
    return {"n": len(f), "areas": int(f.nga.nunique()) if len(f) else 0, "big_centuries": len(big),
            "big_areas": int(big.nga.nunique()),
            "per_1000y": round(len(f) / (len(big) / 10), 2) if len(big) else None,
            "list": f.sort_values("drop", ascending=False).head(12).to_dict("records")}


def panel(w: pd.DataFrame, x: str) -> pd.DataFrame:
    rows = []
    for nga, g in w.groupby("nga"):
        g = g.set_index("time")
        for t in g.index:
            if t - STEP not in g.index or t + STEP not in g.index:
                continue
            a, b, c = g.loc[t - STEP], g.loc[t], g.loc[t + STEP]
            rows.append({"nga": nga, "time": t, "s_now": b.Pop, "x_now": b[x], "ds_next": c.Pop - b.Pop, "ds_past": b.Pop - a.Pop,
                         "dx_next": c[x] - b[x], "dx_past": b[x] - a[x]})
    d = pd.DataFrame(rows).dropna()
    d["era"] = (d.time // 1000).astype(int)
    return d


def ols(d: pd.DataFrame, y: str, xs: list[str]) -> float:
    z = d[[y] + xs].copy()
    z = z - z.groupby(d.era).transform("mean")
    sd = z.std().replace(0, np.nan)
    z = (z / sd).dropna(axis=1)
    if y not in z or xs[0] not in z:
        return np.nan
    cols = [c for c in xs if c in z]
    beta, *_ = np.linalg.lstsq(z[cols].values, z[y].values, rcond=None)
    return float(beta[0])


def test(d: pd.DataFrame, y: str, xs: list[str], reps: int = 500) -> dict:
    b = ols(d, y, xs)
    rng = np.random.default_rng(7)
    areas = d.nga.unique()
    by = {a: d[d.nga == a] for a in areas}
    boot = []
    for _ in range(reps):
        s = pd.concat([by[a] for a in rng.choice(areas, len(areas))], ignore_index=True)
        boot.append(ols(s, y, xs))
    lo, hi = np.nanpercentile(boot, [2.5, 97.5])
    return {"beta": round(b, 3), "lo": round(float(lo), 3), "hi": round(float(hi), 3), "sig": bool(lo > 0 or hi < 0)}


def heat(w: pd.DataFrame, p: pd.DataFrame) -> dict:
    """Runs of equal SPC per area (the imputed data is constant within a polity) - compact for the site."""
    meta = p.drop_duplicates("nga").set_index("nga")
    names = p.set_index("pol_id").name
    areas = []
    for nga, g in w.dropna(subset=["SPC"]).groupby("nga"):
        g = g[(g.time >= -10000)].sort_values("time")
        runs = []
        for _, r in g.iterrows():
            v = round(float(r.SPC), 1)
            if runs and runs[-1][2] == v and runs[-1][3] == r.pol_id and runs[-1][1] == r.time - 100:
                runs[-1][1] = int(r.time)
            else:
                runs.append([int(r.time), int(r.time), v, r.pol_id])
        first = next((t for t, _, v, _ in runs if v >= 5), None)
        areas.append({"nga": nga, "region": meta.loc[nga, "region"], "sub": meta.loc[nga, "subregion"], "first5": first,
                      "runs": [[a, b, v, names.get(pid, pid)] for a, b, v, pid in runs]})
    return {"areas": areas}


def main() -> None:
    w, p = load()
    STATES.update(w[w.Pop >= 5].pol_id.dropna().unique())  # polities that reached 100,000+ people
    res = {"lifespan": lifespans(p), "falls": falls(w, p), "heat": heat(w, p), "tests": [], "step": STEP}
    for x in TESTS:
        d = panel(w, x)
        if len(d) < 50:
            continue
        a = test(d, "ds_next", ["x_now", "s_now", "ds_past"])
        b = test(d, "dx_next", ["s_now", "x_now", "dx_past"])
        res["tests"].append({"x": x, "x_leads": a, "scale_leads": b, "obs": len(d), "areas": int(d.nga.nunique())})
        print(f"  {x:8s} X->scale {a['beta']:+.2f}{'*' if a['sig'] else ' '}  scale->X {b['beta']:+.2f}{'*' if b['sig'] else ' '}  n={len(d)}")
    l, f = res["lifespan"], res["falls"]
    print(f"  lifespan: all median {l['all']['median']:.0f}y (n={l['all']['n']}), states median {l['states']['median']:.0f}y (n={l['states']['n']})")
    print(f"  falls: {f['n']} halvings in {f['areas']} areas; {f['per_1000y']} per 1000 years of a big polity")
    for r in f["list"][:8]:
        print("   ", r)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"  -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
