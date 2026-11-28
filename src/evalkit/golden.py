"""Golden-set runner: load cases, run a target on each, score, compare with a baseline."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from evalkit.assertions import AssertionResult, build_check
from evalkit.stats import wilson_interval

Target = Callable[[str], str]


@dataclass(frozen=True)
class GoldenCase:
    id: str
    input: str
    checks: tuple[Mapping[str, Any], ...]
    tags: tuple[str, ...] = ()


@dataclass
class CaseResult:
    case: GoldenCase
    runs: list[list[AssertionResult]]
    min_pass_fraction: float

    @property
    def run_passes(self) -> int:
        return sum(all(r.passed for r in run) for run in self.runs)

    @property
    def passed(self) -> bool:
        return self.run_passes / len(self.runs) >= self.min_pass_fraction

    def failures(self) -> list[AssertionResult]:
        return [r for run in self.runs for r in run if not r.passed]


@dataclass
class Report:
    results: list[CaseResult] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(r.passed for r in self.results)

    @property
    def pass_rate(self) -> float:
        return self.passed / self.total if self.total else 0.0

    def interval(self, confidence: float = 0.95) -> tuple[float, float]:
        return wilson_interval(self.passed, self.total, confidence)

    def by_tag(self) -> dict[str, tuple[int, int]]:
        counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for r in self.results:
            for tag in r.case.tags or ("untagged",):
                counts[tag][0] += int(r.passed)
                counts[tag][1] += 1
        return {tag: (p, t) for tag, (p, t) in sorted(counts.items())}

    def outcomes(self) -> dict[str, bool]:
        return {r.case.id: r.passed for r in self.results}


def load_cases(path: Path) -> list[GoldenCase]:
    cases: list[GoldenCase] = []
    seen: set[str] = set()
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip() or line.lstrip().startswith("//"):
            continue
        raw = json.loads(line)
        case_id = raw["id"]
        # Duplicate IDs silently overwrite each other in baselines, hiding regressions.
        if case_id in seen:
            raise ValueError(f"{path}:{lineno}: duplicate case id {case_id!r}")
        seen.add(case_id)
        cases.append(
            GoldenCase(
                id=case_id,
                input=raw["input"],
                checks=tuple(raw["checks"]),
                tags=tuple(raw.get("tags", ())),
            )
        )
    return cases


def run_golden(
    cases: Iterable[GoldenCase],
    target: Target,
    *,
    repeats: int = 1,
    min_pass_fraction: float = 1.0,
) -> Report:
    """Run every case ``repeats`` times.

    A case passes when at least ``min_pass_fraction`` of its runs pass every check.
    With a non-deterministic model, ``repeats=5, min_pass_fraction=0.8`` tolerates one
    bad sample per case instead of making the whole gate flaky.
    """
    if repeats < 1:
        raise ValueError("repeats must be at least 1")
    report = Report()
    for case in cases:
        checks = [build_check(spec) for spec in case.checks]
        runs = []
        for _ in range(repeats):
            output = target(case.input)
            runs.append([check(output) for check in checks])
        report.results.append(CaseResult(case, runs, min_pass_fraction))
    return report


def regressions(baseline: Mapping[str, bool], current: Mapping[str, bool]) -> list[str]:
    """Case IDs that passed in the baseline and fail now.

    Gating on "no new failures" catches a change that breaks three cases while fixing
    three others, which an unchanged pass rate would hide.
    """
    return sorted(cid for cid, ok in baseline.items() if ok and current.get(cid) is False)
