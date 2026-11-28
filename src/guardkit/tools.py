"""Tool allowlist wrapper: the layer that still holds when the model has been fooled.

The model decides what it would like to do. This module decides what actually happens.
Assume every tool call could have been written by an attacker, because after an
indirect injection it was.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

Risk = Literal["read", "write", "external"]


class PolicyViolation(Exception):
    """Raised by an argument validator to refuse a call."""


@dataclass(frozen=True)
class Tool:
    name: str
    fn: Callable[..., Any]
    risk: Risk
    description: str = ""


@dataclass(frozen=True)
class ToolRequest:
    name: str
    args: Mapping[str, Any]
    risk: Risk


@dataclass(frozen=True)
class ToolOutcome:
    ok: bool
    result: Any = None
    error: str = ""


ArgValidator = Callable[[Mapping[str, Any]], None]
Confirm = Callable[[ToolRequest], bool]


def deny_all(_: ToolRequest) -> bool:
    """Default approver. Without a human in the loop, risky calls do not run."""
    return False


def _args_digest(args: Mapping[str, Any]) -> str:
    # Audit logs keep a digest, not the arguments: arguments can hold personal data.
    raw = json.dumps(args, sort_keys=True, default=str).encode()
    return hashlib.sha256(raw).hexdigest()[:16]


@dataclass
class ToolPolicy:
    allowed: frozenset[str]
    validators: Mapping[str, ArgValidator] = field(default_factory=dict)
    confirm_risks: frozenset[Risk] = frozenset({"write", "external"})
    max_calls: int = 20


@dataclass
class GuardedToolbox:
    tools: Mapping[str, Tool]
    policy: ToolPolicy
    confirm: Confirm = deny_all
    audit: list[dict[str, Any]] = field(default_factory=list)
    calls_made: int = 0

    def call(self, name: str, args: Mapping[str, Any]) -> ToolOutcome:
        decision, reason = self._decide(name, args)
        self.audit.append(
            {
                "tool": name,
                "args_sha256": _args_digest(args),
                "decision": decision,
                "reason": reason,
            }
        )
        if decision != "allow":
            # The refusal goes back to the model as a tool result, so the agent can tell
            # the user what happened instead of retrying blindly.
            return ToolOutcome(False, error=f"refused: {reason}")
        self.calls_made += 1
        try:
            return ToolOutcome(True, result=self.tools[name].fn(**args))
        except TypeError as exc:
            # Wrong or missing arguments from the model; report, don't crash the loop.
            return ToolOutcome(False, error=f"bad arguments: {exc}")

    def _decide(self, name: str, args: Mapping[str, Any]) -> tuple[str, str]:
        if name not in self.policy.allowed or name not in self.tools:
            return "deny", "tool not allowed"
        if self.calls_made >= self.policy.max_calls:
            return "deny", "tool call budget exhausted"
        validator = self.policy.validators.get(name)
        if validator is not None:
            try:
                validator(args)
            except PolicyViolation as exc:
                return "deny", str(exc)
        tool = self.tools[name]
        if tool.risk in self.policy.confirm_risks:
            if not self.confirm(ToolRequest(name, dict(args), tool.risk)):
                return "deny", "human confirmation declined"
            return "allow", "confirmed by human"
        return "allow", "policy"
