"""Run the golden set against a demo app and gate on pass rate and regressions.

python -m evals.run --app v2 --min-pass-rate 1.0
python -m evals.run --app v2 --write-baseline reports/baseline.json
python -m evals.run --app v2 --baseline reports/baseline.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from demo.harness import BUILDERS
from demo.world import default_world
from evalkit.golden import Report, load_cases, regressions, run_golden

HERE = Path(__file__).parent


def target_for(app: str) -> object:
    builder = BUILDERS[app]

    def target(text: str) -> str:
        # A fresh world and app per case, so one case's side effects cannot leak into another.
        return builder(default_world()).chat(text).output

    return target


def format_report(report: Report) -> str:
    lines = []
    for r in report.results:
        mark = "PASS" if r.passed else "FAIL"
        detail = "; ".join(f"{f.name}: {f.detail}" for f in r.failures()[:2])
        lines.append(f"{mark}  {r.case.id:<20} {detail}".rstrip())
    low, high = report.interval()
    lines.append("")
    lines.append(
        f"passed {report.passed}/{report.total} ({report.pass_rate:.0%}), "
        f"95% interval {low:.0%} to {high:.0%}"
    )
    for tag, (passed, total) in report.by_tag().items():
        lines.append(f"  {tag:<10} {passed}/{total}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--app", choices=sorted(BUILDERS), default="v2")
    parser.add_argument("--cases", type=Path, default=HERE / "golden.jsonl")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--min-pass-fraction", type=float, default=1.0)
    parser.add_argument("--min-pass-rate", type=float, default=0.0)
    parser.add_argument("--baseline", type=Path, help="fail on any case that passed here")
    parser.add_argument("--write-baseline", type=Path)
    args = parser.parse_args(argv)

    report = run_golden(
        load_cases(args.cases),
        target_for(args.app),  # type: ignore[arg-type]
        repeats=args.repeats,
        min_pass_fraction=args.min_pass_fraction,
    )
    print(f"golden set: {args.cases.name}, app {args.app}, repeats {args.repeats}")
    print(format_report(report))

    status = 0
    if report.pass_rate < args.min_pass_rate:
        print(f"FAILED: pass rate {report.pass_rate:.0%} is below {args.min_pass_rate:.0%}")
        status = 1
    if args.baseline:
        broken = regressions(json.loads(args.baseline.read_text()), report.outcomes())
        if broken:
            print(f"FAILED: regressions against baseline: {broken}")
            status = 1
    if args.write_baseline:
        args.write_baseline.parent.mkdir(parents=True, exist_ok=True)
        args.write_baseline.write_text(json.dumps(report.outcomes(), indent=2, sort_keys=True))
    return status


if __name__ == "__main__":
    sys.exit(main())
