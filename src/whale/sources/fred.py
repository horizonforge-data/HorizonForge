"""Branch "macro": FRED (St. Louis Fed) economic series via the public CSV endpoint (no key).

Note: FRED serves the *latest revised* values. For strict point-in-time backtests of revised
series (CPI, unemployment) the vintages from ALFRED would be needed; market series
(yields, VIX, oil, spreads) are not revised.
"""
from __future__ import annotations

import io

import pandas as pd

from ..core.registry import Context, branch, source

branch("macro", "Macro economy: rates, inflation, jobs, volatility, oil, credit")

SERIES = {
    "DGS10": "10-year Treasury yield",
    "DGS2": "2-year Treasury yield",
    "T10Y2Y": "10y minus 2y yield spread",
    "FEDFUNDS": "Fed funds rate",
    "CPIAUCSL": "Consumer price index",
    "UNRATE": "Unemployment rate",
    "VIXCLS": "VIX volatility index",
    "DCOILWTICO": "WTI crude oil price",
    "DTWEXBGS": "US dollar index (broad)",
    "BAMLH0A0HYM2": "High-yield credit spread",
    "ICSA": "Initial jobless claims",
    "INDPRO": "Industrial production",
    # short-term rates = what cash earns (used by the zone test)
    "TB3MS": "3-month Treasury bill (USA)",
    "IR3TIB01DEM156N": "3-month interbank rate, Germany",
    "IR3TIB01CHM156N": "3-month interbank rate, Switzerland",
    "IRSTCI01JPM156N": "Call money rate, Japan",
    "INTDSRJPM193N": "Discount rate, Japan",
    # moods: what people feel and how uncertain the news sounds
    "UMCSENT": "Consumer sentiment (University of Michigan)",
    "USEPUINDXM": "Economic policy uncertainty, US newspapers (Baker-Bloom-Davis)",
    "AEXCAUS": "Canadian dollars per US dollar, yearly average",
    "AEXMXUS": "Mexican pesos per US dollar, yearly average",
    "AEXUSEU": "US dollars per euro, yearly average",
    "AEXTAUS": "Taiwan dollars per US dollar, yearly average",
    "AEXUSUK": "US dollars per British pound, yearly average",
    "AEXSDUS": "Swedish kronor per US dollar, yearly average",
    "AEXDNUS": "Danish kroner per US dollar, yearly average",
    "AEXNOUS": "Norwegian kroner per US dollar, yearly average",
    "AEXSZUS": "Swiss francs per US dollar, yearly average",
}


@source("macro.fred", f"{len(SERIES)} FRED series (rates, CPI, jobs, VIX, oil, spreads)", "macro_fred",
        ["series", "date"], note="revised values; see module doc about vintages")
def run_fred(ctx: Context) -> pd.DataFrame:
    f = ctx.fetcher()
    frames = []
    for sid, name in SERIES.items():
        try:
            raw = f.get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}", ttl_hours=12)
        except Exception as e:
            print(f"  ! {sid}: {e}")
            continue
        df = pd.read_csv(io.BytesIO(raw))
        df.columns = ["date", "value"]
        df["value"] = pd.to_numeric(df["value"], errors="coerce")  # "." means missing
        df = df.dropna()
        df["date"] = pd.to_datetime(df["date"])
        df["series"], df["name"] = sid, name
        frames.append(df)
        print(f"  {sid}: {len(df)} points, last {df['date'].max().date()}")
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
