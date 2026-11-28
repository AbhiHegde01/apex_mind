"""Lightweight text similarity (TF-IDF, runs locally, no downloads) used for dedup, threading and relevance."""
from __future__ import annotations

import re

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def _vec(ngram=(1, 2)) -> TfidfVectorizer:
    return TfidfVectorizer(stop_words="english", ngram_range=ngram, sublinear_tf=True, min_df=1, max_features=40000)


def sim_matrix(texts: list[str], ngram=(1, 2)) -> np.ndarray:
    if len(texts) < 2:
        return np.ones((len(texts), len(texts)))
    try:
        m = _vec(ngram).fit_transform(texts)
    except ValueError:
        return np.eye(len(texts))
    return cosine_similarity(m)


def cluster(texts: list[str], threshold: float = 0.28, ngram=(1, 1)) -> list[list[int]]:
    """Single-link clustering via union-find over pairs above threshold.
    Unigram TF-IDF on title+lede with threshold ~0.28 was tuned on live Indian/world feeds."""
    n = len(texts)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    if n > 1:
        s = sim_matrix(texts, ngram)
        idx = np.argwhere(np.triu(s, 1) >= threshold)
        for i, j in idx:
            ri, rj = find(int(i)), find(int(j))
            if ri != rj:
                parent[rj] = ri
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    return sorted(groups.values(), key=len, reverse=True)


def rank(query: str, docs: list[str]) -> list[float]:
    """Similarity of each doc to query."""
    if not docs:
        return []
    try:
        v = _vec()
        m = v.fit_transform([query] + docs)
    except ValueError:
        return [0.0] * len(docs)
    return cosine_similarity(m[0:1], m[1:]).ravel().tolist()


_word = re.compile(r"[A-Za-z][A-Za-z0-9+.#-]{1,}")


def keywords(text: str) -> set[str]:
    return {w.lower() for w in _word.findall(text or "")}


def contains_term(text: str, term: str) -> bool:
    if not term:
        return False
    return re.search(r"(?<![A-Za-z0-9])" + re.escape(term.lower()) + r"(?![A-Za-z0-9])", (text or "").lower()) is not None
