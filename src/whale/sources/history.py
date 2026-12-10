"""Branch "history": long-run data — the first bricks of the Chronicle.

shiller - Robert Shiller's monthly US stock market data since 1871 (Yale): S&P price, dividends, earnings,
          CPI, 10-year rate, CAPE. Used for dividends in the zone test and for 150-year history.
"""
from __future__ import annotations

import io
from pathlib import Path

import pandas as pd

from ..core.registry import Context, branch, source

branch("history", "Long-run history: the Chronicle of 10,000 years and 150 years of US markets")

COLS = {0: "date_frac", 1: "price", 2: "dividend", 3: "earnings", 4: "cpi", 6: "gs10", 12: "cape"}


@source("history.shiller", "Shiller monthly S&P data since 1871 (price, dividend, earnings, CPI, CAPE)",
        "shiller_monthly", ["date"], note="dividends/earnings lag a few months behind prices")
def run_shiller(ctx: Context) -> pd.DataFrame:
    raw = ctx.fetcher().get("http://www.econ.yale.edu/~shiller/data/ie_data.xls", ttl_hours=24 * 7)
    d = pd.read_excel(io.BytesIO(raw), sheet_name="Data", header=None, skiprows=8)
    d = d[list(COLS)].rename(columns=COLS)
    d["date_frac"] = pd.to_numeric(d["date_frac"], errors="coerce")
    d = d.dropna(subset=["date_frac"])
    year = d["date_frac"].astype(int)
    month = ((d["date_frac"] - year) * 100).round().astype(int)  # 1871.1 means October (".1" = 10)
    d["date"] = pd.to_datetime(dict(year=year, month=month, day=1))
    for c in ["price", "dividend", "earnings", "cpi", "gs10", "cape"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.drop(columns="date_frac").dropna(subset=["price"])
    print(f"  {len(d)} months, {d['date'].min():%Y-%m} .. {d['date'].max():%Y-%m}; "
          f"dividends until {d.dropna(subset=['dividend'])['date'].max():%Y-%m}")
    return d[["date", "price", "dividend", "earnings", "cpi", "gs10", "cape"]]


# --- Chronicle: 10,000 years -------------------------------------------------------------------------------------
# Long-run series via Our World in Data, which carries the original reconstructions:
# HYDE 3.x (population, urban share from 10,000 BCE), Maddison Project 2023 (GDP from year 1, GDP per head),
# Riley / UN (life expectancy), van Zanden et al. / UNESCO (literacy), Bourguignon-Morrisson + World Bank (poverty),
# Smil + Energy Institute (primary energy). Values before ~1800 are reconstructions with wide error bands.
GRAPHER = "https://ourworldindata.org/grapher/{}.csv?v=1&csvType=full&useColumnShortNames=true"
LONGRUN = {  # indicator -> grapher slug
    "population": "population",
    "urban_share": "urbanization-last-500-years",
    "gdp": "global-gdp-over-the-long-run",
    "gdp_pc": "gdp-per-capita-maddison",
    "life_expectancy": "life-expectancy",
    "literacy": "cross-country-literacy-rates",
    "poverty_share": "world-population-in-extreme-poverty-absolute",
    "energy_twh": "global-primary-energy",
}


@source("history.longrun", "Long-run world series: population and cities since 10,000 BCE, GDP since year 1 (OWID: HYDE, "
        "Maddison, Smil)", "longrun_yearly", ["iso3", "indicator", "year"],
        note="pre-1800 values are reconstructions with wide error bands")
def run_longrun(ctx: Context) -> pd.DataFrame:
    f = ctx.fetcher()
    parts = []
    for ind, slug in LONGRUN.items():
        try:
            d = pd.read_csv(io.BytesIO(f.get(GRAPHER.format(slug), ttl_hours=24 * 7)))
        except Exception as e:
            print(f"  ! {ind}: {e}")
            continue
        d = d[d.code.notna() & ((d.code.str.len() == 3) | (d.code == "OWID_WRL"))]
        cols = [c for c in d.columns if c not in ("entity", "code", "year", "owid_region")]
        if ind == "poverty_share":
            poor = [c for c in cols if "living_in" in c][0]
            v = 100 * d[poor] / d[cols].sum(axis=1)
        elif ind == "energy_twh":
            v = d[cols].apply(pd.to_numeric, errors="coerce").sum(axis=1, min_count=1)
        else:
            v = pd.to_numeric(d[cols[0]], errors="coerce")
        parts.append(pd.DataFrame({"iso3": d.code.replace({"OWID_WRL": "WLD"}), "indicator": ind,
                                   "year": d.year.astype(int), "value": v}).dropna())
        last = parts[-1]
        print(f"  {ind}: {last.iso3.nunique()} areas, {last.year.min()}..{last.year.max()}")
    return pd.concat(parts, ignore_index=True)


EVENTS = Path(__file__).resolve().parent.parent / "curated" / "events.tsv"


@source("history.events", "Chronicle: hand-curated turning points of 10,000 years, by layer (events.tsv)",
        "events", ["id"], note="dates before ~500 BCE are approximate; 'led_to' links are commonly drawn, not proven")
def run_events(ctx: Context) -> pd.DataFrame:
    d = pd.read_csv(EVENTS, sep="\t", comment="#", dtype={"led_to": str}).fillna({"led_to": ""})
    print(f"  {len(d)} events, {d.year.min()}..{d.year.max()}, layers: {', '.join(d.layer.unique())}")
    return d
