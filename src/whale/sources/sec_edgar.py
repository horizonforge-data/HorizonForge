"""Branch "sec": SEC EDGAR — official reports of US-listed companies (free, no key).

SEC requires a User-Agent with a contact e-mail: set HORIZONFORGE_SEC_USER_AGENT,
e.g. "HorizonForge research your.name@example.com" (in .env or the environment).

Leaves:
    sec.tickers  ticker -> CIK map for all SEC filers
    sec.facts    fundamentals from XBRL (10-K/10-Q/20-F...), point-in-time via the `filed` date
    sec.filings  list of every filing (10-K, 10-Q, 8-K, Form 4 insider trades, ...) with links
"""
from __future__ import annotations

import json

import pandas as pd

from ..core.registry import Context, branch, source

UA_ENV = "HORIZONFORGE_SEC_USER_AGENT"

branch("sec", "SEC EDGAR: US company reports, fundamentals, filings")

# metric -> list of (taxonomy, concept) in priority order. Companies change concepts over time
# (Apple moved from SalesRevenueNet to RevenueFromContract... in 2018), so all are collected.
METRICS = {
    "revenue": [("us-gaap", "Revenues"),
                ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax"),
                ("us-gaap", "SalesRevenueNet"),
                ("ifrs-full", "Revenue")],
    "gross_profit": [("us-gaap", "GrossProfit"), ("ifrs-full", "GrossProfit")],
    "operating_income": [("us-gaap", "OperatingIncomeLoss"), ("ifrs-full", "ProfitLossFromOperatingActivities")],
    "net_income": [("us-gaap", "NetIncomeLoss"), ("ifrs-full", "ProfitLoss")],
    "eps_diluted": [("us-gaap", "EarningsPerShareDiluted"), ("ifrs-full", "DilutedEarningsLossPerShare")],
    "assets": [("us-gaap", "Assets"), ("ifrs-full", "Assets")],
    "liabilities": [("us-gaap", "Liabilities"), ("ifrs-full", "Liabilities")],
    "equity": [("us-gaap", "StockholdersEquity"), ("ifrs-full", "Equity")],
    "cash": [("us-gaap", "CashAndCashEquivalentsAtCarryingValue"), ("ifrs-full", "CashAndCashEquivalents")],
    "long_term_debt": [("us-gaap", "LongTermDebtNoncurrent"), ("us-gaap", "LongTermDebt")],
    "operating_cash_flow": [("us-gaap", "NetCashProvidedByUsedInOperatingActivities"),
                            ("ifrs-full", "CashFlowsFromUsedInOperatingActivities")],
    "capex": [("us-gaap", "PaymentsToAcquirePropertyPlantAndEquipment"),
              ("ifrs-full", "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities")],
    "rnd_expense": [("us-gaap", "ResearchAndDevelopmentExpense")],
    "shares_outstanding": [("dei", "EntityCommonStockSharesOutstanding")],
}
REPORT_FORMS = {"10-K", "10-Q", "10-K/A", "10-Q/A", "20-F", "20-F/A", "40-F", "40-F/A", "6-K"}


def _sec_fetcher(ctx: Context):
    ua = ctx.env(UA_ENV)
    return ctx.fetcher(ua)


def _cik_map(ctx: Context) -> dict[str, int]:
    if not ctx.lake.exists("sec_tickers"):
        ctx.lake.upsert("sec_tickers", run_tickers(ctx), ["ticker"])  # dependency: build the map first
    df = ctx.lake.read("sec_tickers")
    return dict(zip(df["ticker"], df["cik"]))


def _norm(ticker: str) -> str:
    return ticker.upper().replace(".", "-")


@source("sec.tickers", "ticker -> CIK map of all SEC filers", "sec_tickers", ["ticker"], needs_env=(UA_ENV,))
def run_tickers(ctx: Context) -> pd.DataFrame:
    raw = json.loads(_sec_fetcher(ctx).get("https://www.sec.gov/files/company_tickers.json", ttl_hours=24 * 7))
    df = pd.DataFrame(raw.values()).rename(columns={"cik_str": "cik", "title": "company"})
    df["ticker"] = df["ticker"].map(_norm)
    return df[["ticker", "cik", "company"]].drop_duplicates("ticker")


@source("sec.facts", "fundamentals from XBRL reports (point-in-time by filing date)", "sec_facts",
        ["ticker", "metric", "start", "end", "accn", "unit"], needs_env=(UA_ENV,), depends=("sec.tickers",),
        per_ticker=True, note="use `filed` as the date the market knew the number (no look-ahead)")
def run_facts(ctx: Context) -> pd.DataFrame:
    ciks = _cik_map(ctx)
    f = _sec_fetcher(ctx)
    frames = []
    for t in ctx.tickers:
        cik = ciks.get(_norm(t))
        if cik is None:
            continue  # ETF / not an SEC filer
        try:
            data = json.loads(f.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json"))
        except Exception as e:  # one company failing must not stop the whale
            print(f"  ! {t}: {e}")
            continue
        facts = data.get("facts", {})
        rows = []
        for metric, concepts in METRICS.items():
            for prio, (tax, concept) in enumerate(concepts):
                units = facts.get(tax, {}).get(concept, {}).get("units", {})
                for unit, items in units.items():
                    for it in items:
                        if it.get("form") not in REPORT_FORMS and tax != "dei":
                            continue
                        rows.append({
                            "ticker": _norm(t), "cik": int(cik), "metric": metric, "concept": f"{tax}:{concept}",
                            "prio": prio, "unit": unit, "start": it.get("start"), "end": it.get("end"),
                            "value": it.get("val"), "form": it.get("form"), "fy": it.get("fy"),
                            "fp": it.get("fp"), "filed": it.get("filed"), "accn": it.get("accn"),
                            "frame": it.get("frame"),
                        })
        if rows:
            df = pd.DataFrame(rows).sort_values("prio")
            # same number reported under several concepts -> keep the preferred concept
            df = df.drop_duplicates(["metric", "start", "end", "accn", "unit"], keep="first")
            frames.append(df.drop(columns="prio"))
        print(f"  {t}: {len(rows)} facts")
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames, ignore_index=True)
    for c in ("start", "end", "filed"):
        out[c] = pd.to_datetime(out[c], errors="coerce")
    out["fy"] = pd.to_numeric(out["fy"], errors="coerce").astype("Int64")
    out["start"] = out["start"].fillna(pd.Timestamp("1900-01-01"))  # instant facts (balance sheet) have no start
    return out


@source("sec.filings", "every filing with link: 10-K, 10-Q, 8-K, Form 4 insiders, ...", "sec_filings",
        ["accn"], needs_env=(UA_ENV,), depends=("sec.tickers",), per_ticker=True)
def run_filings(ctx: Context) -> pd.DataFrame:
    ciks = _cik_map(ctx)
    f = _sec_fetcher(ctx)
    frames = []
    for t in ctx.tickers:
        cik = ciks.get(_norm(t))
        if cik is None:
            continue
        try:
            data = json.loads(f.get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", ttl_hours=12))
        except Exception as e:
            print(f"  ! {t}: {e}")
            continue
        rec = data.get("filings", {}).get("recent", {})
        if not rec:
            continue
        df = pd.DataFrame({k: rec.get(k) for k in ("accessionNumber", "filingDate", "reportDate", "acceptanceDateTime",
                                                    "form", "items", "primaryDocument", "primaryDocDescription")})
        df.insert(0, "ticker", _norm(t))
        df.insert(1, "cik", int(cik))
        df["url"] = [f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{a.replace('-', '')}/{d}"
                     for a, d in zip(df["accessionNumber"], df["primaryDocument"])]
        frames.append(df)
        print(f"  {t}: {len(df)} filings")
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames, ignore_index=True).rename(columns={
        "accessionNumber": "accn", "filingDate": "filed", "reportDate": "period",
        "acceptanceDateTime": "accepted", "primaryDocument": "document", "primaryDocDescription": "description"})
    out["filed"] = pd.to_datetime(out["filed"], errors="coerce")
    out["period"] = pd.to_datetime(out["period"], errors="coerce")
    out["accepted"] = pd.to_datetime(out["accepted"], errors="coerce", utc=True)
    return out


@source("sec.profiles", "company profile: industry code (SIC), home country/state, exchange", "sec_profiles",
        ["ticker"], needs_env=(UA_ENV,), depends=("sec.tickers",), per_ticker=True)
def run_profiles(ctx: Context) -> pd.DataFrame:
    """One row per company from the same submissions file as sec.filings (cached, so it costs no extra requests)."""
    ciks = _cik_map(ctx)
    f = _sec_fetcher(ctx)
    rows = []
    for t in ctx.tickers:
        cik = ciks.get(_norm(t))
        if cik is None:
            continue
        try:
            d = json.loads(f.get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", ttl_hours=24 * 30))
        except Exception as e:
            print(f"  ! {t}: {e}")
            continue
        biz = (d.get("addresses") or {}).get("business") or {}
        rows.append({"ticker": _norm(t), "cik": int(cik), "name": d.get("name"), "sic": d.get("sic") or None,
                     "sic_desc": d.get("sicDescription") or None, "state_inc": d.get("stateOfIncorporation") or None,
                     "biz_code": biz.get("stateOrCountry"), "biz_place": biz.get("stateOrCountryDescription"),
                     "biz_city": biz.get("city"), "exchanges": ",".join(x for x in (d.get("exchanges") or []) if x),
                     "category": d.get("category"), "fy_end": d.get("fiscalYearEnd")})
    return pd.DataFrame(rows)
