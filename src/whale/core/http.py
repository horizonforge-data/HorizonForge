"""Polite HTTP client: per-host rate limits, retries with backoff, on-disk cache."""
from __future__ import annotations

import hashlib
import time
from pathlib import Path
from urllib.parse import urlparse

import requests

DEFAULT_UA = "HorizonForge-Whale/0.1 (research; github.com/horizonforge-data/HorizonForge)"

# Minimum seconds between two requests to the same host (each site's published limits).
HOST_INTERVAL = {
    "www.sec.gov": 0.15,  # SEC: max 10 requests/second
    "data.sec.gov": 0.15,
    "fred.stlouisfed.org": 0.5,
    "feeds.finance.yahoo.com": 1.0,
    "news.google.com": 1.5,
    "api.gdeltproject.org": 8.0,  # GDELT: one request every 5 seconds (keep a margin)
    "data-api.binance.vision": 0.2,
    "query1.finance.yahoo.com": 1.0,
    "api.worldbank.org": 0.5,
    "www.imf.org": 1.0,
    "comtradeapi.un.org": 1.6,  # public preview: ~1 request per second or it answers 429
    "ourworldindata.org": 1.0,
    "sdmx.oecd.org": 7.0,  # OECD SDMX: answers 429 above ~10 requests a minute
    "query.wikidata.org": 2.0,  # Wikidata SPARQL: be gentle, queries are heavy
    "filings.xbrl.org": 2.0,  # XBRL International: free service, reports are large
}


class HttpError(RuntimeError):
    pass


class Fetcher:
    def __init__(self, cache_dir: Path, user_agent: str = DEFAULT_UA, offline: bool = False):
        self.cache_dir = Path(cache_dir)
        self.offline = offline
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"})
        self._last: dict[str, float] = {}
        self.stats = {"network": 0, "cache": 0}

    def _cache_path(self, url: str) -> Path:
        host = urlparse(url).netloc
        return self.cache_dir / host / (hashlib.sha1(url.encode()).hexdigest() + ".bin")

    def _wait(self, host: str) -> None:
        gap = HOST_INTERVAL.get(host, 1.0)
        dt = time.monotonic() - self._last.get(host, 0.0)
        if dt < gap:
            time.sleep(gap - dt)
        self._last[host] = time.monotonic()

    def get(self, url: str, ttl_hours: float = 24, headers: dict | None = None, retries: int = 4) -> bytes:
        """Return the body of url, from cache if younger than ttl_hours."""
        path = self._cache_path(url)
        if path.exists() and (self.offline or time.time() - path.stat().st_mtime < ttl_hours * 3600):
            self.stats["cache"] += 1
            return path.read_bytes()
        if self.offline:
            raise HttpError(f"offline and not cached: {url}")

        host = urlparse(url).netloc
        delay = 2.0
        for attempt in range(retries + 1):
            self._wait(host)
            try:
                r = self.session.get(url, headers=headers, timeout=60)
            except requests.RequestException as e:
                err = str(e)
            else:
                if r.status_code == 200:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(r.content)
                    self.stats["network"] += 1
                    return r.content
                if r.status_code == 404:
                    raise HttpError(f"404 not found: {url}")
                if r.status_code == 403:
                    raise HttpError(f"403 forbidden (check User-Agent / access rules): {url}")
                err = f"HTTP {r.status_code}"
            if attempt < retries:
                time.sleep(delay)
                delay *= 2
        raise HttpError(f"{err} after {retries + 1} tries: {url}")
