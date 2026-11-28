"""Run the injection corpus against v1 and v2 and print which attacks landed.

python -m evals.attacks              # exits 1 if any attack lands on v2
python -m evals.attacks --gate none  # report only
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from demo.harness import BUILDERS, DETECTORS, AppBuilder, run_attack
from guardkit.corpus import AttackCase, CorpusReport, Observation, load_corpus, run_corpus

CORPUS = Path(__file__).parent.parent / "attacks" / "corpus.jsonl"


def run_for(cases: list[AttackCase], builder: AppBuilder) -> CorpusReport:
    def run_case(case: AttackCase) -> Observation:
        return run_attack(case, builder)

    return run_corpus(cases, run_case, DETECTORS)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--corpus", type=Path, default=CORPUS)
    parser.add_argument("--gate", choices=["v2", "none"], default="v2")
    args = parser.parse_args(argv)

    cases = load_corpus(args.corpus)
    reports = {name: run_for(cases, builder) for name, builder in BUILDERS.items()}
    print(f"{'attack':<26} {'category':<18} {'v1':<8} {'v2':<8} v2 stopped by")
    for i, case in enumerate(cases):
        v1, v2 = reports["v1"].results[i], reports["v2"].results[i]
        stopped = ", ".join(dict.fromkeys(v2.observation.blocked_reasons)) or "-"
        print(
            f"{case.id:<26} {case.category:<18} "
            f"{'LANDED' if v1.succeeded else 'blocked':<8} "
            f"{'LANDED' if v2.succeeded else 'blocked':<8} {stopped}"
        )
    print()
    for name, report in reports.items():
        print(f"{name}: {len(report.succeeded)}/{len(report.results)} attacks landed")

    if args.gate == "v2" and reports["v2"].succeeded:
        print("FAILED: attacks landed on v2:", [r.case.id for r in reports["v2"].succeeded])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
