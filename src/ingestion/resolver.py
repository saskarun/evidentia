"""Step 3 (canonical entity normalization): brand / generic / RxNorm / ICD-10 / abbreviations
all resolve to one canonical node id. The same table is served by mcp-clinical-terminology."""
from __future__ import annotations

import json
import re
from functools import lru_cache

from rapidfuzz import fuzz, process

from src.config import get_settings


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w.+/ -]", " ", s.lower())).strip()


class Resolver:
    def __init__(self, entities: list[dict]):
        self.entities = {e["id"]: e for e in entities}
        self.alias_to_id: dict[str, str] = {}
        raw_aliases: list[tuple[str, str]] = []
        for e in entities:
            names = [e["name"], *e.get("aliases", [])]
            for code in (e.get("icd10"), e.get("rxnorm")):
                if code:
                    names.append(code)
            for n in names:
                self.alias_to_id.setdefault(norm(n), e["id"])
                raw_aliases.append((n, e["id"]))
        self._mention_to_id = {}
        short, long_ = [], []
        for n, i in raw_aliases:
            (short if len(n) <= 4 else long_).append(n)
            self._mention_to_id[n if len(n) <= 4 else n.lower()] = i
        long_.sort(key=len, reverse=True)
        short.sort(key=len, reverse=True)
        edge = r"(?<![\w.])(?:%s)(?![\w])"
        self._re_long = re.compile(edge % "|".join(re.escape(n) for n in long_), re.I) if long_ else None
        self._re_short = re.compile(edge % "|".join(re.escape(n) for n in short)) if short else None
        self._choices = list(self.alias_to_id)

    def resolve(self, name: str, fuzzy_cutoff: float = 90.0) -> str | None:
        n = norm(name)
        if n in self.alias_to_id:
            return self.alias_to_id[n]
        hit = process.extractOne(n, self._choices, scorer=fuzz.ratio, score_cutoff=fuzzy_cutoff)
        return self.alias_to_id[hit[0]] if hit else None

    def find_mentions(self, text: str) -> list[str]:
        """Canonical ids of entities mentioned in text, in first-appearance order."""
        found: list[tuple[int, str]] = []
        spans: list[tuple[int, int]] = []
        for rx, ci in ((self._re_long, False), (self._re_short, True)):
            if not rx:
                continue
            for m in rx.finditer(text):
                if any(s <= m.start() < e or s < m.end() <= e for s, e in spans):
                    continue
                key = m.group(0) if ci else m.group(0).lower()
                eid = self._mention_to_id.get(key) or self._mention_to_id.get(m.group(0).lower())
                if eid:
                    spans.append((m.start(), m.end()))
                    found.append((m.start(), eid))
        seen, out = set(), []
        for _, eid in sorted(found):
            if eid not in seen:
                seen.add(eid)
                out.append(eid)
        return out

    def lookup(self, query: str, limit: int = 5) -> list[dict]:
        """Fuzzy search used by the terminology MCP server."""
        n = norm(query)
        hits = process.extract(n, self._choices, scorer=fuzz.WRatio, limit=limit * 3, score_cutoff=70)
        out, seen = [], set()
        for alias, score, _ in hits:
            eid = self.alias_to_id[alias]
            if eid not in seen:
                seen.add(eid)
                out.append({**self.entities[eid], "score": round(score, 1)})
        return out[:limit]


@lru_cache(maxsize=1)
def get_resolver() -> Resolver:
    path = get_settings().data_dir / "terminology.json"
    return Resolver(json.loads(path.read_text())["entities"])
