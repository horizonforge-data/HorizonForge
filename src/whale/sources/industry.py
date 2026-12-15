"""Branch "industry": how industries and countries are tied together through what they make for each other.

Source: OECD Trade in Value Added (TiVA, 2026 edition), built from the OECD Inter-Country Input-Output tables.
industry.tiva - for every exporting country: how much of the value inside its exports was created at home and
                how much in each other country (parts, materials, services bought along the chain). US$, by year.

Served by the OECD "sti-public" SDMX endpoint (not the main one). One request per exporter, all years since 2015.
"""
from __future__ import annotations

import io

import pandas as pd

from ..core.registry import Context, branch, source

branch("industry", "Industries: value chains between countries (OECD TiVA / ICIO)")

API = "https://sdmx.oecd.org/sti-public/rest/data/OECD.STI.PIE,DSD_TIVA_EXGRVA@DF_EXGRVA,1.2"
START = 2015
OTHER = {"W": "WLD", "ROW": "ROW", "TWN": "TWN"}  # world total, rest of the world, Taiwan (not a WB country)


def _csv(f, key: str, start: int = START, end: int | None = None) -> pd.DataFrame:
    url = f"{API}/{key}?startPeriod={start}" + (f"&endPeriod={end}" if end else "") + "&format=csv"
    return pd.read_csv(io.BytesIO(f.get(url, ttl_hours=24 * 30)))


@source("industry.tiva", "origin of the value inside each country's exports (home vs each other country), US$",
        "tiva_origin", ["exporter", "source", "year"], note="~80 requests to OECD; 2026 edition")
def run_tiva(ctx: Context) -> pd.DataFrame:
    f = ctx.fetcher()
    countries = set(ctx.lake.read("wb_countries").get("iso3", pd.Series(dtype=str)))
    keep = lambda code: OTHER.get(code) or (code if code in countries else None)
    exporters = _csv(f, ".W._T.._T..A", start=2020, end=2020).EXPORTING_AREA.unique()
    exporters = sorted(e for e in exporters if e in countries or e == "TWN")
    print(f"  {len(exporters)} exporting countries", flush=True)
    parts = []
    for i, e in enumerate(exporters, 1):
        try:
            d = _csv(f, f".._T.{e}._T..A")
        except Exception as err:
            print(f"  ! {e}: {err}")
            continue
        d["source"] = d.VALUE_ADDED_SOURCE_AREA.map(keep)
        d = d.dropna(subset=["source", "OBS_VALUE"])
        parts.append(pd.DataFrame({"exporter": e, "source": d.source, "year": d.TIME_PERIOD.astype(int),
                                   "value_usd": d.OBS_VALUE * 10.0 ** d.UNIT_MULT}))
        if i % 10 == 0:
            print(f"  {i}/{len(exporters)} ...", flush=True)
    out = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
    if len(out):
        print(f"  {out.exporter.nunique()} exporters x {out.source.nunique()} sources, years {out.year.min()}-{out.year.max()}")
    return out


# industries whose value ends up inside exports: non-overlapping detail (sums to ~100%) + group totals for checks
ACTS = ["A", "B05_06", "B07_08", "B09", "C10T12", "C13T15", "C16T18", "C19", "C20_21", "C22", "C23", "C24_25",
        "C26_27", "C28", "C29_30", "C30", "C31T33", "D_E", "F", "G", "H", "I", "J", "K", "L", "M_N", "OTQ", "R_S", "T",
        "C", "GTT", "_T"]


@source("industry.activities", "which industries (home and abroad) created the value inside each country's exports, US$",
        "tiva_activity", ["exporter", "activity", "year"], note="one request to OECD for all countries")
def run_activities(ctx: Context) -> pd.DataFrame:
    f = ctx.fetcher()
    countries = set(ctx.lake.read("wb_countries").get("iso3", pd.Series(dtype=str))) | {"TWN"}
    d = _csv(f, f".W.{'+'.join(ACTS)}.._T..A")
    d = d[d.EXPORTING_AREA.isin(countries)].dropna(subset=["OBS_VALUE"])
    out = pd.DataFrame({"exporter": d.EXPORTING_AREA, "activity": d.VALUE_ADDED_SOURCE_ACTIVITY,
                        "year": d.TIME_PERIOD.astype(int), "value_usd": d.OBS_VALUE * 10.0 ** d.UNIT_MULT})
    print(f"  {out.exporter.nunique()} exporters x {out.activity.nunique()} industries, years {out.year.min()}-{out.year.max()}")
    return out


ECI_DOI = "doi:10.7910/DVN/XTAQMC"  # Harvard Growth Lab, "Growth Projections and Complexity Rankings", CC0


@source("industry.complexity", "Economic Complexity Index (know-how in what a country exports) and 10-year growth "
        "projection, Atlas of Economic Complexity, 1995-", "complexity_eci", ["iso3", "year"],
        note="Harvard Growth Lab via Harvard Dataverse; licence CC0; cite the Atlas of Economic Complexity")
def run_complexity(ctx: Context) -> pd.DataFrame:
    import json
    f = ctx.fetcher()
    meta = json.loads(f.get(f"https://dataverse.harvard.edu/api/datasets/:persistentId/?persistentId={ECI_DOI}", ttl_hours=24 * 7))
    fid = next(x["dataFile"]["id"] for x in meta["data"]["latestVersion"]["files"]
               if x["dataFile"]["filename"].startswith("growth_proj_eci_rankings"))
    d = pd.read_csv(io.BytesIO(f.get(f"https://dataverse.harvard.edu/api/access/datafile/{fid}", ttl_hours=24 * 7)))
    d = d.rename(columns={"country_iso3_code": "iso3"}).drop(columns=["country_id"])
    print(f"  {d.iso3.nunique()} countries, {d.year.min()}-{d.year.max()}, version {meta['data']['latestVersion'].get('versionNumber')}")
    return d
