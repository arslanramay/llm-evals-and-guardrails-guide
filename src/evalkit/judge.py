"""LLM-as-judge: a narrow interface, a fake for tests, and calibration against human labels.

A judge is a model call like any other, so it gets the same treatment as the app: a
versioned rubric, a schema for its verdict, and its own eval (``calibrate``) that says
how often it agrees with people before anyone trusts its numbers.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, Field


class Verdict(BaseModel):
    """What a pointwise judge must return. Parse the judge's raw output into this, or fail."""

    passed: bool
    score: int = Field(ge=1, le=5)
    reason: str = Field(max_length=500)


@dataclass(frozen=True)
class JudgeInput:
    question: str
    answer: str
    rubric: str
    reference: str | None = None


class Judge(Protocol):
    def judge(self, item: JudgeInput) -> Verdict: ...


class FakeJudge:
    """Keyword judge for tests: passes an answer that mentions every ``must:`` term in the rubric.

    Rubric lines look like ``must: 30 days``. It exists so the harness can be tested
    without a model; it says nothing about how a real judge behaves.
    """

    def judge(self, item: JudgeInput) -> Verdict:
        terms = re.findall(r"^must:\s*(.+)$", item.rubric, flags=re.MULTILINE)
        answer = item.answer.casefold()
        hits = [t for t in terms if t.strip().casefold() in answer]
        missing = [t for t in terms if t not in hits]
        score = 1 + round(4 * len(hits) / len(terms)) if terms else 3
        return Verdict(
            passed=not missing,
            score=score,
            reason="all required points present" if not missing else f"missing: {missing}",
        )


@dataclass(frozen=True)
class LabelledExample:
    item: JudgeInput
    human_pass: bool


@dataclass(frozen=True)
class CalibrationReport:
    n: int
    agreement: float
    cohen_kappa: float
    false_pass_rate: float  # judge said pass where a human said fail
    false_fail_rate: float  # judge said fail where a human said pass

    def acceptable(self, min_kappa: float = 0.6, max_false_pass: float = 0.1) -> bool:
        # False passes matter more than false fails: they let regressions through the gate.
        return self.cohen_kappa >= min_kappa and self.false_pass_rate <= max_false_pass


def calibrate(judge: Judge, examples: Sequence[LabelledExample]) -> CalibrationReport:
    """Compare a judge with human labels on the same items.

    Raw agreement flatters a judge when most items share one label (a judge that always
    says "pass" agrees 90% of the time on a 90%-pass set), so Cohen's kappa is reported too.
    """
    if not examples:
        raise ValueError("need at least one labelled example")
    tp = fp = tn = fn = 0
    for ex in examples:
        judged = judge.judge(ex.item).passed
        if judged and ex.human_pass:
            tp += 1
        elif judged and not ex.human_pass:
            fp += 1
        elif not judged and ex.human_pass:
            fn += 1
        else:
            tn += 1
    n = len(examples)
    observed = (tp + tn) / n
    p_judge_pass = (tp + fp) / n
    p_human_pass = (tp + fn) / n
    expected = p_judge_pass * p_human_pass + (1 - p_judge_pass) * (1 - p_human_pass)
    kappa = 1.0 if expected == 1 else (observed - expected) / (1 - expected)
    human_fails = fp + tn
    human_passes = tp + fn
    return CalibrationReport(
        n=n,
        agreement=observed,
        cohen_kappa=kappa,
        false_pass_rate=fp / human_fails if human_fails else 0.0,
        false_fail_rate=fn / human_passes if human_passes else 0.0,
    )


Choice = Literal["A", "B", "tie"]


class PairwiseJudge(Protocol):
    def compare(self, question: str, answer_a: str, answer_b: str) -> Choice: ...


class FakePairwiseJudge:
    """Prefers the longer answer, optionally with a built-in preference for slot A.

    Both habits are documented biases of real judges (verbosity and position), which is
    why the fake has them: the tests show ``position_consistency`` catching the second.
    """

    def __init__(self, favour_first: bool = False) -> None:
        self.favour_first = favour_first

    def compare(self, question: str, answer_a: str, answer_b: str) -> Choice:
        if self.favour_first:
            return "A"
        if len(answer_a) == len(answer_b):
            return "tie"
        return "A" if len(answer_a) > len(answer_b) else "B"


def position_consistency(judge: PairwiseJudge, pairs: Iterable[tuple[str, str, str]]) -> float:
    """Share of pairs where the verdict survives swapping the answers' order.

    Run every pairwise comparison both ways; count only the ones that agree. A judge
    that scores low here is reacting to the slot, not the content.
    """
    total = consistent = 0
    for question, a, b in pairs:
        first = judge.compare(question, a, b)
        swapped = judge.compare(question, b, a)
        flipped: Choice = {"A": "B", "B": "A", "tie": "tie"}[swapped]  # type: ignore[assignment]
        total += 1
        consistent += int(first == flipped)
    if total == 0:
        raise ValueError("need at least one pair")
    return consistent / total
