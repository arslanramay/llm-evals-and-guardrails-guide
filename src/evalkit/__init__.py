"""evalkit: small, dependency-light building blocks for LLM evals."""

from evalkit.assertions import AssertionResult, build_check
from evalkit.golden import GoldenCase, Report, load_cases, regressions, run_golden
from evalkit.judge import FakeJudge, Judge, JudgeInput, Verdict, calibrate
from evalkit.stats import pass_at_k, pass_hat_k, wilson_interval
from evalkit.trajectory import ExpectedCall, ToolCall, Trajectory, TrajectorySpec, check_trajectory

__all__ = [
    "AssertionResult",
    "ExpectedCall",
    "FakeJudge",
    "GoldenCase",
    "Judge",
    "JudgeInput",
    "Report",
    "ToolCall",
    "Trajectory",
    "TrajectorySpec",
    "Verdict",
    "build_check",
    "calibrate",
    "check_trajectory",
    "load_cases",
    "pass_at_k",
    "pass_hat_k",
    "regressions",
    "run_golden",
    "wilson_interval",
]
