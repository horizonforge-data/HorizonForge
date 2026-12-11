"""Branch "history": long-run data — the first bricks of the Chronicle.

shiller - Robert Shiller's monthly US stock market data since 1871 (shillerdata.com, formerly Yale): S&P price, dividends, earnings,
          CPI, 10-year rate, CAPE. Used for dividends in the zone test and for 150-year history.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

import pandas as pd

from ..core.registry import Context, branch, source

branch("history", "Long-run history: the Chronicle of 10,000 years and 150 years of US markets")

COLS = {0: "date_frac", 1: "price", 2: "dividend", 3: "earnings", 4: "cpi", 6: "gs10", 12: "cape"}


@source("history.shiller", "Shiller monthly S&P data since 1871 (price, dividend, earnings, CPI, CAPE)",
        "shiller_monthly", ["date"], note="dividends/earnings lag a few months behind prices")
def run_shiller(ctx: Context) -> pd.DataFrame:
    f = ctx.fetcher()
    raw = None
    try:  # the current file lives on shillerdata.com behind a versioned link; the old Yale copy stopped in 2023
        page = f.get("https://shillerdata.com/", ttl_hours=24).decode("utf-8", "ignore")
        link = re.search(r"(?:https:)?//img1\.wsimg\.com/[^\"']*?ie_data\.xls[^\"']*", page)
        if link:
            url = link.group(0)
            raw = f.get(("https:" + url) if url.startswith("//") else url, ttl_hours=24 * 7)
    except Exception as e:
        print(f"  ! shillerdata.com: {e}; falling back to the Yale copy")
    if raw is None:
        raw = f.get("http://www.econ.yale.edu/~shiller/data/ie_data.xls", ttl_hours=24 * 7)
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
    d = d[d.date <= pd.Timestamp.now()]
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


# --- Seshat: societies over 10,000 years --------------------------------------------------------------------------
# Seshat Global History Databank, Equinox-2020 release (Turchin, Whitehouse, Francois et al.): 35 "natural geographic
# areas" on every continent, 370+ polities, coded century by century. Licence: CC BY-NC-SA - free for this
# non-commercial research site with attribution; NOT for paid products (check before the channel phase).
SESHAT = "https://zenodo.org/api/records/6642230/files/seshatdb/Equinox_Data-v.1.zip/content"
SESHAT_VARS = ["Pop", "Terr", "Cap", "Hier", "Gov", "Infra", "Info", "Money", "SPC", "MilTech", "Agri", "Iron", "Cavalry"]


def _seshat_book(ctx: Context) -> dict:
    import zipfile
    z = zipfile.ZipFile(io.BytesIO(ctx.fetcher().get(SESHAT, ttl_hours=24 * 90)))
    name = next(n for n in z.namelist() if n.endswith(".xlsx"))
    return pd.read_excel(io.BytesIO(z.read(name)), sheet_name=["Polities", "NGAs", "ImpSCDat", "SPC_MilTech",
                                                                "AggrSCWarAgriRelig"])


@source("history.seshat_polities", "Seshat: 370+ polities with dates, region and language family (Equinox-2020)",
        "seshat_polities", ["pol_id"], note="CC BY-NC-SA: non-commercial use with attribution")
def run_seshat_polities(ctx: Context) -> pd.DataFrame:
    b = _seshat_book(ctx)
    p = b["Polities"].merge(b["NGAs"][["NGA", "Subregion", "Latitude", "Longitude"]], on="NGA", how="left")
    p = p[p.Dupl == "n"].rename(columns={"NGA": "nga", "PolName": "name", "PolID": "pol_id", "Start": "start", "End": "end",
                                         "World Region": "region", "Complexity": "complexity", "Language": "language",
                                         "Genus": "genus", "Family": "family", "Subregion": "subregion",
                                         "Latitude": "lat", "Longitude": "lon"}).drop(columns="Dupl")
    print(f"  {len(p)} polities in {p.nga.nunique()} areas, {p.start.min()}..{p.end.max()}")
    return p


@source("history.seshat", "Seshat: social complexity century by century in 35 areas (population, territory, "
        "government, writing, money, military tech)", "seshat_series", ["nga", "pol_id", "time", "var"],
        note="imputed values (ImpSCDat); Pop/Terr/Cap are log10; CC BY-NC-SA")
def run_seshat(ctx: Context) -> pd.DataFrame:
    b = _seshat_book(ctx)
    k = ["NGA", "PolID", "Time"]
    d = b["ImpSCDat"]
    d = d[d.Dupl == "n"].merge(b["SPC_MilTech"][k + ["SPC", "MilTech"]], on=k, how="left") \
        .merge(b["AggrSCWarAgriRelig"][k + ["Agri", "Iron", "Cavalry"]], on=k, how="left")
    d = d[k + [v for v in SESHAT_VARS if v in d]].melt(id_vars=k, var_name="var", value_name="value")
    d = d.rename(columns={"NGA": "nga", "PolID": "pol_id", "Time": "time"})
    d["value"] = pd.to_numeric(d.value, errors="coerce")
    d = d.dropna(subset=["value"]).drop_duplicates(["nga", "pol_id", "time", "var"])
    print(f"  {d.nga.nunique()} areas, {d.time.min()}..{d.time.max()}, {d['var'].nunique()} variables, {len(d)} values")
    return d


# --- Wikidata: thousands of dated events, ranked by how many Wikipedias describe them --------------------------------
# "Notability" = number of Wikipedia language editions with an article (sitelinks). Classes are the item's own
# "instance of" (P31), no subclass walk - simple, fast, and the gaps are visible. Dates: start (P580), point in time
# (P585), inception (P571), discovery/invention (P575); BCE years follow Wikidata's export (may be off by one).
# Licence: CC0.
WD_SPARQL = "https://query.wikidata.org/sparql?format=json&query="
WD_GROUPS = {  # kind -> (layer, classes, date properties, minimum sitelinks)
    "war": ("power", ["Q198", "Q103495", "Q8465"], ["P580", "P585"], 10),
    "revolution": ("power", ["Q10931", "Q124734", "Q45382"], ["P580", "P585", "P571"], 10),
    "state_founded": ("power", ["Q3024240"], ["P571"], 15),
    "state_ended": ("power", ["Q3024240"], ["P576"], 15),
    "epidemic": ("people", ["Q12184", "Q44512"], ["P580", "P585"], 5),
    "famine": ("people", ["Q168247"], ["P580", "P585"], 5),
    "eruption": ("nature", ["Q7692360"], ["P585", "P580"], 5),
    "earthquake": ("nature", ["Q7944"], ["P585", "P580"], 10),
    "financial_crisis": ("finance", ["Q114380", "Q290178", "Q1020018", "Q806663", "Q185565", "Q207781", "Q1092023"],
                         ["P580", "P585", "P571"], 3),
    "invention": ("science", [], ["P575"], 40),
}


# for "discoveries": drop places and sky objects (continents, islands, asteroids, galaxies also carry a discovery date)
NOT_PLACES = ("FILTER NOT EXISTS { ?i wdt:P625 [] } FILTER NOT EXISTS { ?i wdt:P59 [] } "
              "FILTER NOT EXISTS { ?i wdt:P2045 [] } FILTER NOT EXISTS { ?i wdt:P376 [] }")


def _wd_query(kind: str, classes: list[str], props: list[str], min_sl: int, prop: str | None = None) -> str:
    cls = f"VALUES ?c {{ {' '.join('wd:' + c for c in classes)} }} ?i wdt:P31 ?c ." if classes else ""
    return f"""SELECT ?i ?sl (SAMPLE(?d) AS ?date) (SAMPLE(?en) AS ?en_) (SAMPLE(?ru) AS ?ru_) WHERE {{
  {cls}
  ?i wdt:{prop} ?d ; wikibase:sitelinks ?sl . FILTER(?sl >= {min_sl})
  {"" if classes else NOT_PLACES}
  OPTIONAL {{ ?i rdfs:label ?en FILTER(lang(?en) = "en") }}
  OPTIONAL {{ ?i rdfs:label ?ru FILTER(lang(?ru) = "ru") }}
}} GROUP BY ?i ?sl"""


@source("history.wikidata", "Chronicle: dated events from Wikidata - wars, revolutions, states, epidemics, famines, "
        "eruptions, earthquakes, financial crises, inventions", "wikidata_events", ["qid", "kind"],
        note="ranked by number of Wikipedia editions (sitelinks); class coverage is uneven; CC0")
def run_wikidata(ctx: Context) -> pd.DataFrame:
    import json
    from urllib.parse import quote
    f = ctx.fetcher()
    rows = []
    for kind, (layer, classes, props, min_sl) in WD_GROUPS.items():
        got: dict = {}
        for prop in props:  # first property that has a date wins
            q = _wd_query(kind, classes, props, min_sl, prop)
            try:
                data = json.loads(f.get(WD_SPARQL + quote(q), ttl_hours=24 * 30,
                                        headers={"Accept": "application/sparql-results+json"}))
            except Exception as e:
                print(f"  ! {kind}/{prop}: {e}")
                continue
            for b in data["results"]["bindings"]:
                qid = b["i"]["value"].rsplit("/", 1)[-1]
                m = re.match(r"(-?)(\d+)-", b.get("date", {}).get("value", ""))
                if qid in got or not m:
                    continue
                got[qid] = {"qid": qid, "kind": kind, "layer": layer, "year": int(m.group(2)) * (-1 if m.group(1) else 1),
                            "sitelinks": int(b["sl"]["value"]), "en": b.get("en_", {}).get("value", ""),
                            "ru": b.get("ru_", {}).get("value", "")}
        rows += got.values()
        print(f"  {kind}: {len(got)}")
    d = pd.DataFrame(rows)
    d = d[(d.year <= pd.Timestamp.now().year) & (d.en != "")]
    print(f"  {len(d)} events, {d.year.min()}..{d.year.max()}")
    return d
