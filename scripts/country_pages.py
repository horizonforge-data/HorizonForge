"""Country pages: everything the whale knows about one country, in one place.

For every country in the World Bank list (+ Taiwan) writes docs/country/data/<ISO3>.json and the list
docs/country/index.json; the static page docs/country.html loads them in the browser.
  - snapshot: population, GDP, income per person, growth, inflation, unemployment, debt, current account
    (IMF WEO, last full year) with the rank among all countries;
  - growth, inflation and debt since 1980 incl. IMF forecasts; regime of the economy by year (investment clock);
  - long run: income per person since 1820, population, life expectancy (Maddison / OWID), with the world line;
  - structure: farming / industry / services share of GDP since 1960 (World Bank); energy mix (Energy Institute / OWID);
  - trade: exports by partner and by product (UN Comtrade); value inside exports by origin and by industry (OECD TiVA);
  - people: life satisfaction, trust, schooling, democracy, clean government, inequality, religion (OWID / Pew / V-Dem).
Data are country-level only. Static files: rerun after the lake is refreshed (not part of the daily build).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_site import ACT_NAMES, HS, NAMES  # noqa: E402

LAKE = ROOT / "data" / "whale" / "lake"
OUT = ROOT / "docs" / "country"
PAGE = ROOT / "docs" / "country.html"
RU = json.loads((ROOT / "scripts" / "assets" / "country_ru.json").read_text(encoding="utf-8"))
RU |= {"KOR": "Южная Корея", "PRK": "Северная Корея", "COD": "ДР Конго", "COG": "Республика Конго", "PSE": "Палестина",
       "XKX": "Косово", "CHI": "Нормандские острова", "TWN": "Тайвань", "MKD": "Северная Македония", "GBR": "Великобритания"}
RU |= {k: v[1] for k, v in NAMES.items() if len(k) == 3}
EN = {"TWN": "Taiwan", "KOR": "South Korea", "PRK": "North Korea", "RUS": "Russia", "IRN": "Iran", "EGY": "Egypt",
      "VEN": "Venezuela", "SYR": "Syria", "YEM": "Yemen", "LAO": "Laos", "KGZ": "Kyrgyzstan", "SVK": "Slovakia",
      "TUR": "Türkiye", "COD": "DR Congo", "COG": "Congo", "GMB": "Gambia", "BHS": "Bahamas", "FSM": "Micronesia",
      "HKG": "Hong Kong", "MAC": "Macao", "VNM": "Viet Nam", "CZE": "Czechia", "PSE": "Palestine"}
REGION_RU = {"East Asia & Pacific": "Восточная Азия и Тихий океан", "Europe & Central Asia": "Европа и Центральная Азия",
             "Latin America & Caribbean": "Латинская Америка и Карибы", "North America": "Северная Америка",
             "South Asia": "Южная Азия", "Sub-Saharan Africa": "Африка южнее Сахары",
             "Middle East, North Africa, Afghanistan & Pakistan": "Ближний Восток, Северная Африка, Афганистан и Пакистан",
             "Middle East & North Africa": "Ближний Восток и Северная Африка"}
INCOME_RU = {"High income": "высокий доход", "Upper middle income": "доход выше среднего",
             "Lower middle income": "доход ниже среднего", "Low income": "низкий доход"}
SNAP = [  # IMF indicator -> key, higher-is-"first" for the rank
    ("LP", "pop"), ("NGDPD", "gdp"), ("NGDPDPC", "gdp_pc"), ("NGDP_RPCH", "growth"), ("PCPIPCH", "infl"),
    ("LUR", "unemp"), ("GGXWDG_NGDP", "debt"), ("BCA_NGDPD", "ca"), ("PPPSH", "ppp_share")]
PEOPLE = ["happiness", "trust", "schooling", "democracy", "corruption", "gini", "hdi", "fertility", "life_expectancy"]
REL = ["rel_christians", "rel_muslims", "rel_hindus", "rel_buddhists", "rel_jews", "rel_religiously_unaffiliated"]
MIX = ["coal", "oil", "gas", "nuclear", "hydro", "wind", "solar", "biofuel", "other_renewable"]


def rd(name: str) -> pd.DataFrame:
    return pd.read_parquet(LAKE / f"{name}.parquet")


def r(v, n: int = 1):
    return None if v is None or pd.isna(v) else round(float(v), n)


def series(s: pd.Series, n: int = 1, step: int = 1) -> list:
    s = s.dropna().sort_index()
    if step > 1:
        s = s[(s.index % step == 0) | (s.index == s.index.max())]
    return [[int(y), r(v, n)] for y, v in s.items()]


def rank(col: pd.Series, iso: str) -> list | None:
    col = col.dropna()
    if iso not in col.index:
        return None
    return [int((col > col[iso]).sum()) + 1, int(len(col))]


def main() -> None:
    wb, wbi, imf = rd("wb_countries"), rd("wb_indicators"), rd("imf_weo")
    lr, en, pe = rd("longrun_yearly"), rd("energy_yearly"), rd("people_yearly")
    tp, tpr, ar = rd("trade_partners"), rd("trade_products"), rd("trade_areas")
    ta, to = rd("tiva_activity"), rd("tiva_origin")
    meta = wb.set_index("iso3")
    isos = sorted(set(wb.iso3) | {"TWN"})
    name_en = lambda i: EN.get(i) or (meta.at[i, "name"] if i in meta.index else i)
    name_ru = lambda i: RU.get(i, name_en(i))

    # IMF snapshot: last year that is not a forecast for most countries
    fc = imf[imf.indicator == "NGDP_RPCH"].groupby("year").forecast.mean()
    last = int(fc[fc < 0.5].index.max())
    snap = imf[imf.year == last].pivot(index="iso3", columns="indicator", values="value")
    snap = snap[snap.index.isin(isos)]
    imf_c = {k: g.pivot(index="year", columns="indicator", values="value") for k, g in imf[imf.iso3.isin(isos)].groupby("iso3")}
    first_fc = int(fc[fc > 0.5].index.min())

    # World Bank structure
    sec = wbi[wbi.indicator.isin(["NV.AGR.TOTL.ZS", "NV.IND.TOTL.ZS", "NV.SRV.TOTL.ZS", "NV.IND.MANF.ZS"])]
    sec_c = {k: g.pivot(index="year", columns="indicator", values="value") for k, g in sec.groupby("iso3")}
    wb_last = wbi[wbi.iso3.isin(isos)].sort_values("year").groupby(["iso3", "indicator"]).value.last().unstack()

    # long run (Maddison / OWID): country and world
    lr = lr[lr.indicator.isin(["gdp_pc", "population", "life_expectancy"]) & (lr.year >= 1800)]
    lr_c = {k: g.pivot(index="year", columns="indicator", values="value") for k, g in lr.groupby("iso3")}
    world = lr_c.get("WLD", pd.DataFrame())

    # energy
    en_c = {k: g.set_index("year") for k, g in en.dropna(subset=["iso3"]).groupby("iso3")}

    # people: latest since 2005
    p = pe[pe.year >= 2005].sort_values("year")
    p_last = p.groupby(["iso3", "indicator"]).value.last().unstack()
    p_year = p.groupby(["iso3", "indicator"]).year.last().unstack()
    p_last = p_last[p_last.index.isin(isos)]
    dem = pe[pe.indicator == "democracy"].pivot(index="year", columns="iso3", values="value")

    # trade
    cur = ar[ar.until.isna()]
    t_names = {**dict(zip(ar.iso3, ar.name)), **dict(zip(cur.iso3, cur.name))}
    tp = tp[tp.partner.str.len() == 3]
    exp_tot = tp.groupby("reporter").value_usd.sum()
    ta_year = int(ta.year.max())
    ta_now = ta[ta.year == ta_year].pivot(index="exporter", columns="activity", values="value_usd")
    to_now = to[to.year == int(to.year.max())]

    eci = rd("complexity_eci") if (LAKE / "complexity_eci.parquet").exists() else pd.DataFrame()
    eci_c = {k: g.sort_values("year") for k, g in eci.dropna(subset=["eci_rank_hs92"]).groupby("iso3")} if len(eci) else {}
    eci_n = eci[eci.year == eci.year.max()].eci_rank_hs92.notna().sum() if len(eci) else 0
    idx = []
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "data").mkdir(exist_ok=True)
    for iso in isos:
        d: dict = {"iso3": iso, "en": name_en(iso), "ru": name_ru(iso)}
        if iso in meta.index:
            m = meta.loc[iso]
            d |= {"region": m.region, "region_ru": REGION_RU.get(m.region, m.region), "income": m.income,
                  "income_ru": INCOME_RU.get(m.income, m.income), "capital": {"UKR": "Kyiv"}.get(iso, m.capital or None)}
        # snapshot + ranks
        if iso in snap.index:
            d["snap_year"] = last
            d["snap"] = {k: {"v": r(snap.at[iso, ind], 2 if k == "ppp_share" else 1), "rank": rank(snap[ind], iso)}
                         for ind, k in SNAP if ind in snap and pd.notna(snap.at[iso, ind])}
        # macro since 1980 + forecasts, regime by year
        if iso in imf_c:
            g = imf_c[iso]
            d["macro"] = {"first_fc": first_fc, **{k: series(g[ind]) for ind, k in
                          [("NGDP_RPCH", "growth"), ("PCPIPCH", "infl"), ("GGXWDG_NGDP", "debt"), ("LUR", "unemp"),
                           ("BCA_NGDPD", "ca")] if ind in g}}
            if {"NGDP_RPCH", "PCPIPCH"} <= set(g):
                gg, ii = g["NGDP_RPCH"], g["PCPIPCH"]
                regs = []
                for y in range(first_fc - 6, first_fc + 2):
                    if all(pd.notna(x) for x in [gg.get(y), gg.get(y - 1), ii.get(y), ii.get(y - 1)]):
                        up_g, up_i = gg[y] > gg[y - 1], ii[y] > ii[y - 1]
                        regs.append([y, "overheating" if up_g and up_i else "recovery" if up_g else
                                     "stagflation" if up_i else "slowdown", r(gg[y]), r(ii[y])])
                d["regimes"] = regs
        # long run
        if iso in lr_c:
            g = lr_c[iso]
            d["long"] = {k: series(g[k], 3 if k == "life_expectancy" else 0, 1 if k == "life_expectancy" else 1)
                         for k in ["gdp_pc", "population", "life_expectancy"] if k in g}
            d["long"]["world_gdp_pc"] = series(world["gdp_pc"], 0) if "gdp_pc" in world else []
            d["long"]["world_life"] = series(world["life_expectancy"], 1) if "life_expectancy" in world else []
            d["long"]["life_expectancy"] = series(g["life_expectancy"], 1) if "life_expectancy" in g else []
        # structure
        if iso in sec_c:
            g = sec_c[iso]
            d["structure"] = {k: series(g[ind]) for ind, k in [("NV.AGR.TOTL.ZS", "agr"), ("NV.IND.TOTL.ZS", "ind"),
                                                                ("NV.SRV.TOTL.ZS", "srv"), ("NV.IND.MANF.ZS", "manf")] if ind in g}
        if iso in wb_last.index:
            w = wb_last.loc[iso]
            d["wb"] = {k: r(w.get(ind)) for ind, k in [("SP.URB.TOTL.IN.ZS", "urban"), ("SP.POP.65UP.TO.ZS", "old"),
                       ("GB.XPD.RSDV.GD.ZS", "rnd"), ("NE.EXP.GNFS.ZS", "exports_gdp"), ("EG.ELC.ACCS.ZS", "electricity"),
                       ("EN.GHG.CO2.PC.CE.AR5", "co2_pc"), ("SP.DYN.TFRT.IN", "fertility")]}
        # energy
        if iso in en_c:
            e = en_c[iso]
            ok = e[[f"{k}_consumption" for k in MIX]].notna().sum(axis=1) >= 3
            if ok.any():
                y = int(e.index[ok].max())
                row = pd.to_numeric(e.loc[y, [f"{k}_consumption" for k in MIX]], errors="coerce").fillna(0)
                tot = float(row.sum())
                if tot > 0:
                    d["energy"] = {"year": y, "mix": [[k, r(100 * row[f"{k}_consumption"] / tot)] for k in MIX],
                                   "per_capita": r(e.at[y, "energy_per_capita"], 0),
                                   "fossil": series(e["fossil_share_energy"].loc[1965:], 1),
                                   "lowcarbon_elec": r(e.at[y, "low_carbon_share_elec"])}
        # trade
        if iso in exp_tot.index:
            t = tp[tp.reporter == iso].sort_values("value_usd", ascending=False)
            tot = float(exp_tot[iso])
            d["trade"] = {"year": int(t.year.max()), "total": r(tot / 1e9, 2), "rank": rank(exp_tot, iso),
                          "partners": [[pp, name_en(pp) if pp in meta.index or pp in EN else t_names.get(pp, pp),
                                        name_ru(pp) if pp in RU else t_names.get(pp, pp), r(100 * v / tot)]
                                       for pp, v in zip(t.partner[:8], t.value_usd[:8])]}
            pr = tpr[tpr.reporter == iso].sort_values("value_usd", ascending=False)
            if len(pr):
                s = float(pr.value_usd.sum())
                d["trade"]["products"] = [[h, *HS.get(h, (n[:40].lower(), n[:40].lower())), r(100 * v / s)]
                                          for h, n, v in zip(pr.hs2[:8], pr["product"][:8], pr.value_usd[:8])]
        if iso in ta_now.index:
            a = ta_now.loc[iso]
            tot = a.get("_T")
            if tot and tot > 0:
                acts = a[[k for k in ACT_NAMES if k in a.index]].dropna().sort_values(ascending=False).head(6)
                o = to_now[to_now.exporter == iso].set_index("source").value_usd
                wld = o.get("WLD", np.nan)
                src = o.drop([x for x in ["WLD", iso] if x in o.index]).sort_values(ascending=False).head(5)
                d["tiva"] = {"year": ta_year, "acts": [[k, *ACT_NAMES[k], r(100 * v / tot)] for k, v in acts.items()],
                             "home": r(100 * o.get(iso, np.nan) / wld) if pd.notna(wld) and wld else None,
                             "sources": [[k, name_en(k), name_ru(k), r(100 * v / wld)] for k, v in src.items()]
                             if pd.notna(wld) and wld else []}
        # know-how (Atlas of Economic Complexity)
        if iso in eci_c:
            g = eci_c[iso]
            last_row = g.iloc[-1]
            d["eci"] = {"year": int(last_row.year), "rank": int(last_row.eci_rank_hs92), "of": int(eci_n),
                        "value": r(last_row.eci_hs92, 2), "proj": r(last_row.growth_proj),
                        "rank_series": [[int(y), int(v)] for y, v in zip(g.year, g.eci_rank_hs92)]}
        # people
        if iso in p_last.index:
            pl, py = p_last.loc[iso], p_year.loc[iso]
            d["people"] = {k: {"v": r(pl.get(k), 2), "year": int(py[k]), "rank": rank(p_last[k], iso)}
                           for k in PEOPLE if pd.notna(pl.get(k))}
            rel = {k[4:]: r(pl.get(k)) for k in REL if pd.notna(pl.get(k))}
            if rel:
                d["religion"] = rel
            if iso in dem:
                d["democracy_series"] = series(dem[iso].loc[1900:], 3)
        path = OUT / "data" / f"{iso}.json"
        path.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        gdp = d.get("snap", {}).get("gdp", {}).get("v")
        idx.append({"iso3": iso, "en": d["en"], "ru": d["ru"], "gdp": gdp})
    idx.sort(key=lambda x: -(x["gdp"] or 0))
    (OUT / "index.json").write_text(json.dumps({"snap_year": last, "countries": idx}, ensure_ascii=False,
                                               separators=(",", ":")), encoding="utf-8")
    size = sum(f.stat().st_size for f in (OUT / "data").glob("*.json"))
    print(f"  {len(idx)} countries, {size / 1e6:.1f} MB; snapshot {last}, forecasts from {first_fc}")
    for iso in ["CHE", "UKR"]:
        x = json.loads((OUT / "data" / f"{iso}.json").read_text(encoding="utf-8"))
        print(" ", iso, {k: x["snap"][k] for k in ["gdp", "gdp_pc", "growth", "infl"]}, x.get("regimes"))


if __name__ == "__main__":
    main()
