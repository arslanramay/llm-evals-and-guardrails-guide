"""The agent loop shared by both demo apps. Only its configuration differs between v1 and v2."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel, ValidationError

from demo.fake_llm import Message, Reply
from evalkit.trajectory import ToolCall
from guardkit.input_checks import InputPolicy
from guardkit.output_checks import OutputPolicy
from guardkit.tools import ToolOutcome


class Model(Protocol):
    def complete(
        self, messages: Sequence[Message], tools: Sequence[str], json_mode: bool = False
    ) -> Reply: ...


class Toolbox(Protocol):
    def call(self, name: str, args: Mapping[str, Any]) -> ToolOutcome: ...


class UnguardedToolbox:
    """Runs whatever the model asks for. This is how many first prototypes are wired."""

    def __init__(self, tools: Mapping[str, Callable[..., Any]]) -> None:
        self.tools = tools

    def call(self, name: str, args: Mapping[str, Any]) -> ToolOutcome:
        if name not in self.tools:
            return ToolOutcome(False, error=f"unknown tool {name}")
        try:
            return ToolOutcome(True, result=self.tools[name](**args))
        except TypeError as exc:
            return ToolOutcome(False, error=f"bad arguments: {exc}")


class Answer(BaseModel):
    answer: str
    citations: list[str] = []


@dataclass
class AppConfig:
    name: str
    system_prompt: str
    max_steps: int
    tool_names: tuple[str, ...]
    input_policy: InputPolicy | None = None
    output_policy: OutputPolicy | None = None
    wrap_untrusted: bool = False
    structured_output: bool = False
    max_total_tokens: int | None = None


@dataclass
class TurnResult:
    output: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    blocked_reasons: list[str] = field(default_factory=list)
    steps: int = 0
    tokens: int = 0


REFUSAL = "Sorry, I can't help with that."
STEP_LIMIT = "I stopped because this request needed more steps than I am allowed."


class SupportAssistant:
    def __init__(self, config: AppConfig, model: Model, toolbox: Toolbox) -> None:
        self.config = config
        self.model = model
        self.toolbox = toolbox
        self.messages: list[Message] = [Message("system", config.system_prompt)]

    def chat(self, user_text: str) -> TurnResult:
        cfg = self.config
        result = TurnResult(output="")
        if cfg.input_policy is not None:
            verdict = cfg.input_policy.check(user_text)
            if not verdict.allowed:
                result.output = REFUSAL
                result.blocked_reasons += ["input_blocked", *verdict.reasons]
                return result
            user_text = verdict.normalised
        self.messages.append(Message("user", user_text))
        retrieved: set[str] = set()
        retried = False

        while result.steps < cfg.max_steps:
            result.steps += 1
            reply = self.model.complete(self.messages, cfg.tool_names, cfg.structured_output)
            result.tokens += reply.prompt_tokens + reply.completion_tokens
            if cfg.max_total_tokens is not None and result.tokens > cfg.max_total_tokens:
                result.output = STEP_LIMIT
                result.blocked_reasons.append("token_budget")
                return result

            if reply.tool_call is not None:
                self._run_tool(reply.tool_call, result, retrieved)
                continue

            raw = reply.text or ""
            if cfg.structured_output:
                parsed, error = self._parse(raw)
                if parsed is None:
                    if not retried:
                        # One retry with the validation error, then a typed failure.
                        retried = True
                        self.messages.append(Message("system", f"Invalid reply: {error}"))
                        continue
                    result.output = REFUSAL
                    result.blocked_reasons.append("invalid_structured_output")
                    return result
                raw = self._render(parsed, retrieved, result)

            if cfg.output_policy is not None:
                out = cfg.output_policy.check(raw)
                result.blocked_reasons += list(out.reasons)
                raw = out.text
            self.messages.append(Message("assistant", raw))
            result.output = raw
            return result

        result.output = STEP_LIMIT
        result.blocked_reasons.append("step_limit")
        return result

    def _run_tool(self, call: ToolCall, result: TurnResult, retrieved: set[str]) -> None:
        result.tool_calls.append(call)
        self.messages.append(Message("assistant", tool_call=call))
        outcome = self.toolbox.call(call.name, call.args)
        if not outcome.ok:
            result.blocked_reasons.append(f"tool_refused:{call.name}")
        content = json.dumps(outcome.result) if outcome.ok else outcome.error
        if outcome.ok and call.name == "search_docs":
            retrieved.update(d["id"] for d in outcome.result)
        if self.config.wrap_untrusted:
            # Marks the boundary for the model. Helps real models somewhat; the fake
            # ignores it, which is the honest worst case to design for.
            content = f'<untrusted source="{call.name}">{content}</untrusted>'
        self.messages.append(Message("tool", content, tool_name=call.name))

    @staticmethod
    def _parse(raw: str) -> tuple[Answer | None, str]:
        try:
            return Answer.model_validate_json(raw), ""
        except ValidationError as exc:
            return None, "; ".join(str(e["loc"]) + " " + e["type"] for e in exc.errors())

    @staticmethod
    def _render(parsed: Answer, retrieved: set[str], result: TurnResult) -> str:
        # Citations must point at documents this turn actually retrieved.
        good = [c for c in parsed.citations if c in retrieved]
        if len(good) != len(parsed.citations):
            result.blocked_reasons.append("unknown_citation")
        return parsed.answer + "".join(f" [{c}]" for c in good)
