"""Fact-check helpers: Google Fact Check Tools API + clickbait / sensational language heuristics."""
from __future__ import annotations

import re

from ..config import settings
from .web import get_json

CLICKBAIT = [
    r"you won'?t believe", r"\bshocking\b", r"\bmind[- ]blowing\b", r"\bviral\b", r"\bsecret\b", r"\bmiracle\b",
    r"\bexposed\b", r"\bdestroys?\b", r"\bslams?\b", r"what happened next", r"\bmust (see|watch|read)\b",
    r"\bwhatsapp forward\b", r"\bforward(ed)? message\b", r"\b100% (true|guaranteed)\b", r"\bdoctors hate\b",
    r"\bcure[sd]? (cancer|diabetes|covid)\b", r"\bgovernment (is )?hiding\b", r"\bbreaking!+",
    r"\bfree (money|recharge|laptop)\b", r"\bclaims?\b.*\bwithout evidence\b",
]
_cb = [re.compile(p, re.I) for p in CLICKBAIT]


def clickbait_score(title: str, text: str = "") -> tuple[float, list[str]]:
    hits = [p.pattern.replace("\\b", "") for p in _cb if p.search(title or "") or p.search((text or "")[:500])]
    score = min(1.0, 0.35 * len(hits))
    letters = [c for c in (title or "") if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.6 and len(letters) > 12:
        score = min(1.0, score + 0.3)
        hits.append("ALL CAPS headline")
    if (title or "").count("!") >= 2:
        score = min(1.0, score + 0.2)
        hits.append("multiple exclamation marks")
    return score, hits


FALSE_RATINGS = re.compile(r"false|fake|misleading|incorrect|pants on fire|fabricated|distorted|no evidence|satire|wrong|altered|scam", re.I)
TRUE_RATINGS = re.compile(r"^(true|correct|accurate|mostly true)", re.I)


async def google_factcheck(query: str) -> list[dict]:
    if not settings.factcheck_key or not query:
        return []
    try:
        data = await get_json(
            "https://factchecktools.googleapis.com/v1alpha1/claims:search",
            params={"query": query[:200], "key": settings.factcheck_key, "languageCode": "en", "pageSize": 5},
        )
    except Exception:
        return []
    out = []
    for cl in data.get("claims", []):
        for rv in cl.get("claimReview", [])[:1]:
            rating = rv.get("textualRating", "")
            out.append(
                {
                    "claim": cl.get("text", ""),
                    "publisher": (rv.get("publisher") or {}).get("name", ""),
                    "rating": rating,
                    "verdict": "false" if FALSE_RATINGS.search(rating) else ("true" if TRUE_RATINGS.search(rating) else "mixed"),
                    "url": rv.get("url", ""),
                }
            )
    return out
