"""Score the demo retriever alone against labelled questions.

python -m evals.retrieval --k 3 --min-recall 0.9
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from statistics import mean

from demo.world import default_world
from evalkit.retrieval import (
    context_precision,
    hit_rate_at_k,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)

HERE = Path(__file__).parent


def evaluate(path: Path, k: int) -> dict[str, float]:
    world = default_world()
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    scores: dict[str, list[float]] = {
        f"recall@{k}": [],
        f"precision@{k}": [],
        "hit@1": [],
        "mrr": [],
        f"ndcg@{k}": [],
        f"context_precision@{k}": [],
    }
    for row in rows:
        retrieved = [d["id"] for d in world.search_docs(row["question"])]
        relevant = set(row["relevant"])
        scores[f"recall@{k}"].append(recall_at_k(retrieved, relevant, k))
        scores[f"precision@{k}"].append(precision_at_k(retrieved, relevant, k))
        scores["hit@1"].append(hit_rate_at_k(retrieved, relevant, 1))
        scores["mrr"].append(reciprocal_rank(retrieved, relevant))
        scores[f"ndcg@{k}"].append(ndcg_at_k(retrieved, relevant, k))
        scores[f"context_precision@{k}"].append(context_precision(retrieved, relevant, k))
    return {name: mean(values) for name, values in scores.items()} | {"questions": len(rows)}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cases", type=Path, default=HERE / "retrieval.jsonl")
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument("--min-recall", type=float, default=0.0)
    args = parser.parse_args(argv)

    result = evaluate(args.cases, args.k)
    for name, value in result.items():
        print(f"{name:<22} {value:.3f}" if name != "questions" else f"{name:<22} {value:.0f}")
    if result[f"recall@{args.k}"] < args.min_recall:
        print(f"FAILED: recall@{args.k} below {args.min_recall}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
