"""Branch "moods": how the world's news sounds (GDELT), on top of the sentiment series in macro.fred.

GDELT DOC 2.0 API: monitors online news in 65 languages (machine-translated) since 2017.
  timelinetone - average tone of articles matching a query (negative = gloomy), daily
  timelinevol  - share of all monitored articles that match the query (%), daily
One request every 5+ seconds (their rule). Licence: free use with attribution ("GDELT Project").
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pandas as pd

from ..core.registry import Context, branch, source

branch("moods", "Moods: tone and topics of the world's news (GDELT), consumer sentiment and uncertainty")

API = "https://api.gdeltproject.org/api/v2/doc/doc?query={q}&mode={m}&format=json&startdatetime=20170101000000&enddatetime={end}"
QUERIES = {  # key -> (query, mode)
    "economy_tone": ("economy", "timelinetone"),
    "markets_tone": ('"stock market"', "timelinetone"),
    "recession_vol": ("recession", "timelinevol"),
    "inflation_vol": ("inflation", "timelinevol"),
    "layoffs_vol": ("layoffs", "timelinevol"),
}


@source("moods.gdelt", "GDELT: tone of world news about the economy and markets, share of news about recession, "
        "inflation, layoffs (daily since 2017)", "gdelt_daily", ["key", "date"],
        note="machine-translated news in 65 languages; tone is a word-count score, not a survey")
def run_gdelt(ctx: Context) -> pd.DataFrame:
    from urllib.parse import quote
    f = ctx.fetcher()
    end = datetime.now(timezone.utc).strftime("%Y%m%d000000")
    rows = []
    for key, (q, mode) in QUERIES.items():
        try:
            raw = f.get(API.format(q=quote(q), m=mode, end=end), ttl_hours=20, retries=6)
            data = json.loads(raw.decode("utf-8", "ignore") or "{}")
        except Exception as e:
            print(f"  ! {key}: {e}")
            continue
        for s in data.get("timeline", [])[:1]:
            for p in s.get("data", []):
                rows.append({"key": key, "date": pd.to_datetime(p["date"][:8]), "value": float(p["value"])})
        n = sum(r["key"] == key for r in rows)
        print(f"  {key}: {n} days")
    return pd.DataFrame(rows)
