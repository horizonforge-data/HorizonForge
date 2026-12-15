"""Branch "europe": European companies from their official ESEF annual reports.

Since 2021 listed companies in the EU (and the UK, Norway) must publish annual reports in ESEF: an XHTML report with
machine-readable XBRL tags (IFRS). XBRL International collects them at filings.xbrl.org and serves each as xBRL-JSON.
europe.esef - for each company in src/whale/curated/europe_esef.tsv: the latest annual report, key IFRS numbers
              (revenue, profit, assets, equity, cash, operating cash flow) for the reported years, in the report currency.
Coverage gaps (honest): the repository is not complete - Germany, Ireland and Switzerland have no automatic feed,
so German and Swiss companies come through SEC (20-F) where they report there. Each report is ~5 MB of JSON.
"""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

import pandas as pd

from ..core.registry import Context, branch, source

branch("europe", "Europe: official ESEF annual reports of listed companies (filings.xbrl.org)")

BASE = "https://filings.xbrl.org"
LIST = Path(__file__).resolve().parents[1] / "curated" / "europe_esef.tsv"
CONCEPTS = {  # metric -> IFRS concepts in priority order
    "revenue": ["ifrs-full:Revenue", "ifrs-full:RevenueFromContractsWithCustomers"],
    "net_income": ["ifrs-full:ProfitLoss"],
    "net_income_owners": ["ifrs-full:ProfitLossAttributableToOwnersOfParent"],
    "assets": ["ifrs-full:Assets"],
    "equity": ["ifrs-full:Equity"],
    "cash": ["ifrs-full:CashAndCashEquivalents"],
    "operating_cash_flow": ["ifrs-full:CashFlowsFromUsedInOperatingActivities"],
}


def _filings(f, country: str, like: str) -> list[dict]:
    flt = [{"name": "country", "op": "eq", "val": country},
           {"name": "entity", "op": "has", "val": {"name": "name", "op": "ilike", "val": like}}]
    url = f"{BASE}/api/filings?page%5Bsize%5D=10&include=entity&sort=-period_end&filter={quote(json.dumps(flt))}"
    d = json.loads(f.get(url, ttl_hours=24 * 7))
    ent = {e["id"]: e["attributes"] for e in d.get("included", [])}
    out = []
    for x in d.get("data", []):
        a = x["attributes"]
        e = ent.get(x["relationships"]["entity"]["data"]["id"], {})
        out.append({**a, "lei": e.get("identifier"), "entity": e.get("name")})
    return out


def _is_annual(j: dict, report_end: str) -> bool:
    """True if the report has a ~12-month profit or revenue fact ending at the report date (an annual report)."""
    end0 = pd.Timestamp(report_end)
    for fact in j.get("facts", {}).values():
        dm = fact.get("dimensions", {})
        if dm.get("concept") not in ("ifrs-full:ProfitLoss", "ifrs-full:Revenue", "ifrs-full:RevenueFromContractsWithCustomers"):
            continue
        start, _, end = (dm.get("period") or "").partition("/")
        if not end:
            continue
        a, b = pd.Timestamp(start[:10]), pd.Timestamp(end[:10])
        if 350 <= (b - a).days <= 380 and abs((b - end0).days) <= 7:
            return True
    return False


@source("europe.esef", "European companies: key IFRS numbers from the latest ESEF annual report", "esef_facts",
        ["lei", "metric", "period_end"], note="filings.xbrl.org (XBRL International); list in curated/europe_esef.tsv")
def run_esef(ctx: Context) -> pd.DataFrame:
    f = ctx.fetcher()
    comp = pd.read_csv(LIST, sep="\t", comment="#", dtype=str)
    rows = []
    for c in comp.itertuples():
        try:
            fl = [x for x in _filings(f, c.country, c.name_like) if x.get("json_url")]
        except Exception as e:
            print(f"  ! {c.short}: {e}")
            continue
        if not fl:
            print(f"  ! {c.short}: no report with JSON")
            continue
        names = {x["entity"] for x in fl}
        if len(names) > 1:  # pattern matched several filers: keep the one with the latest report, say so
            print(f"  ? {c.short}: several filers {sorted(names)[:3]} - using {fl[0]['entity']}")
        # some countries (DK) also file quarterly/half-year reports in ESEF: take the newest report that covers a full year
        j = x = None
        for cand in fl[:4]:
            try:
                jj = json.loads(f.get(BASE + cand["json_url"], ttl_hours=24 * 60))
            except Exception as e:
                print(f"  ! {c.short}: {e}")
                continue
            if _is_annual(jj, cand["period_end"]):
                j, x = jj, cand
                break
            if j is None:
                j, x = jj, cand  # fallback: newest readable report, even if not annual
            else:
                del jj
        if j is None:
            continue
        got = {}
        for fact in j.get("facts", {}).values():
            dm = fact.get("dimensions", {})
            if set(dm) - {"concept", "entity", "period", "unit", "language"}:
                continue  # skip segment / breakdown facts
            for metric, concepts in CONCEPTS.items():
                if dm.get("concept") not in concepts:
                    continue
                per = dm.get("period", "")
                start, _, end = per.partition("/")
                end = end or start
                try:
                    v = float(fact["value"])
                except (TypeError, ValueError):
                    continue
                key = (metric, end[:10])
                prio = concepts.index(dm["concept"])
                if key not in got or prio < got[key]["prio"]:
                    got[key] = {"prio": prio, "lei": x["lei"], "name": x["entity"], "short": c.short, "country": c.country,
                                "industry": c.industry, "metric": metric, "concept": dm["concept"],
                                "period_start": start[:10] if "/" in per else None, "period_end": pd.Timestamp(end[:10]),
                                "value": v, "unit": (dm.get("unit") or "").replace("iso4217:", ""),
                                "report_period": x["period_end"], "fxo_id": x["fxo_id"], "report_url": BASE + (x.get("report_url") or "")}
        rows += [{k: v for k, v in r.items() if k != "prio"} for r in got.values()]
        rev = [r for r in got.values() if r["metric"] == "revenue"]
        last = max(rev, key=lambda r: r["period_end"]) if rev else None
        print(f"  {c.short}: {x['period_end']} {len(got)} numbers" + (f", revenue {last['value'] / 1e9:.1f} bn {last['unit']}" if last else ""))
        del j
    return pd.DataFrame(rows)
