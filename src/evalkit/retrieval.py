"""Retrieval metrics: score the retriever on its own, before blaming the generator.

All functions take the ranked list of retrieved IDs and the set of IDs a person marked
relevant for that question. Labels are the expensive part; the maths is not.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence, Set


def _check_k(k: int) -> None:
    if k < 1:
        raise ValueError("k must be at least 1")


def recall_at_k(retrieved: Sequence[str], relevant: Set[str], k: int) -> float:
    """Share of the relevant documents that appear in the top ``k``."""
    _check_k(k)
    if not relevant:
        raise ValueError("recall is undefined without relevant documents")
    return len(set(retrieved[:k]) & relevant) / len(relevant)


def precision_at_k(retrieved: Sequence[str], relevant: Set[str], k: int) -> float:
    """Share of the top ``k`` that is relevant. Divides by ``k`` even if fewer came back."""
    _check_k(k)
    return sum(doc in relevant for doc in retrieved[:k]) / k


def hit_rate_at_k(retrieved: Sequence[str], relevant: Set[str], k: int) -> float:
    """1.0 if anything relevant is in the top ``k``, else 0.0. Average it over questions."""
    _check_k(k)
    return float(any(doc in relevant for doc in retrieved[:k]))


def reciprocal_rank(retrieved: Sequence[str], relevant: Set[str]) -> float:
    """1/rank of the first relevant document; average over questions for MRR."""
    for rank, doc in enumerate(retrieved, start=1):
        if doc in relevant:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(retrieved: Sequence[str], relevant: Set[str], k: int) -> float:
    """Normalised discounted cumulative gain with binary relevance."""
    _check_k(k)
    dcg = sum(
        1.0 / math.log2(rank + 1)
        for rank, doc in enumerate(retrieved[:k], start=1)
        if doc in relevant
    )
    ideal = sum(1.0 / math.log2(rank + 1) for rank in range(1, min(len(relevant), k) + 1))
    return dcg / ideal if ideal else 0.0


def context_precision(retrieved: Sequence[str], relevant: Set[str], k: int) -> float:
    """Mean of precision@i over the ranks i (up to ``k``) that hold a relevant item.

    This is the rank-weighted formula Ragas documents for Context Precision, computed
    from human labels instead of an LLM's relevance calls. It rewards putting relevant
    chunks first, which plain precision@k ignores.
    """
    _check_k(k)
    total = 0.0
    hits = 0
    for i, doc in enumerate(retrieved[:k], start=1):
        if doc in relevant:
            hits += 1
            total += hits / i
    return total / hits if hits else 0.0


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.casefold()) if len(t) > 2}


def token_overlap_support(claim: str, contexts: Sequence[str], threshold: float = 0.6) -> bool:
    """Crude stand-in for an entailment check: most of the claim's words appear in one context.

    Good enough for unit tests and obvious cases; replace with an NLI model or an LLM judge
    for real faithfulness scoring. Paraphrases defeat it.
    """
    claim_tokens = _tokens(claim)
    if not claim_tokens:
        return True
    return any(len(claim_tokens & _tokens(c)) / len(claim_tokens) >= threshold for c in contexts)


def split_claims(answer: str) -> list[str]:
    """Sentence split as a cheap proxy for claim extraction (Ragas uses an LLM for this)."""
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", answer) if s.strip()]


def faithfulness(
    answer: str,
    contexts: Sequence[str],
    supports: Callable[[str, Sequence[str]], bool] = token_overlap_support,
) -> float:
    """Supported claims / total claims, the same ratio Ragas defines for Faithfulness.

    The structure matches; the parts do not. Claims come from a sentence split and
    support from ``supports``, so treat the number as a smoke test, not a Ragas score.
    """
    claims = split_claims(answer)
    if not claims:
        return 0.0
    return sum(supports(c, contexts) for c in claims) / len(claims)
