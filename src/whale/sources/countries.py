"""Branch "countries": the world economy country by country (no API keys).

countries.list       - World Bank country list: region, income group, capital and its coordinates
countries.worldbank  - World Bank WDI, yearly since 1960: size, growth, people, structure of the economy, energy, trade
countries.imf        - IMF World Economic Outlook (DataMapper): growth, inflation, debt, unemployment, current account,
                 with IMF forecasts ~5 years ahead (flag `forecast`)
"""
from __future__ import annotations

import json
from datetime import date

import pandas as pd

from ..core.registry import Context, branch, source

branch("countries", "Countries: World Bank and IMF data for every country, 1960 → IMF forecasts")

WB = "https://api.worldbank.org/v2"
WB_INDICATORS = {
    # size and growth
    "NY.GDP.MKTP.CD": "GDP, current US$",
    "NY.GDP.PCAP.CD": "GDP per person, current US$",
    "NY.GDP.PCAP.PP.CD": "GDP per person, PPP, current international $",
    "NY.GDP.MKTP.KD.ZG": "GDP growth, %",
    "FP.CPI.TOTL.ZG": "Inflation, consumer prices, %",
    # people
    "SP.POP.TOTL": "Population",
    "SP.POP.GROW": "Population growth, %",
    "SP.DYN.TFRT.IN": "Births per woman",
    "SP.DYN.LE00.IN": "Life expectancy, years",
    "SP.POP.65UP.TO.ZS": "Population 65+, %",
    "SP.URB.TOTL.IN.ZS": "Urban population, %",
    "SL.UEM.TOTL.ZS": "Unemployment, %",
    # structure of the economy
    "NV.AGR.TOTL.ZS": "Agriculture, % of GDP",
    "NV.IND.TOTL.ZS": "Industry incl. construction, % of GDP",
    "NV.IND.MANF.ZS": "Manufacturing, % of GDP",
    "NV.IND.MANF.CD": "Manufacturing value added, current US$",
    "NV.SRV.TOTL.ZS": "Services, % of GDP",
    "GB.XPD.RSDV.GD.ZS": "Research & development, % of GDP",
    # trade and capital
    "NE.EXP.GNFS.ZS": "Exports, % of GDP",
    "NE.IMP.GNFS.ZS": "Imports, % of GDP",
    "BX.KLT.DINV.WD.GD.ZS": "Foreign direct investment inflow, % of GDP",
    "NE.GDI.TOTL.ZS": "Investment (gross capital formation), % of GDP",
    # energy
    "EG.ELC.ACCS.ZS": "Access to electricity, %",
    "EG.FEC.RNEW.ZS": "Renewable energy, % of final consumption",
    "EN.GHG.CO2.PC.CE.AR5": "CO2 per person, tonnes",
}
IMF_INDICATORS = {
    "NGDPD": "GDP, billion US$",
    "NGDP_RPCH": "Real GDP growth, %",
    "PPPSH": "Share of world GDP (PPP), %",
    "NGDPDPC": "GDP per person, US$",
    "PCPIPCH": "Inflation, %",
    "LUR": "Unemployment, %",
    "GGXWDG_NGDP": "Government debt, % of GDP",
    "GGXCNL_NGDP": "Government budget balance, % of GDP",
    "BCA_NGDPD": "Current account, % of GDP",
    "LP": "Population, millions",
}


def _wb_pages(f, url: str) -> list:
    rows, page = [], 1
    while True:
        meta, data = json.loads(f.get(f"{url}&page={page}", ttl_hours=24 * 7))[:2]
        rows += data or []
        if page >= meta["pages"]:
            return rows
        page += 1


@source("countries.list", "World Bank country list with region, income group, capital", "wb_countries", ["iso3"])
def run_wb_countries(ctx: Context) -> pd.DataFrame:
    rows = _wb_pages(ctx.fetcher(), f"{WB}/country?format=json&per_page=400")
    df = pd.DataFrame([{
        "iso3": r["id"], "iso2": r["iso2Code"], "name": r["name"], "region": r["region"]["value"],
        "income": r["incomeLevel"]["value"], "capital": r["capitalCity"],
        "lon": pd.to_numeric(r["longitude"] or None), "lat": pd.to_numeric(r["latitude"] or None),
    } for r in rows if r["region"]["id"] != "NA"])  # NA = aggregates like "World", "Euro area"
    print(f"  {len(df)} countries in {df.region.nunique()} regions")
    return df


@source("countries.worldbank", f"{len(WB_INDICATORS)} World Bank indicators per country per year since 1960",
        "wb_indicators", ["iso3", "indicator", "year"], note="includes aggregates (World, regions) too")
def run_wb_indicators(ctx: Context) -> pd.DataFrame:
    f = ctx.fetcher()
    frames = []
    for code, name in WB_INDICATORS.items():
        try:
            rows = _wb_pages(f, f"{WB}/country/all/indicator/{code}?format=json&per_page=20000&date=1960:{date.today().year}")
        except Exception as e:
            print(f"  ! {code}: {e}")
            continue
        df = pd.DataFrame([{"iso3": r["countryiso3code"], "indicator": code, "name": name,
                            "year": int(r["date"]), "value": r["value"]}
                           for r in rows if r["value"] is not None and r["countryiso3code"]])
        if df.empty:
            print(f"  ! {code}: no data")
            continue
        frames.append(df)
        print(f"  {code}: {len(df)} values, {df.iso3.nunique()} countries, last year {df.year.max()}")
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


@source("countries.imf", f"{len(IMF_INDICATORS)} IMF World Economic Outlook series incl. forecasts", "imf_weo",
        ["iso3", "indicator", "year"], note="years >= current year are IMF forecasts")
def run_imf(ctx: Context) -> pd.DataFrame:
    f = ctx.fetcher()
    this_year = date.today().year
    frames = []
    for code, name in IMF_INDICATORS.items():
        try:
            vals = json.loads(f.get(f"https://www.imf.org/external/datamapper/api/v1/{code}", ttl_hours=24 * 7))
            vals = vals["values"][code]
        except Exception as e:
            print(f"  ! {code}: {e}")
            continue
        df = pd.DataFrame([{"iso3": c, "indicator": code, "name": name, "year": int(y), "value": float(v)}
                           for c, series in vals.items() for y, v in series.items() if v is not None])
        df["forecast"] = df["year"] >= this_year
        frames.append(df)
        print(f"  {code}: {len(df)} values, {df.iso3.nunique()} countries/groups, {df.year.min()}..{df.year.max()}")
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
