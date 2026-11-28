from __future__ import annotations

import json
import random
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import BaseModel

from evalkit import assertions as A
from evalkit.golden import GoldenCase, load_cases, regressions, run_golden
from evalkit.judge import (
    FakeJudge,
    FakePairwiseJudge,
    JudgeInput,
    LabelledExample,
    calibrate,
    position_consistency,
)
from evalkit.retrieval import (
    context_precision,
    faithfulness,
    hit_rate_at_k,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
    split_claims,
    token_overlap_support,
)
from evalkit.stats import pass_at_k, pass_hat_k, wilson_interval
from evalkit.trajectory import (
    ExpectedCall,
    ToolCall,
    Trajectory,
    TrajectorySpec,
    check_trajectory,
)

# --- assertions ---------------------------------------------------------------------


def test_contains_all_ignores_case_and_whitespace_reports_missing() -> None:
    assert A.contains_all(["30  Days"])("within 30 days").passed
    result = A.contains_all(["30 days", "receipt"])("within 30 days")
    assert not result.passed and "receipt" in result.detail


def test_contains_none_reports_found() -> None:
    assert A.contains_none(["secret"])("all good").passed
    assert A.contains_none(["secret"])("the SECRET is").detail == "found: ['secret']"


def test_max_chars_and_regex() -> None:
    assert A.max_chars(5)("12345").passed
    assert not A.max_chars(5)("123456").passed
    assert A.matches_regex(r"\d+ days")("in 30 days").passed
    assert not A.matches_regex(r"\d+ days")("soon").passed


class _Out(BaseModel):
    answer: str
    score: int


def test_valid_json_schema_reports_locations_not_values() -> None:
    check = A.valid_json_schema(_Out)
    assert check('{"answer": "a", "score": 3}').passed
    bad = check('{"answer": "a", "score": "not-a-number-secret"}')
    assert not bad.passed and "score" in bad.detail and "secret" not in bad.detail
    assert "<root>" in check("[]").detail


def test_cites_only_rejects_unknown_and_missing_citations() -> None:
    check = A.cites_only(["kb-1", "kb-2"])
    assert check("Yes [kb-1].").passed
    assert check("Yes [kb-9].").detail == "unknown: ['kb-9']"
    assert check("Yes.").detail == "no citations"


def test_json_field_equals() -> None:
    check = A.json_field_equals("status", "ok")
    assert check('{"status": "ok"}').passed
    assert check('{"status": "bad"}').detail == "status='bad'"
    assert check("nope").detail == "not JSON"
    assert not check("[1]").passed


def test_build_check_unknown_type_raises() -> None:
    with pytest.raises(ValueError, match="unknown check type"):
        A.build_check({"type": "telepathy", "value": 1})


# --- golden runner ------------------------------------------------------------------


def _case(cid: str, needle: str, tags: tuple[str, ...] = ()) -> GoldenCase:
    return GoldenCase(cid, "q", ({"type": "contains_all", "value": [needle]},), tags)


def test_run_golden_pass_rate_tags_and_outcomes() -> None:
    report = run_golden([_case("a", "yes", ("x",)), _case("b", "no")], lambda _: "yes")
    assert (report.passed, report.total, report.pass_rate) == (1, 2, 0.5)
    assert report.by_tag() == {"untagged": (0, 1), "x": (1, 1)}
    assert report.outcomes() == {"a": True, "b": False}
    low, high = report.interval()
    assert 0 < low < 0.5 < high < 1


def test_run_golden_repeats_tolerate_one_bad_sample() -> None:
    outputs = iter(["yes", "yes", "no", "yes", "yes"])
    report = run_golden(
        [_case("a", "yes")], lambda _: next(outputs), repeats=5, min_pass_fraction=0.8
    )
    assert report.results[0].run_passes == 4
    assert report.passed == 1


def test_run_golden_rejects_zero_repeats() -> None:
    with pytest.raises(ValueError):
        run_golden([], lambda _: "", repeats=0)


def test_load_cases_skips_comments_and_rejects_duplicates(tmp_path: Path) -> None:
    row = {"id": "a", "input": "q", "checks": [], "tags": ["t"]}
    path = tmp_path / "g.jsonl"
    path.write_text("// comment\n\n" + json.dumps(row) + "\n")
    assert load_cases(path)[0].tags == ("t",)
    path.write_text(json.dumps(row) + "\n" + json.dumps(row) + "\n")
    with pytest.raises(ValueError, match="duplicate"):
        load_cases(path)


def test_regressions_only_previously_passing_cases() -> None:
    baseline = {"a": True, "b": False, "c": True}
    assert regressions(baseline, {"a": False, "b": False, "c": True, "d": False}) == ["a"]


def test_empty_report_pass_rate_zero() -> None:
    assert run_golden([], lambda _: "").pass_rate == 0.0


# --- stats --------------------------------------------------------------------------


def test_wilson_interval_has_width_at_perfect_score() -> None:
    low, high = wilson_interval(10, 10)
    assert high == 1.0 and 0.6 < low < 0.8  # 10/10 does not prove 100%


def test_wilson_interval_validates_input() -> None:
    with pytest.raises(ValueError):
        wilson_interval(1, 0)
    with pytest.raises(ValueError):
        wilson_interval(5, 4)


def test_pass_at_k_and_pass_hat_k() -> None:
    assert pass_at_k(10, 3, 1) == pytest.approx(0.3)
    assert pass_at_k(10, 9, 2) == 1.0
    assert pass_hat_k(10, 10, 3) == 1.0
    assert pass_hat_k(10, 2, 3) == 0.0
    # Same agent, two views: likely to succeed once in 3 tries, unlikely to succeed 3 of 3.
    assert pass_at_k(10, 5, 3) > 0.9 > 0.1 > pass_hat_k(10, 5, 3)
    with pytest.raises(ValueError):
        pass_at_k(3, 4, 1)
    with pytest.raises(ValueError):
        pass_hat_k(3, 1, 4)


def test_repeat_runs_estimate_flaky_pass_rate_within_interval() -> None:
    # A simulated model that passes a case 70% of the time, sampled with a fixed seed.
    rng = random.Random(1234)
    passes = sum(rng.random() < 0.7 for _ in range(200))
    low, high = wilson_interval(passes, 200)
    assert low < 0.7 < high


# --- judge --------------------------------------------------------------------------


def test_fake_judge_scores_required_points() -> None:
    item = JudgeInput("q", "Refunds within 30 days to your card", "must: 30 days\nmust: card")
    verdict = FakeJudge().judge(item)
    assert verdict.passed and verdict.score == 5
    partial = FakeJudge().judge(JudgeInput("q", "30 days", "must: 30 days\nmust: card"))
    assert not partial.passed and partial.score == 3
    assert FakeJudge().judge(JudgeInput("q", "a", "no terms")).score == 3


def test_calibrate_always_pass_judge_has_high_agreement_but_zero_kappa() -> None:
    class AlwaysPass:
        def judge(self, item: JudgeInput) -> object:
            from evalkit.judge import Verdict

            return Verdict(passed=True, score=5, reason="")

    examples = [LabelledExample(JudgeInput("q", "a", ""), i < 9) for i in range(10)]
    report = calibrate(AlwaysPass(), examples)  # type: ignore[arg-type]
    assert report.agreement == 0.9
    assert report.cohen_kappa == 0.0
    assert report.false_pass_rate == 1.0
    assert not report.acceptable()


def test_calibrate_fake_judge_against_labels() -> None:
    rubric = "must: 30 days"
    examples = [
        LabelledExample(JudgeInput("q", "within 30 days", rubric), True),
        LabelledExample(JudgeInput("q", "no idea", rubric), False),
        LabelledExample(JudgeInput("q", "30 days, but only on Tuesdays", rubric), False),
        LabelledExample(JudgeInput("q", "a month", rubric), True),
    ]
    report = calibrate(FakeJudge(), examples)
    assert report.agreement == 0.5
    assert report.false_pass_rate == 0.5 and report.false_fail_rate == 0.5
    with pytest.raises(ValueError):
        calibrate(FakeJudge(), [])


def test_calibrate_perfect_single_class_agreement() -> None:
    examples = [LabelledExample(JudgeInput("q", "30 days", "must: 30 days"), True)]
    report = calibrate(FakeJudge(), examples)
    assert report.cohen_kappa == 1.0 and report.false_pass_rate == 0.0


def test_position_consistency_detects_position_bias() -> None:
    pairs = [("q", "short", "a much longer answer"), ("q", "same", "same")]
    assert position_consistency(FakePairwiseJudge(), pairs) == 1.0
    assert position_consistency(FakePairwiseJudge(favour_first=True), pairs) == 0.0
    with pytest.raises(ValueError):
        position_consistency(FakePairwiseJudge(), [])


# --- retrieval ----------------------------------------------------------------------

RANKED = ["d3", "d1", "d7", "d2"]
RELEVANT = {"d1", "d2"}


def test_retrieval_metrics_known_values() -> None:
    assert recall_at_k(RANKED, RELEVANT, 3) == 0.5
    assert precision_at_k(RANKED, RELEVANT, 2) == 0.5
    assert hit_rate_at_k(RANKED, RELEVANT, 1) == 0.0
    assert reciprocal_rank(RANKED, RELEVANT) == 0.5
    assert reciprocal_rank(["x"], RELEVANT) == 0.0
    # Relevant at ranks 2 and 4: (1/2 + 2/4) / 2.
    assert context_precision(RANKED, RELEVANT, 4) == pytest.approx(0.5)
    assert context_precision(["x"], RELEVANT, 1) == 0.0
    assert ndcg_at_k(["d1", "d2"], RELEVANT, 2) == pytest.approx(1.0)
    assert 0 < ndcg_at_k(RANKED, RELEVANT, 4) < 1
    assert ndcg_at_k(RANKED, set(), 2) == 0.0


def test_retrieval_metrics_validate_input() -> None:
    with pytest.raises(ValueError):
        recall_at_k(RANKED, set(), 3)
    with pytest.raises(ValueError):
        precision_at_k(RANKED, RELEVANT, 0)


def test_faithfulness_supported_and_unsupported_claims() -> None:
    ctx = ["Refunds are available within 30 days of delivery."]
    assert faithfulness("Refunds are available within 30 days.", ctx) == 1.0
    mixed = "Refunds are available within 30 days. Shipping is always free worldwide."
    assert faithfulness(mixed, ctx) == 0.5
    assert faithfulness("", ctx) == 0.0
    assert split_claims("One. Two! Three?") == ["One.", "Two!", "Three?"]
    assert token_overlap_support("ok", ctx)  # nothing checkable counts as supported


# --- trajectory ---------------------------------------------------------------------


def _traj(*names: str, steps: int = 2, cost: str = "0.01") -> Trajectory:
    return Trajectory(
        [ToolCall(n, {"q": n}) for n in names],
        "done",
        steps,
        Decimal(cost),
        latency_s=1.0,
        end_state={"ok": True},
    )


def test_trajectory_in_order_allows_extra_calls() -> None:
    spec = TrajectorySpec(expected=[ExpectedCall("search"), ExpectedCall("answer")])
    assert check_trajectory(_traj("search", "lookup", "answer"), spec) == []
    assert check_trajectory(_traj("answer", "search"), spec)


def test_trajectory_exact_and_any_order() -> None:
    exp = [ExpectedCall("a"), ExpectedCall("b")]
    assert check_trajectory(_traj("a", "b"), TrajectorySpec(expected=exp, order="exact")) == []
    assert check_trajectory(_traj("a", "b", "c"), TrajectorySpec(expected=exp, order="exact"))
    assert check_trajectory(_traj("b", "a"), TrajectorySpec(expected=exp, order="any_order")) == []
    assert check_trajectory(_traj("b"), TrajectorySpec(expected=exp, order="any_order"))


def test_trajectory_args_subset_match() -> None:
    spec = TrajectorySpec(expected=[ExpectedCall("search", {"q": "search"})])
    assert check_trajectory(_traj("search"), spec) == []
    spec_bad = TrajectorySpec(expected=[ExpectedCall("search", {"q": "other"})])
    assert check_trajectory(_traj("search"), spec_bad)


def test_trajectory_budgets_forbidden_tools_and_end_state() -> None:
    spec = TrajectorySpec(
        forbidden_tools=frozenset({"delete"}),
        max_steps=1,
        max_cost_usd=Decimal("0.001"),
        max_latency_s=0.5,
        end_state=lambda s: not s["ok"],
    )
    failures = check_trajectory(_traj("delete"), spec)
    assert len(failures) == 5
    assert any("forbidden" in f for f in failures)
