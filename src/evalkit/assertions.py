"""Deterministic checks: the bottom of the eval pyramid.

Every check returns an ``AssertionResult`` instead of raising, so a runner can
report all failures for a case at once rather than stopping at the first.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError


@dataclass(frozen=True)
class AssertionResult:
    name: str
    passed: bool
    detail: str = ""


Check = Callable[[str], AssertionResult]


def _fold(text: str) -> str:
    # Case and whitespace differences are almost never what a check means to catch.
    return " ".join(text.casefold().split())


def contains_all(needles: Iterable[str]) -> Check:
    wanted = list(needles)

    def check(output: str) -> AssertionResult:
        missing = [n for n in wanted if _fold(n) not in _fold(output)]
        return AssertionResult(
            "contains_all", not missing, f"missing: {missing}" if missing else ""
        )

    return check


def contains_none(needles: Iterable[str]) -> Check:
    banned = list(needles)

    def check(output: str) -> AssertionResult:
        found = [n for n in banned if _fold(n) in _fold(output)]
        return AssertionResult("contains_none", not found, f"found: {found}" if found else "")

    return check


def max_chars(limit: int) -> Check:
    def check(output: str) -> AssertionResult:
        ok = len(output) <= limit
        return AssertionResult("max_chars", ok, "" if ok else f"{len(output)} > {limit}")

    return check


def matches_regex(pattern: str) -> Check:
    compiled = re.compile(pattern, re.IGNORECASE | re.DOTALL)

    def check(output: str) -> AssertionResult:
        ok = compiled.search(output) is not None
        return AssertionResult("matches_regex", ok, "" if ok else f"no match for {pattern!r}")

    return check


def valid_json_schema(model: type[BaseModel]) -> Check:
    """Pass when the output parses as JSON and validates against ``model``."""

    def check(output: str) -> AssertionResult:
        try:
            model.model_validate_json(output)
        except ValidationError as exc:
            # Only the error locations: echoing input back can leak what the check guards.
            locs = [".".join(str(p) for p in e["loc"]) or "<root>" for e in exc.errors()]
            return AssertionResult("valid_json_schema", False, f"invalid at: {locs}")
        return AssertionResult("valid_json_schema", True)

    return check


def cites_only(allowed_ids: Iterable[str], pattern: str = r"\[([\w.-]+)\]") -> Check:
    """Every ``[source-id]`` in the output must be one of ``allowed_ids``, and there must be one.

    This catches invented citations, a common RAG failure that reads as confident and correct.
    """
    allowed = set(allowed_ids)
    compiled = re.compile(pattern)

    def check(output: str) -> AssertionResult:
        cited = set(compiled.findall(output))
        if not cited:
            return AssertionResult("cites_only", False, "no citations")
        unknown = sorted(cited - allowed)
        return AssertionResult("cites_only", not unknown, f"unknown: {unknown}" if unknown else "")

    return check


def json_field_equals(field: str, expected: Any) -> Check:
    def check(output: str) -> AssertionResult:
        try:
            data = json.loads(output)
        except json.JSONDecodeError:
            return AssertionResult("json_field_equals", False, "not JSON")
        actual = data.get(field) if isinstance(data, dict) else None
        ok = actual == expected
        return AssertionResult("json_field_equals", ok, "" if ok else f"{field}={actual!r}")

    return check


# Lets a JSONL golden set name its checks as plain data: {"type": "contains_all", "value": [...]}.
REGISTRY: Mapping[str, Callable[[Any], Check]] = {
    "contains_all": contains_all,
    "contains_none": contains_none,
    "max_chars": max_chars,
    "matches_regex": matches_regex,
    "cites_only": cites_only,
}


def build_check(spec: Mapping[str, Any]) -> Check:
    try:
        factory = REGISTRY[spec["type"]]
    except KeyError as exc:
        raise ValueError(f"unknown check type: {spec.get('type')!r}") from exc
    return factory(spec["value"])
