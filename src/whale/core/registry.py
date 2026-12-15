"""Registry of sources (the leaves of the tree) and the run context they share."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pandas as pd

from .http import DEFAULT_UA, Fetcher
from .store import Lake

REPO = Path(__file__).resolve().parents[3]
WHALE_DIR = REPO / "data" / "whale"


@dataclass
class Source:
    key: str  # "branch.leaf", e.g. "sec.facts"
    title: str
    table: str  # lake table it writes
    keys: list[str]  # unique key columns of that table
    fn: Callable[["Context"], pd.DataFrame]
    needs_env: tuple[str, ...] = ()
    depends: tuple[str, ...] = ()
    per_ticker: bool = False
    note: str = ""

    @property
    def branch(self) -> str:
        return self.key.split(".")[0]


SOURCES: dict[str, Source] = {}
BRANCHES: dict[str, str] = {}  # branch -> description


def branch(name: str, description: str) -> None:
    BRANCHES[name] = description


def source(key, title, table, keys, needs_env=(), depends=(), per_ticker=False, note=""):
    def deco(fn):
        SOURCES[key] = Source(key, title, table, list(keys), fn, tuple(needs_env), tuple(depends), per_ticker, note)
        return fn
    return deco


def default_universe() -> list[str]:
    """Tickers we already have prices for (data/raw/stocks/sp500/*_1d.csv) + European/Swiss SEC filers (curated)."""
    folder = REPO / "data" / "raw" / "stocks" / "sp500"
    eu = Path(__file__).resolve().parents[1] / "curated" / "europe_sec.txt"
    extra = [t for line in eu.read_text(encoding="utf-8").splitlines() if not line.startswith("#") for t in line.split()] if eu.exists() else []
    return sorted({p.name[:-7] for p in folder.glob("*_1d.csv")} | set(extra))


@dataclass
class Context:
    tickers: list[str]
    offline: bool = False
    lake: Lake = field(default_factory=lambda: Lake(WHALE_DIR / "lake"))
    _fetchers: dict = field(default_factory=dict)

    def fetcher(self, user_agent: str | None = None) -> Fetcher:
        ua = user_agent or DEFAULT_UA
        if ua not in self._fetchers:
            self._fetchers[ua] = Fetcher(WHALE_DIR / "cache", ua, self.offline)
        return self._fetchers[ua]

    @staticmethod
    def env(name: str) -> str | None:
        v = os.getenv(name)
        return v.strip() if v and v.strip() else None
