"""Branch "people": how people live, believe and trust, country by country - the human layer under the economy.

Source: Our World in Data grapher datasets, which carry the original surveys and statistics:
World Values Survey / European Values Study (trust), Gallup World Poll via the World Happiness Report (life
satisfaction), UN WPP (life expectancy, children per woman), Barro-Lee & Lee-Lee (schooling), V-Dem (democracy),
Transparency International (corruption), World Bank PIP (inequality), UNDP (HDI), Pew Research Center (religion).

Country / group level only. These are averages of whole populations - they describe countries, never individuals,
and a pattern across countries is a correlation, not a cause.
"""
from __future__ import annotations

import io

import pandas as pd

from ..core.registry import Context, branch, source

branch("people", "People: trust, happiness, health, schooling, faith, democracy (WVS, Gallup, UN, V-Dem, Pew via OWID)")

GRAPHER = "https://ourworldindata.org/grapher/{}.csv?v=1&csvType=full&useColumnShortNames=true{}"
SERIES = {  # indicator -> (grapher slug, extra query)
    "trust": ("self-reported-trust-attitudes", ""),                 # % saying most people can be trusted (WVS/EVS)
    "happiness": ("happiness-cantril-ladder", ""),                  # life satisfaction 0-10 (Gallup)
    "life_expectancy": ("life-expectancy", ""),                     # years at birth (UN WPP)
    "schooling": ("mean-years-of-schooling-long-run", ""),          # average years of education, age 15-64
    "fertility": ("children-per-woman-un", ""),                     # children per woman (UN WPP)
    "democracy": ("electoral-democracy-index", ""),                 # 0-1 (V-Dem)
    "corruption": ("corruption-perceptions-index", ""),            # 0-100, higher = cleaner (TI)
    "gini": ("gini-coefficient-wb", ""),                            # income inequality 0-1 (World Bank PIP)
    "hdi": ("human-development-index", ""),                         # 0-1 (UNDP)
    **{f"rel_{r}": ("religious-composition", f"&religion={r}&indicator=share")  # % of population (Pew)
       for r in ["christians", "muslims", "hindus", "buddhists", "jews", "religiously_unaffiliated"]},
}


@source("people.owid", f"{len(SERIES)} people indicators per country and year (OWID)", "people_yearly",
        ["iso3", "indicator", "year"], note="country level only - describes populations, not individuals")
def run_people(ctx: Context) -> pd.DataFrame:
    f = ctx.fetcher()
    parts = []
    for ind, (slug, extra) in SERIES.items():
        try:
            d = pd.read_csv(io.BytesIO(f.get(GRAPHER.format(slug, extra), ttl_hours=24 * 7)))
        except Exception as e:
            print(f"  ! {ind}: {e}")
            continue
        value = [c for c in d.columns if c not in ("entity", "code", "year", "owid_region")][0]
        d = d[d.code.notna() & ((d.code.str.len() == 3) | (d.code == "OWID_WRL"))]
        parts.append(pd.DataFrame({"iso3": d.code.replace({"OWID_WRL": "WLD"}), "indicator": ind,
                                   "year": d.year.astype(int), "value": pd.to_numeric(d[value], errors="coerce")}).dropna())
        last = parts[-1]
        print(f"  {ind}: {last.iso3.nunique()} countries, {last.year.min()}-{last.year.max()}")
    return pd.concat(parts, ignore_index=True)
