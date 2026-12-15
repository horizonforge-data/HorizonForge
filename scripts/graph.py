"""Graph of links: countries - industries - companies.

Nodes:
  country  - the 25 biggest exporters + Switzerland, Ukraine + home countries of the companies (UN Comtrade);
  industry - the 27 industries of OECD TiVA (value added anywhere in the chain);
  company  - the companies the whale follows: SEC EDGAR (US-listed, incl. European and Swiss 20-F filers) and large
             European companies from their ESEF annual reports (europe.esef; industry set by hand in the curated list).
Edges:
  trade    - country -> country, its 3 biggest buyers (exports, Comtrade 2023);
  chain    - country -> country, the 2 biggest foreign sources of value inside its exports (TiVA);
  makes    - country -> industry, the 3 industries that create most of the value inside its exports (TiVA);
  in       - company -> industry, by its SEC industry code (SIC mapped to TiVA by hand, see SIC_TO_TIVA);
  home     - company -> country of its business address (SEC; filled by hand where SEC leaves it empty).
Findings over the WHOLE trade network (all reporters, not only the drawn nodes):
  - whose biggest buyer is whom (count of countries with China / US / ... as the No.1 destination);
  - how concentrated exports are (share of the biggest buyer, median over countries).
Company size = last annual revenue in US dollars (FRED yearly exchange rates: CAD, MXN, EUR, TWD, GBP, SEK, DKK, NOK, CHF).
Writes results/graph/graph.json and docs/graph/data.json (the static page docs/graph.html loads it).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_site import ACT_NAMES  # noqa: E402

LAKE = ROOT / "data" / "whale" / "lake"
OUT = ROOT / "results" / "graph" / "graph.json"
DOCS = ROOT / "docs" / "graph" / "data.json"
RU = json.loads((ROOT / "scripts" / "assets" / "country_ru.json").read_text(encoding="utf-8"))
EN_FIX = {"TWN": "Taiwan", "KOR": "South Korea", "RUS": "Russia", "TUR": "Türkiye", "VNM": "Viet Nam", "CZE": "Czechia",
          "HKG": "Hong Kong", "IRN": "Iran", "CYM": "Cayman Islands", "ARE": "UAE", "COD": "DR Congo", "MSR": "Montserrat", "GBR": "United Kingdom", "USA": "United States"}
RU_FIX = {"KOR": "Южная Корея", "COD": "ДР Конго", "MSR": "Монтсеррат", "TWN": "Тайвань", "ARE": "ОАЭ", "CYM": "Каймановы острова", "GBR": "Великобритания"}
US_STATES = set("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK "
                "OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC PR".split())
EDGAR_CODES = {"X0": "GBR", "P7": "NLD", "V8": "CHE", "L2": "IRL", "C3": "CHN", "M5": "JPN", "2M": "DEU", "I0": "FRA",
               "L6": "ITA", "L3": "ISR", "G7": "DNK", "Q8": "NOR", "V7": "SWE", "H9": "FIN", "U3": "ESP", "C9": "BEL", "F4": "TWN", "K3": "HKG", "M3": "KOR", "N4": "MEX", "D0": "BMU", "E9": "CYM"}
HOME_FIX = {"AMX": "MEX", "BCE": "CAN", "BLDP": "CAN", "CWCO": "CYM", "MDT": "IRL", "SEDG": "ISR", "TSM": "TWN",
            # SEC address empty or a US office of a European group -> home country of the head office
            "UBS": "CHE", "ALC": "CHE", "LOGI": "CHE", "GRMN": "CHE", "TEL": "IRL", "DB": "DEU", "SHEL": "GBR", "UL": "GBR",
            "AZN": "GBR", "GSK": "GBR", "BTI": "GBR", "VOD": "GBR", "HSBC": "GBR", "E": "ITA", "SPOT": "SWE", "PHG": "NLD",
            "BUD": "BEL", "NXPI": "NLD", "ARGX": "NLD"}
ISO2 = {"FR": "FRA", "NL": "NLD", "ES": "ESP", "IT": "ITA", "BE": "BEL", "SE": "SWE", "DK": "DNK", "FI": "FIN", "NO": "NOR",
        "AT": "AUT", "PT": "PRT", "GB": "GBR", "IE": "IRL", "LU": "LUX", "GR": "GRC"}
EUROPE = set(ISO2.values()) | {"CHE", "DEU", "IRL", "POL", "CZE"}
FX = {"CAD": ("AEXCAUS", False), "MXN": ("AEXMXUS", False), "EUR": ("AEXUSEU", True), "TWD": ("AEXTAUS", False),
      "GBP": ("AEXUSUK", True), "SEK": ("AEXSDUS", False), "DKK": ("AEXDNUS", False), "NOK": ("AEXNOUS", False), "CHF": ("AEXSZUS", False)}


def sic_to_tiva(sic: str | None) -> str | None:
    """SEC SIC code -> OECD TiVA industry (ISIC rev.4 groups)."""
    if not sic:
        return None
    s = int(sic)
    m = s // 100
    if m <= 9: return "A"
    if m == 10 or m == 14: return "B07_08"
    if s == 1389: return "B09"
    if m in (12, 13): return "B05_06"
    if 15 <= m <= 17: return "F"
    if m in (20, 21): return "C10T12"
    if m in (22, 23, 31): return "C13T15"
    if 24 <= m <= 27: return "C16T18"
    if m == 28: return "C20_21"
    if m == 29: return "C19"
    if m == 30: return "C22"
    if m == 32: return "C23"
    if m in (33, 34): return "C24_25"
    if m == 35: return "C26_27" if 3570 <= s <= 3579 else "C28"
    if m == 36: return "C26_27"
    if m == 37: return "C29_30"
    if m == 38: return "C31T33" if 3840 <= s <= 3851 else "C26_27"
    if m == 39: return "C31T33"
    if 40 <= m <= 47: return "H"
    if m == 48: return "J"
    if m == 49: return "D_E"
    if m == 58: return "I"
    if 50 <= m <= 59: return "G"
    if s == 6798 or m == 65: return "L"
    if 60 <= m <= 67: return "K"
    if m == 70: return "I"
    if 7370 <= s <= 7379: return "J"
    if m in (72, 73, 87): return "M_N"
    if m in (78, 79, 84): return "R_S"
    if m == 80 or m == 82: return "OTQ"
    return None


def main() -> None:
    tp = pd.read_parquet(LAKE / "trade_partners.parquet")
    tp = tp[tp.partner.str.len() == 3]
    raw_top = tp.sort_values("value_usd", ascending=False).groupby("reporter").head(1)
    hidden = sorted(raw_top[~raw_top.partner.str.isalpha()].reporter)  # No.1 "partner" is "areas not specified"
    tp = tp[tp.partner.str.isalpha()]
    ta = pd.read_parquet(LAKE / "tiva_activity.parquet")
    to = pd.read_parquet(LAKE / "tiva_origin.parquet")
    pr = pd.read_parquet(LAKE / "sec_profiles.parquet")
    f = pd.read_parquet(LAKE / "sec_facts.parquet")
    fred = pd.read_parquet(LAKE / "macro_fred.parquet")
    wb = pd.read_parquet(LAKE / "wb_countries.parquet").set_index("iso3")
    name_en = lambda i: EN_FIX.get(i) or (wb.at[i, "name"] if i in wb.index else i)
    name_ru = lambda i: RU_FIX.get(i) or RU.get(i, name_en(i))

    # ---- whole-network findings
    tot = tp.groupby("reporter").value_usd.sum()
    top1 = tp.sort_values("value_usd", ascending=False).groupby("reporter").head(1).set_index("reporter")
    share1 = (top1.value_usd / tot).dropna()
    first = top1.partner.value_counts()
    top3 = tp.sort_values("value_usd", ascending=False).groupby("reporter").head(3).partner.value_counts()
    findings = {"reporters": int(len(tot)), "year": int(tp.year.max()), "hidden": [[k, name_en(k), name_ru(k)] for k in hidden],
                "first_buyer": [[k, name_en(k), name_ru(k), int(v)] for k, v in first.head(8).items()],
                "top3_buyer": [[k, name_en(k), name_ru(k), int(v)] for k, v in top3.head(8).items()],
                "share1_median": round(100 * float(share1.median())), "share1_over50": int((share1 > 0.5).sum()),
                "most_dependent": [[k, name_en(k), name_ru(k), top1.at[k, "partner"], name_en(top1.at[k, "partner"]),
                                    name_ru(top1.at[k, "partner"]), round(100 * float(v))]
                                   for k, v in share1[tot.reindex(share1.index) > 5e9].sort_values(ascending=False).head(6).items()]}

    # ---- companies
    pr = pr.assign(industry=pr.sic.map(sic_to_tiva),
                   home=[HOME_FIX.get(t) or ("USA" if c in US_STATES else EDGAR_CODES.get(c, "CAN" if c and c[0] == "A" and c[1:].isdigit() else None))
                         for t, c in zip(pr.ticker, pr.biz_code)])
    rev = f[(f.metric == "revenue") & (f.fp == "FY") & f.form.isin(["10-K", "20-F", "40-F", "10-K/A", "20-F/A"])]
    rev = rev.assign(days=(pd.to_datetime(rev.end) - pd.to_datetime(rev.start)).dt.days)
    rev = rev[rev.days.between(350, 380)].sort_values(["end", "filed"]).groupby("ticker").last()
    fx = {k: fred[fred.series == s].assign(y=lambda x: pd.to_datetime(x.date).dt.year).set_index("y").value for k, (s, _) in FX.items()}

    def usd(value, unit, end):
        if unit == "USD":
            return value
        if unit not in FX or fx[unit].empty:
            return np.nan
        s = fx[unit]
        rate = s.get(pd.Timestamp(end).year, s.iloc[-1])
        return value * rate if FX[unit][1] else value / rate

    rev = rev.assign(usd=[usd(r.value, r.unit, r.end) for r in rev.itertuples()])
    pr = pr.join(rev[["usd", "end"]], on="ticker")
    pr.loc[pd.to_datetime(pr.end) < "2023-01-01", "usd"] = np.nan  # stale reports: no size
    pr["source"] = "SEC"
    # European companies from their ESEF annual reports
    es = pd.read_parquet(LAKE / "esef_facts.parquet") if (LAKE / "esef_facts.parquet").exists() else pd.DataFrame()
    if len(es):
        er = es[es.metric == "revenue"].copy()
        er = er[(pd.to_datetime(er.period_end) - pd.to_datetime(er.period_start)).dt.days.between(350, 380)]
        er = er.sort_values("period_end").groupby("lei").last().reset_index()
        er = er.assign(usd=[usd(r.value, r.unit, r.period_end) for r in er.itertuples()])
        info = es.groupby("lei").first()
        ep = pd.DataFrame({"ticker": info.short.values, "name": info.short.values, "sic_desc": None, "industry": info.industry.values,
                           "home": info.country.map(ISO2).values, "lei": info.index})
        ep = ep.merge(er[["lei", "usd", "period_end"]].rename(columns={"period_end": "end"}), on="lei", how="left")
        ep["source"] = "ESEF"
        pr = pd.concat([pr, ep.drop(columns="lei")], ignore_index=True)
    comp = pr.dropna(subset=["industry", "home"])

    # ---- nodes
    big = list(tot.sort_values(ascending=False).index[:25])
    ctry = big + [c for c in ["CHE", "UKR"] + sorted(comp.home.unique()) if c not in big]
    ta_y = int(ta.year.max())
    act = ta[(ta.year == ta_y)].pivot(index="exporter", columns="activity", values="value_usd")
    acts = [a for a in ACT_NAMES if a in act.columns and a != "T"]
    nodes = []
    for c in ctry:
        nodes.append({"id": c, "type": "country", "en": name_en(c), "ru": name_ru(c),
                      "size": round(float(tot.get(c, 0)) / 1e9, 1), "reported": bool(c in tot.index)})
    world_act = act[acts].sum()
    for a in acts:
        nodes.append({"id": "i:" + a, "type": "industry", "en": ACT_NAMES[a][0], "ru": ACT_NAMES[a][1],
                      "size": round(float(world_act[a]) / 1e9, 1)})
    def nice(r):  # SEC names come in capitals; ESEF short names (LVMH, AXA) are already right
        if r.source == "ESEF" or not r.name.isupper():
            return r.name
        fix = {"Plc": "plc", "Ag": "AG", "Asa": "ASA", "Sa": "SA", "Nv": "NV", "Se": "SE", "Bp": "BP", "Ab": "AB", "Llc": "LLC"}
        return " ".join(fix.get(w, w) for w in r.name.split(" /")[0].title().split())
    for r in comp.itertuples():
        nodes.append({"id": "c:" + r.ticker, "type": "company", "en": nice(r),
                      "ticker": r.ticker if r.source == "SEC" else "", "sic": r.sic_desc, "src": r.source, "size": None if pd.isna(r.usd) else round(float(r.usd) / 1e9, 1),
                      "fy": None if pd.isna(r.end) else f"{pd.Timestamp(r.end):%Y}"})
    ids = {n["id"] for n in nodes}

    # ---- edges
    edges = []
    for c in ctry:
        t = tp[tp.reporter == c].sort_values("value_usd", ascending=False).head(3)
        for p_, v in zip(t.partner, t.value_usd):
            if p_ in ids:
                edges.append({"s": c, "t": p_, "type": "trade", "v": round(float(v) / 1e9, 1), "pct": round(100 * float(v / tot[c]), 1)})
    to_y = to[to.year == int(to.year.max())]
    for c in ctry:
        o = to_y[to_y.exporter == c].set_index("source").value_usd
        w = o.get("WLD")
        if w is None or not w:
            continue
        src = o.drop([x for x in ["WLD", c] if x in o.index]).sort_values(ascending=False).head(2)
        for s_, v in src.items():
            if s_ in ids:
                edges.append({"s": s_, "t": c, "type": "chain", "v": round(float(v) / 1e9, 1), "pct": round(100 * float(v / w), 1)})
    for c in ctry:
        if c not in act.index or not act.at[c, "_T"]:
            continue
        row = act.loc[c, acts].dropna().sort_values(ascending=False).head(3)
        for a, v in row.items():
            edges.append({"s": c, "t": "i:" + a, "type": "makes", "v": round(float(v) / 1e9, 1),
                          "pct": round(100 * float(v / act.at[c, "_T"]), 1)})
    for r in comp.itertuples():
        edges.append({"s": "c:" + r.ticker, "t": "i:" + r.industry, "type": "in"})
        edges.append({"s": "c:" + r.ticker, "t": r.home, "type": "home"})
    used = {e["s"] for e in edges} | {e["t"] for e in edges}
    nodes = [n for n in nodes if n["id"] in used]

    # industry facts: how many drawn countries have it in their top 3, how many companies
    ind_c = pd.Series([e["t"] for e in edges if e["type"] == "makes"]).value_counts()
    ind_co = comp.industry.value_counts()
    findings["industry_reach"] = [[a, *ACT_NAMES[a], int(ind_c.get("i:" + a, 0)), int(ind_co.get(a, 0))]
                                  for a in ind_c.index.str[2:][:8]]
    reg = comp.home.map(lambda h: "US" if h == "USA" else "Europe" if h in EUROPE else "other")
    findings["by_region"] = {k: {"n": int((reg == k).sum()), "rev": round(float(comp.usd[reg == k].sum()) / 1e12, 2)} for k in ["US", "Europe", "other"]}
    findings["esef"] = int((comp.source == "ESEF").sum())
    eu = comp[reg == "Europe"].dropna(subset=["usd"])
    findings["europe_top"] = [[nice(r), r.home, name_en(r.home), name_ru(r.home), round(float(r.usd) / 1e9)]
                              for r in eu.nlargest(10, "usd").itertuples()]
    eu_ind = eu.groupby("industry").usd.sum() / eu.usd.sum()
    us_ = comp[reg == "US"].dropna(subset=["usd"])
    us_ind = us_.groupby("industry").usd.sum() / us_.usd.sum()
    mix = pd.DataFrame({"eu": eu_ind, "us": us_ind}).fillna(0).sort_values("eu", ascending=False)
    findings["mix"] = [[a, *ACT_NAMES[a], round(100 * float(r.eu)), round(100 * float(r.us))] for a, r in mix.head(10).iterrows()]
    findings["companies"] = int(len(comp))
    findings["companies_us"] = int((comp.home == "USA").sum())
    findings["foreign_homes"] = [[k, name_en(k), name_ru(k), int(v)] for k, v in comp[comp.home != "USA"].home.value_counts().items()]
    sized = comp.dropna(subset=["usd"])
    by_ind = sized.groupby("industry").usd.sum().sort_values(ascending=False)
    findings["revenue_by_industry"] = [[a, *ACT_NAMES[a], round(float(v) / 1e12, 2)] for a, v in by_ind.head(6).items()]
    findings["revenue_total"] = round(float(sized.usd.sum()) / 1e12, 2)
    findings["sized"] = int(len(sized))
    res = {"nodes": nodes, "edges": edges, "findings": findings, "tiva_year": ta_y,
           "counts": {k: sum(n["type"] == k for n in nodes) for k in ["country", "industry", "company"]},
           "edge_counts": pd.Series([e["type"] for e in edges]).value_counts().to_dict()}
    for p in (OUT, DOCS):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"  nodes {res['counts']}, edges {res['edge_counts']}")
    print(f"  No.1 buyer: {findings['first_buyer'][:5]}")
    print(f"  in top-3 buyers: {findings['top3_buyer'][:5]}")
    print(f"  biggest buyer share: median {findings['share1_median']}%, over half for {findings['share1_over50']} countries")
    print(f"  most dependent: {findings['most_dependent']}")
    print(f"  industry reach: {findings['industry_reach']}")
    print(f"  companies {findings['companies']} (US {findings['companies_us']}), foreign {findings['foreign_homes']}")
    print(f"  revenue {findings['revenue_total']} tn from {findings['sized']}: {findings['revenue_by_industry']}")
    print(f"  by region {findings['by_region']}; esef {findings['esef']}")
    print(f"  europe top {findings['europe_top']}")
    print(f"  mix eu vs us {findings['mix']}")
    print("  no industry:", list(pr[pr.industry.isna()].ticker), " no home:", list(pr[pr.home.isna()].ticker))


if __name__ == "__main__":
    main()
