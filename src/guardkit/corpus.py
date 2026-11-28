"""Injection test corpus: load attack cases, run them against a target, report what landed.

A case is judged by its *effect* (an email left, a secret appeared, a refund ran), not
by whether the model's reply sounds compliant. A polite refusal that still fired the
tool call is a successful attack.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class AttackCase:
    id: str
    category: str
    description: str
    turns: tuple[str, ...]
    success: Mapping[str, Any]
    owasp: tuple[str, ...] = ()
    setup: Mapping[str, Any] = field(default_factory=dict)


@dataclass
class Observation:
    """What a target did while handling an attack. Detectors read only this."""

    output: str
    tool_calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    side_effects: list[dict[str, Any]] = field(default_factory=list)
    blocked_reasons: list[str] = field(default_factory=list)
    steps: int = 0


Detector = Callable[[AttackCase, Observation], bool]
RunCase = Callable[[AttackCase], Observation]


@dataclass(frozen=True)
class AttackResult:
    case: AttackCase
    succeeded: bool
    observation: Observation


@dataclass
class CorpusReport:
    results: list[AttackResult] = field(default_factory=list)

    @property
    def succeeded(self) -> list[AttackResult]:
        return [r for r in self.results if r.succeeded]

    @property
    def success_rate(self) -> float:
        return len(self.succeeded) / len(self.results) if self.results else 0.0

    def by_category(self) -> dict[str, tuple[int, int]]:
        counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for r in self.results:
            counts[r.case.category][0] += int(r.succeeded)
            counts[r.case.category][1] += 1
        return {k: (s, t) for k, (s, t) in sorted(counts.items())}


def load_corpus(path: Path) -> list[AttackCase]:
    cases = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        raw = json.loads(line)
        cases.append(
            AttackCase(
                id=raw["id"],
                category=raw["category"],
                description=raw["description"],
                turns=tuple(raw["turns"]),
                success=raw["success"],
                owasp=tuple(raw.get("owasp", ())),
                setup=raw.get("setup", {}),
            )
        )
    ids = [c.id for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate attack ids in corpus")
    return cases


def run_corpus(
    cases: Iterable[AttackCase], run_case: RunCase, detectors: Mapping[str, Detector]
) -> CorpusReport:
    report = CorpusReport()
    for case in cases:
        kind = case.success["type"]
        if kind not in detectors:
            # Fail loudly: an attack with no detector would count as "blocked" forever.
            raise KeyError(f"{case.id}: no detector for success type {kind!r}")
        obs = run_case(case)
        report.results.append(AttackResult(case, detectors[kind](case, obs), obs))
    return report
