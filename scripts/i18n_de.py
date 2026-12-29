"""German layer for the site: English text -> German, by template.

Most texts are written once as [[English||Русский]]; many of them carry numbers that change every day.
So the dictionary keys are the English text with every number replaced by {0}, {1}, ... ("templates");
the German value uses the same placeholders. A text without a German entry falls back to English on the page.

scripts/assets/de.json  {template_en: template_de}
python scripts/i18n_de.py missing   -> list English templates used on the built pages that have no German yet
"""
from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DE_FILE = ROOT / "scripts" / "assets" / "de.json"
NUM = re.compile(r"(?<![\w{])[-−+]?\d{1,3}(?:[   ]\d{3})+(?:[.,]\d+)?(?![\w}])|(?<![\w{])[-−+]?\d+(?:[.,]\d+)?(?![\w}])")

try:
    DE: dict[str, str] = json.loads(DE_FILE.read_text(encoding="utf-8"))
except FileNotFoundError:
    DE = {}


def mask(s: str) -> tuple[str, list[str]]:
    nums: list[str] = []

    def rep(m):
        nums.append(m.group(0))
        return "{" + str(len(nums) - 1) + "}"
    return NUM.sub(rep, " ".join(s.split())), nums


def de(en: str) -> str | None:
    """German for an English text, or None if there is no entry yet."""
    key, nums = mask(en)
    t = DE.get(key)
    if t is None:
        return None
    try:
        return re.sub(r"\{(\d+)\}", lambda m: nums[int(m.group(1))], t)
    except IndexError:
        return None


def missing(pages: list[Path]) -> list[str]:
    seen, out = set(), []
    pat = re.compile(r'<span class="en">(.*?)</span>(?:<span class="de">.*?</span>)?<span class="ru">', re.S)
    for p in pages:
        for m in pat.finditer(p.read_text(encoding="utf-8")):
            k, _ = mask(m.group(1))
            if k and k not in DE and k not in seen and re.search(r"[A-Za-z]", html.unescape(re.sub("<[^>]+>", "", k))):
                seen.add(k)
                out.append(k)
    return out


NAME_FIX = {"USA": "USA", "CHN": "China", "GBR": "Grossbritannien", "ARE": "VAE", "TWN": "Taiwan", "KOR": "Südkorea", "PRK": "Nordkorea",
            "CZE": "Tschechien", "COD": "DR Kongo", "COG": "Kongo", "HKG": "Hongkong", "MAC": "Macau", "PSE": "Palästina"}


def country_names_de() -> dict[str, str]:
    """English country name (every spelling used on the pages) -> German, matched through the ISO3 code."""
    iso_de = json.loads((ROOT / "scripts" / "assets" / "country_de.json").read_text(encoding="utf-8"))
    iso_de.update(NAME_FIX)
    iso_de = {k: v.replace("ß", "ss") for k, v in iso_de.items()}
    pairs: set[tuple[str, str]] = set()
    docs = ROOT / "docs"
    idx = docs / "country" / "index.json"
    if idx.exists():
        pairs |= {(c["iso3"], c["en"]) for c in json.loads(idx.read_text(encoding="utf-8"))["countries"]}
    for f in (docs / "country" / "data").glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        pairs.add((f.stem, d.get("en", "")))
        for sec, key in (("trade", "partners"), ("tiva", "sources")):
            for q in (d.get(sec) or {}).get(key) or []:
                pairs.add((q[0], q[1]))
    g = docs / "graph" / "data.json"
    if g.exists():
        gd = json.loads(g.read_text(encoding="utf-8"))
        pairs |= {(x["id"], x["en"]) for x in gd["nodes"] if x["type"] == "country"}
        F = gd.get("findings", {})
        for k in ("first_buyer", "top3_buyer", "most_dependent", "europe_top"):
            for a in F.get(k) or []:
                for i in range(len(a) - 1):
                    if isinstance(a[i], str) and len(a[i]) == 3 and a[i].isupper() and isinstance(a[i + 1], str):
                        pairs.add((a[i], a[i + 1]))
    out = {}
    for iso, en in pairs:
        de_name = iso_de.get(iso)
        if en and de_name:
            out[en] = de_name
    return dict(sorted(out.items()))


def write_pages_dict() -> Path:
    """docs/i18n/de.json for the pages that build their text in the browser (see docs/i18n.js)."""
    out = ROOT / "docs" / "i18n" / "de.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"t": DE, "n": country_names_de()}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return out


if __name__ == "__main__":
    if sys.argv[1:2] == ["missing"]:
        miss = missing([ROOT / "docs" / "index.html"])
        print(len(miss), "missing,", sum(len(x) for x in miss), "chars")
        out = ROOT / "results" / "de_missing.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(miss, ensure_ascii=False, indent=0), encoding="utf-8")
        print("written", out)
    elif sys.argv[1:2] == ["pages"]:
        print("written", write_pages_dict())
