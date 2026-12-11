"""Chronicle from Wikidata: thousands of dated events, counted by century and by decade.

1. Events per century by kind, 3000 BCE - today (how much the world's encyclopedias record).
2. Per decade since 1700: wars, revolutions, financial crises, epidemics and famines, states ending.
3. How long historical states lasted, by Wikidata's own start and end dates - a cross-check of Seshat.
4. The most-described events of each kind (by the number of Wikipedia editions).
Counts measure what is RECORDED, not what happened: recent centuries and Europe are far better covered.
Writes results/chronicle/wikidata.json; the site keeps a copy in docs/stats.json.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
LAKE = ROOT / "data" / "whale" / "lake"
OUT = ROOT / "results" / "chronicle" / "wikidata.json"
KINDS = ["war", "revolution", "state_founded", "state_ended", "epidemic", "famine", "earthquake", "eruption",
         "financial_crisis", "invention"]
DECADE_KINDS = ["war", "revolution", "financial_crisis", "state_ended", "epidemic_famine"]


def main() -> None:
    d = pd.read_parquet(LAKE / "wikidata_events.parquet")
    res = {"n": len(d), "kinds": {}}
    # 1. per century, -3000 .. 2000 (bucket start years)
    cents = list(range(-3000, 2001, 100))
    for k in KINDS:
        g = d[d.kind == k]
        c = (g.year // 100 * 100).value_counts()
        res["kinds"][k] = {"n": len(g), "cent": [int(c.get(b, 0)) for b in cents],
                           "top": g.sort_values("sitelinks", ascending=False).head(4)[["year", "en", "ru", "sitelinks"]]
                           .to_dict("records")}
    res["cents"] = cents
    res["since1800"] = round(100 * float((d.year >= 1800).mean()))
    res["before0"] = int((d.year < 0).sum())
    # 2. per decade since 1700
    dd = d.assign(kind=d.kind.replace({"epidemic": "epidemic_famine", "famine": "epidemic_famine"}))
    dec = list(range(1700, 2021, 10))
    res["decades"] = dec
    res["dec"] = {}
    for k in DECADE_KINDS:
        c = (dd[dd.kind == k].year // 10 * 10).value_counts()
        res["dec"][k] = [int(c.get(y, 0)) for y in dec]
    # 3. state lifespans: same item with both an inception and a dissolution date
    f = d[d.kind == "state_founded"].set_index("qid").year
    e = d[d.kind == "state_ended"].set_index("qid").year
    life = (e - f).dropna()
    life = life[(life > 0) & (life < 5000)]
    res["life"] = {"n": int(len(life)), "median": int(life.median()), "q1": int(life.quantile(.25)), "q3": int(life.quantile(.75)),
                   "over500": int((life > 500).sum())}
    old = life[f.reindex(life.index) < 1500]
    res["life_pre1500"] = {"n": int(len(old)), "median": int(old.median())}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  {res['n']} events; {res['since1800']}% since 1800; {res['before0']} BCE")
    print(f"  state lifespan: {res['life']}; founded before 1500: {res['life_pre1500']}")
    for k in DECADE_KINDS:
        s = pd.Series(res["dec"][k], index=dec)
        print(f"  {k:16s} top decades: {', '.join(f'{y}s:{v}' for y, v in s.nlargest(4).items())}")


if __name__ == "__main__":
    main()
