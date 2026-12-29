"""Build the HorizonForge website (docs/index.html, served by GitHub Pages).

Numbers come from the Whale lake (data/whale/lake) and the honest backtest (results/honest_backtest).
Run after `python -m src.whale run all` to refresh:  python scripts/build_site.py

Languages: every text is written as [[English||Русский]]. The page has five modes —
EN, RU, "bridge" (English with the Russian line under it, for learning English step by step),
DE and RU→DE (German, with the Russian line under it). German comes from scripts/assets/de.json, keyed by the English
text with numbers masked (scripts/i18n_de.py); a text without German shows in English.
"""
from __future__ import annotations

import html
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path

import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from i18n_de import de as de_text  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
LAKE = ROOT / "data" / "whale" / "lake"
RES = ROOT / "results" / "honest_backtest"
ZONES = ROOT / "results" / "zones" / "summary.json"  # made by scripts/zone_backtest.py
OUT = ROOT / "docs" / "index.html"
# Snapshot of numbers that only exist on the main machine (SEC lake, news history, backtest results),
# so the daily GitHub Actions run (prices + macro only) can rebuild the page without them.
SNAP = ROOT / "docs" / "stats.json"
REPO = "https://github.com/horizonforge-data/HorizonForge"

STRATEGIES = [  # (row in summary.csv, English label, Russian label, highlight)
    ("Ежедневно, топ-20", "Daily top-20", "Каждый день, топ-20", False),
    ("Ежедневно, топ-20 (без комиссии)", "Daily top-20, before costs", "Каждый день, топ-20, без комиссий", False),
    ("Раз в неделю, топ-20, буфер 40", "Weekly top-20, buffer 40", "Раз в неделю, топ-20, буфер 40", True),
    ("Раз в месяц, топ-20, буфер 40", "Monthly top-20, buffer 40", "Раз в месяц, топ-20, буфер 40", False),
    ("SPY buy & hold", "SPY buy &amp; hold", "Просто держать SPY", False),
    ("Равновесный (все акции)", "Equal-weight, all stocks", "Все акции поровну", False),
]
MACRO = [  # series, English, Russian, unit, decimals
    ("DGS10", "10-year Treasury", "10-летние облигации США", "%", 2),
    ("T10Y2Y", "10y – 2y spread", "Разница 10 и 2 лет", "pp", 2),
    ("FEDFUNDS", "Fed funds rate", "Ставка ФРС", "%", 2),
    ("VIXCLS", "VIX", "VIX, индекс страха", "", 1),
    ("DCOILWTICO", "WTI oil", "Нефть WTI", "$", 1),
    ("BAMLH0A0HYM2", "High-yield spread", "Спред мусорных облигаций", "pp", 2),
]
CRYPTO = {  # lake symbol -> CoinGecko id (for live prices in the browser)
    "BTC": "bitcoin", "ETH": "ethereum", "BNB": "binancecoin", "SOL": "solana", "XRP": "ripple",
    "ADA": "cardano", "DOGE": "dogecoin", "TRX": "tron", "AVAX": "avalanche-2", "LINK": "chainlink",
}
CRYPTO_NAMES = {"BTC": "Bitcoin", "ETH": "Ethereum", "BNB": "BNB", "SOL": "Solana", "XRP": "XRP",
                "ADA": "Cardano", "DOGE": "Dogecoin", "TRX": "TRON", "AVAX": "Avalanche", "LINK": "Chainlink"}
WORLD = {  # lake symbol -> (English, Russian)
    "^GSPC": ("S&P 500 · USA", "S&P 500 · США"), "^IXIC": ("Nasdaq · USA", "Nasdaq · США"),
    "^GDAXI": ("DAX · Germany", "DAX · Германия"), "^SSMI": ("SMI · Switzerland", "SMI · Швейцария"),
    "^STOXX50E": ("Euro Stoxx 50", "Euro Stoxx 50 · Европа"), "^FTSE": ("FTSE 100 · UK", "FTSE 100 · Британия"),
    "^N225": ("Nikkei 225 · Japan", "Nikkei 225 · Япония"), "000001.SS": ("Shanghai · China", "Шанхай · Китай"),
    "^BSESN": ("Sensex · India", "Sensex · Индия"), "GC=F": ("Gold", "Золото"), "CL=F": ("Oil WTI", "Нефть WTI"),
}
NAMES = {  # iso3 -> (English, Russian) for the countries section
    "USA": ("United States", "США"), "CHN": ("China", "Китай"), "DEU": ("Germany", "Германия"), "JPN": ("Japan", "Япония"),
    "GBR": ("United Kingdom", "Великобритания"), "IND": ("India", "Индия"), "FRA": ("France", "Франция"),
    "RUS": ("Russia", "Россия"), "ITA": ("Italy", "Италия"), "BRA": ("Brazil", "Бразилия"), "CAN": ("Canada", "Канада"),
    "KOR": ("South Korea", "Южная Корея"), "MEX": ("Mexico", "Мексика"), "AUS": ("Australia", "Австралия"),
    "ESP": ("Spain", "Испания"), "TUR": ("Türkiye", "Турция"), "IDN": ("Indonesia", "Индонезия"),
    "NLD": ("Netherlands", "Нидерланды"), "SAU": ("Saudi Arabia", "Саудовская Аравия"), "CHE": ("Switzerland", "Швейцария"),
    "POL": ("Poland", "Польша"), "TWN": ("Taiwan", "Тайвань"), "UKR": ("Ukraine", "Украина"),
    "IRN": ("Iran", "Иран"), "EU": ("European Union", "Евросоюз"), "WEOWORLD": ("World", "Мир"),
    "HKG": ("Hong Kong", "Гонконг"), "ARE": ("UAE", "ОАЭ"), "SGP": ("Singapore", "Сингапур"),
    "BEL": ("Belgium", "Бельгия"), "IRL": ("Ireland", "Ирландия"), "MYS": ("Malaysia", "Малайзия"), "THA": ("Thailand", "Таиланд"), "VNM": ("Vietnam", "Вьетнам"), "ROU": ("Romania", "Румыния"),
}
HOME = ("CHE", "UKR")  # always shown and highlighted
SHIFT = ["USA", "EU", "CHN", "IND", "JPN", "RUS", "BRA", "CHE", "UKR"]
SHIFT_YEARS = [1980, 2000, 2010, 2026, 2031]
HALVING = pd.Timestamp("2024-04-20")  # last Bitcoin halving; the cycle is ~4 years (~1 460 days)


def T(en: str, ru: str) -> str:
    d = de_text(en)  # German from scripts/assets/de.json (by template); missing -> the page shows English
    dspan = f'<span class="de">{d}</span>' if d else ""
    return f'<span class="t"><span class="en">{en}</span>{dspan}<span class="ru">{ru}</span></span>'


def fmt(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def price(v: float) -> str:
    if v >= 1000:
        return fmt(round(v))
    return f"{v:.2f}" if v >= 1 else f"{v:.4f}"


def rd(name: str) -> pd.DataFrame:
    p = LAKE / f"{name}.parquet"
    return pd.read_parquet(p) if p.exists() else pd.DataFrame()


def lake_stats() -> dict:
    f, fl, m, n = rd("sec_facts"), rd("sec_filings"), rd("macro_fred"), rd("news_headlines")
    c, w = rd("crypto_daily"), rd("market_daily")
    runs = pd.read_csv(LAKE / "_runs.csv") if (LAKE / "_runs.csv").exists() else pd.DataFrame()
    macro = []
    for sid, en, ru, unit, dec in MACRO:
        s = m[m.series == sid].sort_values("date") if not m.empty else pd.DataFrame()
        if s.empty:
            continue
        last = s.iloc[-1]
        year_ago = s[s.date <= last.date - pd.Timedelta(days=365)]
        delta = last.value - year_ago.iloc[-1].value if not year_ago.empty else None
        macro.append((en, ru, unit, dec, last.value, delta, last.date))
    return {
        "facts": len(f), "companies": f.ticker.nunique() if not f.empty else 0,
        "filings": len(fl), "macro": len(m), "series": m.series.nunique() if not m.empty else 0,
        "news": len(n), "news_tickers": n.ticker.nunique() if not n.empty else 0,
        "prices": len(c) + len(w), "coins": c.symbol.nunique() if not c.empty else 0,
        "markets": w.symbol.nunique() if not w.empty else 0,
        "updated": runs.time_utc.max()[:10] if not runs.empty else "—",
        "macro_rows": macro, "crypto": c, "world": w,
        "_have": {"sec": not f.empty, "news": not n.empty},
    }


def zone_rows(df: pd.DataFrame, names: dict, live_ids: dict | None = None) -> str:
    """One table row per asset: price, changes, where it sits in its 1-year range, distance to 200-day average."""
    rows = []
    for sym, name in names.items():
        s = df[df.symbol == sym].sort_values("date")
        if len(s) < 260:
            continue
        close = s.set_index("date")["close"]
        last, prev = close.iloc[-1], close.iloc[-2]
        year = close[close.index > close.index[-1] - pd.Timedelta(days=365)]
        lo, hi = year.min(), year.max()
        pos = 100 * (last - lo) / (hi - lo) if hi > lo else 50
        y_ago = close[close.index <= close.index[-1] - pd.Timedelta(days=365)].iloc[-1]
        ma200 = close.iloc[-200:].mean()
        dd = last / close.max() - 1
        if pos <= 33:
            zone = f'<span class="zone low">{T("low", "внизу")}</span>'
        elif pos >= 67:
            zone = f'<span class="zone high">{T("high", "вверху")}</span>'
        else:
            zone = f'<span class="zone mid">{T("middle", "середина")}</span>'
        en, ru = name if isinstance(name, tuple) else (name, name)
        label = f"<b>{sym}</b> {name}" if live_ids else T(en, ru)
        live = f' data-cg="{live_ids[sym]}"' if live_ids else ""
        d1, y1, ma = last / prev - 1, last / y_ago - 1, last / ma200 - 1
        rows.append(
            f'<tr><td>{label}</td>'
            f'<td class="px"{live}>{price(last)}</td>'
            f'<td class="d1 {"neg" if d1 < 0 else "pos"}">{d1:+.1%}</td>'
            f'<td class="{"neg" if y1 < 0 else "pos"}">{y1:+.0%}</td>'
            f'<td><div class="range" title="1y low {price(lo)} · high {price(hi)}"><i style="left:{pos:.0f}%"></i></div></td>'
            f'<td>{zone}</td>'
            f'<td class="{"neg" if ma < 0 else "pos"}">{ma:+.0%}</td>'
            f'<td class="neg">{dd:.0%}</td></tr>'
        )
    return "\n".join(rows)


def macro_cards(rows) -> str:
    out = []
    for en, ru, unit, dec, val, delta, date in rows:
        v = f"{'$' if unit == '$' else ''}{val:.{dec}f}{unit if unit != '$' else ''}"
        d = ""
        if delta is not None:
            arrow = "▲" if delta > 0 else "▼" if delta < 0 else "•"
            d = f'<span class="delta">{arrow} {abs(delta):.{dec}f} {T("vs 1y ago", "за год")}</span>'
        out.append(f'<div class="macro"><p class="k">{T(en, ru)}</p><p class="v">{v}</p>{d}'
                   f'<p class="date">{date:%d.%m.%Y}</p></div>')
    return "\n".join(out)


def backtest_rows(snap: dict) -> list:
    if not (RES / "summary.csv").exists():
        return snap.get("backtest", [])
    df = pd.read_csv(RES / "summary.csv", index_col=0, encoding="utf-8-sig")
    return [[en, ru, hi, float(df.loc[k, "CAGR, %"]), float(df.loc[k, "Sharpe"]), float(df.loc[k, "Макс. просадка, %"])]
            for k, en, ru, hi in STRATEGIES]


def results_table(data: list) -> str:
    rows = []
    for en, ru, hi, cagr, sharpe, dd in data:
        rows.append(
            f'<tr class="{"hi" if hi else ""}"><td>{T(en, ru)}</td>'
            f'<td class="{"neg" if cagr < 0 else ""}">{cagr:+.1f}%</td>'
            f'<td>{sharpe:.2f}</td><td>{dd:.1f}%</td></tr>'
        )
    return "\n".join(rows)


def countries_data() -> dict:
    """Top economies and the shift of world weight, from the IMF table (empty dict if the lake has no IMF data)."""
    imf, wb = rd("imf_weo"), rd("wb_countries")
    if imf.empty:
        return {}
    year = pd.Timestamp.now().year
    piv = imf.pivot_table(index=["iso3", "year"], columns="indicator", values="value")
    now = piv.xs(year, level="year")
    later = piv[piv.index.get_level_values("year").isin(range(year + 1, year + 6))].groupby(level="iso3")["NGDP_RPCH"].mean()
    countries = set(wb.iso3) | {"TWN"}
    top = now[now.index.isin(countries)].sort_values("NGDPD", ascending=False)
    pick = list(top.index[:20]) + [h for h in HOME if h not in top.index[:20]]
    rows = []
    for iso in pick + ["WEOWORLD"]:
        r = now.loc[iso]
        rank = int(list(top.index).index(iso)) + 1 if iso in top.index else None
        rows.append({"iso3": iso, "rank": rank, "gdp": r.get("NGDPD"), "share": r.get("PPPSH"), "growth": r.get("NGDP_RPCH"),
                     "growth_next": later.get(iso), "infl": r.get("PCPIPCH"), "debt": r.get("GGXWDG_NGDP"), "pc": r.get("NGDPDPC")})
    shift = []
    for iso in SHIFT:
        vals = {str(y): (piv.loc[(iso, y), "PPPSH"] if (iso, y) in piv.index else None) for y in SHIFT_YEARS}
        shift.append({"iso3": iso, **vals})
    clean = lambda v: None if v is None or pd.isna(v) else round(float(v), 2)
    return {"year": year, "top": [{k: (clean(v) if k not in ("iso3", "rank") else v) for k, v in r.items()} for r in rows],
            "shift": [{k: (clean(v) if k != "iso3" else v) for k, v in r.items()} for r in shift]}


LAND = Path(__file__).parent / "assets" / "land_110m.path"  # made once by scripts/make_land.py
MAP_W, MAP_TOP, MAP_BOTTOM = 1000, 75, -56
START_TIVA = 2015
EXTRA_COORDS = {"TWN": (121.56, 25.04)}  # not in the World Bank country list
MAP_LABELS = {"USA": "up", "CAN": "right", "BRA": "up", "GBR": "left", "FRA": "left", "DEU": "up", "CHE": "down",
              "UKR": "right", "RUS": "up", "CHN": "up", "IND": "down", "JPN": "right", "AUS": "down"}  # label side per dot
GROWTH_BINS = [  # (upper bound %, colour, English, Russian) - diverging: red = shrinking, grey = flat, blue = growing
    (0, "#e66767", "shrinking", "падает"), (2, "#8a8780", "0–2%", "0–2%"),
    (4, "#3987e5", "2–4%", "2–4%"), (99, "#8fc1ff", "over 4%", "больше 4%")]


def map_data() -> dict:
    """Every economy as a dot at its capital (size = GDP, colour = growth) and the strongest trade threads."""
    imf, wb, tp = rd("imf_weo"), rd("wb_countries"), rd("trade_partners")
    if imf.empty or wb.empty:
        return {}
    year = pd.Timestamp.now().year
    now = imf[imf.year == year].pivot_table(index="iso3", columns="indicator", values="value")
    coords = {r.iso3: (r.lon, r.lat) for r in wb.itertuples() if pd.notna(r.lon)} | EXTRA_COORDS
    names = dict(zip(wb.iso3, wb.name)) | {"TWN": "Taiwan"}
    dots = [{"iso3": iso, "name": names.get(iso, iso), "lon": round(coords[iso][0], 2), "lat": round(coords[iso][1], 2),
             "gdp": round(float(r.NGDPD), 1), "growth": None if pd.isna(r.NGDP_RPCH) else round(float(r.NGDP_RPCH), 1)}
            for iso, r in now.iterrows() if iso in coords and pd.notna(r.get("NGDPD"))]
    links = []
    if not tp.empty:
        t = tp[tp.reporter.isin(coords) & tp.partner.isin(coords)].nlargest(30, "value_usd")
        links = [[a, b, round(v / 1e9)] for a, b, v in zip(t.reporter, t.partner, t.value_usd)]
    return {"year": year, "dots": sorted(dots, key=lambda d: -d["gdp"]), "links": links}


def map_html(m: dict) -> str:
    if not m or not LAND.exists():
        return ""
    k = MAP_W / 360
    h = round((MAP_TOP - MAP_BOTTOM) * k)
    pos = {d["iso3"]: ((d["lon"] + 180) * k, (MAP_TOP - d["lat"]) * k) for d in m["dots"]}
    gmax = m["dots"][0]["gdp"]
    radius = lambda g: max(1.6, 26 * (g / gmax) ** 0.5)
    vmax = max((v for *_, v in m["links"]), default=1)
    lines = []
    for a, b, v in m["links"]:
        (x1, y1), (x2, y2) = pos[a], pos[b]
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2 - abs(x2 - x1) * 0.18 - 8  # arc bends north
        lines.append(f'<path class="thread" d="M{x1:.1f},{y1:.1f} Q{mx:.1f},{my:.1f} {x2:.1f},{y2:.1f}" '
                     f'stroke-width="{0.6 + 3.4 * v / vmax:.1f}"><title>{a} → {b}: ${v} bn</title></path>')
    colour = lambda g: "#55544f" if g is None else next(c for up, c, *_ in GROWTH_BINS if g < up)
    dots, labels = [], []
    for d in m["dots"]:
        x, y = pos[d["iso3"]]
        en, ru = NAMES.get(d["iso3"], (d["name"], d["name"]))
        g = "—" if d["growth"] is None else f'{d["growth"]:+.1f}%'
        dots.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius(d["gdp"]):.1f}" fill="{colour(d["growth"])}" '
                    f'data-en="{html.escape(en)}" data-ru="{html.escape(ru)}" data-gdp="{fmt(round(d["gdp"]))}" data-g="{g}"/>')
        if d["iso3"] in MAP_LABELS:
            r_ = radius(d["gdp"])
            side = MAP_LABELS[d["iso3"]]
            lx, ly, anchor = {"up": (x, y - r_ - 4, "middle"), "down": (x, y + r_ + 11, "middle"),
                              "left": (x - r_ - 4, y + 4, "end"), "right": (x + r_ + 4, y + 4, "start")}[side]
            labels += [f'<text class="lbl-{c}" x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anchor}">{html.escape(n)}</text>'
                       for c, n in (("en", en), ("ru", ru))]
    legend = "".join(f'<span><i style="background:{c}"></i>{T(e, r)}</span>' for _, c, e, r in GROWTH_BINS)
    return f"""
<figure class="worldmap">
  <div class="map-wrap">
    <svg viewBox="0 0 {MAP_W} {h}" role="img" aria-label="World map: economies by size and growth, with the strongest trade links">
      <path class="land" d="{LAND.read_text(encoding="utf-8")}"/>
      <g class="threads">{"".join(lines)}</g>
      <g class="dots">{"".join(dots)}</g>
      <g class="labels">{"".join(labels)}</g>
    </svg>
    <div class="map-tip" hidden></div>
  </div>
  <figcaption>
    <div class="map-legend">{T("Growth in " + str(m["year"]) + ":", f"Рост в {m['year']} году:")} {legend}
      <span class="lg-note">{T("dot size = size of the economy (GDP, US$)", "размер точки = размер экономики (ВВП, $)")}</span>
      <span class="lg-note"><i class="thread-key"></i>{T(f"the {len(m['links'])} strongest trade threads (exports, 2023)", f"{len(m['links'])} самых сильных торговых нитей (экспорт, 2023)")}</span>
    </div>
  </figcaption>
  <script>
  (function () {{
    var wrap = document.currentScript.parentNode.querySelector('.map-wrap'), tip = wrap.querySelector('.map-tip');
    wrap.addEventListener('mousemove', function (e) {{
      var c = e.target.closest('circle');
      if (!c) {{ tip.hidden = true; return; }}
      var lang = document.documentElement.dataset.lang, ru = lang === 'ru';
      var name = ru ? c.dataset.ru : lang === 'bridge' && c.dataset.ru !== c.dataset.en ? c.dataset.en + ' · ' + c.dataset.ru : c.dataset.en;
      tip.innerHTML = '<b>' + name + '</b><br>' + (ru ? 'ВВП ' : 'GDP ') + '$' + c.dataset.gdp
        + (ru ? ' млрд' : ' bn') + '<br>' + (ru ? 'рост ' : 'growth ') + c.dataset.g;
      var r = wrap.getBoundingClientRect();
      tip.style.left = Math.min(e.clientX - r.left + 14, r.width - 150) + 'px';
      tip.style.top = (e.clientY - r.top + 14) + 'px';
      tip.hidden = false;
    }});
    wrap.addEventListener('mouseleave', function () {{ tip.hidden = true; }});
  }})();
  </script>
</figure>"""


def countries_html(c: dict) -> tuple[str, str]:
    if not c:
        return "", ""
    def n(v, fmt_, suffix=""):
        return "—" if v is None else f"{v:{fmt_}}{suffix}"
    rows = []
    for r in c["top"]:
        en, ru = NAMES.get(r["iso3"], (r["iso3"], r["iso3"]))
        cls = "world" if r["iso3"] == "WEOWORLD" else "home" if r["iso3"] in HOME else ""
        g = r["growth"]
        rows.append(
            f'<tr class="{cls}"><td><span class="rank">{r["rank"] or ""}</span>{T(en, ru)}</td>'
            f'<td>{fmt(round(r["gdp"])) if r["gdp"] else "—"}</td><td>{n(r["share"], ".1f", "%")}</td>'
            f'<td class="{"neg" if g is not None and g < 0 else ""}">{n(g, "+.1f", "%")}</td>'
            f'<td>{n(r["growth_next"], "+.1f", "%")}</td><td>{n(r["infl"], ".1f", "%")}</td>'
            f'<td>{n(r["debt"], ".0f", "%")}</td><td>{fmt(round(r["pc"])) if r["pc"] else "—"}</td></tr>')
    srows = []
    for r in c["shift"]:
        en, ru = NAMES.get(r["iso3"], (r["iso3"], r["iso3"]))
        vals = [r.get(str(y)) for y in SHIFT_YEARS]
        known = [v for v in vals if v is not None]
        trend = "" if len(known) < 2 else ("up" if known[-1] > known[0] else "down")
        cells = "".join(f'<td>{n(v, ".1f", "%")}</td>' for v in vals)
        srows.append(f'<tr class="{"home" if r["iso3"] in HOME else ""}"><td>{T(en, ru)}</td>{cells}'
                     f'<td><span class="arrow {trend}">{"▲" if trend == "up" else "▼" if trend == "down" else ""}</span></td></tr>')
    return "\n".join(rows), "\n".join(srows)


MIX = [  # energy source column -> (English, Russian)
    ("oil", "Oil", "Нефть"), ("coal", "Coal", "Уголь"), ("gas", "Gas", "Газ"), ("hydro", "Hydro", "Гидро"),
    ("nuclear", "Nuclear", "Атом"), ("wind_solar", "Wind + solar", "Ветер + солнце"), ("other", "Bio & other", "Био и другое"),
]
MIX_YEARS = [1965, 1990, 2010]


def energy_data() -> dict:
    e = rd("energy_yearly")
    if e.empty:
        return {}
    w = e[e.country == "World"].dropna(subset=["primary_energy_consumption"]).set_index("year")
    last = int(w.index.max())
    w = w.assign(wind_solar=w.wind_consumption.fillna(0) + w.solar_consumption.fillna(0),
                 other=w.biofuel_consumption.fillna(0) + w.other_renewable_consumption.fillna(0))
    years = MIX_YEARS + [last]
    mix = [{"key": k, **{str(y): round(100 * float(w.loc[y, f"{k}_consumption" if k not in ("wind_solar", "other") else k])
                                       / float(w.loc[y, "primary_energy_consumption"]), 1) for y in years}}
           for k, _, _ in MIX]
    total = {str(y): round(float(w.loc[y, "primary_energy_consumption"])) for y in years}
    c = e[e.iso3.notna() & ~e.iso3.astype(str).str.startswith("OWID")]
    now = c[c.year == last].set_index("iso3")
    before = c[c.year == last - 10].set_index("iso3")["primary_energy_consumption"]
    top = now.sort_values("primary_energy_consumption", ascending=False)
    pick = list(top.index[:15]) + [h for h in HOME if h not in top.index[:15]]
    world_total = float(w.loc[last, "primary_energy_consumption"])
    fuels = ["coal", "oil", "gas", "nuclear", "hydro", "wind", "solar"]
    rows = []
    for iso in pick:
        r = now.loc[iso]
        main = max(fuels, key=lambda f: 0 if pd.isna(r.get(f"{f}_consumption")) else r.get(f"{f}_consumption"))
        b = before.get(iso)
        rows.append({"iso3": iso, "name": r["country"], "rank": list(top.index).index(iso) + 1,
                     "twh": round(float(r.primary_energy_consumption)), "share": round(100 * r.primary_energy_consumption / world_total, 1),
                     "pp": None if pd.isna(r.energy_per_capita) else round(float(r.energy_per_capita)),
                     "chg10": None if b is None or pd.isna(b) else round(100 * (r.primary_energy_consumption / b - 1)),
                     "lowc": None if pd.isna(r.low_carbon_share_elec) else round(float(r.low_carbon_share_elec)), "main": main})
    return {"last": last, "mix": mix, "total": total, "top": rows}


FUEL = {"coal": ("coal", "уголь"), "oil": ("oil", "нефть"), "gas": ("gas", "газ"), "nuclear": ("nuclear", "атом"),
        "hydro": ("hydro", "гидро"), "wind": ("wind", "ветер"), "solar": ("solar", "солнце")}


SECTORS = [("NV.AGR.TOTL.ZS", "agr", "Agriculture", "Сельское хозяйство", "#199e70"),
           ("NV.IND.TOTL.ZS", "ind", "Industry & construction", "Промышленность и стройка", "#d95926"),
           ("NV.SRV.TOTL.ZS", "srv", "Services", "Услуги", "#3987e5")]


def industry_data() -> dict:
    """What each big economy lives on (sector shares of GDP) and who makes the world's manufactured goods."""
    wb, imf = rd("wb_indicators"), rd("imf_weo")
    if wb.empty or imf.empty:
        return {}
    year = pd.Timestamp.now().year
    gdp = imf[(imf.indicator == "NGDPD") & (imf.year == year)].set_index("iso3")["value"]
    countries = set(rd("wb_countries").iso3)
    top = [i for i in gdp.sort_values(ascending=False).index if i in countries][:15]
    pick = top + [h for h in HOME if h not in top] + ["WLD"]
    piv = wb[wb.indicator.str.startswith("NV.")].pivot_table(index=["iso3", "year"], columns="indicator", values="value")
    rows = []
    for iso in pick:
        if iso not in piv.index.get_level_values(0):
            continue
        d = piv.loc[iso].dropna(subset=[k for k, *_ in SECTORS])
        if d.empty:
            continue
        last = d.index.max()
        r = d.loc[last]
        m0 = piv.loc[iso]["NV.IND.MANF.ZS"].get(2005) if "NV.IND.MANF.ZS" in piv else None
        rows.append({"iso3": iso, "year": int(last), **{key: round(float(r[k]), 1) for k, key, *_ in SECTORS},
                     "manf": None if pd.isna(r.get("NV.IND.MANF.ZS")) else round(float(r["NV.IND.MANF.ZS"]), 1),
                     "manf0": None if m0 is None or pd.isna(m0) else round(float(m0), 1)})
    mv = wb[wb.indicator == "NV.IND.MANF.CD"].pivot_table(index="iso3", columns="year", values="value")
    makers, y0, y1 = [], 2005, None
    if "WLD" in mv.index:
        big = [i for i in mv.index if i in countries]
        y1 = int(min(mv.loc["WLD"].last_valid_index(),
                     *(mv.loc[i].last_valid_index() for i in mv.loc[big, mv.columns.max()].fillna(0).index
                       if mv.loc[i].max() > 0.02 * mv.loc["WLD"].max())))
        share = (mv[[y0, y1]].loc[big] / mv.loc["WLD", [y0, y1]] * 100).dropna(subset=[y1])
        best = list(share[y1].sort_values(ascending=False).index[:10])
        for iso in best + [h for h in HOME if h not in best and h in share.index]:
            a, b = share.loc[iso, y0], share.loc[iso, y1]
            makers.append({"iso3": iso, "rank": int(list(share[y1].sort_values(ascending=False).index).index(iso)) + 1,
                           "s0": None if pd.isna(a) else round(float(a), 1), "s1": round(float(b), 1)})
    return {"rows": rows, "makers": makers, "y0": y0, "y1": y1}


def industry_html(ind: dict) -> tuple[str, str, str]:
    if not ind:
        return "", "", ""
    bars = []
    for r in ind["rows"]:
        en, ru = NAMES.get(r["iso3"], (r["iso3"], r["iso3"])) if r["iso3"] != "WLD" else ("World", "Мир")
        segs = "".join(f'<span class="seg" style="width:{r[key]}%;background:{c}" title="{e}: {r[key]}%">'
                       f'{f"{r[key]:.0f}" if r[key] >= 7 else ""}</span>' for _, key, e, _r, c in SECTORS)
        m, m0 = r["manf"], r["manf0"]
        ch = None if m is None or m0 is None else round(m - m0) + 0  # + 0 turns -0 into 0
        cls = "world" if r["iso3"] == "WLD" else "home" if r["iso3"] in HOME else ""
        bars.append(f'<tr class="{cls}"><td>{T(en, ru)}</td><td class="secbar"><div class="stack">{segs}</div></td>'
                    f'<td>{"—" if m is None else f"{m:.0f}%"}</td>'
                    f'<td class="{"neg" if ch is not None and ch < -0.5 else "pos" if ch is not None and ch > 0.5 else ""}">'
                    f'{"—" if ch is None else f"{ch:+.0f}"}</td><td>{r["year"]}</td></tr>')
    legend = "".join(f'<span><i style="background:{c}"></i>{T(e, r_)}</span>' for _, _, e, r_, c in SECTORS)
    top = max(m["s1"] for m in ind["makers"]) if ind["makers"] else 1
    mk = []
    for m in ind["makers"]:
        en, ru = NAMES.get(m["iso3"], (m["iso3"], m["iso3"]))
        w0 = 0 if m["s0"] is None else 100 * m["s0"] / top
        mk.append(f'<tr class="{"home" if m["iso3"] in HOME else ""}"><td><span class="rank">{m["rank"]}</span>{T(en, ru)}</td>'
                  f'<td class="mkbar"><div class="b1" style="width:{100 * m["s1"] / top:.1f}%"></div>'
                  f'<div class="b0" style="width:{w0:.1f}%"></div></td>'
                  f'<td>{"—" if m["s0"] is None else f"{m["s0"]:.1f}%"}</td><td><b>{m["s1"]:.1f}%</b></td></tr>')
    return "\n".join(bars), legend, "\n".join(mk)


CHAIN_SOURCES = ["CHN", "USA", "DEU", "JPN", "KOR", "RUS", "SAU", "GBR", "FRA", "ITA"]  # columns of the chain table


def chain_data() -> dict:
    """Whose work is inside each big exporter's exports (OECD TiVA): home share and the share of each big source."""
    tv = rd("tiva_origin")
    if tv.empty:
        return {}
    year = int(tv.year.max())
    y = tv[tv.year == year]
    tot = y[y.source == "WLD"].set_index("exporter").value_usd
    piv = y.pivot_table(index="exporter", columns="source", values="value_usd")
    share = piv.div(tot, axis=0) * 100
    home = pd.Series({e: share.loc[e, e] for e in share.index if e in share.columns})
    first = tv[tv.year == START_TIVA]
    t0 = first[first.source == "WLD"].set_index("exporter").value_usd
    home0 = pd.Series({e: 100 * v / t0[e] for e, v in first[first.source == first.exporter].set_index("exporter").value_usd.items()
                       if e in t0})
    pick = list(tot.sort_values(ascending=False).index[:14]) + [h for h in HOME if h in tot.index and h not in tot.index[:14]]
    rows = []
    for e in pick:
        cells = {s_: (None if s_ == e or s_ not in share.columns or pd.isna(share.loc[e, s_]) else round(float(share.loc[e, s_]), 1))
                 for s_ in CHAIN_SOURCES}
        rows.append({"iso3": e, "exports": round(float(tot[e]) / 1e9), "home": round(float(home[e]), 1),
                     "home0": None if e not in home0 else round(float(home0[e]), 1), "cells": cells})
    return {"year": year, "y0": START_TIVA, "rows": rows}


def chain_html(c: dict) -> tuple[str, str]:
    if not c:
        return "", ""
    head = "".join(f"<th>{T(*NAMES.get(s_, (s_, s_)))}</th>" for s_ in CHAIN_SOURCES)
    vmax = max((v for r in c["rows"] for v in r["cells"].values() if v is not None), default=1)
    rows = []
    for r in c["rows"]:
        en, ru = NAMES.get(r["iso3"], (r["iso3"], r["iso3"]))
        d = None if r["home0"] is None else r["home"] - r["home0"]
        tds = []
        for s_ in CHAIN_SOURCES:
            v = r["cells"][s_]
            if v is None:
                tds.append('<td class="hm self">·</td>')
                continue
            a = min(1, v / vmax) ** 0.6  # perceptual lift so small shares still show
            tds.append(f'<td class="hm" style="background:rgba(57,135,229,{0.08 + 0.8 * a:.2f})" '
                       f'title="{en} ← {NAMES.get(s_, (s_,))[0]}: {v}%">{v:.1f}</td>')
        rows.append(f'<tr class="{"home" if r["iso3"] in HOME else ""}"><td>{T(en, ru)}</td><td>{fmt(r["exports"])}</td>'
                    f'<td><b>{r["home"]:.0f}%</b></td>'
                    f'<td class="{"neg" if d is not None and d < -1 else "pos" if d is not None and d > 1 else ""}">'
                    f'{"—" if d is None else "0" if round(d) == 0 else f"{round(d):+d}"}</td>{"".join(tds)}</tr>')
    return head, "\n".join(rows)


ACT_NAMES = {  # TiVA industry -> (English, Russian)
    "A": ("farming", "сельское хоз."), "B05_06": ("oil & gas", "нефть и газ"), "B07_08": ("ores & stone", "руды и камень"),
    "B09": ("mining services", "услуги добычи"), "C10T12": ("food", "еда"), "C13T15": ("textiles", "текстиль"),
    "C16T18": ("wood & paper", "дерево и бумага"), "C19": ("refineries", "нефтепереработка"),
    "C20_21": ("chemicals & pharma", "химия и фарма"), "C22": ("plastics", "пластик"), "C23": ("glass & cement", "стекло и цемент"),
    "C24_25": ("metals", "металлы"), "C26_27": ("electronics", "электроника"), "C28": ("machinery", "станки и машины"),
    "C29_30": ("vehicles", "транспорт"), "C31T33": ("other goods", "прочие товары"), "D_E": ("power & water", "энергия и вода"),
    "F": ("construction", "стройка"), "G": ("trade", "торговля"), "H": ("transport", "перевозки"), "I": ("hotels & food", "гостиницы"),
    "J": ("IT & telecom", "IT и связь"), "K": ("finance", "финансы"), "L": ("real estate", "недвижимость"),
    "M_N": ("engineering & business", "инженерия и бизнес-услуги"), "OTQ": ("state, health, education", "гос., медицина, образование"),
    "R_S": ("other services", "прочие услуги"), "T": ("households", "домохозяйства")}
INSIDE = [("raw", ["A", "B05_06", "B07_08", "B09"], "Raw materials", "Сырьё", "#199e70"),
          ("fac", ["C"], "Factories", "Заводы", "#d95926"),
          ("enc", ["D_E", "F"], "Energy & construction", "Энергия и стройка", "#9085e9"),
          ("srv", ["GTT"], "Services", "Услуги", "#3987e5")]


def inside_data() -> dict:
    """Which industries (anywhere in the chain) created the value inside each country's exports (OECD TiVA)."""
    ta = rd("tiva_activity")
    if ta.empty:
        return {}
    year, y0 = int(ta.year.max()), START_TIVA
    piv = ta.pivot_table(index=["year", "exporter"], columns="activity", values="value_usd")
    now, old = piv.loc[year], piv.loc[y0]
    sh = now.div(now["_T"], axis=0) * 100
    sh0 = old.div(old["_T"], axis=0) * 100
    pick = list(now["_T"].sort_values(ascending=False).index[:14])
    pick += [e for e in list(HOME) + ["RUS", "SAU"] if e in now.index and e not in pick]
    rows = []
    for e in pick:
        r = sh.loc[e]
        top = r[[a for a in ACT_NAMES if a in r.index]].sort_values(ascending=False).head(3)
        rows.append({"iso3": e, **{k: round(float(r[cols].sum()), 1) for k, cols, *_ in INSIDE},
                     "srv0": round(float(sh0.loc[e, "GTT"]), 1) if e in sh0.index else None,
                     "top": [[a, round(float(v), 1)] for a, v in top.items()]})
    return {"year": year, "y0": y0, "rows": rows}


def inside_html(c: dict) -> tuple[str, str]:
    if not c:
        return "", ""
    rows = []
    for r in c["rows"]:
        en, ru = NAMES.get(r["iso3"], (r["iso3"], r["iso3"]))
        segs = "".join(f'<span class="seg" style="width:{r[k]}%;background:{col}" title="{e}: {r[k]}%">'
                       f'{f"{r[k]:.0f}" if r[k] >= 7 else ""}</span>' for k, _, e, _r, col in INSIDE)
        top = ", ".join(f"{T(*ACT_NAMES[a])} {v:.0f}%" for a, v in r["top"])
        d = None if r["srv0"] is None else round(r["srv"] - r["srv0"])
        rows.append(f'<tr class="{"home" if r["iso3"] in HOME else ""}"><td>{T(en, ru)}</td>'
                    f'<td class="secbar"><div class="stack">{segs}</div></td>'
                    f'<td class="{"pos" if d and d > 0 else "neg" if d and d < 0 else ""}">{"—" if d is None else "0" if d == 0 else f"{d:+d}"}</td>'
                    f'<td class="list">{top}</td></tr>')
    legend = "".join(f'<span><i style="background:{col}"></i>{T(e, r_)}</span>' for _, _, e, r_, col in INSIDE)
    return "\n".join(rows), legend


PEOPLE = [  # indicator -> (English, Russian) as shown in the "goes with wealth" list
    ("life_expectancy", "Life expectancy", "Продолжительность жизни"), ("happiness", "Life satisfaction", "Удовлетворённость жизнью"),
    ("schooling", "Years of schooling", "Годы образования"), ("corruption", "Clean government (low corruption)", "Честная власть (мало коррупции)"),
    ("trust", "Trust in other people", "Доверие к людям"), ("democracy", "Democracy", "Демократия"),
    ("gini", "Income inequality", "Неравенство доходов"), ("religious", "Share of religious people", "Доля верующих"),
    ("fertility", "Children per woman", "Детей на женщину")]
RELIGIONS = {"rel_christians": ("Christian", "христиане"), "rel_muslims": ("Muslim", "мусульмане"), "rel_hindus": ("Hindu", "индуисты"),
             "rel_buddhists": ("Buddhist", "буддисты"), "rel_jews": ("Jewish", "иудеи"),
             "rel_religiously_unaffiliated": ("no religion", "без религии")}


def people_data() -> dict:
    """Latest value per country (since 2010) of each people indicator, and how each goes with income per person."""
    p, imf, wb = rd("people_yearly"), rd("imf_weo"), rd("wb_countries")
    if p.empty or imf.empty:
        return {}
    p = p[(p.year >= 2010) & p.iso3.isin(set(wb.iso3) | {"TWN"})]
    last = p.sort_values("year").groupby(["iso3", "indicator"]).value.last().unstack()
    last["religious"] = 100 - last["rel_religiously_unaffiliated"]
    rel_cols = [c for c in RELIGIONS if c in last]
    has = last[rel_cols].notna().any(axis=1)
    last["main_rel"] = None
    last.loc[has, "main_rel"] = last.loc[has, rel_cols].fillna(-1).idxmax(axis=1)
    pc_year = pd.Timestamp.now().year - 1
    pc = imf[(imf.indicator == "NGDPDPC") & (imf.year == pc_year)].set_index("iso3").value
    d = last.join(pc.rename("pc"))
    corr = []
    for k, en, ru in PEOPLE:
        x = d[[k, "pc"]].dropna()
        corr.append({"key": k, "rho": round(float(x[k].corr(x.pc, method="spearman")), 2), "n": len(x)})
    gdp = imf[(imf.indicator == "NGDPD") & (imf.year == pc_year + 1)].set_index("iso3").value
    top = [i for i in gdp.sort_values(ascending=False).index if i in d.index][:15]
    pick = top + [h for h in HOME if h not in top]
    clean = lambda v: None if pd.isna(v) else round(float(v), 2)
    rows = [{"iso3": i, "pc": clean(d.loc[i, "pc"]), "main_rel": d.loc[i, "main_rel"] if pd.notna(d.loc[i, "main_rel"]) else None,
             **{k: clean(d.loc[i, k]) if k in d else None for k in
                ["trust", "happiness", "life_expectancy", "schooling", "fertility", "religious", "corruption", "democracy"]}}
            for i in pick]
    return {"pc_year": pc_year, "corr": corr, "rows": rows, "n": int(d.pc.notna().sum())}


def people_html(pd_: dict) -> tuple[str, str]:
    if not pd_:
        return "", ""
    names = {k: (en, ru) for k, en, ru in PEOPLE}
    bars = []
    for c in sorted(pd_["corr"], key=lambda c: -c["rho"]):
        en, ru = names[c["key"]]
        w = abs(c["rho"]) * 50
        side = f'left:50%;width:{w:.1f}%;background:#3987e5' if c["rho"] >= 0 else f'left:{50 - w:.1f}%;width:{w:.1f}%;background:#e66767'
        bars.append(f'<div class="corr-row"><span class="corr-name">{T(en, ru)}</span>'
                    f'<span class="corr-track"><i style="{side}"></i></span><span class="corr-val">{c["rho"]:+.2f}</span></div>')
    n = lambda v, f_="", suf="": "—" if v is None else f"{v:{f_}}{suf}"
    rows = []
    for r in pd_["rows"]:
        en, ru = NAMES.get(r["iso3"], (r["iso3"], r["iso3"]))
        rel = T(*RELIGIONS[r["main_rel"]]) if r["main_rel"] else "—"
        rows.append(f'<tr class="{"home" if r["iso3"] in HOME else ""}"><td>{T(en, ru)}</td>'
                    f'<td>{fmt(round(r["pc"])) if r["pc"] else "—"}</td><td>{n(r["trust"], ".0f", "%")}</td><td>{n(r["happiness"], ".1f")}</td>'
                    f'<td>{n(r["life_expectancy"], ".0f")}</td><td>{n(r["schooling"], ".1f")}</td><td>{n(r["fertility"], ".1f")}</td>'
                    f'<td>{n(r["religious"], ".0f", "%")}</td><td class="list">{rel}</td><td>{n(r["corruption"], ".0f")}</td>'
                    f'<td>{n(r["democracy"], ".2f")}</td></tr>')
    return "\n".join(bars), "\n".join(rows)


DYN = ROOT / "results" / "dynamics" / "summary.json"
DYN_NAMES = {"fertility": ("Children per woman", "Детей на женщину"), "schooling": ("Years of schooling", "Годы образования"),
             "life_expectancy": ("Life expectancy", "Продолжительность жизни"), "democracy": ("Democracy", "Демократия"),
             "investment": ("Investment, % of GDP", "Инвестиции, % ВВП"), "manufacturing": ("Factories, % of GDP", "Заводы, % ВВП"),
             "energy": ("Energy per person", "Энергия на человека")}


def lead_bar(t: dict, colour: str, lim: float = 0.4) -> str:
    """Effect bar from the centre (scaled to +-lim) with its 95% range; faded when the range crosses zero."""
    pos = lambda v: 50 + 50 * max(-lim, min(lim, v)) / lim
    lo, hi, b = pos(t["lo"]), pos(t["hi"]), pos(t["beta"])
    left, width = min(50, b), abs(b - 50)
    return (f'<span class="dyn-track"><i class="dyn-bar{"" if t["sig"] else " weak"}" style="left:{left:.1f}%;width:{width:.1f}%;background:{colour}"></i>'
            f'<i class="dyn-ci" style="left:{lo:.1f}%;width:{hi - lo:.1f}%"></i></span>'
            f'<span class="dyn-val">{t["beta"]:+.2f}{"*" if t["sig"] else ""}</span>')


def dynamics_html(d: dict) -> str:
    if not d:
        return ""
    bar = lead_bar
    rows = []
    for t in d["tests"]:
        a, b = t["x_leads"], t["money_leads"]
        if a["sig"] and b["sig"]:
            verdict = (T("mostly money first", "в основном сначала деньги") if abs(b["beta"]) > abs(a["beta"])
                       else T("mostly it first", "в основном сначала он"))
        elif a["sig"]:
            verdict = (T("its rise comes before growth", "его рост идёт перед ростом") if a["beta"] > 0
                       else T("its fall comes before growth", "его падение идёт перед ростом"))
        else:
            verdict = T("money comes first", "первыми идут деньги") if b["sig"] else T("no clear order", "порядок не виден")
        rows.append(f'<tr><td>{T(*DYN_NAMES.get(t["x"], (t["x"], t["x"])))}</td><td class="dyn">{bar(a, "#d95926")}</td>'
                    f'<td class="dyn">{bar(b, "#3987e5")}</td><td class="list">{verdict}</td><td>{t["countries"]}</td></tr>')
    return "\n".join(rows)


# --- Chronicle: 10,000 years --------------------------------------------------------------------------------------
LAYERS = [  # fixed order = fixed categorical slot (dark palette)
    ("nature", "#3987e5", "Climate & nature", "Климат и природа"),
    ("people", "#d95926", "People", "Люди"),
    ("economy", "#199e70", "Economy & tools", "Хозяйство и техника"),
    ("power", "#c98500", "Power & war", "Власть и войны"),
    ("ideas", "#d55181", "Faith & ideas", "Вера и идеи"),
    ("science", "#0ca30c", "Science", "Наука"),
    ("finance", "#9085e9", "Money & markets", "Деньги и рынки"),
]
CHRON_SERIES = [("pop", "World population", "Население мира"), ("gdp_pc", "Income per person, $", "Доход на человека, $"),
                ("urban", "Living in cities, %", "Живут в городах, %")]
THEN_NOW = [-10000, -3000, 1, 1000, 1500, 1820, 1900, 1950, 2000, 2023]
CHRON_KEY = {"farming", "writing", "coins", "fallrome", "printing", "industrial", "plague", "ww2", "web", "akkad", "axial",
             "boe", "haber", "holocene", "event42", "islam", "nixon", "covid"}
CX0, CX1, CY_END, CY_START = 160, 985, 2025, -10000
_f = lambda y: math.log10(2050 - y)
cx = lambda y: CX0 + (_f(CY_START) - _f(y)) / (_f(CY_START) - _f(CY_END)) * (CX1 - CX0)


def year_txt(y: int, approx: int = 0) -> tuple[str, str]:
    en = f"{-y} BCE" if y < 0 else (f"{y} CE" if y < 1000 else str(y))
    ru = f"{-y} до н. э." if y < 0 else (f"{y} н. э." if y < 1000 else str(y))
    return (f"c. {en}", f"ок. {ru}") if approx else (en, ru)


def short_label(t: str, n: int = 32) -> str:
    t = re.split(r"[:;(,—]", t)[0].strip()
    if len(t) <= n:
        return t
    return t[:n].rsplit(" ", 1)[0] + "…"


def chronicle_data() -> dict:
    lr, ev = rd("longrun_yearly"), rd("events")
    if lr.empty or ev.empty:
        return {}
    w = lr[lr.iso3 == "WLD"].pivot_table(index="year", columns="indicator", values="value")
    pop = w.population.dropna()  # population years differ (e.g. 0 vs 1): interpolate in logs onto every year
    w["pop_i"] = np.exp(np.interp(w.index, pop.index, np.log(pop))) if not pop.empty else np.nan
    w["gdp_pc"] = (w.gdp / w.pop_i).where(w.index <= (pop.index.max() if not pop.empty else 0))
    w["energy_pp"] = w.energy_twh * 1e9 / w.population  # kWh per person
    series = {"pop": w.population.dropna(), "gdp_pc": w.gdp_pc.dropna(), "urban": w.urban_share[w.urban_share > 0].dropna()}
    series = {k: [[int(y), round(float(v), 4 if k == "urban" else 0)] for y, v in s.items() if y <= CY_END] for k, s in series.items()}

    def near(col, y):
        s = w[col].dropna()
        if s.empty:
            return None
        tol = (10 if col == "poverty_share" else 5) if y >= 1800 else 120
        i = (s.index.to_series() - y).abs().idxmin()
        return None if abs(i - y) > tol else float(s[i])
    cols = ["population", "urban_share", "gdp_pc", "life_expectancy", "literacy", "poverty_share", "energy_pp"]
    table = {c: [near(c, y) for y in THEN_NOW] for c in cols}
    events = ev.sort_values("year").to_dict("records")
    return {"series": series, "table": table, "years": THEN_NOW, "events": events}


def chronicle_html(c: dict) -> tuple[str, str, str]:
    if not c:
        return "", "", ""
    top, strip, gap = 18, 58, 16
    lane_y0 = top + len(CHRON_SERIES) * (strip + gap) + 6
    lane_h = 30
    axis_y = lane_y0 + len(LAYERS) * lane_h + 8
    H = axis_y + 30
    parts = []
    for i, (k, en, ru) in enumerate(CHRON_SERIES):
        pts = [(y, v) for y, v in c["series"][k] if y >= CY_START and v > 0]
        y0 = top + i * (strip + gap)
        lo, hi = math.log10(min(v for _, v in pts)), math.log10(max(v for _, v in pts))
        sy = lambda v: y0 + strip - (math.log10(v) - lo) / ((hi - lo) or 1) * strip
        d = "M" + " L".join(f"{cx(y):.1f},{sy(v):.1f}" for y, v in pts)
        fmtv = (lambda v: (f"{v / 1e9:.1f} bn" if v >= 1e9 else f"{v / 1e6:.0f} m") if k == "pop" else
                (fmt(round(v)) if k == "gdp_pc" else f"{v:.1f}%" if v < 10 else f"{v:.0f}%"))
        fmtr = (lambda v: (f"{v / 1e9:.1f} млрд" if v >= 1e9 else f"{v / 1e6:.0f} млн") if k == "pop" else fmtv(v))
        (ya, va), (yb, vb) = pts[0], pts[-1]
        parts.append(f'<line class="grid" x1="{CX0}" x2="{CX1}" y1="{y0 + strip}" y2="{y0 + strip}"/>'
                     f'<text class="lane lbl-en" x="{CX0 - 10}" y="{y0 + strip / 2 + 4}" text-anchor="end">{en}</text>'
                     f'<text class="lane lbl-ru" x="{CX0 - 10}" y="{y0 + strip / 2 + 4}" text-anchor="end">{ru}</text>'
                     f'<path class="sline" d="{d}"/>'
                     f'<text class="val lbl-en" x="{cx(ya) + 4:.1f}" y="{sy(va) - 6:.1f}">{fmtv(va)}</text>'
                     f'<text class="val lbl-ru" x="{cx(ya) + 4:.1f}" y="{sy(va) - 6:.1f}">{fmtr(va)}</text>'
                     f'<text class="val lbl-en" x="{cx(yb) - 4:.1f}" y="{sy(vb) + 14:.1f}" text-anchor="end">{fmtv(vb)}</text>'
                     f'<text class="val lbl-ru" x="{cx(yb) - 4:.1f}" y="{sy(vb) + 14:.1f}" text-anchor="end">{fmtr(vb)}</text>')
    colour = {k: col for k, col, *_ in LAYERS}
    names = {e["id"]: e for e in c["events"]}
    dots, labels = [], []
    for j, (k, col, en, ru) in enumerate(LAYERS):
        ly = lane_y0 + j * lane_h + lane_h / 2
        parts.append(f'<line class="lane-line" x1="{CX0}" x2="{CX1}" y1="{ly}" y2="{ly}"/>'
                     f'<text class="lane lbl-en" x="{CX0 - 10}" y="{ly + 4}" text-anchor="end">{en}</text>'
                     f'<text class="lane lbl-ru" x="{CX0 - 10}" y="{ly + 4}" text-anchor="end">{ru}</text>')
        last_end = -1e9
        for e in [e for e in c["events"] if e["layer"] == k]:
            x = cx(e["year"])
            ye, yr = year_txt(int(e["year"]), int(e["approx"]))
            led = [names[i] for i in str(e.get("led_to") or "").split(",") if i in names]
            dots.append(f'<circle id="ev-{e["id"]}" cx="{x:.1f}" cy="{ly}" r="5.5" fill="{col}" data-en="{html.escape(e["en"])}" '
                        f'data-ru="{html.escape(e["ru"])}" data-ye="{ye}" data-yr="{yr}" data-place="{html.escape(e["place"])}" '
                        f'data-led="{" ".join("ev-" + l["id"] for l in led)}" '
                        f'data-led-en="{html.escape("; ".join(l["en"] for l in led))}" data-led-ru="{html.escape("; ".join(l["ru"] for l in led))}"/>')
            if e["id"] in CHRON_KEY:
                short = [short_label(e[l]) for l in ("en", "ru")]
                w_ = 5.4 * max(len(t) for t in short)
                if x - 4 > last_end and x - 4 + w_ < CX1 + 12:
                    labels += [f'<text class="ev {cls}" x="{x - 4:.1f}" y="{ly - 8}">{html.escape(t)}</text>' for cls, t in
                               zip(("lbl-en", "lbl-ru"), short)]
                    last_end = x - 4 + w_ + 6
    ticks = [-10000, -5000, -3000, -1000, 1, 1000, 1500, 1800, 1900, 1950, 2000, 2025]
    for t in ticks:
        x = cx(t)
        te, tr = (f"{-t // 1000}k BCE", f"{-t // 1000} тыс. до н. э.") if t <= -1000 else (str(t), str(t))
        parts.append(f'<line class="tick" x1="{x:.1f}" x2="{x:.1f}" y1="{top}" y2="{axis_y}"/>'
                     f'<text class="axis lbl-en" x="{x:.1f}" y="{axis_y + 16}" text-anchor="middle">{te}</text>'
                     f'<text class="axis lbl-ru" x="{x:.1f}" y="{axis_y + 16}" text-anchor="middle">{tr if t > -1000 else str(-t // 1000) + "т. до н.э."}</text>')
    data = json.dumps({k: c["series"][k] for k, *_ in CHRON_SERIES}).replace("[[", "[ [").replace("]]", "] ]")  # not [[..||..]] markup
    svg = f"""
<figure class="chron">
  <div class="chron-wrap">
    <svg viewBox="0 0 1000 {H}" role="img" aria-label="Chronicle: world population, income and cities over 12,000 years, with turning points by layer">
      {"".join(parts)}<line class="xhair" x1="0" x2="0" y1="{top}" y2="{axis_y}" visibility="hidden"/>
      <g class="labels">{"".join(labels)}</g><g class="dots">{"".join(dots)}</g>
    </svg>
    <div class="map-tip" hidden></div>
  </div>
  <script>
  (function () {{
    var D = {data}, X0 = {CX0}, X1 = {CX1}, F0 = {_f(CY_START)}, F1 = {_f(CY_END)};
    var wrap = document.currentScript.parentNode.querySelector('.chron-wrap'), svg = wrap.querySelector('svg'),
        tip = wrap.querySelector('.map-tip'), xh = svg.querySelector('.xhair');
    function val(s, y) {{
      if (y < s[0][0] || y > s[s.length - 1][0]) return null;
      for (var i = 1; i < s.length; i++) if (s[i][0] >= y) {{
        var a = s[i - 1], b = s[i], t = (y - a[0]) / ((b[0] - a[0]) || 1);
        return Math.exp(Math.log(a[1]) + t * (Math.log(b[1]) - Math.log(a[1])));
      }}
      return s[s.length - 1][1];
    }}
    function yr(y, ru) {{ y = Math.round(y); return y < 0 ? -y + (ru ? ' до н. э.' : ' BCE') : y < 1000 ? y + (ru ? ' н. э.' : ' CE') : '' + y; }}
    function clear() {{ tip.hidden = true; xh.setAttribute('visibility', 'hidden');
      svg.querySelectorAll('.lit').forEach(function (n) {{ n.classList.remove('lit'); }}); }}
    wrap.addEventListener('mousemove', function (e) {{
      var lang = document.documentElement.dataset.lang, ru = lang === 'ru', both = lang === 'bridge';
      var c = e.target.closest('circle'), r = wrap.getBoundingClientRect(), html;
      svg.querySelectorAll('.lit').forEach(function (n) {{ n.classList.remove('lit'); }});
      if (c) {{
        xh.setAttribute('visibility', 'hidden');
        (c.dataset.led || '').split(' ').forEach(function (id) {{ var n = id && svg.getElementById(id); if (n) n.classList.add('lit'); }});
        html = '<b>' + (ru ? c.dataset.yr : c.dataset.ye) + '</b> · ' + c.dataset.place + '<br>' + (ru ? c.dataset.ru : c.dataset.en)
          + (both ? '<br><span class="tip-ru">' + c.dataset.ru + '</span>' : '')
          + (c.dataset.ledEn ? '<br><i>' + (ru ? 'Часто связывают с: ' + c.dataset.ledRu : 'Often linked to: ' + c.dataset.ledEn) + '</i>' : '');
      }} else {{
        var p = svg.createSVGPoint(); p.x = e.clientX; p.y = e.clientY;
        var q = p.matrixTransform(svg.getScreenCTM().inverse());
        if (q.x < X0 || q.x > X1) {{ clear(); return; }}
        var y = 2050 - Math.pow(10, F0 - (q.x - X0) / (X1 - X0) * (F0 - F1));
        xh.setAttribute('x1', q.x); xh.setAttribute('x2', q.x); xh.setAttribute('visibility', 'visible');
        var pop = val(D.pop, y), inc = val(D.gdp_pc, y), urb = val(D.urban, y);
        html = '<b>' + yr(y, ru) + '</b>'
          + (pop ? '<br>' + (ru ? 'Население ' : 'Population ') + (pop >= 1e9 ? (pop / 1e9).toFixed(2) + (ru ? ' млрд' : ' bn') : Math.round(pop / 1e6) + (ru ? ' млн' : ' m')) : '')
          + (inc ? '<br>' + (ru ? 'Доход на человека $' : 'Income per person $') + Math.round(inc).toLocaleString('en').replace(/,/g, ' ') : '')
          + (urb ? '<br>' + (ru ? 'В городах ' : 'In cities ') + urb.toFixed(urb < 10 ? 1 : 0) + '%' : '');
      }}
      tip.innerHTML = html;
      tip.style.left = Math.min(e.clientX - r.left + 14, r.width - 240) + 'px';
      tip.style.top = (e.clientY - r.top + 14) + 'px';
      tip.hidden = false;
    }});
    wrap.addEventListener('mouseleave', clear);
  }})();
  </script>
</figure>"""
    # Then & Now table
    rows_def = [("population", "People", "Людей", lambda v: f"{v / 1e9:.2f} bn" if v >= 1e9 else f"{v / 1e6:.0f} m",
                 lambda v: f"{v / 1e9:.2f} млрд" if v >= 1e9 else f"{v / 1e6:.0f} млн"),
                ("urban_share", "Living in cities", "Живут в городах", lambda v: f"{v:.1f}%" if v < 10 else f"{v:.0f}%", None),
                ("gdp_pc", "Income per person*", "Доход на человека*", lambda v: "$" + fmt(int(round(v, -1))), None),
                ("life_expectancy", "Life expectancy", "Продолжительность жизни", lambda v: f"{v:.0f}", None),
                ("literacy", "Can read and write", "Умеют читать и писать", lambda v: f"{v:.0f}%", None),
                ("poverty_share", "In extreme poverty", "В крайней бедности", lambda v: f"{v:.0f}%", None),
                ("energy_pp", "Energy per person, kWh", "Энергия на человека, кВт·ч", lambda v: fmt(int(round(v, -2))), None)]
    head = "".join(f"<th>{T(*year_txt(y))}</th>" for y in c["years"])
    body = []
    for k, en, ru, fe, fr in rows_def:
        vals = c["table"].get(k) or []
        cell = lambda v: "—" if v is None else (T(fe(v), fr(v)) if fr else fe(v))
        body.append(f"<tr><td>{T(en, ru)}</td>" + "".join(f"<td>{cell(v)}</td>" for v in vals) + "</tr>")
    then_now = f'<thead><tr><th></th>{head}</tr></thead><tbody>{"".join(body)}</tbody>'
    # full list (table view of the chart)
    lst = []
    for e in c["events"]:
        col = colour[e["layer"]]
        lname = next((T(en, ru) for k, _, en, ru in LAYERS if k == e["layer"]), e["layer"])
        led = [names[i] for i in str(e.get("led_to") or "").split(",") if i in names]
        lst.append(f'<tr><td>{T(*year_txt(int(e["year"]), int(e["approx"])))}</td><td class="list"><i class="sw" style="background:{col}"></i>{lname}</td>'
                   f'<td class="list">{T(html.escape(e["en"]), html.escape(e["ru"]))}</td><td class="list">{html.escape(e["place"])}</td>'
                   f'<td class="list">{T("; ".join(html.escape(l["en"].split(":")[0]) for l in led), "; ".join(html.escape(l["ru"].split(":")[0]) for l in led))}</td></tr>')
    return svg, then_now, "\n".join(lst)


SOC = ROOT / "results" / "societies" / "summary.json"
SOC_NAMES = {"Hier": ("Levels of hierarchy", "Уровни иерархии"),
             "Gov": ("Professional government", "Профессиональное управление"),
             "Infra": ("Roads, canals, ports", "Дороги, каналы, порты"),
             "Info": ("Writing and records", "Письменность и записи"),
             "Money": ("Money", "Деньги"),
             "Agri": ("Farm yields", "Урожайность"),
             "MilTech": ("Military technology", "Военные технологии")}
REGION_RU = {"Africa": "Африка", "CentralEurasia": "Центр. Евразия", "EastAsia": "Вост. Азия", "Europe": "Европа",
             "NorthAmerica": "Сев. Америка", "Oceania-Australia": "Океания", "SouthAmerica": "Юж. Америка",
             "SouthAsia": "Юж. Азия", "SoutheastAsia": "Юго-Вост. Азия", "SouthwestAsia": "Ближний Восток"}
SPC_LO, SPC_HI = 2.3, 8.3


def spc_colour(v: float) -> str:
    """Sequential, one hue (blue): low complexity recedes toward the dark surface, high is light."""
    a, b = (13, 54, 107), (205, 226, 251)  # ramp 700 -> 100
    t = max(0.0, min(1.0, (v - SPC_LO) / (SPC_HI - SPC_LO))) ** 0.9
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def societies_html(s: dict) -> dict:
    if not s:
        return {"soc_svg": "", "soc_table": "", "soc_falls": "", "life_med": "", "life_q1": "", "life_q3": "",
                "falls_n": "", "falls_areas": "", "big_areas": "", "falls_rate": "", "soc_step": ""}
    areas = sorted(s["heat"]["areas"], key=lambda a: (a["first5"] if a["first5"] is not None else 9999, a["nga"]))
    row_h, top = 14, 6
    H = top + len(areas) * row_h + 26
    parts = []
    for i, a in enumerate(areas):
        y = top + i * row_h
        reg = a["region"]
        parts.append(f'<text class="lane lbl-en" x="{CX0 - 8}" y="{y + 10.5}" text-anchor="end">{html.escape(a["nga"])}</text>'
                     f'<text class="lane lbl-ru" x="{CX0 - 8}" y="{y + 10.5}" text-anchor="end">{html.escape(a["nga"])} · {REGION_RU.get(reg, reg)}</text>')
        for t0, t1, v, name in a["runs"]:
            x0, x1 = cx(max(t0, CY_START)), cx(min(t1 + 100, 1950))
            ye0, yr0 = year_txt(t0)
            ye1, yr1 = year_txt(min(t1 + 99, 1950))
            parts.append(f'<rect x="{x0:.1f}" y="{y + 1}" width="{max(0.8, x1 - x0 - 0.6):.1f}" height="{row_h - 2}" rx="2" '
                         f'fill="{spc_colour(v)}" data-a="{html.escape(a["nga"])}" data-p="{html.escape(str(name))}" '
                         f'data-ye="{ye0} – {ye1}" data-yr="{yr0} – {yr1}" data-v="{v}"/>')
    ax = top + len(areas) * row_h + 4
    for t in [-10000, -5000, -3000, -1000, 1, 1000, 1500, 1800, 1900]:
        x = cx(t)
        te, tr = (f"{-t // 1000}k BCE", f"{-t // 1000}т. до н.э.") if t <= -1000 else (str(t), str(t))
        parts.append(f'<text class="axis lbl-en" x="{x:.1f}" y="{ax + 14}" text-anchor="middle">{te}</text>'
                     f'<text class="axis lbl-ru" x="{x:.1f}" y="{ax + 14}" text-anchor="middle">{tr}</text>')
    stops = "".join(f'<i style="background:{spc_colour(SPC_LO + k * (SPC_HI - SPC_LO) / 6)}"></i>' for k in range(7))
    svg = f"""
<figure class="chron soc">
  <div class="chron-wrap">
    <svg viewBox="0 0 1000 {H}" role="img" aria-label="Social complexity in 35 areas of the world over 12,000 years (Seshat)">{"".join(parts)}</svg>
    <div class="map-tip" hidden></div>
  </div>
  <figcaption class="map-legend">{T("Social complexity:", "Сложность общества:")} <span class="ramp">{T("village", "деревня")} {stops} {T("empire", "империя")}</span>
    <span class="lg-note">{T("rows sorted by when a large state first appeared; dark gaps = no data or no polity coded", "строки по времени появления первого крупного государства; тёмные пропуски — нет данных")}</span></figcaption>
  <script>
  (function () {{
    var wrap = document.currentScript.parentNode.querySelector('.chron-wrap'), tip = wrap.querySelector('.map-tip');
    wrap.addEventListener('mousemove', function (e) {{
      var c = e.target.closest('rect');
      if (!c) {{ tip.hidden = true; return; }}
      var ru = document.documentElement.dataset.lang === 'ru', r = wrap.getBoundingClientRect();
      tip.innerHTML = '<b>' + c.dataset.p + '</b><br>' + c.dataset.a + ' · ' + (ru ? c.dataset.yr : c.dataset.ye)
        + '<br>' + (ru ? 'Сложность ' : 'Complexity ') + c.dataset.v + (ru ? ' из ~8' : ' of ~8');
      tip.style.left = Math.min(e.clientX - r.left + 14, r.width - 240) + 'px';
      tip.style.top = (e.clientY - r.top + 14) + 'px';
      tip.hidden = false;
    }});
    wrap.addEventListener('mouseleave', function () {{ tip.hidden = true; }});
  }})();
  </script>
</figure>"""
    rows = []
    for t in s["tests"]:
        a, b = t["x_leads"], t["scale_leads"]
        if a["sig"] and b["sig"]:
            verdict = T("both ways", "в обе стороны")
        elif a["sig"]:
            verdict = T("it comes first, then size", "сначала он, потом размер")
        elif b["sig"]:
            verdict = T("size comes first", "сначала размер")
        else:
            verdict = T("no clear order", "порядок не виден")
        rows.append(f'<tr><td>{T(*SOC_NAMES.get(t["x"], (t["x"], t["x"])))}</td><td class="dyn">{lead_bar(a, "#d95926")}</td>'
                    f'<td class="dyn">{lead_bar(b, "#3987e5")}</td><td class="list">{verdict}</td><td>{t["areas"]}</td></tr>')
    f = s["falls"]
    fl = []
    for r in [r for r in f["list"] if r["from"] != r["to"]][:8]:
        ye, yr = year_txt(int(r["time"]))
        fl.append(f'<tr><td>{T(ye, yr)}</td><td class="list">{html.escape(r["nga"])}</td><td class="list">{html.escape(str(r["from"]))} → {html.escape(str(r["to"]))}</td>'
                  f'<td>÷{10 ** r["drop"]:,.0f}</td></tr>'.replace(",", " "))
    l = s["lifespan"]["states"]
    return {"soc_svg": svg, "soc_table": "\n".join(rows), "soc_falls": "\n".join(fl), "life_med": f"{l['median']:.0f}",
            "life_q1": f"{l['q1']:.0f}", "life_q3": f"{l['q3']:.0f}", "falls_n": f["n"], "falls_areas": f["areas"], "big_areas": f.get("big_areas", 35),
            "falls_rate": f"{1000 / f['per_1000y']:.0f}" if f["per_1000y"] else "—", "soc_step": s["step"]}


# --- Chronicle: Wikidata events ---------------------------------------------------------------------------------
WD = ROOT / "results" / "chronicle" / "wikidata.json"
WD_NAMES = {"war": ("Wars", "Войны"), "revolution": ("Revolutions, revolts, coups", "Революции, восстания, перевороты"),
            "state_founded": ("States founded", "Государства возникли"), "state_ended": ("States ended", "Государства исчезли"),
            "epidemic": ("Epidemics", "Эпидемии"), "famine": ("Famines", "Голод"), "earthquake": ("Earthquakes", "Землетрясения"),
            "eruption": ("Volcanic eruptions", "Извержения вулканов"), "financial_crisis": ("Financial crises", "Финансовые кризисы"),
            "invention": ("Discoveries, inventions", "Открытия, изобретения"),
            "epidemic_famine": ("Epidemics and famines", "Эпидемии и голод")}
WD_COLOURS = {"war": "#3987e5", "revolution": "#d95926", "state_ended": "#199e70", "financial_crisis": "#c98500", "epidemic_famine": "#d55181"}


def ramp(t: float) -> str:
    a, b = (0x0d, 0x36, 0x6b), (0xcd, 0xe2, 0xfb)
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def wikidata_html(w: dict) -> dict:
    keys = ["wd_heat", "wd_dec", "wd_top", "wd_n", "wd_since1800", "wd_life", "wd_life_q1", "wd_life_q3", "wd_life_n", "wd_old"]
    if not w:
        return {k: "" for k in keys}
    cents, kinds = w["cents"], list(w["kinds"])
    L, W, row_h, top = 210, 1000, 18, 4
    cw = (W - L - 10) / len(cents)
    mx = max(max(v["cent"]) for v in w["kinds"].values())
    parts = []
    for i, k in enumerate(kinds):
        y = top + i * row_h
        en, ru = WD_NAMES[k]
        parts.append(f'<text class="lane lbl-en" x="{L - 8}" y="{y + 12}" text-anchor="end">{en}</text>'
                     f'<text class="lane lbl-ru" x="{L - 8}" y="{y + 12}" text-anchor="end">{ru}</text>')
        for j, (c, n) in enumerate(zip(cents, w["kinds"][k]["cent"])):
            if not n:
                continue
            ye, yr = year_txt(c)
            fill = ramp(math.log1p(n) / math.log1p(mx))
            parts.append(f'<rect x="{L + j * cw:.1f}" y="{y + 1}" width="{cw - 1.5:.1f}" height="{row_h - 3}" rx="2" fill="{fill}" '
                         f'data-k="{en}" data-kr="{ru}" data-ye="{ye}" data-yr="{yr}" data-n="{n}"/>')
    ax = top + len(kinds) * row_h + 4
    for c in [-3000, -2000, -1000, 0, 1000, 1500, 2000]:
        j = cents.index(c)
        x = L + j * cw + cw / 2
        te, tr = (f"{-c} BCE", f"{-c} до н.э.") if c < 0 else (str(c), str(c))
        parts.append(f'<text class="axis lbl-en" x="{x:.1f}" y="{ax + 12}" text-anchor="middle">{te}</text>'
                     f'<text class="axis lbl-ru" x="{x:.1f}" y="{ax + 12}" text-anchor="middle">{tr}</text>')
    stops = "".join(f'<i style="background:{ramp(k / 6)}"></i>' for k in range(7))
    heat = f"""
<figure class="chron">
  <div class="chron-wrap">
    <svg viewBox="0 0 {W} {ax + 20}" role="img" aria-label="Wikidata events per century by kind, 3000 BCE to today">{"".join(parts)}</svg>
    <div class="map-tip" hidden></div>
  </div>
  <figcaption class="map-legend">{T("Events per century:", "Событий за век:")} <span class="ramp">1 {stops} {mx}</span>
    <span class="lg-note">{T("log scale; empty = none recorded", "логарифмическая шкала; пусто — ничего не записано")}</span></figcaption>
  <script>
  (function () {{
    var wrap = document.currentScript.parentNode.querySelector('.chron-wrap'), tip = wrap.querySelector('.map-tip');
    wrap.addEventListener('mousemove', function (e) {{
      var c = e.target.closest('rect');
      if (!c) {{ tip.hidden = true; return; }}
      var ru = document.documentElement.dataset.lang === 'ru', r = wrap.getBoundingClientRect();
      tip.innerHTML = '<b>' + (ru ? c.dataset.kr : c.dataset.k) + '</b><br>' + (ru ? 'век с ' + c.dataset.yr : 'century from ' + c.dataset.ye)
        + ': <b>' + c.dataset.n + '</b>';
      tip.style.left = Math.min(e.clientX - r.left + 14, r.width - 220) + 'px';
      tip.style.top = (e.clientY - r.top + 14) + 'px';
      tip.hidden = false;
    }});
    wrap.addEventListener('mouseleave', function () {{ tip.hidden = true; }});
  }})();
  </script>
</figure>"""
    dec = w["decades"]
    series = [{"name_en": WD_NAMES[k][0], "name_ru": WD_NAMES[k][1], "colour": WD_COLOURS[k],
               "pts": [[y, v] for y, v in zip(dec, w["dec"][k])]} for k in WD_COLOURS]
    dchart = svg_lines(series, (1700, 2020), (0, 100), [1700, 1750, 1800, 1850, 1900, 1950, 2000], [0, 20, 40, 60, 80, 100],
                       h=280, w=1000)
    legend = "".join(f'<span><i class="sw" style="background:{WD_COLOURS[k]}"></i>{T(*WD_NAMES[k])}</span> ' for k in WD_COLOURS)
    dchart = f'<p class="map-legend">{legend}</p>' + dchart
    dchart = dchart.replace("x.toFixed(1) + (ru ? ' г.' : ' y')", "x.toFixed(1)")
    rows = []
    for k in kinds:
        tops = ", ".join(f'{html.escape(e["en"])} ({year_txt(int(e["year"]))[0]})' for e in w["kinds"][k]["top"][:3])
        tops_ru = ", ".join(f'{html.escape(e["ru"] or e["en"])} ({year_txt(int(e["year"]))[1]})' for e in w["kinds"][k]["top"][:3])
        rows.append(f'<tr><td>{T(*WD_NAMES[k])}</td><td>{w["kinds"][k]["n"]}</td><td class="list">{T(tops, tops_ru)}</td></tr>')
    l = w["life"]
    return {"wd_heat": heat, "wd_dec": dchart, "wd_top": "\n".join(rows), "wd_n": f'{w["n"]:,}'.replace(",", " "),
            "wd_since1800": w["since1800"], "wd_life": l["median"], "wd_life_q1": l["q1"], "wd_life_q3": l["q3"],
            "wd_life_n": l["n"], "wd_old": w["life_pre1500"]["median"]}


# --- Chronicle: repeats and cycles --------------------------------------------------------------------------------
CYC = ROOT / "results" / "cycles" / "summary.json"
CYC_NAMES = {"seshat": ("States' population, 21 areas (Seshat)", "Население государств, 21 район (Seshat)", "Turchin's secular cycles, 200–300 y", "вековые циклы Турчина, 200–300 лет"),
             "war": ("Wars started per year, 1700–2019 (Wikidata)", "Начало войн по годам, 1700–2019 (Wikidata)", "", ""),
             "state_ended": ("States ending per year, 1700–2019 (Wikidata)", "Исчезновение государств по годам, 1700–2019 (Wikidata)", "", ""),
             "stocks": ("US stocks after inflation, 1871–2025 (Shiller)", "Акции США после инфляции, 1871–2025 (Шиллер)", "Kondratiev long waves, ~50 y", "длинные волны Кондратьева, ~50 лет"),
             "cape": ("US stock valuation CAPE, 1881–2025 (Shiller)", "Оценка акций США CAPE, 1881–2025 (Шиллер)", "", "")}


def cycles_html(c: dict) -> dict:
    keys = ["cy_charts", "cy_table", "cy_pass", "cy_n", "cy_cv", "cy_gaps", "cy_gap_med", "cy_gap_min", "cy_gap_max",
            "cy_pow3", "cy_pow2", "cy_reps"]
    if not c:
        return {k: "" for k in keys}
    charts, rows = [], []
    for x in c["series"]:
        en, ru, hen, hru = CYC_NAMES[x["key"]]
        pts = x["pts"]
        ymax = max(4, math.ceil(max(max(r for _, r, _ in pts), max(q for _, _, q in pts))))
        xr = (pts[0][0], pts[-1][0])
        span = xr[1] - xr[0]
        stepx = 200 if span > 500 else (20 if span > 60 else 10)
        xt = list(range(int(math.ceil(xr[0] / stepx) * stepx), int(xr[1]) + 1, stepx))
        ch = svg_lines([{"name_en": "chance, 95%", "name_ru": "случайность, 95%", "colour": "#8ba3b8", "width": 1,
                         "pts": [[g, q] for g, _, q in pts]},
                        {"name_en": "strength", "name_ru": "сила", "colour": "#3987e5", "pts": [[g, r] for g, r, _ in pts]}],
                       xr, (0, ymax), xt, list(range(0, ymax + 1)), w=520, h=220, unit=("×", "×"))
        ch = ch.replace("Math.floor(x)", "(Math.round(x) + (ru ? ' лет' : ' y'))")
        ok = x["p_global"] < 0.05
        verdict = T("a rhythm beyond chance", "ритм сверх случайности") if ok else T("not beyond chance", "не сверх случайности")
        hint = f'<span class="lg-note">· {T("idea:", "идея:")} {T(hen, hru)}</span>' if hen else ""
        charts.append(f'<div><p class="cy-title">{T(en, ru)} {hint}</p>{ch}</div>')
        rows.append(f'<tr><td class="list">{T(en, ru)}</td><td>{T(str(x["best_period"]) + " y", str(x["best_period"]) + " лет")}</td>'
                    f'<td>×{x["ratio"]:.1f}</td><td>×{x["q95"]:.1f}</td><td>{x["p_global"]:.2f}</td><td class="list">{verdict}</td></tr>')
    f = c["falls"]
    return {"cy_charts": '<div class="cyc-grid">' + "".join(charts) + "</div>", "cy_table": "\n".join(rows),
            "cy_pass": sum(x["p_global"] < 0.05 for x in c["series"]), "cy_n": len(c["series"]), "cy_cv": f'{f["cv"]:.2f}',
            "cy_gaps": f["gaps"], "cy_gap_med": f["median"], "cy_gap_min": f["min"], "cy_gap_max": f'{f["max"]:,}'.replace(",", " "),
            "cy_pow3": c["power"]["third"], "cy_pow2": c["power"]["half"], "cy_reps": f'{c["reps"]:,}'.replace(",", " ")}


# --- Dynamics: regimes of the economy -----------------------------------------------------------------------------
RGM = ROOT / "results" / "regimes" / "summary.json"
RG_NAMES = {"recovery": ("Recovery", "Восстановление", "growth ↑ inflation ↓", "рост ↑ инфляция ↓"),
            "overheating": ("Overheating", "Перегрев", "growth ↑ inflation ↑", "рост ↑ инфляция ↑"),
            "stagflation": ("Stagflation", "Стагфляция", "growth ↓ inflation ↑", "рост ↓ инфляция ↑"),
            "slowdown": ("Slowdown", "Спад", "growth ↓ inflation ↓", "рост ↓ инфляция ↓")}
RG_COLOURS = {"recovery": "#199e70", "overheating": "#d95926", "stagflation": "#c98500", "slowdown": "#3987e5"}
RG_TIP_JS = """
  <script>
  (function () {{
    var wrap = document.currentScript.parentNode.querySelector('.chron-wrap'), tip = wrap.querySelector('.map-tip');
    wrap.addEventListener('mousemove', function (e) {{
      var c = e.target.closest('rect[data-e]');
      if (!c) {{ tip.hidden = true; return; }}
      var ru = document.documentElement.dataset.lang === 'ru', r = wrap.getBoundingClientRect();
      tip.innerHTML = ru ? c.dataset.r : c.dataset.e;
      tip.style.left = Math.min(e.clientX - r.left + 14, r.width - 240) + 'px';
      tip.style.top = (e.clientY - r.top + 14) + 'px';
      tip.hidden = false;
    }});
    wrap.addEventListener('mouseleave', function () {{ tip.hidden = true; }});
  }})();
  </script>"""


def rg_legend() -> str:
    return "".join(f'<span><i class="sw" style="background:{RG_COLOURS[k]}"></i>{T(v[0], v[1])} <span class="lg-note">{T(v[2], v[3])}</span></span> '
                   for k, v in RG_NAMES.items())


def regimes_html(r: dict) -> dict:
    keys = ["rg_strip", "rg_table", "rg_test", "rg_world", "rg_ctry", "rg_ctry_head", "rg_now", "rg_now_ru", "rg_since", "rg_g", "rg_g6",
            "rg_i", "rg_i6", "rg_st_stag", "rg_st_best", "rg_wf", "rg_buy", "rg_wf_from", "rg_picks", "rg_fc", "rg_fc_stag", "rg_to"]
    if not r:
        return {k: "" for k in keys}
    u, w = r["us"], r["world"]
    # 1. US strip, one cell per month
    strip = u["strip"]
    W, L, Rr, H = 1000, 10, 10, 46
    to_x = lambda ym: int(ym[:4]) + (int(ym[5:7]) - 1) / 12
    x0, x1 = to_x(strip[0][0]), to_x(strip[-1][0]) + 1 / 12
    tx = lambda x: L + (x - x0) / (x1 - x0) * (W - L - Rr)
    parts, k0 = [], 0
    for k in range(1, len(strip) + 1):  # merge runs
        if k == len(strip) or strip[k][1] != strip[k0][1]:
            reg = strip[k0][1]
            a, b = strip[k0][0], strip[k - 1][0]
            en, ru = RG_NAMES[reg][:2]
            parts.append(f'<rect x="{tx(to_x(a)):.2f}" y="4" width="{max(0.6, tx(to_x(b) + 1 / 12) - tx(to_x(a))):.2f}" height="26" '
                         f'fill="{RG_COLOURS[reg]}" data-e="<b>{en}</b><br>{a} – {b}" data-r="<b>{ru}</b><br>{a} – {b}"/>')
            k0 = k
    for y in range(1920, 2030, 10):
        if x0 <= y <= x1:
            parts.append(f'<text class="axis" x="{tx(y):.1f}" y="{H - 2}" text-anchor="middle">{y}</text>')
    strip_svg = f"""
<figure class="chron rg">
  <div class="chron-wrap">
    <svg viewBox="0 0 {W} {H}" role="img" aria-label="US economic regime month by month since 1920">{"".join(parts)}</svg>
    <div class="map-tip" hidden></div>
  </div>
  <figcaption class="map-legend">{rg_legend()}</figcaption>{RG_TIP_JS}
</figure>"""
    # 2. table by regime
    rows = []
    for k, v in u["regimes"].items():
        en, ru, hen, hru = RG_NAMES[k]
        kn, hs = v["known"], v["hindsight"]
        home = ' class="home"' if k == u["now"] else ""
        rows.append(f'<tr{home}><td><i class="sw" style="background:{RG_COLOURS[k]}"></i>{T(en, ru)}{" ◀ " + T("now", "сейчас") if k == u["now"] else ""}'
                    f'<br><span class="lg-note">{T(hen, hru)}</span></td><td>{v["share"]}%</td><td>{v["median_months"]}</td>'
                    f'<td>{kn["stocks"]:+.1f}%</td><td>{kn["bonds"]:+.1f}%</td><td>{kn["cash"]:+.1f}%</td><td>{hs["stocks"]:+.1f}%</td></tr>')
    t = u["test"]
    trows = []
    for key, en, ru in [("regime", "Regime rule: hold what did best in this regime before", "Правило режимов: держать то, что раньше было лучше в этом режиме"),
                        ("stocks", "Just hold stocks", "Просто держать акции"), ("mix", "60% stocks, 40% bonds", "60% акций, 40% облигаций"),
                        ("bonds", "Just hold bonds", "Просто держать облигации"), ("cash", "Cash (3-month bills)", "Наличные (3-месячные векселя)")]:
        trows.append(f'<tr class="{"home" if key == "regime" else ""}"><td>{T(en, ru)}</td><td>{t[key]["cagr"]:+.1f}%</td><td>{t[key]["maxdd"]}%</td></tr>')
    # 3. world: stacked columns, share of world GDP by regime
    sh = [x for x in w["share"] if x["year"] <= w["first_forecast"]]
    W2, H2, L2, B2 = 1000, 200, 40, 22
    cw = (W2 - L2 - 10) / len(sh)
    ty = lambda v: 6 + (100 - v) / 100 * (H2 - 6 - B2)
    p2 = [f'<line class="grid" x1="{L2}" x2="{W2 - 10}" y1="{ty(v):.1f}" y2="{ty(v):.1f}"/><text class="axis" x="{L2 - 6}" y="{ty(v) + 4:.1f}" text-anchor="end">{v}%</text>'
          for v in (0, 50, 100)]
    for j, x in enumerate(sh):
        acc = 0
        tip_e = f'<b>{x["year"]}{" (IMF forecast)" if x["forecast"] else ""}</b>' + "".join(f'<br>{RG_NAMES[k][0]}: {x[k]:.0f}%' for k in RG_NAMES)
        tip_r = f'<b>{x["year"]}{" (прогноз МВФ)" if x["forecast"] else ""}</b>' + "".join(f'<br>{RG_NAMES[k][1]}: {x[k]:.0f}%' for k in RG_NAMES)
        for k in RG_NAMES:
            v = x[k]
            if v > 0:
                p2.append(f'<rect x="{L2 + j * cw + 1:.1f}" y="{ty(acc + v):.1f}" width="{cw - 2:.1f}" height="{max(0.5, ty(acc) - ty(acc + v) - 1):.1f}" '
                          f'fill="{RG_COLOURS[k]}" fill-opacity="{0.55 if x["forecast"] else 1}" data-e="{html.escape(tip_e)}" data-r="{html.escape(tip_r)}"/>')
            acc += v
        if (x["year"] % 5 == 0 and x["year"] < w["first_forecast"] - 2) or x["forecast"]:
            p2.append(f'<text class="axis" x="{L2 + j * cw + cw / 2:.1f}" y="{H2 - 6}" text-anchor="middle">{x["year"]}{"*" if x["forecast"] else ""}</text>')
    world_svg = f"""
<figure class="chron rg">
  <div class="chron-wrap">
    <svg viewBox="0 0 {W2} {H2}" role="img" aria-label="Share of world GDP in each regime, by year">{"".join(p2)}</svg>
    <div class="map-tip" hidden></div>
  </div>
  <figcaption class="map-legend">{rg_legend()} <span class="lg-note">* {T("IMF forecast, paler", "прогноз МВФ, бледнее")}</span></figcaption>{RG_TIP_JS}
</figure>"""
    # 4. countries
    show = w["show"]
    head = "".join(f'<th>{y}{"*" if y >= w["first_forecast"] else ""}</th>' for y in show)
    crow = []
    for c in w["rows"]:
        en, ru = NAMES.get(c["iso3"], (c["iso3"], c["iso3"]))
        cells = []
        for reg, g, i in zip(c["regs"], c["g"], c["i"]):
            if not reg:
                cells.append("<td>—</td>")
                continue
            ren, rru = RG_NAMES[reg][:2]
            cells.append(f'<td class="list"><i class="sw" style="background:{RG_COLOURS[reg]}"></i>{T(ren, rru)}'
                         f'<br><span class="lg-note">{T("growth", "рост")} {g:+.1f}% · {T("infl.", "инфл.")} {i:.1f}%</span></td>')
        crow.append(f'<tr class="{"home" if c["iso3"] in HOME else ""}"><td>{T(en, ru)}</td>{"".join(cells)}</tr>')
    best = max((v["known"]["stocks"], k) for k, v in u["regimes"].items())
    fc = next(x for x in w["share"] if x["year"] == w["first_forecast"])
    return {"rg_strip": strip_svg, "rg_table": "\n".join(rows), "rg_test": "\n".join(trows), "rg_world": world_svg,
            "rg_ctry": "\n".join(crow), "rg_ctry_head": head, "rg_now": RG_NAMES[u["now"]][0].lower(), "rg_now_ru": RG_NAMES[u["now"]][1].lower(),
            "rg_since": u["now_since"], "rg_g": u["now_g"], "rg_g6": u["now_g6"], "rg_i": u["now_i"], "rg_i6": u["now_i6"],
            "rg_st_stag": f'{u["regimes"]["stagflation"]["known"]["stocks"]:+.1f}', "rg_st_best": f'{best[0]:+.1f}',
            "rg_wf": f'{t["regime"]["cagr"]:.1f}', "rg_buy": f'{t["stocks"]["cagr"]:.1f}', "rg_wf_from": t["from"][:4],
            "rg_picks": t["picks"]["stocks"], "rg_fc": w["first_forecast"], "rg_fc_stag": f'{fc["stagflation"]:.0f}', "rg_to": u["to"]}


# --- People: moods ------------------------------------------------------------------------------------------------
MOOD = ROOT / "results" / "moods" / "summary.json"


def moods_html(m: dict) -> dict:
    keys = ["md_charts", "md_news", "md_tests", "md_fifths", "md_sent", "md_sent_asof", "md_sent_med", "md_sent_min", "md_sent_min_d",
            "md_epu", "md_epu_pct", "md_epu_max", "md_epu_max_d", "md_ml", "md_tl", "md_tone_pct", "md_g_from", "md_fifths_to",
            "md_low5", "md_rest_lo", "md_rest_hi", "md_low5_ep"]
    if not m:
        return {k: "" for k in keys}
    to_x = lambda ym: int(ym[:4]) + (int(ym[5:7]) - 1) / 12 + (int(ym[8:10]) / 365 if len(ym) > 7 else 0)
    se, ep, g = m["sent"], m["epu"], m["gdelt"]
    c1 = svg_lines([{"name_en": "consumer sentiment", "name_ru": "настроение потребителей", "colour": "#3987e5",
                     "pts": [[round(to_x(t), 3), v] for t, v in se["series"]]},
                    {"name_en": "median", "name_ru": "медиана", "colour": "#8ba3b8", "width": 1,
                     "pts": [[1952.8, se["median"]], [to_x(se["asof"]), se["median"]]]}],
                   (1952, 2028), (40, 120), [1960, 1980, 2000, 2020], [40, 60, 80, 100, 120], w=520, h=220)
    c2 = svg_lines([{"name_en": "uncertainty", "name_ru": "неопределённость", "colour": "#d95926",
                     "pts": [[round(to_x(t), 3), v] for t, v in ep["series"]]}],
                   (1985, 2028), (0, 500), [1990, 2000, 2010, 2020], [0, 100, 200, 300, 400, 500], w=520, h=220)
    charts = (f'<div class="cyc-grid"><div><p class="cy-title">{T("US consumer sentiment (University of Michigan), 1966 = 100", "Настроение потребителей США (Мичиганский университет), 1966 = 100")}</p>{c1}</div>'
              f'<div><p class="cy-title">{T("Economic policy uncertainty in US newspapers (1985–2009 average = 100)", "Экономическая неопределённость в газетах США (среднее 1985–2009 = 100)")}</p>{c2}</div></div>')
    c3 = svg_lines([{"name_en": "tone", "name_ru": "тон", "colour": "#199e70", "pts": [[round(to_x(t), 3), v] for t, v in g["tone"]]},
                    {"name_en": "zero", "name_ru": "ноль", "colour": "#8ba3b8", "width": 1, "pts": [[2017, 0], [2027, 0]]}],
                   (2017, 2027), (-3, 2), [2017, 2019, 2021, 2023, 2025, 2027], [-3, -2, -1, 0, 1, 2], w=520, h=220)
    ymax = max(1, math.ceil(max(v for _, v in g["rec"] + g["inf"])))
    c4 = svg_lines([{"name_en": "recession", "name_ru": "рецессия", "colour": "#c98500", "pts": [[round(to_x(t), 3), v] for t, v in g["rec"]]},
                    {"name_en": "inflation", "name_ru": "инфляция", "colour": "#d55181", "pts": [[round(to_x(t), 3), v] for t, v in g["inf"]]}],
                   (2017, 2027), (0, ymax), [2017, 2019, 2021, 2023, 2025, 2027], list(range(0, ymax + 1)), w=520, h=220, unit=("%", "%"))
    leg = (f'<span><i class="sw" style="background:#c98500"></i>{T("recession", "рецессия")}</span> '
           f'<span><i class="sw" style="background:#d55181"></i>{T("inflation", "инфляция")}</span>')
    news = (f'<div class="cyc-grid"><div><p class="cy-title">{T("Tone of world news about the economy, weekly (below zero = gloomy)", "Тон мировых новостей об экономике, по неделям (ниже нуля — мрачно)")}</p>{c3}</div>'
            f'<div><p class="cy-title">{T("Share of world news mentioning…", "Доля мировых новостей, где упоминается…")} <span class="map-legend">{leg}</span></p>{c4}</div></div>')
    t, gg = m["tests"], m["gdelt"]
    rows = []
    for en, ru, x, col in [("Stock returns → sentiment, next 12 months", "Доходность акций → настроение, следующие 12 мес.", t["stocks_lead"], "#3987e5"),
                           ("Sentiment → stock returns, next 12 months", "Настроение → доходность акций, следующие 12 мес.", t["sent_leads_stocks"], "#d95926"),
                           ("Economy (industry) → sentiment, next 12 months", "Экономика (промышленность) → настроение, следующие 12 мес.", t["economy_leads_sent"], "#3987e5"),
                           ("Sentiment → economy (industry), next 12 months", "Настроение → экономика (промышленность), следующие 12 мес.", t["sent_leads_economy"], "#d95926"),
                           ("Market week → news tone next week", "Неделя рынка → тон новостей на следующей неделе", gg["market_leads"], "#3987e5"),
                           ("News tone week → market next week", "Тон новостей за неделю → рынок на следующей неделе", gg["tone_leads"], "#d95926")]:
        rows.append(f'<tr><td class="list">{T(en, ru)}</td><td class="dyn">{lead_bar(x, col)}</td><td>{x["n"]}</td></tr>')
    fr = []
    for k, f in enumerate(m["fifths"]):
        lab = [T("gloomiest", "самые мрачные"), "", "", "", T("happiest", "самые радостные")][k]
        fr.append(f'<tr><td>{f["lo"]:.0f}–{f["hi"]:.0f} {("· " + lab) if lab else ""}</td><td>{f["median"]:+.1f}%</td><td>{f["neg"]}%</td><td>{f["episodes"]}</td></tr>')
    rest = [f["median"] for f in m["fifths"][1:]]
    return {"md_charts": charts, "md_news": news, "md_tests": "\n".join(rows), "md_fifths": "\n".join(fr),
            "md_sent": se["now"], "md_sent_asof": se["asof"], "md_sent_med": se["median"], "md_sent_min": se["min"], "md_sent_min_d": se["min_date"],
            "md_epu": f'{ep["now"]:.0f}', "md_epu_pct": ep["pct"], "md_epu_max": f'{ep["max"]:.0f}', "md_epu_max_d": ep["max_date"],
            "md_ml": f'{gg["market_leads"]["beta"]:+.2f}', "md_tl": f'{gg["tone_leads"]["beta"]:+.2f}', "md_tone_pct": gg["tone_pct"],
            "md_g_from": gg["from"][:4], "md_fifths_to": m["fifths_to"], "md_low5": f'{m["fifths"][0]["median"]:+.1f}',
            "md_rest_lo": f'{min(rest):+.1f}', "md_rest_hi": f'{max(rest):+.1f}', "md_low5_ep": m["fifths"][0]["episodes"]}


# --- Industries: economic complexity (Atlas) --------------------------------------------------------------------------
CPX = ROOT / "results" / "complexity" / "summary.json"
CPX_HOME = {"CHE": "#3987e5", "UKR": "#c98500", "CHN": "#d95926", "RUS": "#d55181", "USA": "#199e70", "DEU": "#9085e9"}


def complexity_html(c: dict) -> dict:
    keys = ["cx_chart", "cx_test", "cx_top", "cx_moves", "cx_behind", "cx_rho", "cx_mom", "cx_cu", "cx_bias", "cx_mae", "cx_y0",
            "cx_y1", "cx_n", "cx_nc", "cx_year", "cx_ncountries", "cx_beat", "cx_miss", "cx_home"]
    if not c:
        return {k: "" for k in keys}
    N = c["names"]
    nm = lambda i: T(*N.get(i, [i, i]))
    now = c["now"]
    series = [{"name_en": N[k][0], "name_ru": N[k][1], "colour": col, "pts": v["series"]} for k, col in CPX_HOME.items()
              if (v := now["home"].get(k))]
    chart = svg_lines(series, (1995, 2024), (1, 80), [1995, 2000, 2005, 2010, 2015, 2020, 2024], [1, 20, 40, 60, 80],
                      w=1000, h=260, rev=True, label_x=True)
    sc, ci = c["score"], c["ci"]
    rows = []
    for k, en, ru, col in [("projection", "Harvard projection (know-how vs income)", "Прогноз Гарварда (знания против дохода)", "#d95926"),
                           ("momentum", "Momentum: the last 10 years go on", "Инерция: последние 10 лет продолжаются", "#3987e5"),
                           ("catch_up", "Catch-up: poorer countries grow faster", "Догоняние: бедные растут быстрее", "#3987e5"),
                           ("eci", "Complexity alone (ECI)", "Одна сложность (ECI)", "#3987e5")]:
        x = {"beta": sc[k], "lo": ci[k][0], "hi": ci[k][1], "sig": ci[k][0] > 0 or ci[k][1] < 0}
        rows.append(f'<tr><td class="list">{T(en, ru)}</td><td class="dyn">{lead_bar(x, col, 0.6)}</td></tr>')
    top = ", ".join(f'{r[1]}. {nm(r[0])}' for r in now["top"][:10])
    mv = []
    for r in now["climb"][:5]:
        mv.append(f'<tr><td>{nm(r[0])}</td><td>{r[1]}</td><td>{r[2]}</td><td class="pos">+{r[1] - r[2]}</td></tr>')
    for r in now["fall"][:5]:
        mv.append(f'<tr><td>{nm(r[0])}</td><td>{r[1]}</td><td>{r[2]}</td><td class="neg">{r[1] - r[2]}</td></tr>')
    behind = ", ".join(nm(i) for i, _ in c["behind"][:7])
    fmt3 = lambda r: f'{nm(r[0])} ({r[1]:+.1f} → {r[2]:+.1f})'
    h = now["home"]
    home = T(f'Switzerland is No.{h["CHE"]["rank"]} (No.{h["CHE"]["rank2000"]} in 2000); Ukraine No.{h["UKR"]["rank"]} (No.{h["UKR"]["rank2000"]}); Russia fell from No.{h["RUS"]["rank2000"]} to No.{h["RUS"]["rank"]}; China rose from No.{h["CHN"]["rank2000"]} to No.{h["CHN"]["rank"]}.',
             f'Швейцария — №{h["CHE"]["rank"]} (в 2000 году №{h["CHE"]["rank2000"]}); Украина — №{h["UKR"]["rank"]} (№{h["UKR"]["rank2000"]}); Россия упала с №{h["RUS"]["rank2000"]} до №{h["RUS"]["rank"]}; Китай поднялся с №{h["CHN"]["rank2000"]} до №{h["CHN"]["rank"]}.')
    return {"cx_chart": chart, "cx_test": "\n".join(rows), "cx_top": top, "cx_moves": "\n".join(mv), "cx_behind": behind,
            "cx_rho": f'{sc["projection"]:.2f}', "cx_mom": f'{sc["momentum"]:.2f}', "cx_cu": f'{sc["catch_up"]:.2f}',
            "cx_bias": f'{c["bias"]:+.1f}', "cx_mae": f'{c["mae"]:.1f}', "cx_y0": c["start_years"][0], "cx_y1": c["start_years"][1],
            "cx_n": c["n"], "cx_nc": c["countries"], "cx_year": now["year"], "cx_ncountries": now["n"],
            "cx_beat": ", ".join(fmt3(r) for r in c["scatter"]["beat"][:4]), "cx_miss": ", ".join(fmt3(r) for r in c["scatter"]["miss"][:4]),
            "cx_home": home}


# --- Then & Now #1: bubbles ---------------------------------------------------------------------------------------
TN = ROOT / "results" / "then_now" / "bubbles.json"
TN_COLOURS = {"1929": "#3987e5", "1966": "#d95926", "2000": "#199e70", "2021": "#c98500", "now": "#e6f0f8"}
TN_COLOURS.update({str(y): "#e6f0f8" for y in range(2023, 2100)})  # the recent high is marked like "today"


def svg_lines(series: list[dict], xr: tuple, yr: tuple, xticks: list, yticks: list, log: bool = False,
              w: int = 1000, h: int = 300, x_fmt=lambda v: str(v), unit: tuple = ("", ""), label_x=None, rev: bool = False) -> str:
    """Small line chart: series = [{key, name_en, name_ru, colour, pts:[[x, y]], width}], crosshair tooltip with all values."""
    L, R, Tp, B = 52, 70, 12, 26
    tx = lambda x: L + (x - xr[0]) / (xr[1] - xr[0]) * (w - L - R)
    f = (lambda v: math.log10(v)) if log else (lambda v: v)
    ty = lambda y: Tp + (f(yr[1]) - f(max(y, yr[0]))) / (f(yr[1]) - f(yr[0])) * (h - Tp - B)
    if rev:  # rank charts: 1 at the top
        ty = lambda y: Tp + (f(max(y, yr[0])) - f(yr[0])) / (f(yr[1]) - f(yr[0])) * (h - Tp - B)
    p = []
    for y in yticks:
        p.append(f'<line class="grid" x1="{L}" x2="{w - R}" y1="{ty(y):.1f}" y2="{ty(y):.1f}"/>'
                 f'<text class="axis" x="{L - 6}" y="{ty(y) + 4:.1f}" text-anchor="end">{y:g}</text>')
    for x in xticks:
        p.append(f'<text class="axis" x="{tx(x):.1f}" y="{h - 8}" text-anchor="middle">{x_fmt(x)}</text>')
    data, ends = [], []
    for s in series:
        d = "M" + " L".join(f"{tx(x):.1f},{ty(y):.1f}" for x, y in s["pts"])
        p.append(f'<path class="sline" d="{d}" style="stroke:{s["colour"]};stroke-width:{s.get("width", 2)}"/>')
        if label_x is not None:
            x, y = s["pts"][-1]
            ends.append([ty(y) + 4, tx(x) + 6, s])
        data.append({"en": s["name_en"], "ru": s["name_ru"], "c": s["colour"], "p": s["pts"]})
    ends.sort(key=lambda e: e[0])
    for i in range(1, len(ends)):  # keep end labels at least 12px apart
        if ends[i][1] > w - R - 40 and ends[i - 1][1] > w - R - 40:
            ends[i][0] = max(ends[i][0], ends[i - 1][0] + 12)
    for ly, lx, s in ends:
        p += [f'<text class="val {c}" x="{lx:.1f}" y="{ly:.1f}" style="fill:{s["colour"]}">{html.escape(n)}</text>'
              for c, n in (("lbl-en", s["name_en"]), ("lbl-ru", s["name_ru"]))]
    js = json.dumps({"s": data, "L": L, "R": R, "W": w, "x0": xr[0], "x1": xr[1], "u": unit}).replace("[[", "[ [").replace("]]", "] ]")
    return f"""
<div class="chron-wrap tn-chart">
  <svg viewBox="0 0 {w} {h}" role="img">{"".join(p)}<line class="xhair" x1="0" x2="0" y1="{Tp}" y2="{h - B}" visibility="hidden"/></svg>
  <div class="map-tip" hidden></div>
  <script>
  (function () {{
    var D = {js}, wrap = document.currentScript.parentNode, svg = wrap.querySelector('svg'), tip = wrap.querySelector('.map-tip'),
        xh = svg.querySelector('.xhair');
    function near(p, x) {{ var b = null, bd = 1e9; for (var i = 0; i < p.length; i++) {{ var d = Math.abs(p[i][0] - x); if (d < bd) {{ bd = d; b = p[i]; }} }}
      return bd <= (D.x1 - D.x0) / 150 ? b : null; }}
    wrap.addEventListener('mousemove', function (e) {{
      var pt = svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY;
      var q = pt.matrixTransform(svg.getScreenCTM().inverse());
      if (q.x < D.L || q.x > D.W - D.R) {{ tip.hidden = true; xh.setAttribute('visibility', 'hidden'); return; }}
      var x = D.x0 + (q.x - D.L) / (D.W - D.L - D.R) * (D.x1 - D.x0), ru = document.documentElement.dataset.lang === 'ru', h = '';
      D.s.forEach(function (s) {{ var b = near(s.p, x); if (b) h += '<br><i class="sw" style="background:' + s.c + '"></i>' + (ru ? s.ru : s.en) + ': <b>' + b[1] + '</b>' + (ru ? D.u[1] : D.u[0]); }});
      if (!h) {{ tip.hidden = true; return; }}
      xh.setAttribute('x1', q.x); xh.setAttribute('x2', q.x); xh.setAttribute('visibility', 'visible');
      tip.innerHTML = '<b>' + (Math.abs(x) < 50 ? (x >= 0 ? '+' : '') + x.toFixed(1) + (ru ? ' г.' : ' y') : Math.floor(x)) + '</b>' + h;
      var r = wrap.getBoundingClientRect();
      tip.style.left = Math.min(e.clientX - r.left + 14, r.width - 220) + 'px'; tip.style.top = (e.clientY - r.top + 14) + 'px'; tip.hidden = false;
    }});
    wrap.addEventListener('mouseleave', function () {{ tip.hidden = true; xh.setAttribute('visibility', 'hidden'); }});
  }})();
  </script>
</div>"""


def then_now_html(t: dict) -> dict:
    keys = ["tn_cape", "tn_paths", "tn_buckets", "tn_peaks", "tn_now", "tn_pct", "tn_median", "tn_asof", "tn_corr", "tn_fwd_last",
            "tn_high", "tn_high_date", "tn_above30"]
    if not t:
        return {k: "" for k in keys}
    to_x = lambda ym: int(ym[:4]) + (int(ym[5:7]) - 1) / 12
    cape = [[round(to_x(ym), 3), v] for ym, v in t["cape"]]
    med = t["median"]
    cape_chart = svg_lines([{"name_en": "CAPE", "name_ru": "CAPE", "colour": "#3987e5", "pts": cape},
                            {"name_en": "median", "name_ru": "медиана", "colour": "#8ba3b8", "width": 1,
                             "pts": [[cape[0][0], med], [cape[-1][0], med]]}],
                           (1880, 2028), (0, 50), [1880, 1900, 1920, 1940, 1960, 1980, 2000, 2020], [0, 10, 20, 30, 40, 50],
                           h=280)
    # peak markers: insert labelled dots
    L, R, w, h, Tp, B = 52, 70, 1000, 280, 12, 26
    tx = lambda x: L + (x - 1880) / (2028 - 1880) * (w - L - R)
    ty = lambda y: Tp + (50 - y) / 50 * (h - Tp - B)
    marks = "".join(f'<circle cx="{tx(to_x(p["date"])):.1f}" cy="{ty(p["cape"]):.1f}" r="4" fill="{TN_COLOURS[p["label"]]}"/>'
                    f'<text class="val" x="{tx(to_x(p["date"])):.1f}" y="{ty(p["cape"]) - 9:.1f}" text-anchor="middle">{p["label"]}: {p["cape"]}</text>'
                    for p in t["peaks"] + ([t["high"]] if t.get("high") else []))
    xn = tx(to_x(t["asof"]))
    marks += (f'<circle cx="{xn:.1f}" cy="{ty(t["cape_now"]):.1f}" r="5" fill="#e6f0f8"/>'
              f'<text class="val lbl-en" x="{xn + 8:.1f}" y="{ty(t["cape_now"]) + 4:.1f}">now {t["cape_now"]}</text>'
              f'<text class="val lbl-ru" x="{xn + 8:.1f}" y="{ty(t["cape_now"]) + 4:.1f}">сейчас {t["cape_now"]}</text>'
              f'<text class="val" x="{w - R + 4}" y="{ty(med) + 4:.1f}" style="fill:#8ba3b8">{med}</text>')
    cape_chart = cape_chart.replace('<line class="xhair"', marks + '<line class="xhair"', 1)
    series = []
    for p in t["paths"]:
        now = p["label"] == "now"
        series.append({"name_en": "today" if now else f'{p["label"]} peak', "name_ru": "сегодня" if now else f'пик {p["label"]}',
                       "colour": TN_COLOURS[p["label"]], "width": 3 if now else 2, "pts": p["pts"]})
    paths_chart = svg_lines(series, (-5, 10), (20, 200), [-5, -2, 0, 2, 5, 8, 10], [20, 30, 50, 70, 100, 150, 200], log=True,
                            h=320, x_fmt=lambda v: ("0" if v == 0 else f"{v:+d}"), unit=("", ""), label_x=True)
    rows = []
    lim = 20
    pos = lambda v: 50 + 50 * max(-lim, min(lim, v)) / lim
    for b in t["buckets"]:
        hit = b["lo"] <= t["cape_now"] < b["hi"]
        rng = f"{b['lo']}–{b['hi']}" if b["hi"] < 99 else f"{b['lo']}+"
        lo, hi, m = pos(b["p10"]), pos(b["p90"]), pos(b["median"])
        col = "#3987e5" if b["median"] >= 0 else "#e66767"
        bar = (f'<span class="dyn-track"><i class="dyn-bar" style="left:{min(50, m):.1f}%;width:{abs(m - 50):.1f}%;background:{col}"></i>'
               f'<i class="dyn-ci" style="left:{lo:.1f}%;width:{hi - lo:.1f}%"></i></span><span class="dyn-val">{b["median"]:+.1f}%</span>')
        rows.append(f'<tr class="{"home" if hit else ""}"><td>{rng}{" ◀ " + T("today", "сегодня") if hit else ""}</td><td class="dyn">{bar}</td>'
                    f'<td>{b["worst"]:+.1f}%</td><td>{b["best"]:+.1f}%</td><td>{b["neg"]:.0f}%</td><td>{b["episodes"]}</td></tr>')
    peaks = []
    for p in t["paths"][:-1]:
        back = (T(f'{p["back_years"]:.0f} years', f'{p["back_years"]:.0f} лет') if p["back_years"] else T("more than 10 years", "больше 10 лет"))
        ten = "—" if p.get("ten_y") is None else f'{p["ten_y"]:+.1f}%'
        peaks.append(f'<tr><td><i class="sw" style="background:{TN_COLOURS[p["label"]]}"></i>{p["date"]}</td><td>{p["cape"]}</td>'
                     f'<td>{p["drawdown"]}%</td><td>{p["trough"]}</td><td>{back}</td><td>{ten}</td></tr>')
    return {"tn_cape": cape_chart, "tn_paths": paths_chart, "tn_buckets": "\n".join(rows), "tn_peaks": "\n".join(peaks),
            "tn_now": t["cape_now"], "tn_pct": f'{t["pct_now"]:.0f}', "tn_median": med, "tn_asof": t["asof"],
            "tn_corr": t["corr"], "tn_fwd_last": t["fwd_last"],
            "tn_high": t.get("high", {}).get("cape", ""), "tn_high_date": t.get("high", {}).get("date", ""), "tn_above30": t.get("above30", "")}

TN2 = ROOT / "results" / "then_now" / "inflation.json"
TN2_COLOURS = {"1947": "#3987e5", "1970": "#d95926", "2022": "#e6f0f8"}


def inflation_html(t: dict) -> dict:
    keys = ["t2_chart", "t2_waves", "t2_buckets", "t2_periods", "t2_now", "t2_median", "t2_asof", "t2_p70", "t2_p70d", "t2_p20",
            "t2_p20d", "t2_low20", "t2_low20d", "t2_ry", "t2_gs10", "t2_rymin", "t2_rymind", "t2_ry70", "t2_from", "t2_to"]
    if not t:
        return {k: "" for k in keys}
    to_x = lambda ym: int(ym[:4]) + (int(ym[5:7]) - 1) / 12
    infl = [[round(to_x(ym), 3), v] for ym, v in t["infl"]]
    gs = [[round(to_x(ym), 3), v] for ym, v in t["gs10"] if ym >= t["infl"][0][0]]
    chart = svg_lines([{"name_en": "10-year yield", "name_ru": "доходность 10-летних", "colour": "#3987e5", "width": 1.5, "pts": gs},
                       {"name_en": "inflation", "name_ru": "инфляция", "colour": "#d95926", "pts": infl}],
                      (1872, 2028), (-15, 25), [1880, 1900, 1920, 1940, 1960, 1980, 2000, 2020], [-15, -10, -5, 0, 5, 10, 15, 20, 25],
                      h=300, unit=("%", "%"))
    L, R, w, h, Tp, B = 52, 70, 1000, 300, 12, 26
    tx = lambda x: L + (x - 1872) / (2028 - 1872) * (w - L - R)
    ty = lambda y: Tp + (25 - y) / 40 * (h - Tp - B)
    marks = f'<line class="grid" x1="{L}" x2="{w - R}" y1="{ty(0):.1f}" y2="{ty(0):.1f}" style="stroke:#8ba3b8;stroke-opacity:.6"/>'
    for wv in t["waves"]:
        x, y = tx(to_x(wv["peak"])), ty(wv["v"])
        marks += (f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{"#e6f0f8" if wv["label"] == "2022" else "#d95926"}"/>'
                  f'<text class="val" x="{x:.1f}" y="{y - 9:.1f}" text-anchor="middle">{wv["peak"][:4]}: {wv["v"]}%</text>')
    p = t["peak70"]
    marks += (f'<circle cx="{tx(to_x(p["date"])):.1f}" cy="{ty(p["v"]):.1f}" r="4" fill="#d95926"/>'
              f'<text class="val" x="{tx(to_x(p["date"])):.1f}" y="{ty(p["v"]) - 9:.1f}" text-anchor="middle">{p["date"][:4]}: {p["v"]}%</text>')
    xn = tx(to_x(t["asof"]))
    marks += (f'<circle cx="{xn:.1f}" cy="{ty(t["infl_now"]):.1f}" r="5" fill="#e6f0f8"/>'
              f'<text class="val lbl-en" x="{xn + 8:.1f}" y="{ty(t["infl_now"]) + 14:.1f}">now {t["infl_now"]}%</text>'
              f'<text class="val lbl-ru" x="{xn + 8:.1f}" y="{ty(t["infl_now"]) + 14:.1f}">сейчас {t["infl_now"]}%</text>')
    chart = chart.replace('<line class="xhair"', marks + '<line class="xhair"', 1)
    names = {"1947": ("1940s", "1940-е"), "1970": ("1970s", "1970-е"), "2022": ("today", "сегодня")}
    waves = svg_lines([{"name_en": names[wv["label"]][0], "name_ru": names[wv["label"]][1], "colour": TN2_COLOURS[wv["label"]],
                        "width": 3 if wv["label"] == "2022" else 2, "pts": wv["pts"]} for wv in t["waves"]],
                      (-3, 12), (-5, 20), [-3, 0, 3, 6, 9, 12], [-5, 0, 5, 10, 15, 20], h=300,
                      x_fmt=lambda v: ("0" if v == 0 else f"{v:+d}"), unit=("%", "%"), label_x=True)
    lim = 15
    pos = lambda v: 50 + 50 * max(-lim, min(lim, v)) / lim

    def bar(v):
        m = pos(v)
        col = "#3987e5" if v >= 0 else "#e66767"
        return (f'<span class="dyn-track"><i class="dyn-bar" style="left:{min(50, m):.1f}%;width:{abs(m - 50):.1f}%;background:{col}"></i></span>'
                f'<span class="dyn-val">{v:+.1f}%</span>')
    names_b = {"deflation": ("Prices falling", "Цены падали"), "0-3%": ("0–3%", "0–3%"), "3-6%": ("3–6%", "3–6%"), "6%+": ("6% and more", "6% и выше")}
    rows = []
    for b in t["buckets"]:
        hit = b["lo"] <= t["infl_now"] < b["hi"]
        rows.append(f'<tr class="{"home" if hit else ""}"><td>{T(*names_b[b["name"]])}{" ◀ " + T("today", "сегодня") if hit else ""}</td>'
                    f'<td>{b["years"]}</td><td class="dyn">{bar(b["stock"])}</td><td>{b["stock_neg"]}%</td>'
                    f'<td class="dyn">{bar(b["bond"])}</td><td>{b["bond_neg"]}%</td><td>{b["examples"]}</td></tr>')
    per = []
    for q in t["periods"]:
        lab = f'{q["from"]}–{q["to"][:4]}' if q["to"][:4] != t["asof"][:4] else f'{q["from"]}–{q["to"]}'
        per.append(f'<tr><td>{lab}</td><td>{q["years"]:.0f}</td><td>{q["cash_cpi"]:+.1f}%</td><td>{q["stock"]:+.1f}%</td><td>{q["bond"]:+.1f}%</td></tr>')
    w70 = next(wv for wv in t["waves"] if wv["label"] == "2022")
    return {"t2_chart": chart, "t2_waves": waves, "t2_buckets": "\n".join(rows), "t2_periods": "\n".join(per),
            "t2_now": t["infl_now"], "t2_median": t["median"], "t2_asof": t["asof"], "t2_p70": t["peak70"]["v"], "t2_p70d": t["peak70"]["date"],
            "t2_p20": t["peak20"]["v"], "t2_p20d": t["peak20"]["date"], "t2_low20": w70["low_v"], "t2_low20d": w70["low"],
            "t2_ry": f'{t["ry_now"]:+.1f}', "t2_gs10": t["gs10_now"], "t2_rymin": t["ry_min20"]["v"], "t2_rymind": t["ry_min20"]["date"],
            "t2_ry70": t["ry_min70"]["v"], "t2_from": t["years_from"], "t2_to": t["years_to"]}


def energy_html(en_: dict) -> tuple[str, str, str]:
    if not en_:
        return "", "", ""
    years = [str(y) for y in MIX_YEARS] + [str(en_["last"])]
    head = "".join(f"<th>{y}</th>" for y in years)
    mrows = []
    for (k, en, ru), r in zip(MIX, en_["mix"]):
        mrows.append(f"<tr><td>{T(en, ru)}</td>" + "".join(f"<td>{r[y]:.1f}%</td>" for y in years) + "</tr>")
    mrows.append(f'<tr class="world"><td>{T("Total, thousand TWh", "Всего, тыс. ТВт·ч")}</td>'
                 + "".join(f"<td>{en_['total'][y] / 1000:.0f}</td>" for y in years) + "</tr>")
    crows = []
    for r in en_["top"]:
        en, ru = NAMES.get(r["iso3"], (r["name"], r["name"]))
        ch = r["chg10"]
        fe, fr = FUEL[r["main"]]
        crows.append(
            f'<tr class="{"home" if r["iso3"] in HOME else ""}"><td><span class="rank">{r["rank"]}</span>{T(en, ru)}</td>'
            f'<td>{fmt(r["twh"])}</td><td>{r["share"]:.1f}%</td><td>{fmt(r["pp"]) if r["pp"] else "—"}</td>'
            f'<td class="{"pos" if ch and ch > 0 else "neg" if ch and ch < 0 else ""}">{"—" if ch is None else f"{ch:+d}%"}</td>'
            f'<td>{"—" if r["lowc"] is None else str(r["lowc"]) + "%"}</td><td>{T(fe, fr)}</td></tr>')
    return head, "\n".join(mrows), "\n".join(crows)


HS = {  # HS chapter -> (short English, Russian)
    "01": ("live animals", "живые животные"), "02": ("meat", "мясо"), "03": ("fish", "рыба"), "04": ("dairy", "молочное"),
    "08": ("fruit & nuts", "фрукты и орехи"), "09": ("coffee & tea", "кофе и чай"), "10": ("grain", "зерно"),
    "12": ("oil seeds", "масличные"), "15": ("oils & fats", "масла и жиры"), "17": ("sugar", "сахар"), "18": ("cocoa", "какао"),
    "22": ("drinks", "напитки"), "23": ("animal feed", "корма"), "24": ("tobacco", "табак"), "25": ("salt & stone", "соль и камень"),
    "26": ("ores", "руды"), "27": ("oil, gas & coal", "нефть, газ, уголь"), "28": ("inorganic chemicals", "неорг. химия"),
    "29": ("organic chemicals", "орг. химия"), "30": ("medicines", "лекарства"), "31": ("fertilisers", "удобрения"),
    "33": ("cosmetics", "косметика"), "38": ("chemical products", "хим. продукты"), "39": ("plastics", "пластик"),
    "40": ("rubber", "резина"), "44": ("wood", "древесина"), "47": ("pulp", "целлюлоза"), "48": ("paper", "бумага"),
    "52": ("cotton", "хлопок"), "61": ("clothing", "одежда"), "62": ("clothing", "одежда"), "64": ("shoes", "обувь"),
    "71": ("gold & jewels", "золото и камни"), "72": ("iron & steel", "чёрные металлы"), "73": ("steel goods", "изделия из стали"),
    "74": ("copper", "медь"), "75": ("nickel", "никель"), "76": ("aluminium", "алюминий"), "84": ("machinery", "машины и оборудование"),
    "85": ("electronics", "электроника"), "86": ("railway", "ж/д техника"), "87": ("cars & vehicles", "автомобили"),
    "88": ("aircraft", "самолёты"), "89": ("ships", "суда"), "90": ("instruments", "приборы"), "91": ("watches", "часы"),
    "93": ("arms", "оружие"), "94": ("furniture", "мебель"), "95": ("toys", "игрушки"), "99": ("unspecified", "не указано"),
}


def trade_data() -> dict:
    tp, pr, ar = rd("trade_partners"), rd("trade_products"), rd("trade_areas")
    if tp.empty:
        return {}
    cur = ar[ar.until.isna()] if "until" in ar else ar  # skip expired codes like "Belgium-Luxembourg (...1998)"
    names = {**dict(zip(ar.iso3, ar.name)), **dict(zip(cur.iso3, cur.name))}
    tp = tp[tp.partner.str.len() == 3]  # digits = "areas not specified" (e.g. UAE re-exports), shown as such
    tot = tp.groupby("reporter").agg(value=("value_usd", "sum"), year=("year", "max")).sort_values("value", ascending=False)
    pick = list(tot.index[:15]) + [h for h in HOME if h in tot.index and h not in tot.index[:15]]
    rows = []
    for iso in pick:
        t = tp[tp.reporter == iso].sort_values("value_usd", ascending=False)
        prod = pr[pr.reporter == iso].sort_values("value_usd", ascending=False) if not pr.empty else pd.DataFrame()
        rows.append({"iso3": iso, "name": names.get(iso, iso), "rank": list(tot.index).index(iso) + 1,
                     "value": float(tot.loc[iso, "value"]), "year": int(tot.loc[iso, "year"]),
                     "partners": [[p, names.get(p, p), round(100 * v / tot.loc[iso, "value"], 1)]
                                  for p, v in zip(t.partner[:3], t.value_usd[:3])],
                     "products": [[h, n, round(100 * v / prod.value_usd.sum(), 1)] for h, n, v in
                                  zip(prod.hs2[:2], prod["product"][:2], prod.value_usd[:2])] if len(prod) else []})
    links = tp.sort_values("value_usd", ascending=False).head(15)
    return {"exporters": len(tot), "links_n": len(tp), "top": rows,
            "links": [[a, names.get(a, a), b, names.get(b, b), round(v / 1e9, 1), int(y)]
                      for a, b, v, y in zip(links.reporter, links.partner, links.value_usd, links.year)]}


def trade_html(t: dict) -> tuple[str, str]:
    if not t:
        return "", ""
    def cname(iso, fallback):
        if str(iso).isdigit():
            return T("not specified", "не указано")
        en, ru = NAMES.get(iso, (fallback, fallback))
        return T(en, ru)
    rows = []
    for r in t["top"]:
        partners = ", ".join(f"{cname(p, n)} {s:.0f}%" for p, n, s in r["partners"])
        prods = ", ".join(f"{T(*HS.get(h, (n[:28], n[:28])))} {s:.0f}%" for h, n, s in r["products"]) or T("coming soon", "скоро")
        rows.append(f'<tr class="{"home" if r["iso3"] in HOME else ""}"><td><span class="rank">{r["rank"]}</span>{cname(r["iso3"], r["name"])}</td>'
                    f'<td>{fmt(round(r["value"] / 1e9))}</td><td>{r["year"]}</td>'
                    f'<td class="list">{partners}</td><td class="list">{prods}</td></tr>')
    links = [f'<tr><td>{cname(a, an)} → {cname(b, bn)}</td><td>{fmt(round(v))}</td><td>{y}</td></tr>'
             for a, an, b, bn, v, y in t["links"]]
    return "\n".join(rows), "\n".join(links)


def zones_html(z: dict) -> tuple[str, str]:
    """Rows for the zone-test table (hold / zone / trend per asset) and the 12-month-forward table."""
    if not z:
        return "", ""
    by = {}
    for r in z["main"]:
        by.setdefault((r["en"], r["ru"], r["start"][:4]), {})[r["rule"]] = r
    rows = []
    for (en, ru, start), d in by.items():
        best = max(d.values(), key=lambda r: r["cagr"])["rule"]
        cells = "".join(
            f'<td class="{"best" if k == best else ""}">{d[k]["cagr"]:+.1f}%<small>{d[k]["max_dd"]:.0f}%</small></td>'
            for k in ("hold", "zone", "trend"))
        rows.append(f'<tr><td>{T(en, ru)} <span class="since">{start}–</span></td>{cells}</tr>')
    fwd = {}
    for r in z["forward"]:
        fwd.setdefault((r["en"], r["ru"]), {})[r["zone"]] = r
    frows = []
    for (en, ru), d in fwd.items():
        cells = "".join(f'<td>{d[k]["pos_share"]:.0f}%<small>{d[k]["median"]:+.0f}%</small></td>' for k in ("low", "mid", "high"))
        frows.append(f"<tr><td>{T(en, ru)}</td>{cells}</tr>")
    return "\n".join(rows), "\n".join(frows)


def build() -> str:
    s = lake_stats()
    snap = json.loads(SNAP.read_text(encoding="utf-8")) if SNAP.exists() else {}
    for group, keys in {"sec": ["facts", "companies", "filings"], "news": ["news", "news_tickers"]}.items():
        for k in keys:
            if not s["_have"][group] and k in snap:
                s[k] = snap[k]
    bt = backtest_rows(snap)
    zones = json.loads(ZONES.read_text(encoding="utf-8")) if ZONES.exists() else snap.get("zones", {})
    zones = {k: zones[k] for k in ("main", "forward", "new_summary") if k in zones} if zones else {}
    ctry = countries_data() or snap.get("countries", {})
    ctry_table, shift_table = countries_html(ctry)
    world = next((r for r in ctry.get("top", []) if r["iso3"] == "WEOWORLD"), {})
    indu = industry_data() or snap.get("industry", {})
    sector_table, sector_legend, makers_table = industry_html(indu)
    chain = chain_data() or snap.get("chain", {})
    chain_head, chain_table = chain_html(chain)
    inside = inside_data() or snap.get("inside", {})
    inside_table, inside_legend = inside_html(inside)
    ppl = people_data() or snap.get("people", {})
    corr_bars, people_table = people_html(ppl)
    dyn = json.loads(DYN.read_text(encoding="utf-8")) if DYN.exists() else snap.get("dynamics", {})
    chron = chronicle_data() or snap.get("chronicle", {})
    chron_svg, then_now, chron_list = chronicle_html(chron)
    soc = json.loads(SOC.read_text(encoding="utf-8")) if SOC.exists() else snap.get("societies", {})
    wdc = json.loads(WD.read_text(encoding="utf-8")) if WD.exists() else snap.get("wikidata", {})
    cyc = json.loads(CYC.read_text(encoding="utf-8")) if CYC.exists() else snap.get("cycles", {})
    rgm = json.loads(RGM.read_text(encoding="utf-8")) if RGM.exists() else snap.get("regimes", {})
    mood = json.loads(MOOD.read_text(encoding="utf-8")) if MOOD.exists() else snap.get("moods", {})
    cpx = json.loads(CPX.read_text(encoding="utf-8")) if CPX.exists() else snap.get("complexity", {})
    tn = json.loads(TN.read_text(encoding="utf-8")) if TN.exists() else snap.get("then_now", {})
    tn2 = json.loads(TN2.read_text(encoding="utf-8")) if TN2.exists() else snap.get("then_now_inflation", {})
    enrg = energy_data() or snap.get("energy", {})
    mix_head, mix_table, energy_table = energy_html(enrg)
    trd = trade_data() or snap.get("trade", {})
    wmap = map_data() or snap.get("map", {})
    trade_table, links_table = trade_html(trd)
    SNAP.write_text(json.dumps({**{k: int(s[k]) for k in ["facts", "companies", "filings", "news", "news_tickers"]},
                                "backtest": bt, "zones": zones, "countries": ctry, "energy": enrg, "trade": trd, "map": wmap, "industry": indu, "chain": chain, "inside": inside, "people": ppl, "dynamics": dyn, "chronicle": chron, "societies": soc, "then_now": tn, "then_now_inflation": tn2, "wikidata": wdc, "cycles": cyc, "regimes": rgm, "moods": mood, "complexity": cpx}, ensure_ascii=False, indent=1), encoding="utf-8")
    zone_table, fwd_table = zones_html(zones)
    ns = zones.get("new_summary", {"market": {"n": 0, "drawdown": 0, "return": 0}, "crypto": {"n": 0, "drawdown": 0, "return": 0}})
    tiles = [
        (fmt(s["prices"]), T("daily prices", "дневных цен"),
         T(f"{s['coins']} coins since 2017, {s['markets']} world markets since 1927",
           f"{s['coins']} монет с 2017 года, {s['markets']} мировых рынков с 1927 года")),
        (fmt(s["facts"]), T("fundamental facts", "цифр из отчётов"),
         T(f"from 10-K / 10-Q reports of {s['companies']} companies", f"из отчётов 10-K / 10-Q {s['companies']} компаний")),
        (fmt(s["filings"]), T("SEC filings", "документов SEC"),
         T("annual reports, 8-K news, insider trades", "годовые отчёты, новости 8-K, сделки инсайдеров")),
        (fmt(s["macro"]), T("macro data points", "точек макроэкономики"),
         T(f"{s['series']} FRED series, back to 1919", f"{s['series']} рядов FRED, с 1919 года")),
        (fmt(s["news"]), T("news headlines", "заголовков новостей"),
         T(f"for {s['news_tickers']} tickers, growing every run", f"по {s['news_tickers']} тикерам, растёт с каждым запуском")),
    ]
    tiles_html = "\n".join(
        f'<div class="tile"><p class="num">{n}</p><p class="lbl">{l}</p><p class="sub">{d}</p></div>' for n, l, d in tiles)

    c = s["crypto"]
    asof = c.date.max() if not c.empty else pd.Timestamp.now()
    day = (asof - HALVING).days
    page = TEMPLATE.format(
        tiles=tiles_html, updated=html.escape(s["updated"]), macro=macro_cards(s["macro_rows"]),
        results=results_table(bt), repo=REPO, built=datetime.now(timezone.utc).strftime("%d.%m.%Y"),
        crypto=zone_rows(c, CRYPTO_NAMES, CRYPTO), world=zone_rows(s["world"], WORLD),
        mix_head=mix_head, mix_table=mix_table, energy_table=energy_table, elast=enrg.get("last", ""),
        eprev=(enrg.get("last") or 10) - 10,
        sector_table=sector_table, sector_legend=sector_legend, makers_table=makers_table,
        dyn_table=dynamics_html(dyn), chron_svg=chron_svg, then_now=then_now, chron_list=chron_list, chron_n=len(chron.get("events", [])), **societies_html(soc), **wikidata_html(wdc), **cycles_html(cyc), **regimes_html(rgm), **moods_html(mood), **complexity_html(cpx), **then_now_html(tn), **inflation_html(tn2), corr_bars=corr_bars, people_table=people_table, ppy=ppl.get("pc_year", ""), ppn=ppl.get("n", 0),
        inside_table=inside_table, inside_legend=inside_legend, sy1=inside.get("year", ""), sy0=inside.get("y0", ""),
        chain_head=chain_head, chain_table=chain_table, cy1=chain.get("year", ""), cy0=chain.get("y0", ""),
        iy0=indu.get("y0", ""), iy1=indu.get("y1", ""), world_map=map_html(wmap), trade_table=trade_table, links_table=links_table, t_exp=trd.get("exporters", 0), t_links=fmt(trd.get("links_n", 0)),
        zone_table=zone_table, fwd_table=fwd_table, ctry_table=ctry_table, shift_table=shift_table,
        cyear=ctry.get("year", ""), world_gdp=f"{(world.get('gdp') or 0) / 1000:.0f}",
        world_growth=f"{world.get('growth') or 0:.1f}",
        nm_n=ns["market"]["n"], nm_dd=ns["market"]["drawdown"], nm_ret=ns["market"]["return"],
        nc_n=ns["crypto"]["n"], nc_dd=ns["crypto"]["drawdown"], nc_ret=ns["crypto"]["return"], asof=f"{asof:%d.%m.%Y}", cycle_day=day, cycle_pct=min(100, round(100 * day / 1460)),
    )
    return re.sub(r"\[\[(.+?)\|\|(.+?)\]\]", lambda m: T(m.group(1), m.group(2)), page, flags=re.S)


TEMPLATE = """<!doctype html>
<html lang="en" data-lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>HorizonForge — the market whale</title>
<meta name="description" content="HorizonForge: a data whale that swallows company reports, prices, macro data and news — and tests honestly what any of it means.">
<script>
(function () {{
  var l = null;
  try {{ l = localStorage.getItem("hf-lang"); }} catch (e) {{}}
  if (!l) l = (navigator.language || "").toLowerCase().indexOf("ru") === 0 ? "bridge" : (navigator.language || "").toLowerCase().indexOf("de") === 0 ? "de" : "en";
  var r = document.documentElement, g = {{de: "en", debridge: "bridge"}}[l];
  r.setAttribute("data-mode", l);
  r.setAttribute("data-lang", g || l);
  if (g) r.setAttribute("data-de", "");
}})();
</script>
<style>
:root {{
  --bg: #04101c; --bg2: #071a2c; --card: rgba(255,255,255,.04); --line: rgba(255,255,255,.10);
  --text: #e6f0f8; --muted: #8ba3b8; --accent: #38bdf8; --accent2: #f5b14c; --neg: #f87171; --pos: #4ade80;
  color-scheme: dark;
}}
* {{ box-sizing: border-box; }}
html {{ scroll-behavior: smooth; }}
body {{ margin: 0; background: var(--bg); color: var(--text);
  font: 16px/1.6 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }}
a {{ color: var(--accent); }}
.wrap {{ max-width: 1080px; margin: 0 auto; padding-inline: 20px; }}

/* languages: en | ru | bridge (English + Russian line underneath); data-de on top of en/bridge swaps English for German where a translation exists */
.t > .de {{ display: none; }}
html[data-de] .t > .de {{ display: inline; }}
html[data-de] .t:has(> .de) > .en {{ display: none; }}
html[data-lang="en"] .t > .ru, html[data-lang="ru"] .t > .en {{ display: none; }}
html[data-lang="bridge"] .t > .ru {{ display: block; font-size: .8em; font-weight: 400; color: var(--muted);
  letter-spacing: 0; line-height: 1.45; margin-top: 2px; text-transform: none; }}
html[data-lang="bridge"] h1 .t > .ru {{ font-size: .38em; margin-top: 10px; }}
html[data-lang="bridge"] td .t > .ru, html[data-lang="bridge"] th .t > .ru {{ font-size: .75em; }}

nav.top {{ position: sticky; top: env(safe-area-inset-top, 0px); z-index: 10; background: rgba(4,16,28,.85);
  backdrop-filter: blur(8px); border-bottom: 1px solid var(--line); }}
nav.top .wrap {{ display: flex; align-items: center; gap: 18px; flex-wrap: wrap; padding-block: 10px; }}
nav.top .brand {{ font-weight: 800; letter-spacing: .2em; color: var(--text); text-decoration: none; margin-right: auto; }}
nav.top .links a {{ color: #c3d4e2; text-decoration: none; font-size: 13px; margin-right: 8px; }}
nav.top .links a:hover {{ color: var(--accent); }}
html[data-lang="bridge"] nav.top .links .ru {{ display: none; }}
.lang {{ display: inline-flex; border: 1px solid var(--line); border-radius: 999px; overflow: hidden; }}
.lang button {{ background: none; border: 0; color: var(--muted); padding: 5px 12px; font: inherit; font-size: 13px; cursor: pointer; }}
.lang button[aria-pressed="true"] {{ background: var(--accent); color: #032033; font-weight: 700; }}

header.hero {{ background: radial-gradient(ellipse at 70% 0%, #0e4a73 0%, transparent 60%),
  linear-gradient(180deg, var(--bg2), var(--bg)); padding-block: 64px 52px; border-bottom: 1px solid var(--line); }}
.eyebrow {{ text-transform: uppercase; letter-spacing: .3em; font-size: 13px; color: var(--accent); margin: 0; }}
h1 {{ font-size: clamp(40px, 7vw, 72px); line-height: 1.05; margin: 12px 0 16px; letter-spacing: -.02em; }}
h1 span span span {{ color: var(--accent2); }}
.lead {{ font-size: clamp(18px, 2.4vw, 21px); color: #c3d4e2; max-width: 760px; margin: 0; }}
.cta {{ display: flex; flex-wrap: wrap; gap: 12px; margin-top: 28px; }}
.btn {{ display: inline-block; padding: 10px 18px; border-radius: 999px; text-decoration: none; font-weight: 600;
  border: 1px solid var(--line); color: var(--text); }}
.btn.primary {{ background: var(--accent); color: #032033; border-color: var(--accent); }}
html[data-lang="bridge"] .btn .ru {{ display: none; }}
section {{ padding-block: 56px; border-bottom: 1px solid var(--line); scroll-margin-top: 56px; }}
h2 {{ font-size: clamp(26px, 3.6vw, 34px); margin: 0 0 8px; letter-spacing: -.01em; }}
h3 {{ margin: 32px 0 12px; font-size: 20px; }}
.intro {{ color: var(--muted); max-width: 760px; margin: 0 0 28px; }}
.tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 16px; }}
.tile, .macro, .branch, .howto, .cycle {{ background: var(--card); border: 1px solid var(--line); border-radius: 16px; padding: 20px; }}
.num {{ font-size: 32px; font-weight: 800; margin: 0; color: var(--accent); font-variant-numeric: tabular-nums; }}
.lbl {{ margin: 2px 0 0; font-weight: 600; }}
.sub, .date {{ margin: 4px 0 0; color: var(--muted); font-size: 14px; }}
.updated {{ color: var(--muted); font-size: 14px; margin-top: 16px; }}

.howto {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px; margin-bottom: 8px; }}
.howto p {{ margin: 0; font-size: 15px; color: #c3d4e2; }}
.howto b {{ color: var(--text); }}
.range {{ position: relative; height: 8px; min-width: 90px; border-radius: 99px;
  background: linear-gradient(90deg, rgba(56,189,248,.55), rgba(255,255,255,.12) 50%, rgba(245,177,76,.6)); }}
.range i {{ position: absolute; top: -4px; width: 4px; height: 16px; margin-left: -2px; border-radius: 2px; background: var(--text); }}
.zone {{ display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 13px; font-weight: 600; white-space: nowrap; }}
.zone.low {{ background: rgba(56,189,248,.15); color: var(--accent); }}
.zone.mid {{ background: rgba(255,255,255,.08); color: #c3d4e2; }}
.zone.high {{ background: rgba(245,177,76,.15); color: var(--accent2); }}
td.px {{ font-weight: 700; }}
td.px.live::after {{ content: " ●"; color: var(--pos); font-size: 10px; vertical-align: middle; }}
.cycle {{ margin-top: 24px; }}
.cycle .bar {{ height: 10px; border-radius: 99px; background: rgba(255,255,255,.08); overflow: hidden; margin: 12px 0 8px; }}
.cycle .bar i {{ display: block; height: 100%; background: linear-gradient(90deg, var(--accent), var(--accent2)); }}
.cycle p {{ margin: 0; color: #c3d4e2; font-size: 15px; }}
#test td small {{ display: block; color: var(--muted); font-size: 12px; font-weight: 400; }}
#test td.best {{ color: var(--pos); font-weight: 700; }}
.since {{ color: var(--muted); font-size: 13px; }}
.findings {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 16px; margin-top: 24px; }}
.findings > div {{ background: var(--card); border: 1px solid var(--line); border-radius: 16px; padding: 18px 20px; }}
.findings p {{ margin: 8px 0 0; color: #c3d4e2; font-size: 15px; }}
.findings p.num {{ font-size: 32px; margin: 0; color: var(--accent); }}
table.ctry td:first-child {{ white-space: nowrap; }}
table.trade td.list {{ text-align: left; font-size: 14px; color: #c3d4e2; min-width: 220px; }}
table.trade th:nth-child(4), table.trade th:nth-child(5) {{ text-align: left; }}
html[data-lang="bridge"] td.list .t > .ru {{ display: inline; margin-left: 4px; }}
.worldmap {{ margin: 8px 0 28px; }}
.map-wrap {{ position: relative; overflow-x: auto; border: 1px solid var(--line); border-radius: 14px; background: var(--bg2); }}
.map-wrap svg {{ display: block; width: 100%; min-width: 640px; height: auto; }}
.worldmap .land {{ fill: #10263b; stroke: #1b3954; stroke-width: .5; }}
.worldmap .thread {{ fill: none; stroke: var(--accent2); stroke-opacity: .45; stroke-linecap: round; }}
.worldmap .thread:hover {{ stroke-opacity: .95; }}
.worldmap circle {{ stroke: var(--bg2); stroke-width: 1; fill-opacity: .9; cursor: default; }}
.worldmap circle:hover {{ stroke: var(--text); stroke-width: 1.5; }}
.worldmap text {{ fill: var(--text); font-size: 10.5px; paint-order: stroke; stroke: var(--bg2); stroke-width: 3px; pointer-events: none; }}
html[data-lang="ru"] .worldmap .lbl-en, html:not([data-lang="ru"]) .worldmap .lbl-ru {{ display: none; }}
.map-tip {{ position: absolute; pointer-events: none; background: #0b2236; border: 1px solid var(--line); border-radius: 8px;
  padding: 6px 10px; font-size: 13px; line-height: 1.4; color: var(--text); white-space: nowrap; }}
.map-legend {{ display: flex; flex-wrap: wrap; gap: 6px 16px; align-items: center; margin-top: 10px; font-size: 13px; color: var(--muted); }}
.map-legend i {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px; vertical-align: -1px; }}
.map-legend i.thread-key {{ width: 18px; height: 3px; border-radius: 2px; background: var(--accent2); opacity: .7; vertical-align: 2px; }}
html[data-lang="bridge"] .map-legend .t > .ru {{ display: inline; margin-left: 4px; }}
.sector-legend {{ margin: 0 0 10px; }}
td.secbar {{ width: 55%; min-width: 260px; }}
.stack {{ display: flex; gap: 2px; height: 22px; }}
.corr {{ display: grid; gap: 8px; margin: 6px 0 18px; max-width: 760px; }}
td.dyn {{ min-width: 230px; }}
td.dyn .dyn-track {{ position: relative; display: inline-block; width: calc(100% - 56px); height: 18px; vertical-align: middle;
  background: linear-gradient(90deg, transparent calc(50% - 1px), var(--line) calc(50% - 1px), var(--line) calc(50% + 1px), transparent calc(50% + 1px)); }}
.dyn-bar {{ position: absolute; top: 3px; bottom: 3px; border-radius: 4px; }}
.dyn-bar.weak {{ opacity: .35; }}
.dyn-ci {{ position: absolute; top: 50%; height: 0; border-top: 2px solid var(--text); opacity: .6; }}
.dyn-val {{ display: inline-block; width: 52px; text-align: right; font-variant-numeric: tabular-nums; color: var(--muted); font-size: 13px; }}
table.dyntab td.list {{ text-align: left; color: #c3d4e2; }}
.corr-row {{ display: grid; grid-template-columns: minmax(150px, 260px) 1fr 52px; align-items: center; gap: 12px; font-size: 14px; }}
.corr-track {{ position: relative; height: 16px; border-radius: 4px; background: linear-gradient(90deg, transparent calc(50% - 1px), var(--line) calc(50% - 1px), var(--line) calc(50% + 1px), transparent calc(50% + 1px)); }}
.corr-track i {{ position: absolute; top: 2px; bottom: 2px; border-radius: 4px; }}
.corr-val {{ text-align: right; font-variant-numeric: tabular-nums; color: var(--muted); }}
html[data-lang="bridge"] .corr-name .t > .ru {{ font-size: .78em; }}
table.people td.list {{ text-align: left; color: #c3d4e2; white-space: nowrap; }}
table.chain td.hm {{ color: #fff; font-size: 13px; border-left: 2px solid var(--bg); }}
table.chain td.hm.self {{ color: var(--muted); background: transparent; }}
.stack .seg {{ display: flex; align-items: center; justify-content: center; font-size: 12px; color: #fff; border-radius: 4px; }}
td.mkbar {{ width: 50%; min-width: 220px; position: relative; }}
td.mkbar .b1 {{ height: 14px; background: #d95926; border-radius: 0 4px 4px 0; }}
td.mkbar .b0 {{ position: absolute; top: 50%; height: 0; margin-top: 10px; border-top: 2px solid var(--muted); }}
table.sectors td:nth-child(2), table.makers td:nth-child(2) {{ text-align: left; }}
table.inside td.list {{ text-align: left; font-size: 14px; color: #c3d4e2; min-width: 240px; }}
html[data-lang="bridge"] table.inside td.list .t > .ru {{ display: inline; margin-left: 4px; }}
.rank {{ display: inline-block; width: 26px; color: var(--muted); font-size: 13px; }}
tr.home td {{ background: rgba(245,177,76,.08); }}
tr.world td {{ background: rgba(56,189,248,.08); font-weight: 700; }}
.arrow.up {{ color: var(--pos); }}
.arrow.down {{ color: var(--neg); }}
.chron {{ margin: 8px 0 28px; }}
.chron-wrap {{ position: relative; overflow-x: auto; }}
.chron svg {{ display: block; width: 100%; min-width: 720px; height: auto; }}
.chron .grid {{ stroke: var(--line); }}
.chron .lane-line {{ stroke: var(--line); stroke-dasharray: 2 4; }}
.chron .tick {{ stroke: var(--line); stroke-opacity: .5; }}
.chron .xhair {{ stroke: var(--muted); stroke-width: 1; pointer-events: none; }}
.chron .sline {{ fill: none; stroke: #3987e5; stroke-width: 2; stroke-linejoin: round; }}
.chron text {{ fill: var(--muted); font-size: 12px; }}
.chron text.val {{ fill: var(--text); font-size: 11px; font-variant-numeric: tabular-nums; }}
.chron text.ev {{ fill: #c3d4e2; font-size: 10px; pointer-events: none; }}
.chron text.axis {{ font-size: 11px; }}
.chron circle {{ stroke: var(--bg); stroke-width: 2; cursor: default; }}
.chron circle:hover, .chron circle.lit {{ stroke: var(--text); stroke-width: 2; r: 7; }}
html[data-lang="ru"] .chron .lbl-en, html:not([data-lang="ru"]) .chron .lbl-ru {{ display: none; }}
.ramp i {{ display: inline-block; width: 16px; height: 10px; margin: 0 1px; vertical-align: -1px; }}
.soc svg {{ min-width: 820px; }}
h4 {{ margin: 28px 0 8px; font-size: 16px; color: #c3d4e2; }}
.cyc-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 440px), 1fr)); gap: 8px 24px; }}
.cy-title {{ margin: 16px 0 0; font-size: 14px; color: #c3d4e2; }}
.cyc-grid .tn-chart svg {{ min-width: 0; }}
.rg svg {{ min-width: 640px; }}
.tn-chart {{ margin: 8px 0 20px; }}
.tn-chart svg {{ min-width: 640px; }}
.tn-chart text.axis {{ fill: var(--muted); font-size: 11px; }}
.tn-chart .map-tip .sw {{ margin-right: 4px; }}
.tn-chart .grid {{ stroke: var(--line); }}
.tn-chart .sline {{ fill: none; stroke-linejoin: round; }}
.tn-chart .xhair {{ stroke: var(--muted); pointer-events: none; }}
.tn-chart text.val {{ fill: var(--text); font-size: 11px; }}
.tn-chart circle {{ stroke: var(--bg); stroke-width: 2; }}
html[data-lang="ru"] .tn-chart .lbl-en, html:not([data-lang="ru"]) .tn-chart .lbl-ru {{ display: none; }}
.tip-ru {{ color: var(--muted); }}
table.thennow td, table.thennow th {{ white-space: nowrap; }}
table.chrontab td.list {{ text-align: left; }}
i.sw {{ display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 6px; vertical-align: -1px; }}
details.chron-list {{ margin-top: 16px; }}
details.chron-list summary {{ cursor: pointer; color: var(--accent); }}
.honest {{ border-left: 3px solid var(--accent2); padding: 4px 0 4px 16px; color: #c3d4e2; margin: 24px 0 0; max-width: 820px; }}

.tree {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 16px; }}
.branch h3 {{ margin: 0 0 6px; font-size: 18px; }}
.branch p {{ margin: 0; color: #c3d4e2; font-size: 15px; }}
.tag {{ display: inline-block; font-size: 12px; padding: 2px 10px; border-radius: 999px; margin-bottom: 10px;
  background: rgba(74,222,128,.12); color: var(--pos); }}
.tag.plan {{ background: rgba(245,177,76,.12); color: var(--accent2); }}
.split {{ display: grid; grid-template-columns: 1fr 1fr; gap: 32px; align-items: start; }}
@media (max-width: 820px) {{ .split {{ grid-template-columns: 1fr; }} }}
.verdict {{ font-size: 22px; font-weight: 700; margin: 0 0 12px; }}
.verdict b {{ color: var(--accent2); }}
.story p {{ margin: 0 0 12px; color: #c3d4e2; }}
.table-wrap {{ overflow-x: auto; border: 1px solid var(--line); border-radius: 16px; }}
table {{ border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; min-width: 420px; }}
.markets table {{ min-width: 760px; }}
th, td {{ text-align: right; padding: 10px 14px; border-bottom: 1px solid var(--line); vertical-align: middle; }}
th:first-child, td:first-child {{ text-align: left; }}
th {{ color: var(--muted); font-weight: 600; font-size: 14px; }}
tr:last-child td {{ border-bottom: 0; }}
tr.hi td {{ background: rgba(56,189,248,.08); font-weight: 600; }}
td.neg {{ color: var(--neg); }}
td.pos {{ color: var(--pos); }}
figure {{ margin: 0; }}
figure img {{ width: 100%; border-radius: 16px; border: 1px solid var(--line); background: #fff; }}
figcaption {{ color: var(--muted); font-size: 14px; margin-top: 8px; }}
.quality {{ display: flex; flex-wrap: wrap; gap: 12px; margin-top: 16px; }}
.quality div {{ background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 10px 14px; font-size: 14px; }}
.quality b {{ color: var(--accent); }}
.macros {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 12px; }}
.macro .k {{ margin: 0; color: var(--muted); font-size: 14px; }}
.macro .v {{ margin: 2px 0; font-size: 26px; font-weight: 800; font-variant-numeric: tabular-nums; }}
.delta {{ font-size: 13px; color: #c3d4e2; }}
ol.road {{ counter-reset: r; list-style: none; padding: 0; margin: 0; display: grid; gap: 12px; }}
ol.road li {{ counter-increment: r; background: var(--card); border: 1px solid var(--line); border-radius: 14px;
  padding: 14px 16px 14px 56px; position: relative; }}
ol.road li::before {{ content: counter(r, decimal-leading-zero); position: absolute; left: 16px; top: 14px;
  color: var(--accent2); font-weight: 800; }}
ol.road b {{ display: block; }}
ol.road span.d {{ color: var(--muted); font-size: 15px; }}
footer {{ padding-block: 36px; color: var(--muted); font-size: 14px; }}
</style>
</head>
<body>

<nav class="top">
  <div class="wrap">
    <a class="brand" href="#">HORIZONFORGE</a>
    <span class="links">
      <a href="#markets">[[Markets||Рынки]]</a><a href="#test">[[Test||Проверка]]</a><a href="#countries">[[Countries||Страны]]</a><a href="country.html">[[Country page||Страница страны]]</a><a href="graph.html">[[Graph of links||Граф связей]]</a><a href="#industry">[[Industries||Отрасли]]</a><a href="#people">[[People||Люди]]</a><a href="#dynamics">[[Dynamics||Динамика]]</a><a href="#chronicle">[[Chronicle||Летопись]]</a><a href="#thennow">[[Then &amp; Now||Тогда и сейчас]]</a><a href="#energy">[[Energy||Энергия]]</a><a href="#trade">[[Trade||Торговля]]</a><a href="#results">[[Results||Результаты]]</a><a href="#next">[[Roadmap||План]]</a>
    </span>
    <span class="lang" role="group" aria-label="Language">
      <button data-set="ru">RU</button><button data-set="bridge" title="English with Russian hints">RU→EN</button><button data-set="en">EN</button><button data-set="debridge" title="Deutsch mit russischen Hinweisen">RU→DE</button><button data-set="de">DE</button>
    </span>
  </div>
</nav>

<header class="hero">
  <div class="wrap">
    <p class="eyebrow">HorizonForge</p>
    <h1>[[The market <span>whale</span>.||Рыночный <span>кит</span>.]]</h1>
    <p class="lead">[[A research engine that swallows prices, company reports, macro data and news —
      to see the world economy as one picture, and to test honestly what really predicts markets.||Исследовательская машина, которая поглощает цены, отчёты компаний, макроэкономику и новости,
      чтобы видеть мировую экономику одной картиной и честно проверять, что на самом деле предсказывает рынки.]]</p>
    <div class="cta">
      <a class="btn primary" href="#markets">[[Markets now||Рынки сейчас]]</a>
      <a class="btn" href="#results">[[The honest results||Честные результаты]]</a>
      <a class="btn" href="{repo}">GitHub</a>
    </div>
  </div>
</header>

<section id="markets" class="markets">
  <div class="wrap">
    <h2>[[Markets now||Рынки сейчас]]</h2>
    <p class="intro">[[Where each market stands compared with its own past year. Crypto prices update live in your browser;
      everything else is the last daily close ({asof}).||Где стоит каждый рынок по сравнению со своим прошлым годом. Цены крипты обновляются вживую в браузере;
      остальное — последнее дневное закрытие ({asof}).]]</p>

    <div class="howto">
      <p>[[<b>1-year range.</b> The marker shows where today's price sits between the lowest and highest price of the last 12 months.||<b>Диапазон года.</b> Метка показывает, где сегодняшняя цена между самой низкой и самой высокой за 12 месяцев.]]</p>
      <p>[[<b>Zone.</b> Low = bottom third of the range, high = top third. It describes the past, not the future.||<b>Зона.</b> Внизу — нижняя треть диапазона, вверху — верхняя. Это описание прошлого, не прогноз.]]</p>
      <p>[[<b>vs 200-day.</b> Distance from the average price of the last 200 days — the long-term trend line.||<b>К 200 дням.</b> Насколько цена выше или ниже средней за 200 дней — линии долгого тренда.]]</p>
      <p>[[<b>From peak.</b> How far below its all-time high (in our data) the price is now.||<b>От пика.</b> Насколько цена ниже своего исторического максимума (в наших данных).]]</p>
    </div>

    <h3>[[Crypto||Криптовалюты]]</h3>
    <div class="table-wrap">
      <table>
        <thead><tr><th>[[Coin||Монета]]</th><th>[[Price, $||Цена, $]]</th><th>[[Day||День]]</th><th>[[Year||Год]]</th>
          <th>[[1-year range||Диапазон года]]</th><th>[[Zone||Зона]]</th><th>[[vs 200-day||К 200 дням]]</th><th>[[From peak||От пика]]</th></tr></thead>
        <tbody>
{crypto}
        </tbody>
      </table>
    </div>

    <div class="cycle">
      <b>[[Bitcoin 4-year cycle: day {cycle_day} of ~1 460||4-летний цикл биткоина: день {cycle_day} из ~1 460]]</b>
      <div class="bar"><i style="width:{cycle_pct}%"></i></div>
      <p>[[Counted from the last halving (20 April 2024). In past cycles the peak came 12–18 months after a halving and a deep fall followed.
        Only three cycles exist — a pattern, not a law.||Считаем от последнего халвинга (20 апреля 2024). В прошлых циклах пик приходил через 12–18 месяцев после халвинга, потом шло глубокое падение.
        Циклов было всего три — это закономерность, а не закон.]]</p>
    </div>

    <h3>[[World markets||Мировые рынки]]</h3>
    <div class="table-wrap">
      <table>
        <thead><tr><th>[[Market||Рынок]]</th><th>[[Level||Уровень]]</th><th>[[Day||День]]</th><th>[[Year||Год]]</th>
          <th>[[1-year range||Диапазон года]]</th><th>[[Zone||Зона]]</th><th>[[vs 200-day||К 200 дням]]</th><th>[[From peak||От пика]]</th></tr></thead>
        <tbody>
{world}
        </tbody>
      </table>
    </div>

    <p class="honest">[[<b>Honestly:</b> "low in its range" does not mean "buy". We tested it on up to 98 years of data — see below.
      Not investment advice.||<b>Честно:</b> «внизу диапазона» не значит «покупай». Мы проверили это на данных до 98 лет — смотри ниже.
      Не инвестиционный совет.]]</p>
  </div>
</section>

<section id="test">
  <div class="wrap">
    <h2>[[Do the zones work? The test||Работают ли зоны? Проверка]]</h2>
    <p class="intro">[[Three simple rules, parameters fixed in advance. Every decision uses only past data and is executed the next day, with trading costs.
      Cash earns the local interest rate; dividends are included for the S&amp;P 500 (back to 1928) and the DAX.||Три простых правила, параметры заданы заранее. Каждое решение — только по прошлым данным, сделка на следующий день, с комиссиями.
      Наличные приносят местную процентную ставку; дивиденды учтены для S&amp;P 500 (с 1928 года) и DAX.]]</p>

    <div class="howto">
      <p>[[<b>Hold.</b> Buy once and never sell.||<b>Держать.</b> Купить один раз и не продавать.]]</p>
      <p>[[<b>Zone.</b> Buy in the bottom third of the 1-year range, sell in the top third: "buy low, sell high".||<b>Зона.</b> Покупать в нижней трети диапазона года, продавать в верхней: «купи дёшево, продай дорого».]]</p>
      <p>[[<b>Trend.</b> Be in the market only while the price is above its 200-day average, otherwise cash.||<b>Тренд.</b> Быть в рынке, только пока цена выше средней за 200 дней, иначе в деньгах.]]</p>
    </div>

    <h3>[[Return per year · worst fall||Доходность в год · худшее падение]]</h3>
    <div class="table-wrap">
      <table>
        <thead><tr><th>[[Market, since||Рынок, с года]]</th><th>[[Hold||Держать]]</th><th>[[Zone||Зона]]</th><th>[[Trend||Тренд]]</th></tr></thead>
        <tbody>
{zone_table}
        </tbody>
      </table>
    </div>

    <div class="findings">
      <div><b>[["Buy low, sell high" lost everywhere.||«Купи дёшево, продай дорого» проиграло везде.]]</b>
        <p>[[On all 7 markets and with every threshold we tried. It sells too early: strong markets spend most of their time near the top of their range and keep rising.||На всех 7 рынках и при всех порогах, что мы пробовали. Правило продаёт слишком рано: сильный рынок большую часть времени стоит у верха диапазона и продолжает расти.]]</p></div>
      <div><b>[[The trend rule did not earn more on stocks — but it cut the crashes.||Правило тренда не заработало больше на акциях, зато смягчило обвалы.]]</b>
        <p>[[S&amp;P 500 with dividends since 1928: the same 9.9% a year, but the worst fall was −50% instead of −84%. On Bitcoin and Ethereum it earned more, but that is only 8 years and two cycles.||S&amp;P 500 с дивидендами с 1928 года: те же 9,9% в год, но худшее падение −50% вместо −84%. На биткоине и эфире оно заработало больше, но это всего 8 лет и два цикла.]]</p></div>
      <div><b>[[On markets it had never seen, it again mainly cut the falls.||На рынках, которых правило не видело, оно снова в основном уменьшило падения.]]</b>
        <p>[[Stock indices: smaller worst fall on {nm_dd} of {nm_n}, higher return on only {nm_ret}. Other coins: smaller fall on {nc_dd} of {nc_n}, higher return on {nc_ret}.
          Protection is the stable effect; extra profit is not.||Индексы: худшее падение меньше на {nm_dd} из {nm_n}, доходность выше лишь на {nm_ret}. Другие монеты: падение меньше на {nc_dd} из {nc_n}, доходность выше на {nc_ret}.
          Устойчивый эффект — защита, а не дополнительная прибыль.]]</p></div>
      <div><b>[[Being low in the range says little about the next year.||Положение внизу диапазона мало говорит о следующем годе.]]</b>
        <p>[[After a "high" zone stocks rose about as often as after a "low" one. Gold did best after "high". Bitcoin is the exception (81% after "low"), but it has had only two bear markets.||После зоны «вверху» акции росли примерно так же часто, как после «внизу». Золото лучше всего росло после «вверху». Исключение — биткоин (81% после «внизу»), но у него было всего два медвежьих рынка.]]</p></div>
    </div>

    <h3>[[What happened in the next 12 months, by zone||Что было в следующие 12 месяцев, по зонам]]</h3>
    <div class="table-wrap">
      <table>
        <thead><tr><th>[[Market||Рынок]]</th><th>[[Low||Внизу]]</th><th>[[Middle||Середина]]</th><th>[[High||Вверху]]</th></tr></thead>
        <tbody>
{fwd_table}
        </tbody>
      </table>
    </div>
    <p class="updated">[[Big number: share of days after which the price was higher 12 months later. Small: the typical (median) 12-month change.
      Windows overlap, so this describes the past rather than proving anything.||Крупно — доля дней, после которых цена через 12 месяцев была выше. Мелко — типичное (медианное) изменение за 12 месяцев.
      Окна перекрываются, поэтому это описание прошлого, а не доказательство.]]</p>
    <p class="honest">[[<b>What we take from this:</b> the zone on this page is a description, not a buy signal. The 200-day trend is a risk filter: across 31 markets it reliably made crashes smaller,
      but it did not reliably earn more.||<b>Что мы из этого берём:</b> зона на сайте — это описание, а не сигнал покупки. Тренд 200 дней — фильтр риска: на 31 рынке он устойчиво уменьшал обвалы,
      но не давал устойчиво больше прибыли.]]</p>
  </div>
</section>

<section id="countries">
  <div class="wrap">
    <h2>[[The world economy, country by country||Мировая экономика по странам]]</h2>
    <p class="intro">[[In {cyear} the world produces about ${world_gdp} trillion a year and grows by about {world_growth}% (IMF estimate).
      Data: IMF World Economic Outlook and the World Bank, 217 countries, back to 1960.||В {cyear} году мир производит примерно на ${world_gdp} трлн в год и растёт примерно на {world_growth}% (оценка МВФ).
      Данные: МВФ World Economic Outlook и Всемирный банк, 217 стран, с 1960 года.]]</p>
    <p class="cta" style="margin:0 0 20px"><a class="btn primary" href="country.html">[[Open a country page →||Открыть страницу страны →]]</a></p>
{world_map}

    <h3>[[The 20 largest economies — plus Switzerland and Ukraine||20 крупнейших экономик — и Швейцария с Украиной]]</h3>
    <div class="table-wrap">
      <table class="ctry">
        <thead><tr><th>[[Country||Страна]]</th><th>[[GDP, $ bn||ВВП, млрд $]]</th><th>[[Share of world*||Доля мира*]]</th>
          <th>[[Growth {cyear}||Рост {cyear}]]</th><th>[[Growth next 5 y.**||Рост след. 5 лет**]]</th><th>[[Inflation||Инфляция]]</th>
          <th>[[State debt, % GDP||Госдолг, % ВВП]]</th><th>[[GDP per person, $||ВВП на человека, $]]</th></tr></thead>
        <tbody>
{ctry_table}
        </tbody>
      </table>
    </div>
    <p class="updated">[[* Share of world output measured at purchasing-power parity (what money actually buys locally). ** IMF forecast, average per year.||* Доля мирового производства по паритету покупательной способности (сколько на деньги реально можно купить в стране). ** Прогноз МВФ, в среднем за год.]]</p>

    <h3>[[Where the world's weight is moving||Куда смещается вес мира]]</h3>
    <div class="table-wrap">
      <table class="ctry">
        <thead><tr><th>[[Share of world economy (PPP)||Доля мировой экономики (ППС)]]</th><th>1980</th><th>2000</th><th>2010</th><th>{cyear}</th><th>[[2031 forecast||2031 прогноз]]</th><th></th></tr></thead>
        <tbody>
{shift_table}
        </tbody>
      </table>
    </div>
    <p class="honest">[[<b>The big picture:</b> in one lifetime the centre of the world economy moved from the Atlantic towards Asia.
      Next we connect countries through trade and industries — who feeds whom — to see what grows, what shrinks and what it sets in motion.||<b>Общая картина:</b> за одну человеческую жизнь центр мировой экономики сместился от Атлантики к Азии.
      Дальше свяжем страны торговлей и отраслями — кто кого кормит, — чтобы видеть, что растёт, что убывает и что это запускает.]]</p>
  </div>
</section>

<section id="industry">
  <div class="wrap">
    <h2>[[Industries — what countries live on||Отрасли — чем живут страны]]</h2>
    <p class="intro">[[Every economy is a mix of three big parts: farming, industry (factories, mines, energy, construction) and services (trade, finance, health, IT, state).
      How the mix changes shows where a country is on its path. Data: World Bank national accounts.||Каждая экономика — смесь трёх больших частей: сельское хозяйство, промышленность (заводы, шахты, энергетика, стройка) и услуги (торговля, финансы, медицина, IT, государство).
      По тому, как меняется смесь, видно, где страна находится на своём пути. Данные: национальные счета Всемирного банка.]]</p>
    <p class="cta" style="margin:0 0 8px"><a class="btn primary" href="graph.html">[[Graph: countries · industries · companies →||Граф: страны · отрасли · компании →]]</a></p>

    <h3>[[What the economy is made of — share of GDP||Из чего состоит экономика — доля в ВВП]]</h3>
    <div class="map-legend sector-legend">{sector_legend}</div>
    <div class="table-wrap">
      <table class="ctry sectors">
        <thead><tr><th>[[Country||Страна]]</th><th>[[Farming · industry · services, %||Сельское хоз. · промышленность · услуги, %]]</th>
          <th>[[Factories*||Заводы*]]</th><th>[[vs 2005, pp||к 2005, п.п.]]</th><th>[[Year||Год]]</th></tr></thead>
        <tbody>
{sector_table}
        </tbody>
      </table>
    </div>
    <p class="updated">[[* Manufacturing — the part of industry that makes goods — as % of GDP, and its change since 2005 in percentage points. The three parts add up to a little less than 100%: the rest is taxes on products.||* Обрабатывающая промышленность — часть промышленности, которая делает товары, — в % ВВП и её изменение с 2005 года в процентных пунктах. Три части дают чуть меньше 100%: остаток — налоги на продукты.]]</p>

    <h3>[[Who makes the world's goods — share of world manufacturing||Кто делает товары мира — доля в мировой обрабатывающей промышленности]]</h3>
    <div class="table-wrap">
      <table class="ctry makers">
        <thead><tr><th>[[Country||Страна]]</th><th>[[Share: {iy1} (bar) and {iy0} (line)||Доля: {iy1} (полоса) и {iy0} (линия)]]</th><th>{iy0}</th><th>{iy1}</th></tr></thead>
        <tbody>
{makers_table}
        </tbody>
      </table>
    </div>
    <p class="updated">[[Value added by manufacturing in current US dollars. {iy1} is the latest year for which all big makers have reported (US data end there).||Добавленная стоимость обрабатывающей промышленности в текущих долларах. {iy1} — последний год, за который отчитались все крупные производители (данные США заканчиваются на нём).]]</p>
    <h3>[[What is really inside the exports — by industry||Что на самом деле внутри экспорта — по отраслям]]</h3>
    <p class="intro">[[A car is "a good", but part of its price is the engineers who designed it, the bank that financed it, the trucks and the shop.
      Counting every step of the chain, at home and abroad, this is which industries created the value of each country's exports ({sy1}).||Машина — «товар», но часть её цены — это инженеры, которые её спроектировали, банк, который дал кредит, грузовики и магазин.
      Если считать каждый шаг цепочки, дома и за границей, — вот какие отрасли создали стоимость экспорта каждой страны ({sy1}).]]</p>
    <div class="map-legend sector-legend">{inside_legend}</div>
    <div class="table-wrap">
      <table class="ctry sectors inside">
        <thead><tr><th>[[Exporter||Экспортёр]]</th><th>[[Raw · factories · energy & construction · services, %||Сырьё · заводы · энергия и стройка · услуги, %]]</th>
          <th>[[Services vs {sy0}, pp||Услуги к {sy0}, п.п.]]</th><th>[[Biggest industries inside||Главные отрасли внутри]]</th></tr></thead>
        <tbody>
{inside_table}
        </tbody>
      </table>
    </div>

    <p class="honest">[[<b>Services hide inside goods:</b> even in Germany, the land of cars and machines, 59% of the export value comes from services — engineering, trade, transport — up from 52% in 2015. The factory countries are China, Korea, Japan and Mexico: 40–45% of the value from plants, electronics first in Korea. Russia and Saudi Arabia sell raw materials — oil and gas alone give 28% and 66% of their export value. Ukraine: farming (13%) and, right behind it, IT (12%).||<b>Услуги прячутся внутри товаров:</b> даже в Германии, стране машин и станков, 59% стоимости экспорта создают услуги — инженеры, торговля, перевозки; в 2015 году было 52%. Страны-заводы — Китай, Корея, Япония и Мексика: 40–45% стоимости дают заводы, в Корее первая отрасль — электроника. Россия и Саудовская Аравия продают сырьё — одни нефть и газ дают 28% и 66% стоимости их экспорта. Украина: сельское хозяйство (13%) и сразу за ним IT (12%).]]</p>

    <h3>[[Whose work is inside the exports||Чей труд внутри экспорта]]</h3>
    <p class="intro">[[A German car contains Chinese electronics, Russian gas burnt in the steel mill and American software. OECD input–output tables follow every part back to where its value was created.
      Each row: how much of the country's exports was made at home, and how many % came from each big supplier ({cy1}).||В немецкой машине — китайская электроника, российский газ, сожжённый на сталелитейном заводе, и американский софт. Таблицы «затраты — выпуск» OECD прослеживают каждую деталь до места, где создана её стоимость.
      Каждая строка: какая часть экспорта страны сделана дома и сколько % пришло от каждого крупного поставщика ({cy1}).]]</p>
    <div class="table-wrap">
      <table class="ctry chain">
        <thead><tr><th>[[Exporter||Экспортёр]]</th><th>[[Exports, $ bn||Экспорт, млрд $]]</th><th>[[Made at home||Сделано дома]]</th>
          <th>[[vs {cy0}, pp||к {cy0}, п.п.]]</th>{chain_head}</tr></thead>
        <tbody>
{chain_table}
        </tbody>
      </table>
    </div>
    <p class="updated">[[Source: OECD Trade in Value Added (TiVA), 2026 edition. Cells: % of the exporter's gross exports whose value was created in that country. Darker = bigger.||Источник: OECD Trade in Value Added (TiVA), выпуск 2026 года. Клетки: % экспорта страны, стоимость которого создана в этой стране. Темнее — больше.]]</p>
    <p class="honest">[[<b>The chains:</b> the US and China make almost everything inside their exports themselves (94% and 83%). The most entangled are the hubs — in Singapore and Ireland only about half of the export value is made at home; in Ireland 14% is American (US pharma and tech firms ship from there). Mexico and Canada carry about 10% American value — North America works as one factory. Korea leans on China (7%). Since 2015 most of Europe and Asia make a slightly smaller part at home — the chains got longer. Switzerland went from 79% to 74%; its biggest supplier is Germany.||<b>Цепочки:</b> США и Китай почти всё внутри своего экспорта делают сами (94% и 83%). Сильнее всех переплетены хабы — в Сингапуре и Ирландии дома создана лишь половина стоимости экспорта; в Ирландии 14% — американские (оттуда отгружают американские фарма- и IT-компании). В экспорте Мексики и Канады около 10% американской стоимости — Северная Америка работает как один завод. Корея опирается на Китай (7%). С 2015 года большая часть Европы и Азии делает дома чуть меньше — цепочки стали длиннее. Швейцария: с 79% до 74%, главный поставщик — Германия.]]</p>
    <p class="honest">[[<b>The great move of the factories:</b> in 2005 the US made a fifth of the world's goods and China a tenth; by 2021 China made almost a third — twice as much as the US — while Japan's share halved. Rich countries drift to services: factories are only about a tenth of GDP in the US, UK, France and Canada. The exceptions hold on — Korea, Germany, Japan and Switzerland (medicines, machines, watches) still make goods worth about a fifth of GDP or more. In Ukraine the share of factories fell from 18% to 8% — the war and the loss of the industrial east.||<b>Великое переселение заводов:</b> в 2005 году США делали пятую часть товаров мира, Китай — десятую; к 2021 году Китай делает почти треть — вдвое больше США, а доля Японии упала вдвое. Богатые страны уходят в услуги: в США, Великобритании, Франции и Канаде заводы дают лишь около десятой части ВВП. Исключения держатся — Корея, Германия, Япония и Швейцария (лекарства, станки, часы) по-прежнему делают товаров на пятую часть ВВП и больше. На Украине доля заводов упала с 18% до 8% — война и потеря промышленного востока.]]</p>

    <h3 id="complexity">[[Know-how — the Atlas of Economic Complexity||Знания — Атлас сложности экономик]]</h3>
    <p class="intro">[[Harvard's Growth Lab reads a country's know-how from what it exports: many products, and products few others can make, mean much know-how (the Economic Complexity Index, ECI). Their claim is bold: a country whose know-how is ahead of its income will grow faster — and each year they publish a 10-year growth projection from it. {cx_ncountries} countries, {cx_year}.||Гарвардская Growth Lab читает знания страны по её экспорту: много товаров, и таких, которые мало кто умеет делать, — значит много знаний (индекс экономической сложности, ECI). Их утверждение смелое: страна, чьи знания опережают её доход, будет расти быстрее, — и каждый год они публикуют на этой основе прогноз роста на 10 лет. {cx_ncountries} стран, {cx_year} год.]]</p>
    <p>[[<b>Most complex:</b>||<b>Самые сложные:</b>]] {cx_top}.</p>
    <p class="cy-title">[[Place in the complexity ranking, 1995–{cx_year} (1 = most complex)||Место в рейтинге сложности, 1995–{cx_year} (1 — самая сложная)]]</p>
{cx_chart}
    <p class="sub">{cx_home}</p>
    <div class="split">
      <div>
        <h4>[[Biggest moves since 2000 (place in the ranking)||Самые большие сдвиги с 2000 года (место в рейтинге)]]</h4>
        <div class="table-wrap"><table class="chrontab"><tr><th>[[Country||Страна]]</th><th>2000</th><th>{cx_year}</th><th>[[Move||Сдвиг]]</th></tr>
{cx_moves}
        </table></div>
      </div>
      <div>
        <h4>[[Did the projections come true?||Сбылись ли прогнозы?]]</h4>
        <p class="sub">[[Projections for start years {cx_y0}–{cx_y1} vs real growth per person over the next 10 years ({cx_n} country-decades, {cx_nc} countries). Rank correlation, average over start years; line = 95% range (bootstrap by country).||Прогнозы на стартовые годы {cx_y0}–{cx_y1} против реального роста на человека за следующие 10 лет ({cx_n} пар «страна — десятилетие», {cx_nc} стран). Ранговая корреляция, среднее по стартовым годам; линия — 95% диапазон (бутстрап по странам).]]</p>
        <div class="table-wrap"><table class="dyntab"><tr><th>[[Rule||Правило]]</th><th>[[How well it ranks the growers||Насколько верно упорядочивает растущих]]</th></tr>
{cx_test}
        </table></div>
      </div>
    </div>
    <p class="honest">[[<b>Honest result:</b> the Harvard projection does order countries better than chance ({cx_rho}), but no better than two rules that need no complexity at all — "the last decade goes on" ({cx_mom}) and "poorer countries catch up" ({cx_cu}). It was also too hopeful: on average {cx_bias} percentage points a year above what happened (typical miss {cx_mae} points). Biggest surprises of the last window — grew more: {cx_beat}; grew less: {cx_miss} (projection → actual, % a year). Countries whose income runs far ahead of their know-how are mostly oil and mineral sellers: {cx_behind}. Limit: past projections are recomputed with today's method, not the numbers printed back then — if anything, that flatters them.||<b>Честный итог:</b> прогноз Гарварда упорядочивает страны лучше случайности ({cx_rho}), но не лучше двух правил, которым сложность не нужна вовсе: «последнее десятилетие продолжается» ({cx_mom}) и «бедные догоняют» ({cx_cu}). И он был слишком оптимистичным: в среднем на {cx_bias} процентного пункта в год выше того, что случилось (типичный промах {cx_mae} п.п.). Самые большие сюрпризы последнего окна — выросли больше: {cx_beat}; меньше: {cx_miss} (прогноз → факт, % в год). Страны, где доход сильно опережает знания, — в основном продавцы нефти и руды: {cx_behind}. Ограничение: прошлые прогнозы пересчитаны сегодняшним методом, а не взяты такими, какими их печатали тогда, — если это что-то и меняет, то в их пользу.]]</p>
  </div>
</section>

<section id="people">
  <div class="wrap">
    <h2>[[People — the layer under the economy||Люди — слой под экономикой]]</h2>
    <p class="intro">[[Money is a trace of what people need, fear, trust and believe. Here are whole countries side by side: how long people live, how satisfied they are, how much they trust each other, how they believe and how they are governed.
      Data: World Values Survey, Gallup, UN, V-Dem, Transparency International, Pew Research Center (via Our World in Data).||Деньги — след того, что люди хотят, чего боятся, кому доверяют и во что верят. Здесь целые страны рядом: сколько живут люди, насколько довольны жизнью, насколько доверяют друг другу, во что верят и как ими управляют.
      Данные: World Values Survey, Gallup, ООН, V-Dem, Transparency International, Pew Research Center (через Our World in Data).]]</p>

    <h3>[[What goes together with wealth||Что идёт рядом с богатством]]</h3>
    <p class="intro">[[Rank correlation with income per person ({ppy}) across up to {ppn} countries: +1 = the richer the country, the higher; −1 = the richer, the lower; 0 = no link.||Ранговая корреляция с доходом на человека ({ppy}) по {ppn} странам: +1 — чем богаче страна, тем выше; −1 — чем богаче, тем ниже; 0 — связи нет.]]</p>
    <div class="corr">
{corr_bars}
    </div>
    <p class="honest">[[<b>Read it carefully.</b> These are links between countries, not causes, and not statements about any person. Richer countries live longer, learn longer and have cleaner government — but money, health, schools and institutions grow together over generations, each feeding the others.
      Faith is the most common in poorer and faster-growing countries (with growth the link turns positive, +0.24); the data cannot say which way any influence runs. Trust from surveys can also mean different things in different political systems.||<b>Читать внимательно.</b> Это связи между странами, а не причины и не утверждения о каком-либо человеке. Богатые страны дольше живут, дольше учатся и имеют более честную власть — но деньги, здоровье, школы и институты растут вместе поколениями, питая друг друга.
      Вера чаще всего в более бедных и быстрее растущих странах (с ростом связь становится положительной, +0,24); куда направлено влияние, данные сказать не могут. Доверие из опросов может значить разное в разных политических системах.]]</p>

    <h3>[[The 15 largest economies — plus Switzerland and Ukraine||15 крупнейших экономик — и Швейцария с Украиной]]</h3>
    <div class="table-wrap">
      <table class="ctry people">
        <thead><tr><th>[[Country||Страна]]</th><th>[[Income per person, $||Доход на человека, $]]</th><th>[[Trust*||Доверие*]]</th>
          <th>[[Life satisfaction (0–10)||Довольство жизнью (0–10)]]</th><th>[[Life expectancy||Жизнь, лет]]</th><th>[[School years||Лет учёбы]]</th>
          <th>[[Children per woman||Детей на женщину]]</th><th>[[Religious||Верующих]]</th><th>[[Largest group||Крупнейшая группа]]</th>
          <th>[[Clean govt (0–100)||Честность власти (0–100)]]</th><th>[[Democracy (0–1)||Демократия (0–1)]]</th></tr></thead>
        <tbody>
{people_table}
        </tbody>
      </table>
    </div>
    <p class="updated">[[Latest year since 2010 for each figure. * Share who say "most people can be trusted" (World Values Survey). Religion: self-identification, Pew Research Center 2020. Children per woman below 2.1 means each generation is smaller than the last.||Последний год с 2010 по каждому показателю. * Доля тех, кто говорит «большинству людей можно доверять» (World Values Survey). Религия: самоопределение, Pew Research Center 2020. Меньше 2,1 детей на женщину — каждое поколение меньше предыдущего.]]</p>

    <h3 id="moods">[[Moods — do feelings lead, or follow?||Настроения — чувства ведут или следуют?]]</h3>
    <p class="intro">[[Markets are made by people, and people have moods. Three measures: how US households feel about money (University of Michigan survey, since 1952), how uncertain US newspapers sound about the economy (EPU index, since 1985), and the tone of the world's online news in 65 languages (GDELT, since {md_g_from}).||Рынки делают люди, а у людей есть настроение. Три мерки: как американские семьи оценивают свои деньги (опрос Мичиганского университета, с 1952 года), насколько неуверенно газеты США пишут об экономике (индекс EPU, с 1985 года) и тон мировых онлайн-новостей на 65 языках (GDELT, с {md_g_from} года).]]</p>
    <div class="findings">
      <div><p class="num">{md_sent}</p><p class="sub">[[US consumer sentiment ({md_sent_asof}) — near the lowest ever ({md_sent_min} in {md_sent_min_d}); the median since 1952 is {md_sent_med}||настроение потребителей США ({md_sent_asof}) — у самого низкого уровня за всё время ({md_sent_min} в {md_sent_min_d}); медиана с 1952 года — {md_sent_med}]]</p></div>
      <div><p class="num">{md_epu}</p><p class="sub">[[economic uncertainty in US newspapers — higher than in {md_epu_pct}% of months since 1985; the record, {md_epu_max}, was in {md_epu_max_d}||экономическая неопределённость в газетах США — выше, чем в {md_epu_pct}% месяцев с 1985 года; рекорд {md_epu_max} был в {md_epu_max_d}]]</p></div>
      <div><p class="num">{md_ml} / {md_tl}</p><p class="sub">[[news follows the market: a bad week for stocks makes next week's news gloomier ({md_ml}, reliable), gloomy news does not move next week's market ({md_tl})||новости идут за рынком: плохая неделя на бирже делает новости следующей недели мрачнее ({md_ml}, надёжно), а мрачные новости рынок следующей недели не двигают ({md_tl})]]</p></div>
    </div>
{md_charts}
{md_news}
    <p class="updated">[[News tone: GDELT's word-based score of each article, averaged by week — a measure of wording, not a survey. Share of news: the percentage of all monitored articles that mention the word.||Тон новостей — оценка GDELT по словам каждой статьи, средняя за неделю: мерка формулировок, а не опрос. Доля новостей — процент всех отслеживаемых статей, где встречается слово.]]</p>
    <h4>[[What comes first?||Что идёт первым?]]</h4>
    <div class="table-wrap">
      <table class="ctry dyntab">
        <thead><tr><th>[[Link||Связь]]</th><th>[[Effect (line: 95% range)||Эффект (линия: 95% диапазон)]]</th><th>[[Observations||Наблюдений]]</th></tr></thead>
        <tbody>
{md_tests}
        </tbody>
      </table>
    </div>
    <p class="updated">[[Standardised effect, holding the past of the other series fixed; 95% range from 1,000 resamples of blocks (24 months, or 8 weeks) because the windows overlap; * = the range does not cross zero. Stocks: S&amp;P 500 with dividends after inflation; economy: US industrial production.||Стандартизированный эффект при фиксированном прошлом другого ряда; 95% диапазон из 1 000 пересэмплирований блоками (24 месяца или 8 недель), потому что окна перекрываются; * — диапазон не пересекает ноль. Акции — S&amp;P 500 с дивидендами после инфляции; экономика — промышленное производство США.]]</p>
    <div class="table-wrap">
      <table class="ctry">
        <thead><tr><th>[[Consumer sentiment at the start||Настроение потребителей на старте]]</th><th>[[Stocks over the next 12 months, real, median||Акции за следующие 12 месяцев, реально, медиана]]</th><th>[[Below zero||Ниже нуля]]</th><th>[[Separate episodes (5-year periods)||Отдельных эпизодов (пятилетки)]]</th></tr></thead>
        <tbody>
{md_fifths}
        </tbody>
      </table>
    </div>
    <p class="honest">[[<b>Moods follow more than they lead.</b> Week by week, the news reacts to the market, not the other way round. Over a year, neither feelings nor markets reliably come first; the hint that consumer mood comes before industry is just short of reliable. After the gloomiest fifth of months since 1978, stocks did a little better over the next year ({md_low5}% against {md_rest_lo}…{md_rest_hi}%) — the old "buy when others are fearful" — but that rests on about {md_low5_ep} episodes and is not a rule.
      Today is an unusual mix: households are about as gloomy as ever and newspapers sound uncertain, while the tone of world economic news is milder than usual (above {md_tone_pct}% of weeks since 2017). Feelings tell us how people experience prices and jobs — useful context, not a timer.||<b>Настроения скорее следуют, чем ведут.</b> Неделя за неделей новости реагируют на рынок, а не наоборот. На горизонте года ни чувства, ни рынки надёжно не идут первыми; намёк, что настроение потребителей идёт перед промышленностью, чуть-чуть не дотягивает до надёжного. После самой мрачной пятой части месяцев с 1978 года акции за следующий год дали немного больше ({md_low5}% против {md_rest_lo}…{md_rest_hi}%) — старое «покупай, когда другие боятся», — но это всего около {md_low5_ep} эпизодов, а не правило.
      Сегодня необычное сочетание: семьи мрачны почти как никогда, газеты звучат неуверенно, а тон мировых новостей об экономике мягче обычного (выше {md_tone_pct}% недель с 2017 года). Чувства показывают, как люди переживают цены и работу, — полезный контекст, а не таймер.]]</p>
  </div>
</section>

<section id="dynamics">
  <div class="wrap">
    <h2>[[Dynamics — what comes first?||Динамика — что идёт первым?]]</h2>
    <p class="intro">[[Things that go together with wealth do not tell what starts what. So we look at time: decade by decade (1960–2020), in up to 170 countries, does a change in one thing come <i>before</i> a change in the other?
      Orange: a change of the indicator in one decade and income growth in the <b>next</b> decade. Blue: income growth in one decade and the change of the indicator in the <b>next</b>. Both controlled for each side's own past and the starting level of wealth.||То, что идёт рядом с богатством, ещё не говорит, что что запускает. Поэтому смотрим во времени: десятилетие за десятилетием (1960–2020), до 170 стран — изменение одного идёт <i>раньше</i> изменения другого?
      Оранжевое: изменение показателя в одном десятилетии и рост дохода в <b>следующем</b>. Синее: рост дохода в одном десятилетии и изменение показателя в <b>следующем</b>. В обоих учтены собственное прошлое каждой стороны и начальный уровень богатства.]]</p>
    <div class="table-wrap">
      <table class="ctry dyntab">
        <thead><tr><th>[[Indicator||Показатель]]</th><th>[[It → later income growth||Он → будущий рост дохода]]</th>
          <th>[[Income growth → it later||Рост дохода → он потом]]</th><th>[[Order||Порядок]]</th><th>[[Countries||Стран]]</th></tr></thead>
        <tbody>
{dyn_table}
        </tbody>
      </table>
    </div>
    <p class="updated">[[Standardised effect (in standard deviations); thin line = 95% range from 500 resamples of whole countries; * and solid bar = the range does not cross zero. Income: real GDP per person (Maddison Project). Energy is in log, so its change is a growth rate.||Стандартизованный эффект (в стандартных отклонениях); тонкая линия — 95% диапазон по 500 пересборкам стран; * и сплошная полоса — диапазон не пересекает ноль. Доход: реальный ВВП на человека (Maddison Project). Энергия в логарифме, поэтому её изменение — темп роста.]]</p>
    <p class="honest">[[<b>What comes first, as far as the data can tell:</b> when the number of children per woman falls, the economy grows faster in the next decade — fewer dependants, more people at work (the "demographic dividend"); growth does not predict fertility in the same way.
      Investment and energy <i>follow</i> growth: first the money comes, then factories are built and more energy is burnt — energy is the blood of the economy, but the heart beats first. A decade in which energy use races ahead of income tends to be followed by slower growth.
      Schools and health go with growth in both directions, weakly; democracy shows no order within a decade. This is a Granger-style test — "comes first" is not the same as "causes".||<b>Что идёт первым — насколько могут сказать данные:</b> когда детей на женщину становится меньше, экономика в следующем десятилетии растёт быстрее — меньше иждивенцев, больше работающих («демографический дивиденд»); рост же рождаемость так не предсказывает.
      Инвестиции и энергия <i>идут за</i> ростом: сначала приходят деньги, потом строят заводы и сжигают больше энергии — энергия кровь экономики, но сердце бьётся первым. Десятилетие, когда энергия растёт быстрее дохода, обычно сменяется более медленным ростом.
      Школы и здоровье связаны с ростом в обе стороны, слабо; у демократии порядка в пределах десятилетия не видно. Это тест в духе Грейнджера — «идёт первым» не то же самое, что «вызывает».]]</p>

    <h3 id="regimes">[[Regimes of the economy — where are we in the cycle?||Режимы экономики — где мы в цикле?]]</h3>
    <p class="intro">[[The "investment clock": is growth speeding up or slowing down, and is inflation rising or falling? Four combinations, four regimes. Growth: US industrial production over 12 months; inflation: consumer prices over 12 months; "up" means higher than six months earlier. Data: FRED and Shiller, monthly, last month {rg_to}.||«Инвестиционные часы»: рост ускоряется или замедляется, инфляция растёт или падает? Четыре сочетания — четыре режима. Рост — промышленное производство США за 12 месяцев; инфляция — потребительские цены за 12 месяцев; «вверх» — выше, чем полгода назад. Данные: FRED и Шиллер, помесячно, последний месяц {rg_to}.]]</p>
    <div class="findings">
      <div><p class="num">[[{rg_now}||{rg_now_ru}]]</p><p class="sub">[[the US regime now, since {rg_since}: growth {rg_g6}% → {rg_g}%, inflation {rg_i6}% → {rg_i}% (over six months)||режим США сейчас, с {rg_since}: рост {rg_g6}% → {rg_g}%, инфляция {rg_i6}% → {rg_i}% (за полгода)]]</p></div>
      <div><p class="num">{rg_st_stag}%</p><p class="sub">[[a year for stocks after inflation in stagflation, the worst regime — against {rg_st_best}% in the best one||в год для акций после инфляции при стагфляции, худшем режиме, — против {rg_st_best}% в лучшем]]</p></div>
      <div><p class="num">{rg_wf}% / {rg_buy}%</p><p class="sub">[[a year since {rg_wf_from}: switching by regime vs simply holding stocks. Knowing the regime did not pay||в год с {rg_wf_from}: переключение по режимам против простого удержания акций. Знание режима не окупилось]]</p></div>
    </div>
    <h4>[[The US, month by month||США, месяц за месяцем]]</h4>
{rg_strip}
    <div class="table-wrap">
      <table class="ctry">
        <thead><tr><th>[[Regime||Режим]]</th><th>[[Share of months||Доля месяцев]]</th><th>[[Typical length, months||Обычная длина, мес.]]</th><th>[[Stocks, real, a year||Акции, реально, в год]]</th><th>[[Bonds||Облигации]]</th><th>[[Cash||Наличные]]</th><th>[[Stocks with hindsight||Акции, задним числом]]</th></tr></thead>
        <tbody>
{rg_table}
        </tbody>
      </table>
    </div>
    <p class="updated">[[Returns after inflation, 1935–{rg_to}, in the month after the regime could be KNOWN (the data come out about a month late, so we wait two months). "With hindsight" uses no wait — the gap shows how much of the regime's effect is gone by the time you can see it.||Доходность после инфляции, 1935–{rg_to}, в месяц после того, как режим можно было УЗНАТЬ (данные выходят примерно через месяц, поэтому ждём два месяца). «Задним числом» — без ожидания: разница показывает, сколько эффекта режима исчезает к моменту, когда его видно.]]</p>
    <div class="table-wrap">
      <table class="ctry">
        <thead><tr><th>[[Honest test since {rg_wf_from}: each month, decide with the past only||Честная проверка с {rg_wf_from}: каждый месяц решаем только по прошлому]]</th><th>[[A year, real||В год, реально]]</th><th>[[Worst fall||Худшее падение]]</th></tr></thead>
        <tbody>
{rg_test}
        </tbody>
      </table>
    </div>
    <h4>[[The world: share of world GDP in each regime||Мир: доля мирового ВВП в каждом режиме]]</h4>
{rg_world}
    <div class="table-wrap">
      <table class="ctry">
        <thead><tr><th>[[Country||Страна]]</th>{rg_ctry_head}</tr></thead>
        <tbody>
{rg_ctry}
        </tbody>
      </table>
    </div>
    <p class="updated">[[Countries: real GDP growth and inflation for the year compared with the year before (IMF World Economic Outlook). * IMF forecast. The yearly view can differ from the monthly US one above: it compares a whole year with the year before, the monthly one the last months with six months earlier.||Страны: рост реального ВВП и инфляция за год по сравнению с предыдущим годом (МВФ, World Economic Outlook). * прогноз МВФ. Годовой взгляд может отличаться от месячного по США выше: он сравнивает весь год с предыдущим, а месячный — последние месяцы с полугодом раньше.]]</p>
    <p class="honest">[[<b>The clock tells the time, not the future.</b> Stagflation — growth slowing while prices speed up — has been the bad regime for every saver: stocks barely beat inflation, bonds and cash did not. In recovery and slowdown stocks did best. But regimes are short (a few months), the data arrive late, and by the time a regime is visible much of its effect is already in prices: switching by regime since {rg_wf_from} ended up holding stocks {rg_picks}% of the time and earned no more than simply holding them, with the same worst fall.
      Today the US is in overheating, and the IMF expects about {rg_fc_stag}% of world GDP to be in stagflation in {rg_fc} — worth knowing, not a reason to trade. Limit: FRED gives today's revised numbers, not what was known at the time.||<b>Часы показывают время, а не будущее.</b> Стагфляция — рост замедляется, а цены ускоряются — была плохим режимом для любых сбережений: акции едва обгоняли инфляцию, облигации и наличные — нет. При восстановлении и спаде акции были лучше всего. Но режимы короткие (несколько месяцев), данные приходят поздно, и к моменту, когда режим виден, большая часть эффекта уже в ценах: переключение по режимам с {rg_wf_from} года {rg_picks}% времени держало акции и заработало не больше простого удержания, с тем же худшим падением.
      Сейчас США в перегреве, а МВФ ожидает, что в {rg_fc} году около {rg_fc_stag}% мирового ВВП будет в стагфляции, — это стоит знать, но не повод торговать. Ограничение: FRED даёт сегодняшние пересмотренные цифры, а не то, что было известно тогда.]]</p>
  </div>
</section>

<section id="chronicle">
  <div class="wrap">
    <h2>[[Chronicle — 10,000 years||Летопись — 10 000 лет]]</h2>
    <p class="intro">[[The long view behind everything above: how many people there were, how rich they were and how many lived in cities, from the end of the Ice Age to today — and {chron_n} turning points in seven layers of history.
      The time scale squeezes the deep past: each step to the left covers more years. Hover a dot for the event, or anywhere for that year's numbers.||Длинный взгляд за всем, что выше: сколько было людей, насколько богато они жили и сколько жили в городах — от конца ледникового периода до сегодня, и {chron_n} поворотных точек в семи слоях истории.
      Шкала времени сжимает далёкое прошлое: каждый шаг влево — больше лет. Наведите на точку — событие, на любое место — цифры того года.]]</p>
{chron_svg}
    <h3>[[Then &amp; now||Тогда и сейчас]]</h3>
    <div class="table-wrap">
      <table class="ctry thennow">
{then_now}
      </table>
    </div>
    <p class="updated">[[* GDP per person in 2021 international dollars (inflation and price levels removed). Before about 1800 every number is a scholarly reconstruction with wide error bands. Sources: HYDE 3.3 (population, cities), Maddison Project 2023, Riley and UN (life expectancy), van Zanden et al. and UNESCO (literacy), Bourguignon–Morrisson and World Bank (poverty, $1.90 a day, last year 2015 — shown under 2023), Smil and Energy Institute (energy, incl. wood) — via Our World in Data.||* ВВП на человека в международных долларах 2021 года (без инфляции и разницы цен). Примерно до 1800 года все цифры — научные реконструкции с большой погрешностью. Источники: HYDE 3.3 (население, города), Maddison Project 2023, Riley и ООН (продолжительность жизни), van Zanden и др. и ЮНЕСКО (грамотность), Bourguignon–Morrisson и Всемирный банк (бедность, $1,90 в день, последний год 2015 — показан под 2023), Smil и Energy Institute (энергия, включая дрова) — через Our World in Data.]]</p>
    <details class="chron-list">
      <summary>[[All turning points as a list||Все поворотные точки списком]]</summary>
      <div class="table-wrap">
        <table class="ctry chrontab">
          <thead><tr><th>[[When||Когда]]</th><th>[[Layer||Слой]]</th><th>[[Event||Событие]]</th><th>[[Where||Где]]</th><th>[[Often linked to||Часто связывают с]]</th></tr></thead>
          <tbody>
{chron_list}
          </tbody>
        </table>
      </div>
    </details>
    <p class="honest">[[<b>Two worlds.</b> For almost ten thousand years people became more numerous, but hardly richer: from year 1 to 1700 income per person rose only by about a third, close to subsistence. Every gain — farming, iron, ships — turned into more people, not better lives (the "Malthusian trap"); climate shocks, plagues and wars cut the numbers back.
      Around 1800 the trap broke: in two centuries there are seven times more people, each about fourteen times richer, living two and a half times longer; most can read, and extreme poverty fell from about nine in ten to one in ten. What broke it — coal and steam, science, printing and trade, institutions — is still argued over; the dynamics test above suggests that energy follows growth rather than starts it.
      The list is hand-picked and short on purpose: it is the frame for "Then &amp; Now" — matching a pattern from the past to what our data shows today.||<b>Два мира.</b> Почти десять тысяч лет людей становилось больше, но почти не богаче: с 1 года по 1700-й доход на человека вырос лишь примерно на треть, около прожиточного минимума. Любой выигрыш — земледелие, железо, корабли — превращался в число людей, а не в лучшую жизнь («мальтузианская ловушка»); климатические удары, эпидемии и войны снова сокращали население.
      Около 1800 года ловушка сломалась: за два века людей стало в семь раз больше, каждый примерно в четырнадцать раз богаче и живёт в два с половиной раза дольше; большинство умеет читать, а крайняя бедность упала примерно с девяти из десяти до одного из десяти. Что именно её сломало — уголь и пар, наука, книгопечатание и торговля, институты — спорят до сих пор; тест динамики выше подсказывает, что энергия скорее идёт за ростом, чем запускает его.
      Список отобран вручную и нарочно короткий: это рамка для «Тогда и сейчас» — сопоставлять узор из прошлого с тем, что наши данные показывают сегодня.]]</p>
    <h3>[[Societies — how states rise and fall||Общества — как государства поднимаются и падают]]</h3>
    <p class="intro">[[Seshat, the Global History Databank, codes societies in 35 areas on every continent century by century: how many people a state ruled, how many levels of command it had, whether it had officials, courts, roads, writing and money. Together they make one "social complexity" score — from a village to an empire.||Seshat — Глобальный банк данных истории — описывает общества в 35 районах на всех континентах век за веком: сколько людей было под властью государства, сколько уровней управления, были ли чиновники, суды, дороги, письменность и деньги. Вместе это один индекс «сложности общества» — от деревни до империи.]]</p>
{soc_svg}
    <div class="findings">
      <div><p class="num">{life_med} [[years||лет]]</p><p class="sub">[[the median life of a state that ruled 100,000+ people; half lasted between {life_q1} and {life_q3} years||медианная жизнь государства со 100 000+ жителей; половина прожила от {life_q1} до {life_q3} лет]]</p></div>
      <div><p class="num">{falls_n}</p><p class="sub">[[times a state of 100,000+ people lost half of them or more within a century — in {falls_areas} of the {big_areas} areas that ever had such a state||раз государство со 100 000+ жителей за век теряло половину людей и больше — в {falls_areas} из {big_areas} районов, где такие государства были]]</p></div>
      <div><p class="num">~{falls_rate} [[years||лет]]</p><p class="sub">[[on average between such falls wherever large states existed — rise and fall repeats||в среднем между такими падениями там, где были крупные государства, — подъём и падение повторяются]]</p></div>
    </div>
    <div class="table-wrap">
      <table class="ctry dyntab">
        <thead><tr><th>[[Feature of a society||Черта общества]]</th><th>[[It now → size grows in next {soc_step} years||Она сейчас → рост размера за {soc_step} лет]]</th>
          <th>[[Size now → it grows in next {soc_step} years||Размер сейчас → её рост за {soc_step} лет]]</th><th>[[Order||Порядок]]</th><th>[[Areas||Районов]]</th></tr></thead>
        <tbody>
{soc_table}
        </tbody>
      </table>
    </div>
    <p class="updated">[[Size = population of the state (log). Same method as the Dynamics test above, on 300-year steps, controlled for each side's own past and level; 95% range from 500 resamples of whole areas. Seshat fills gaps from neighbouring centuries, so treat this as indicative. Data: Seshat Equinox-2020 (Turchin, Whitehouse, François et al.), CC BY-NC-SA.||Размер — население государства (логарифм). Тот же метод, что в тесте динамики выше, шаг 300 лет, с учётом собственного прошлого и уровня каждой стороны; 95% диапазон по 500 пересборкам районов. Seshat заполняет пропуски по соседним векам, поэтому это ориентир. Данные: Seshat Equinox-2020 (Turchin, Whitehouse, François и др.), CC BY-NC-SA.]]</p>
    <details class="chron-list">
      <summary>[[The deepest falls||Самые глубокие падения]]</summary>
      <div class="table-wrap">
        <table class="ctry chrontab">
          <thead><tr><th>[[When||Когда]]</th><th>[[Area||Район]]</th><th>[[From → to||Было → стало]]</th><th>[[People ruled||Людей под властью]]</th></tr></thead>
          <tbody>
{soc_falls}
          </tbody>
        </table>
      </div>
    </details>
    <p class="honest">[[<b>What builds a state.</b> Better weapons and better harvests come <i>before</i> states grow — the same answer the Seshat team found with a much richer model: farming feeds more people, and military competition pushes small polities to unite or be swallowed. More levels of command also come first. Officials, courts, writing and money mostly come <i>after</i> size: a big state needs them to keep count and keep order.
      And nothing lasts: a large state typically holds for about one and a half centuries, and in {falls_areas} of the {big_areas} areas that ever had one, the state lost half of its people at least once. Rise and fall is the rule, not the exception — the "secular cycles" that Peter Turchin's cliodynamics studies.||<b>Что строит государство.</b> Лучшее оружие и лучшие урожаи идут <i>перед</i> ростом государств — тот же ответ, что получила команда Seshat с гораздо более сложной моделью: земледелие кормит больше людей, а военное соперничество заставляет мелкие общества объединяться или быть поглощёнными. Больше уровней управления — тоже сначала. Чиновники, суды, письменность и деньги в основном приходят <i>после</i> размера: большому государству они нужны, чтобы считать и держать порядок.
      И ничто не вечно: крупное государство обычно держится около полутора веков, и в {falls_areas} из {big_areas} районов, где оно было, государство хотя бы раз теряло половину людей. Подъём и падение — правило, а не исключение; это «вековые циклы», которые изучает клиодинамика Питера Турчина.]]</p>


    <h3 id="wikidata">[[Thousands more events — Wikidata||Тысячи событий — Wikidata]]</h3>
    <p class="intro">[[Beyond our 68 turning points: {wd_n} dated events from Wikidata, the open database behind Wikipedia — wars, revolutions, states, epidemics, famines, earthquakes, eruptions, financial crises, discoveries. Only events described in several Wikipedia languages are kept (the more languages, the better known).||Сверх наших 68 поворотных точек: {wd_n} датированных событий из Wikidata — открытой базы, на которой стоит Википедия: войны, революции, государства, эпидемии, голод, землетрясения, извержения, финансовые кризисы, открытия. Оставлены только события, описанные в нескольких языковых Википедиях (чем больше языков, тем известнее).]]</p>
    <div class="findings">
      <div><p class="num">{wd_life}</p><p class="sub">[[years — median life of {wd_life_n} historical states with both dates in Wikidata. Seshat, a different source and method, gives {life_med}||лет — медианная жизнь {wd_life_n} исторических государств, у которых в Wikidata есть обе даты. Seshat, другой источник и метод, даёт {life_med}]]</p></div>
      <div><p class="num">{wd_life_q1}–{wd_life_q3}</p><p class="sub">[[years — the middle half of state lifespans: most states are short-lived, a few last many centuries||лет — средняя половина сроков жизни государств: большинство живут недолго, немногие — много веков]]</p></div>
      <div><p class="num">{wd_since1800}%</p><p class="sub">[[of all recorded events fall after 1800 — the record is thick for recent times and thin for the past||всех записанных событий приходятся на время после 1800 года — летопись густая для недавнего и тонкая для прошлого]]</p></div>
    </div>
    <h4>[[What is recorded, century by century||Что записано, век за веком]]</h4>
{wd_heat}
    <h4>[[Since 1700, decade by decade||С 1700 года, по десятилетиям]]</h4>
{wd_dec}
    <details class="soc-more">
      <summary>[[The most-described event of each kind||Самые описанные события каждого вида]]</summary>
      <div class="table-wrap">
        <table class="ctry">
          <thead><tr><th>[[Kind||Вид]]</th><th>[[Events||Событий]]</th><th>[[Described in the most Wikipedia languages||Описаны в наибольшем числе Википедий]]</th></tr></thead>
          <tbody>
{wd_top}
          </tbody>
        </table>
      </div>
    </details>
    <p class="honest">[[<b>Recorded is not the same as happened.</b> These counts show what the world's encyclopedias describe — recent times, Europe and big wars are far better covered, so the rise over time is mostly a rise in records. Still, the peaks stand out and match known history: the 1910s and 1940s (world wars, empires falling apart) and the 1990s (the USSR and Yugoslavia break up); the 2020s have only seven years so far. States founded before 1500 show a median life of {wd_old} years — mostly because short-lived ancient states were never recorded. And the two sources agree: a typical state lasts about one and a half centuries.
      Wikidata is CC0 (free for any use). Some noise remains — class coverage is uneven and a few items are mis-tagged.||<b>Записано — не то же, что случилось.</b> Эти числа показывают, что описывают энциклопедии мира: недавнее время, Европа и большие войны описаны гораздо лучше, поэтому рост со временем — это в основном рост записей. Но пики заметны и совпадают с известной историей: 1910-е и 1940-е (мировые войны, распад империй) и 1990-е (распад СССР и Югославии); у 2020-х пока только семь лет. У государств, возникших до 1500 года, медианная жизнь {wd_old} лет — в основном потому, что недолгие древние государства просто не попали в записи. И два источника сходятся: типичное государство живёт около полутора веков.
      Wikidata — CC0 (свободно для любого использования). Немного шума остаётся: охват классов неровный, часть записей размечена неточно.]]</p>


    <h3 id="cycles">[[Repeats and cycles — does history keep time?||Повторы и циклы — есть ли у истории ритм?]]</h3>
    <p class="intro">[[Many thinkers saw cycles in history: Turchin's "secular cycles" of states (200–300 years), Kondratiev's "long waves" of the economy (about 50 years). The trap: any series with memory — this year looks like last year — swings slowly and <i>looks</i> cyclical. So we compare each series with {cy_reps} random series that have the same memory and length ("red noise"). A real cycle must be stronger than what chance gives — and because we look at many periods at once, the strongest peak must beat chance's strongest peak.||Многие видели в истории циклы: «вековые циклы» государств Турчина (200–300 лет), «длинные волны» экономики Кондратьева (около 50 лет). Ловушка: любой ряд с памятью — этот год похож на прошлый — колеблется медленно и <i>выглядит</i> циклическим. Поэтому каждый ряд сравниваем с {cy_reps} случайными рядами той же памяти и длины («красный шум»). Настоящий цикл должен быть сильнее того, что даёт случайность, — а раз мы смотрим сразу на много периодов, самый сильный пик должен обойти самый сильный пик случайности.]]</p>
    <div class="findings">
      <div><p class="num">{cy_pass} / {cy_n}</p><p class="sub">[[series show a rhythm beyond chance — none of the five||рядов показывают ритм сверх случайности — ни один из пяти]]</p></div>
      <div><p class="num">{cy_cv}</p><p class="sub">[[irregularity of the gaps between falls of states in the same area (1 = random, below 1 = regular, above 1 = clustered); {cy_gaps} gaps from {cy_gap_min} to {cy_gap_max} years||нерегулярность промежутков между падениями государств в одном районе (1 — случайно, меньше 1 — регулярно, больше 1 — кучками); {cy_gaps} промежутков, от {cy_gap_min} до {cy_gap_max} лет]]</p></div>
      <div><p class="num">{cy_pow3}%</p><p class="sub">[[how often this test finds a planted 30-year cycle that explains a third of the swings in 155 years of data ({cy_pow2}% if it explains half): the test sees only strong cycles||как часто этот тест находит подложенный 30-летний цикл, объясняющий треть колебаний, на 155 годах данных ({cy_pow2}%, если половину): тест видит только сильные циклы]]</p></div>
    </div>
{cy_charts}
    <p class="updated">[[Horizontal axis: length of the cycle, years. Blue: how strong each period is in the data, as a multiple of the average for red noise. Grey: the level chance reaches in 5% of random series. The blue line crossing the grey one at a single period is expected by luck — we look at dozens of periods.||По горизонтали — длина цикла в годах. Синяя линия: насколько силён каждый период в данных, в разах от среднего для красного шума. Серая — уровень, которого случайность достигает в 5% случайных рядов. Пересечение серой линии на одном периоде ожидаемо по случайности — мы смотрим на десятки периодов.]]</p>
    <div class="table-wrap">
      <table class="ctry">
        <thead><tr><th>[[Series||Ряд]]</th><th>[[Strongest period||Самый сильный период]]</th><th>[[Strength||Сила]]</th><th>[[Chance, 95%||Случайность, 95%]]</th><th>[[Chance of a peak this strong anywhere||Вероятность такого пика где угодно]]</th><th>[[Verdict||Вывод]]</th></tr></thead>
        <tbody>
{cy_table}
        </tbody>
      </table>
    </div>
    <p class="honest">[[<b>History rhymes, but does not keep time.</b> No series shows a rhythm stronger than chance. The closest are stock valuations (a ~30-year swing) and wars (~18 years) — suggestive, but random series with the same memory produce peaks like these quite often. The falls of states come neither on schedule nor in neat waves: their gaps are about as irregular as pure chance (median {cy_gap_med} years).
      Two limits. The test is weak: with 150 years of data it finds even a strong cycle only part of the time, so mild cycles cannot be ruled out. And Seshat codes population once per polity, in century steps — too coarse to see Turchin's secular cycles, which play out inside a dynasty; this neither confirms nor refutes them. What the data do say: rises, peaks and falls repeat again and again, but the timing differs every time — so "a crash every N years" is not something history supports.||<b>История рифмуется, но не держит такт.</b> Ни один ряд не показывает ритма сильнее случайности. Ближе всего — оценка акций (колебание ~30 лет) и войны (~18 лет): наводит на мысль, но случайные ряды с той же памятью дают такие пики довольно часто. Падения государств приходят ни по расписанию, ни ровными волнами: промежутки между ними примерно так же нерегулярны, как чистая случайность (медиана {cy_gap_med} лет).
      Два ограничения. Тест слабый: на 150 годах данных он находит даже сильный цикл лишь иногда, поэтому мягкие циклы исключить нельзя. А Seshat кодирует население один раз на государство, шагом в век — слишком грубо, чтобы увидеть вековые циклы Турчина, которые идут внутри одной династии; это их не подтверждает и не опровергает. Что данные говорят: подъёмы, пики и падения повторяются снова и снова, но сроки каждый раз другие — так что «обвал каждые N лет» история не подтверждает.]]</p>

  </div>
</section>

<section id="thennow">
  <div class="wrap">
    <h2>[[Then &amp; Now #1 — bubbles||Тогда и сейчас №1 — пузыри]]</h2>
    <p class="intro">[[How expensive are US stocks today compared with 150 years of history? The yardstick is Robert Shiller's CAPE: the price of the S&amp;P 500 divided by the average real earnings of the last ten years — it smooths out booms and recessions. Data: Shiller, monthly since 1871, last month {tn_asof}.||Насколько дороги американские акции сегодня по сравнению со 150 годами истории? Мерка — CAPE Роберта Шиллера: цена S&amp;P 500, делённая на среднюю реальную прибыль за последние десять лет, — она сглаживает бумы и спады. Данные: Шиллер, помесячно с 1871 года, последний месяц {tn_asof}.]]</p>
    <div class="findings">
      <div><p class="num">{tn_now}</p><p class="sub">[[CAPE today — higher than in {tn_pct}% of all months since 1881 (median {tn_median})||CAPE сегодня — выше, чем в {tn_pct}% всех месяцев с 1881 года (медиана {tn_median})]]</p></div>
      <div><p class="num">{tn_high}</p><p class="sub">[[the high of this run ({tn_high_date}); only 1999–2000 was higher — record 44.2 in December 1999, before the dot-com crash||максимум нынешнего подъёма ({tn_high_date}); выше было только в 1999–2000 — рекорд 44,2 в декабре 1999, перед крахом доткомов]]</p></div>
      <div><p class="num">{tn_corr}</p><p class="sub">[[correlation of starting CAPE with the real return of the next 10 years: expensive starts, weaker decades||связь стартового CAPE с реальной доходностью следующих 10 лет: дорогой старт — слабее десятилетие]]</p></div>
    </div>
    <h3>[[150 years of CAPE||150 лет CAPE]]</h3>
{tn_cape}
    <h3>[[What the next 10 years brought, by starting CAPE||Что дали следующие 10 лет — по стартовому CAPE]]</h3>
    <div class="table-wrap">
      <table class="ctry dyntab">
        <thead><tr><th>CAPE</th><th>[[Real return a year, median (line: 10–90% of months)||Реальная доходность в год, медиана (линия: 10–90% месяцев)]]</th><th>[[Worst||Худшая]]</th><th>[[Best||Лучшая]]</th><th>[[Below zero||Ниже нуля]]</th><th>[[Decades||Десятилетий]]</th></tr></thead>
        <tbody>
{tn_buckets}
        </tbody>
      </table>
    </div>
    <p class="updated">[[S&amp;P 500 with dividends reinvested, after inflation, start months 1881–{tn_fwd_last}. Start months overlap, so "Decades" shows how many separate decades the evidence comes from: above 30 it is mostly two episodes, 1929 and 1997–2001.||S&amp;P 500 с реинвестированием дивидендов, после инфляции, стартовые месяцы 1881–{tn_fwd_last}. Стартовые месяцы перекрываются, поэтому «Десятилетий» показывает, из скольких разных десятилетий данные: выше 30 — по сути два эпизода, 1929 и 1997–2001.]]</p>
    <h3>[[After the peaks — and today||После пиков — и сегодня]]</h3>
    <p class="intro">[[Real total-return index, 100 = the peak month (for today: 100 = {tn_asof}). Years before and after on the horizontal axis, log scale.||Реальный индекс полной доходности, 100 = месяц пика (для сегодня: 100 = {tn_asof}). По горизонтали — годы до и после, логарифмическая шкала.]]</p>
{tn_paths}
    <div class="table-wrap">
      <table class="ctry">
        <thead><tr><th>[[Peak||Пик]]</th><th>CAPE</th><th>[[Fall after (real)||Падение после (реально)]]</th><th>[[Bottom||Дно]]</th><th>[[Back to the peak||Возврат к пику]]</th><th>[[Next 10 years, a year||Следующие 10 лет, в год]]</th></tr></thead>
        <tbody>
{tn_peaks}
        </tbody>
      </table>
    </div>
    <p class="honest">[[<b>Then and now.</b> A CAPE above 30 has happened in three periods: briefly in 1929, in 1997–2002, and in {tn_above30}% of months since late 2017. The first two ended with the market falling by half or more and ten years with no return after inflation. The third is still running: in 2021 the CAPE reached 38.6, the fall was a quarter and was won back in about two years; in {tn_high_date} it reached {tn_high}, a level only 1999–2000 exceeded.
      So a high CAPE is not a timer — it can stay high for years: it passed 30 in 1997 and the market kept rising until 2000. And our own test of buying cheap and selling expensive did not beat simply holding. What history does say: from a start this expensive, the decade ahead has usually been modest, and a deep fall along the way is normal. This is context, not a forecast and not advice.||<b>Тогда и сейчас.</b> CAPE выше 30 был в три периода: коротко в 1929 году, в 1997–2002 и в {tn_above30}% месяцев с конца 2017-го. Первые два закончились падением рынка вдвое и больше и десятью годами без доходности после инфляции. Третий продолжается: в 2021 году CAPE дошёл до 38,6, падение составило четверть и отыгралось примерно за два года; в {tn_high_date} он дошёл до {tn_high} — выше было только в 1999–2000.
      Значит, высокий CAPE не таймер — он может держаться годами: в 1997 году он перешёл 30, а рынок рос до 2000-го. И наша собственная проверка «купи дёшево, продай дорого» не обыграла простое удержание. Что история говорит: с такого дорогого старта следующее десятилетие обычно было скромным, а глубокое падение по пути — нормально. Это контекст, а не прогноз и не совет.]]</p>
  </div>
</section>

<section id="thennow2">
  <div class="wrap">
    <h2>[[Then &amp; Now #2 — inflation: the 1970s and the 2020s||Тогда и сейчас №2 — инфляция: 1970-е и 2020-е]]</h2>
    <p class="intro">[[Prices in the US rose faster than at any time since the early 1980s in 2022, then slowed down — and are now rising faster again. Does today look like the 1970s, when inflation came back three times, each time higher? Data: Shiller — consumer prices and the 10-year Treasury yield, monthly since 1871, last month {t2_asof}.||В 2022 году цены в США росли быстрее, чем когда-либо с начала 1980-х, потом рост замедлился — а сейчас снова ускоряется. Похоже ли это на 1970-е, когда инфляция возвращалась трижды, каждый раз выше? Данные: Шиллер — потребительские цены и доходность 10-летних казначейских облигаций, помесячно с 1871 года, последний месяц {t2_asof}.]]</p>
    <div class="findings">
      <div><p class="num">{t2_now}%</p><p class="sub">[[inflation over the last 12 months — down from {t2_p20}% ({t2_p20d}), up from {t2_low20}% ({t2_low20d}); the median since 1872 is {t2_median}%||инфляция за последние 12 месяцев — было {t2_p20}% ({t2_p20d}), потом {t2_low20}% ({t2_low20d}); медиана с 1872 года — {t2_median}%]]</p></div>
      <div><p class="num">{t2_p70}%</p><p class="sub">[[the 1970s peak ({t2_p70d}) — after two earlier waves of 6% and 12%||пик 1970-х ({t2_p70d}) — после двух более ранних волн, 6% и 12%]]</p></div>
      <div><p class="num">{t2_ry}%</p><p class="sub">[[real 10-year yield today: {t2_gs10}% minus inflation. In {t2_rymind} it was {t2_rymin}%, in 1974 {t2_ry70}%||реальная доходность 10-летних сегодня: {t2_gs10}% минус инфляция. В {t2_rymind} она была {t2_rymin}%, в 1974 году {t2_ry70}%]]</p></div>
    </div>
    <h3>[[150 years of inflation and interest rates||150 лет инфляции и ставок]]</h3>
{t2_chart}
    <p class="updated">[[Inflation: change of consumer prices over 12 months. Where the orange line is above the blue one, lenders lost money after inflation. Shiller fills the last month or two with his own estimates until the official numbers come out.||Инфляция — рост потребительских цен за 12 месяцев. Где оранжевая линия выше синей, кредиторы теряли деньги после инфляции. Последний месяц-два Шиллер заполняет своими оценками до выхода официальных цифр.]]</p>
    <h3>[[Three waves, aligned on the first peak||Три волны, совмещённые по первому пику]]</h3>
    <p class="intro">[[Inflation over 12 months; 0 on the horizontal axis = the first peak of each wave: 1947, 1969 and 2022. After WWII inflation came back once (Korean War, 9.4% in 1951) and then stayed low for 15 years. In the 1970s it fell to 2.7% in 1972 — and came back at 12.3% (1974) and 14.8% (1980).||Инфляция за 12 месяцев; 0 по горизонтали — первый пик каждой волны: 1947, 1969 и 2022. После войны инфляция вернулась один раз (Корейская война, 9,4% в 1951 году), а потом 15 лет оставалась низкой. В 1970-х она упала до 2,7% в 1972 году — и вернулась: 12,3% (1974) и 14,8% (1980).]]</p>
{t2_waves}
    <h3>[[What inflation did to savers||Что инфляция делала со сбережениями]]</h3>
    <div class="table-wrap">
      <table class="ctry dyntab">
        <thead><tr><th>[[Inflation that year||Инфляция в тот год]]</th><th>[[Years||Лет]]</th><th>[[Stocks, real, median||Акции, реально, медиана]]</th><th>[[Stocks below zero||Акции в минусе]]</th><th>[[Bonds, real, median||Облигации, реально, медиана]]</th><th>[[Bonds below zero||Облигации в минусе]]</th><th>[[For example||Например]]</th></tr></thead>
        <tbody>
{t2_buckets}
        </tbody>
      </table>
    </div>
    <p class="updated">[[Calendar years {t2_from}–{t2_to}. Stocks: S&amp;P 500 with dividends reinvested. Bonds: a 10-year US Treasury, rebuilt from its yield. "Real" means after inflation.||Календарные годы {t2_from}–{t2_to}. Акции — S&amp;P 500 с реинвестированием дивидендов. Облигации — 10-летняя казначейская облигация США, пересчитанная из доходности. «Реально» — после инфляции.]]</p>
    <div class="table-wrap">
      <table class="ctry">
        <thead><tr><th>[[Period||Период]]</th><th>[[Years||Лет]]</th><th>[[Prices rose, a year||Цены росли, в год]]</th><th>[[Stocks, real, a year||Акции, реально, в год]]</th><th>[[Bonds, real, a year||Облигации, реально, в год]]</th></tr></thead>
        <tbody>
{t2_periods}
        </tbody>
      </table>
    </div>
    <p class="honest">[[<b>Then and now.</b> So far the 2020s follow the early 1970s: a first peak, a fall to 2–3% that looked like victory, and a new rise. But history knows both endings. After WWII the second bump was the last; in the 1970s each wave came back higher, until interest rates far above inflation broke it in the early 1980s. The cushion today is thin: the 10-year yield is only {t2_ry} points above inflation. In the 1970s it swung around zero and was negative in about a third of months; what ended that era was 1981–83, when it averaged about +6.
      What 150 years say about savers: when inflation stayed below about 6%, stocks did well and bonds at least kept their value; above 6%, the median year was a loss for both, and for bonds almost always. This is context, not a forecast and not advice.||<b>Тогда и сейчас.</b> Пока 2020-е идут как начало 1970-х: первый пик, спад до 2–3%, похожий на победу, и новый рост. Но история знает оба конца. После войны второй всплеск оказался последним; в 1970-х каждая волна возвращалась выше, пока в начале 1980-х её не сломали ставки намного выше инфляции. Запас сегодня тонкий: доходность 10-летних облигаций выше инфляции всего на {t2_ry} пункта. В 1970-х она колебалась около нуля и была отрицательной примерно в трети месяцев; закончили ту эпоху 1981–83 годы, когда она была в среднем около +6.
      Что 150 лет говорят о сбережениях: пока инфляция держалась ниже примерно 6%, акции росли, а облигации как минимум сохраняли стоимость; выше 6% медианный год был убыточным для обоих, а для облигаций — почти всегда. Это контекст, а не прогноз и не совет.]]</p>
  </div>
</section>

<section id="energy">
  <div class="wrap">
    <h2>[[Energy — the blood of the economy||Энергия — кровь экономики]]</h2>
    <p class="intro">[[Every factory, truck and data centre runs on energy, so energy shows where real activity grows and where it fades.
      Data: Energy Institute Statistical Review, Ember and EIA via Our World in Data, 220 countries.||Каждый завод, грузовик и дата-центр работает на энергии, поэтому энергия показывает, где реальная активность растёт, а где угасает.
      Данные: Energy Institute Statistical Review, Ember и EIA через Our World in Data, 220 стран.]]</p>

    <h3>[[What the world runs on — share of primary energy||На чём работает мир — доля в первичной энергии]]</h3>
    <div class="table-wrap">
      <table class="ctry">
        <thead><tr><th>[[Source||Источник]]</th>{mix_head}</tr></thead>
        <tbody>
{mix_table}
        </tbody>
      </table>
    </div>

    <h3>[[The 15 largest energy users — plus Switzerland and Ukraine||15 крупнейших потребителей энергии — и Швейцария с Украиной]]</h3>
    <div class="table-wrap">
      <table class="ctry">
        <thead><tr><th>[[Country||Страна]]</th><th>[[Energy, TWh||Энергия, ТВт·ч]]</th><th>[[Share of world||Доля мира]]</th>
          <th>[[Per person, kWh||На человека, кВт·ч]]</th><th>[[Change {eprev}–{elast}||Изменение {eprev}–{elast}]]</th>
          <th>[[Low-carbon electricity*||Низкоуглеродное электричество*]]</th><th>[[Main source||Главный источник]]</th></tr></thead>
        <tbody>
{energy_table}
        </tbody>
      </table>
    </div>
    <p class="updated">[[Year {elast}. * Share of electricity from nuclear, hydro, wind, solar and other renewables. Electricity from water, atoms, wind and sun is counted as the fuel a thermal plant would need to make it.||Год {elast}. * Доля электричества из атома, гидро, ветра, солнца и других возобновляемых источников. Электричество из воды, атома, ветра и солнца считается по количеству топлива, которое понадобилось бы тепловой станции.]]</p>
    <p class="honest">[[<b>Where energy flows:</b> in ten years Asia — China, India, Indonesia, Türkiye — added the most, while Europe and Japan use less than before. Ukraine uses half as much as ten years ago — the war.
      The world still gets about four fifths of its energy from oil, coal and gas; wind and solar grow fast but from a small base.||<b>Куда течёт энергия:</b> за десять лет больше всего прибавила Азия — Китай, Индия, Индонезия, Турция, — а Европа и Япония потребляют меньше, чем раньше. Украина — вдвое меньше, чем десять лет назад: война.
      Мир по-прежнему получает около четырёх пятых энергии из нефти, угля и газа; ветер и солнце растут быстро, но с малой базы.]]</p>
  </div>
</section>

<section id="trade">
  <div class="wrap">
    <h2>[[Trade — the threads between countries||Торговля — нити между странами]]</h2>
    <p class="intro">[[Who sells what to whom: {t_exp} countries and {t_links} export links from UN Comtrade, each country's latest reported year.
      These links are the first edges of our map of the world economy.||Кто кому что продаёт: {t_exp} стран и {t_links} экспортных связей из UN Comtrade, по последнему году, за который страна отчиталась.
      Эти связи — первые рёбра нашей карты мировой экономики.]]</p>

    <h3>[[The 15 largest exporters — plus Switzerland and Ukraine||15 крупнейших экспортёров — и Швейцария с Украиной]]</h3>
    <div class="table-wrap">
      <table class="ctry trade">
        <thead><tr><th>[[Country||Страна]]</th><th>[[Exports, $ bn||Экспорт, млрд $]]</th><th>[[Year||Год]]</th>
          <th>[[Main buyers||Главные покупатели]]</th><th>[[Main goods||Главные товары]]</th></tr></thead>
        <tbody>
{trade_table}
        </tbody>
      </table>
    </div>

    <h3>[[The strongest threads||Самые толстые нити]]</h3>
    <div class="table-wrap">
      <table class="ctry">
        <thead><tr><th>[[Exporter → buyer||Экспортёр → покупатель]]</th><th>[[$ bn a year||млрд $ в год]]</th><th>[[Year||Год]]</th></tr></thead>
        <tbody>
{links_table}
        </tbody>
      </table>
    </div>
    <p class="honest">[[<b>Next:</b> join trade with industries — which sectors in one country feed which sectors in another (OECD input-output tables) — to follow how a change in one place sets others in motion.||<b>Дальше:</b> соединим торговлю с отраслями — какие отрасли одной страны питают какие отрасли другой (межотраслевые таблицы OECD), — чтобы следить, как изменение в одном месте запускает изменения в других.]]</p>
  </div>
</section>

<section id="data">
  <div class="wrap">
    <h2>[[What the whale has swallowed||Что проглотил кит]]</h2>
    <p class="intro">[[Everything lives in one data lake, queried with SQL (DuckDB). Every number from a company report keeps the date it
      was filed, so a backtest only sees what the market actually knew on that day.||Всё лежит в одном озере данных, к нему можно обращаться на SQL (DuckDB). Каждая цифра из отчёта хранит дату публикации,
      поэтому бэктест видит только то, что рынок действительно знал в тот день.]]</p>
    <div class="tiles">
{tiles}
    </div>
    <p class="updated">[[Last whale run||Последний запуск кита]]: {updated}</p>

    <h3>[[One trunk, many branches||Один ствол, много ветвей]]</h3>
    <div class="tree">
      <div class="branch"><span class="tag">live</span><h3>[[Prices||Цены]]</h3>
        <p>[[20 cryptocurrencies (Binance) and world indices, gold, oil, dollar (Yahoo) — daily history.||20 криптовалют (Binance) и мировые индексы, золото, нефть, доллар (Yahoo) — дневная история.]]</p></div>
      <div class="branch"><span class="tag">live</span><h3>SEC EDGAR</h3>
        <p>[[Fundamentals from XBRL (revenue, margins, debt, cash flow, R&amp;D…), every filing with links.||Показатели из XBRL (выручка, маржа, долг, денежный поток, R&amp;D…), все документы со ссылками.]]</p></div>
      <div class="branch"><span class="tag">live</span><h3>[[Macro||Макро]]</h3>
        <p>[[Treasury yields, Fed funds, CPI, unemployment, VIX, oil, dollar index, credit spreads from FRED.||Доходности облигаций, ставка ФРС, инфляция, безработица, VIX, нефть, доллар, кредитные спреды из FRED.]]</p></div>
      <div class="branch"><span class="tag">live</span><h3>[[News||Новости]]</h3>
        <p>[[Yahoo Finance and Google News headlines per ticker; history accumulates with each run.||Заголовки Yahoo Finance и Google News по тикерам; история копится с каждым запуском.]]</p></div>
      <div class="branch"><span class="tag plan">next</span><h3>[[Countries &amp; industries||Страны и отрасли]]</h3>
        <p>[[World Bank, IMF, OECD input-output tables, trade flows, energy — the economy as a connected system.||Всемирный банк, МВФ, межотраслевые таблицы OECD, торговля, энергия — экономика как связанная система.]]</p></div>
      <div class="branch"><span class="tag plan">next</span><h3>[[Chronicle||Летопись]]</h3>
        <p>[[10 000 years of recorded history in layers: climate, population, technology, power, ideas, markets.||10 000 лет записанной истории слоями: климат, население, технологии, власть, идеи, рынки.]]</p></div>
    </div>
  </div>
</section>

<section id="results">
  <div class="wrap">
    <h2>[[The honest result||Честный результат]]</h2>
    <div class="split">
      <div class="story">
        <p class="verdict">[[Does the model beat the market? <b>Not yet.</b>||Обгоняет ли модель рынок? <b>Пока нет.</b>]]</p>
        <p>[[My first results looked brilliant: AUC 0.74 and +112%. They were wrong — the model was tested on data
          it had already seen, the time split was sorted by ticker instead of date, and some features were constant.||Первые результаты выглядели блестяще: AUC 0.74 и +112%. Они были ошибкой: модель проверялась на данных,
          которые уже видела, разбиение по времени шло по тикерам, а не по датам, и часть признаков была константой.]]</p>
        <p>[[Rebuilt as a purged walk-forward backtest (2019–2026, ~183 US stocks, monthly retraining, 0.1% costs),
          the edge disappeared. The best variant earns 11.5% a year — less than simply holding SPY.||После перестройки в честный walk-forward бэктест (2019–2026, ~183 акции США, переобучение каждый месяц, комиссия 0.1%)
          преимущество исчезло. Лучший вариант даёт 11.5% в год — меньше, чем просто держать SPY.]]</p>
        <p>[[Trading daily turns a +24.7% paper return into −13.6%: costs eat everything. That lesson alone was worth it.||Ежедневная торговля превращает +24.7% на бумаге в −13.6%: комиссии съедают всё. Один этот урок того стоил.]]</p>
        <div class="quality">
          <div>[[1-day||1 день]] AUC <b>0.508</b></div><div>[[5-day||5 дней]] AUC <b>0.499</b></div><div>[[20-day||20 дней]] AUC <b>0.494</b></div>
        </div>
      </div>
      <div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>[[Strategy, 2019–2026||Стратегия, 2019–2026]]</th><th>[[CAGR||В год]]</th><th>Sharpe</th><th>[[Max DD||Макс. просадка]]</th></tr></thead>
            <tbody>
{results}
            </tbody>
          </table>
        </div>
      </div>
    </div>
    <figure style="margin-top:32px">
      <img src="honest_backtest_equity.png" alt="Equity curves of the model strategies versus SPY and equal-weight, log scale">
      <figcaption>[[Growth of $1, log scale: model strategies vs SPY and an equal-weight portfolio.||Рост $1, логарифмическая шкала: стратегии модели против SPY и портфеля «всё поровну».]]</figcaption>
    </figure>
  </div>
</section>

<section>
  <div class="wrap">
    <h2>[[Macro pulse||Пульс экономики]]</h2>
    <p class="intro">[[Latest values from FRED, with the change over the past year.||Последние значения из FRED и изменение за год.]]</p>
    <div class="macros">
{macro}
    </div>
  </div>
</section>

<section id="next">
  <div class="wrap">
    <h2>[[What comes next||Что дальше]]</h2>
    <ol class="road">
      <li><b>[[Updates every day by itself||Обновление каждый день само]]</b><span class="d">[[A scheduled GitHub robot refreshes prices and rebuilds this page.||Робот GitHub по расписанию обновляет цены и пересобирает эту страницу.]]</span></li>
      <li><b>[[Test the zones honestly||Честно проверить зоны]]</b><span class="d">[[Does buying "low in the range" beat holding? Same walk-forward test, after costs.||Обгоняет ли покупка «внизу диапазона» простое удержание? Тот же честный тест, с комиссиями.]]</span></li>
      <li><b>[[Countries and industries||Страны и отрасли]]</b><span class="d">[[Which sectors feed which, where energy and money accumulate, what starts next.||Какие отрасли питают какие, где копятся энергия и деньги, что запускается следом.]]</span></li>
      <li><b>[[The chronicle||Летопись]]</b><span class="d">[[History in layers, to compare what happened then with what happens now.||История слоями, чтобы сравнивать то, что было тогда, с тем, что происходит сейчас.]]</span></li>
    </ol>
  </div>
</section>

<footer>
  <div class="wrap">
    <p>[[Built with Python, pandas, DuckDB, LightGBM and parquet. Data: Binance, Yahoo Finance, SEC EDGAR, FRED, Google News, CoinGecko (live), IMF, World Bank, OECD, UN Comtrade, Our World in Data, Maddison Project, HYDE, Seshat, Wikidata, GDELT, University of Michigan, EPU, Atlas of Economic Complexity (Harvard Growth Lab), Natural Earth.||Сделано на Python, pandas, DuckDB, LightGBM и parquet. Данные: Binance, Yahoo Finance, SEC EDGAR, FRED, Google News, CoinGecko (вживую), МВФ, Всемирный банк, OECD, UN Comtrade, Our World in Data, Maddison Project, HYDE, Seshat, Natural Earth.]]</p>
    <p>[[Research project, not investment advice.||Исследовательский проект, не инвестиционный совет.]] · <a href="{repo}">GitHub</a> · [[Page built||Страница собрана]] {built}</p>
  </div>
</footer>

<script>
(function () {{
  var root = document.documentElement, btns = document.querySelectorAll(".lang button");
  function set(l) {{
    var g = {{de: "en", debridge: "bridge"}}[l];
    root.setAttribute("data-mode", l);
    root.setAttribute("data-lang", g || l);
    if (g) root.setAttribute("data-de", ""); else root.removeAttribute("data-de");
    root.lang = g ? "de" : l === "ru" ? "ru" : "en";
    btns.forEach(function (b) {{ b.setAttribute("aria-pressed", b.dataset.set === l ? "true" : "false"); }});
    try {{ localStorage.setItem("hf-lang", l); }} catch (e) {{}}
  }}
  btns.forEach(function (b) {{ b.addEventListener("click", function () {{ set(b.dataset.set); }}); }});
  set(root.getAttribute("data-mode") || root.getAttribute("data-lang"));

  // live crypto prices (CoinGecko, no key); on failure the daily close stays
  var cells = document.querySelectorAll("td.px[data-cg]");
  function fmt(v) {{
    if (v >= 1000) return Math.round(v).toLocaleString("en-US").replace(/,/g, " ");
    return v >= 1 ? v.toFixed(2) : v.toFixed(4);
  }}
  function live() {{
    var ids = Array.prototype.map.call(cells, function (c) {{ return c.dataset.cg; }}).join(",");
    fetch("https://api.coingecko.com/api/v3/simple/price?vs_currencies=usd&include_24hr_change=true&ids=" + ids)
      .then(function (r) {{ return r.json(); }})
      .then(function (d) {{
        cells.forEach(function (c) {{
          var q = d[c.dataset.cg]; if (!q || !q.usd) return;
          c.textContent = fmt(q.usd); c.classList.add("live");
          var ch = c.parentNode.querySelector("td.d1");
          if (ch && q.usd_24h_change != null) {{
            ch.textContent = (q.usd_24h_change >= 0 ? "+" : "") + q.usd_24h_change.toFixed(1) + "%";
            ch.className = "d1 " + (q.usd_24h_change < 0 ? "neg" : "pos");
          }}
        }});
      }}).catch(function () {{}});
  }}
  if (cells.length) {{ live(); setInterval(live, 60000); }}
}})();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print("written", OUT.relative_to(ROOT))
    from i18n_de import write_pages_dict  # German for country.html and graph.html (docs/i18n.js)
    print("written", write_pages_dict().relative_to(ROOT))
