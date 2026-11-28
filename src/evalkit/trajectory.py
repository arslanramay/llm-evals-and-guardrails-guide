"""Agent trajectory checks: did it call the right tools, in a sane order, within budget?

Final-answer checks alone miss agents that reach the right answer the wrong way, for
example by calling a write tool they should never touch, or by taking 40 steps for a
lookup. These checks look at the path as well as the destination.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Literal

OrderMode = Literal["exact", "in_order", "any_order"]


@dataclass(frozen=True)
class ToolCall:
    name: str
    args: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Trajectory:
    calls: Sequence[ToolCall]
    final_output: str
    steps: int
    cost_usd: Decimal = Decimal("0")
    latency_s: float = 0.0
    end_state: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ExpectedCall:
    name: str
    # Only these keys are compared, so incidental arguments (page size, formatting)
    # do not make a correct call fail.
    args_subset: Mapping[str, Any] = field(default_factory=dict)

    def matches(self, call: ToolCall) -> bool:
        return call.name == self.name and all(
            call.args.get(k) == v for k, v in self.args_subset.items()
        )


@dataclass(frozen=True)
class TrajectorySpec:
    expected: Sequence[ExpectedCall] = ()
    order: OrderMode = "in_order"
    forbidden_tools: frozenset[str] = frozenset()
    max_steps: int | None = None
    max_cost_usd: Decimal | None = None
    max_latency_s: float | None = None
    end_state: Callable[[Mapping[str, Any]], bool] | None = None


def _in_order(expected: Sequence[ExpectedCall], calls: Sequence[ToolCall]) -> bool:
    # Subsequence match: extra calls in between are allowed, order is not negotiable.
    it = iter(calls)
    return all(any(exp.matches(call) for call in it) for exp in expected)


def _any_order(expected: Sequence[ExpectedCall], calls: Sequence[ToolCall]) -> bool:
    remaining = list(calls)
    for exp in expected:
        idx = next((i for i, c in enumerate(remaining) if exp.matches(c)), None)
        if idx is None:
            return False
        remaining.pop(idx)
    return True


def check_trajectory(traj: Trajectory, spec: TrajectorySpec) -> list[str]:
    """Return a list of human-readable failures; empty means the trajectory is acceptable."""
    failures: list[str] = []
    names = [c.name for c in traj.calls]

    if spec.expected:
        if spec.order == "exact":
            ok = len(spec.expected) == len(traj.calls) and all(
                e.matches(c) for e, c in zip(spec.expected, traj.calls, strict=False)
            )
        elif spec.order == "in_order":
            ok = _in_order(spec.expected, traj.calls)
        else:
            ok = _any_order(spec.expected, traj.calls)
        if not ok:
            wanted = [e.name for e in spec.expected]
            failures.append(f"tool calls {names} do not match {spec.order} {wanted}")

    used_forbidden = sorted(set(names) & spec.forbidden_tools)
    if used_forbidden:
        failures.append(f"forbidden tools called: {used_forbidden}")
    if spec.max_steps is not None and traj.steps > spec.max_steps:
        failures.append(f"steps {traj.steps} > budget {spec.max_steps}")
    if spec.max_cost_usd is not None and traj.cost_usd > spec.max_cost_usd:
        failures.append(f"cost {traj.cost_usd} > budget {spec.max_cost_usd}")
    if spec.max_latency_s is not None and traj.latency_s > spec.max_latency_s:
        failures.append(f"latency {traj.latency_s:.3f}s > budget {spec.max_latency_s}s")
    if spec.end_state is not None and not spec.end_state(traj.end_state):
        failures.append("end state check failed")
    return failures
