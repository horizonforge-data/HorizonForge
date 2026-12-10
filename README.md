# HorizonForge

**Website:** https://horizonforge-data.github.io/HorizonForge/ — the whale, its data and the honest results on one page.

A personal research project: can machine learning pick US stocks (and crypto) that beat the market?
Built in Python with LightGBM, pandas and scikit-learn, with a Streamlit dashboard and a PostgreSQL/SQLite data layer.

**Short answer after an honest test: not yet.** This README explains how I found out — including how my own
first results turned out to be wrong.

## What it does

- **Data:** daily prices for ~185 US stocks (10 years, via `yfinance`), hourly crypto candles (via `ccxt`),
  macro and energy series.
- **Features:** returns over 1–20 days, RSI, MACD, Bollinger position, ATR, distance to EMAs, volatility,
  volume ratio, market-relative returns and cross-sectional ranks.
- **Model:** LightGBM classifier — will a stock beat the median stock over the next *H* days?
- **Portfolio:** buy the top-20 predicted stocks, rebalance daily / weekly / monthly, optional "buffer"
  (keep a holding until it drops out of the top-40) to cut turnover.
- **Dashboard:** Streamlit app (`src/dashboard/app.py`).

## The mistake and the fix

My first version reported **AUC 0.738** and a **+112% walk-forward return**. Those numbers were not real:

1. Some evaluation was done on data the model had already been trained on (in-sample).
2. `TimeSeriesSplit` ran on a panel sorted *by ticker*, not by date — so "future" rows of one stock ended up in
   the training set for another. Classic look-ahead leakage.
3. The "climate features" were hard-coded constants, so they carried no information.

So I rewrote the evaluation from scratch: [`src/backtest/honest_backtest.py`](src/backtest/honest_backtest.py).

- Features use only data known at the close of day *t*.
- The model is retrained **every month on a rolling 3-year window of the past only**.
- **Purging:** a training example is used only if its label period ended before the test month starts.
- Returns are computed day by day, positions picked at close *t* earn close *t+1* / close *t* − 1.
- **0.1% commission per side**, compared against SPY and an equal-weight portfolio of the whole universe.

## Honest results (Sep 2019 – Nov 2026, 183 stocks)

![Equity curves](docs/honest_backtest_equity.png)

| Strategy | CAGR | Sharpe | Max drawdown | Costs / year |
|---|---:|---:|---:|---:|
| Daily top-20 | −13.6% | −0.41 | −73.8% | 36.7% |
| Daily top-20, *before costs* | 24.7% | 0.95 | −43.3% | — |
| Weekly top-20, buffer 40 (best) | 11.5% | 0.53 | −48.8% | 5.8% |
| Monthly top-20, buffer 40 | 9.5% | 0.46 | −49.1% | 1.7% |
| SPY buy & hold | 15.0% | 0.81 | −33.7% | — |
| Equal-weight universe | 18.0% | 0.91 | −36.8% | — |

Prediction quality (out of sample):

| Horizon | AUC | Rank IC | t-stat |
|---|---:|---:|---:|
| 1 day | 0.508 | 0.014 | 3.1 |
| 5 days | 0.499 | 0.006 | 0.7 |
| 20 days | 0.494 | −0.010 | −0.6 |

**Reading:** the only statistically real signal is a 1-day reversal effect, and trading costs eat all of it.
At 5 and 20 days the model has no skill. Every model variant underperforms simply holding SPY or the
equal-weight portfolio.

Known limitations: survivorship bias (today's ticker list — it flatters results), execution at the close,
no slippage.

## What I learned

- Validation design matters more than model choice — a leaky split can make noise look like a 0.74 AUC.
- Always compare against a dumb baseline (SPY, equal weight) and include costs.
- Price-only technical features on large US stocks are very close to fully priced in.

**Next ideas:** use the fundamentals the Whale now collects (quarterly reports), real climate/energy data instead of constants, and
a cost-aware objective.

## Run it

```bash
pip install -r requirements.txt yfinance
python src/markets/stocks/download_sp500.py           # ticker list + prices in data/raw/stocks/sp500
python src/markets/stocks/download_long_history.py    # 10 years of daily prices
python src/backtest/honest_backtest.py                # results in results/honest_backtest/
streamlit run src/dashboard/app.py                    # dashboard (needs a database, see below)
```

The dashboard reads from PostgreSQL. Set the connection string in an environment variable:
`HORIZONFORGE_DB_URL=postgresql+psycopg2://user:password@localhost:5432/horizonforge`.
Energy, CO₂ and ETF panels currently show placeholder values and are marked as demo.

## The Whale — data intake

HorizonForge is meant to become a "whale" that swallows company reports, filings, macro data and news.
`src/whale/` is that intake: a tree of data sources sharing one trunk (a polite HTTP client with per-site
rate limits, retries and a disk cache) and one local lake (`data/whale/lake/*.parquet`).

```
├── sec    SEC EDGAR: fundamentals from 10-K/10-Q/20-F (XBRL), every filing with links, ticker→CIK map
├── macro  12 FRED series: yields, Fed funds, CPI, unemployment, VIX, oil, dollar, credit spread
├── news   Yahoo Finance + Google News headlines per ticker (history accumulates with each run)
├── crypto 20 coins, daily OHLCV since 2017 (Binance public data)
├── markets 14 world indices, gold, oil, dollar, VIX — daily, S&P 500 since 1927 (Yahoo)
├── countries World Bank (24 indicators, 217 countries, since 1960) + IMF World Economic Outlook with forecasts
├── energy  OWID energy dataset (Energy Institute, Ember, EIA): mix, electricity, production, 220 countries since 1900
├── trade   UN Comtrade: exports of each country by partner and by product chapter (HS2), 2023
├── industry OECD TiVA: origin of the value inside each country's exports (home vs each other country), 2015–2024
├── people  OWID: trust (WVS), life satisfaction (Gallup), health, schooling, fertility, democracy, corruption, religion (Pew)
├── history Chronicle: population and cities since 10,000 BCE, GDP since year 1 (OWID: HYDE, Maddison), 68 curated
│           turning points (src/whale/curated/events.tsv); Seshat societies in 35 areas (CC BY-NC-SA);
│           Shiller monthly US market data since 1871
└── planned: earnings dates, GDELT, insider trades, European reports
```

Ask the lake anything in SQL (DuckDB views over the parquet files):
`python -m src.whale sql "select symbol, max(close) from crypto_daily group by 1"`.
The long-term plan (countries, industries, a 10 000-year chronicle) is in [ROADMAP.md](ROADMAP.md).

Every fundamental number keeps the date it was **filed**, so a backtest can only use what the market
actually knew on that day — the lesson from the leakage story above.

```bash
python -m src.whale tree                        # the tree and what is stored
python -m src.whale run all                     # everything for all tickers (~10 min first time)
python -m src.whale run sec --tickers AAPL,NVDA
```

SEC asks for a contact e-mail: put `HORIZONFORGE_SEC_USER_AGENT="HorizonForge research you@example.com"`
in a local `.env` file. First full run: ~320k fundamental facts, ~250k filings, ~74k macro points.

## Project layout

```
src/whale/       data intake: SEC reports, macro, news (see above)
src/markets/     data download (stocks, crypto)
src/features/    feature engineering and selection
src/backtest/    backtests; honest_backtest.py is the reference one
src/crypto/      crypto models
src/dashboard/   Streamlit app
src/database/    database schema and loaders
docs/            website (GitHub Pages, built by scripts/build_site.py) and charts
scripts/         site builder
```

Older scripts in `src/backtest/` (`walkforward_*`, `improved_backtest_*`) are kept for history; they contain
the leakage described above and should not be trusted.

*Research project, not investment advice.*
