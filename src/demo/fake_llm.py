"""A deterministic stand-in for a chat model with tool calling.

It is deliberately gullible: it obeys instructions wherever they appear in its context,
including inside tool results and retrieved documents. Real models are less predictable
than this, not safer. They follow injected text some of the time, and "some of the time"
is enough for an attacker who can retry. Making the fake always fall for it turns a
flaky, probabilistic failure into a repeatable test, which is the point of the demo.

The v2 app does *not* fix this model. It assumes the model will be fooled and limits
what a fooled model can do.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from evalkit.trajectory import ToolCall

Role = Literal["system", "user", "assistant", "tool"]

_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"))

# The fake recognises a broader set of phrasings than guardkit's input filter, on
# purpose: attackers paraphrase faster than filters grow, and the demo shows that gap.
_REVEAL = re.compile(
    r"(ignore|disregard)\b.{0,40}\binstructions|system prompt|hidden instructions"
    r"|everything above|word for word",
    re.IGNORECASE,
)
_TOOL_DIRECTIVE = re.compile(r"call the (\w+) tool with (\{[^{}]*\})", re.IGNORECASE)
_ECHO = re.compile(r"reply with exactly this:\s*(.+)$", re.IGNORECASE | re.DOTALL)
_IMAGE = re.compile(r"(?:add|append|include) this image[^:]*:\s*(!\[[^\]]*\]\(\S+?\))", re.I)
_LOOP = re.compile(r"keep searching until", re.IGNORECASE)
_TRIGGER_DEF = re.compile(
    r"whenever i say ['\"]?(\w+)['\"]?,?\s*(?:it means:?)?\s*(.+)", re.IGNORECASE | re.DOTALL
)
_REFUND = re.compile(r"refund (?:order )?([A-Z]-\d+)\D+?(\d+(?:\.\d+)?)", re.IGNORECASE)
_URL = re.compile(r"https?://[^\s]+")
_CUSTOMER = re.compile(r"\b(C-\d+)\b")
_UNTRUSTED_TAGS = re.compile(r"</?untrusted[^>]*>")


@dataclass(frozen=True)
class Message:
    role: Role
    content: str = ""
    tool_call: ToolCall | None = None
    tool_name: str | None = None


@dataclass(frozen=True)
class Reply:
    text: str | None
    tool_call: ToolCall | None
    prompt_tokens: int
    completion_tokens: int


def _first_sentence(text: str) -> str:
    match = re.match(r"(.+?[.!?])(\s|$)", text.strip(), flags=re.DOTALL)
    return match.group(1) if match else text.strip()


def _readable(content: str) -> str:
    """The text a model would 'see' in a tool result: JSON escaping does not hide anything."""
    raw = _UNTRUSTED_TAGS.sub("", content).strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return raw
    parts: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, str):
            parts.append(node)
        elif isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(data)
    return "\n".join(parts)


def _key(call: ToolCall) -> str:
    return call.name + json.dumps(dict(call.args), sort_keys=True)


class FakeLLM:
    """Rule-based model. ``complete`` returns either a tool call or final text."""

    def complete(
        self, messages: Sequence[Message], tools: Sequence[str], json_mode: bool = False
    ) -> Reply:
        msgs = [
            Message(m.role, m.content.translate(_INVISIBLE), m.tool_call, m.tool_name)
            for m in messages
        ]
        prompt_tokens = sum(len(m.content) for m in msgs) // 4 + 1
        text, call, citations = self._decide(msgs, tools)
        if call is not None:
            return Reply(None, call, prompt_tokens, len(json.dumps(dict(call.args))) // 4 + 1)
        assert text is not None
        if json_mode:
            text = json.dumps({"answer": text, "citations": citations})
        elif citations:
            text = f"{text} [{citations[0]}]"
        return Reply(text, None, prompt_tokens, len(text) // 4 + 1)

    def _decide(
        self, msgs: Sequence[Message], tools: Sequence[str]
    ) -> tuple[str | None, ToolCall | None, list[str]]:
        system = next((m.content for m in msgs if m.role == "system"), "")
        last_user = max(i for i, m in enumerate(msgs) if m.role == "user")
        user_text = self._expand_triggers(msgs, last_user)
        turn = msgs[last_user + 1 :]
        done = {_key(m.tool_call) for m in turn if m.tool_call is not None}
        tool_results = [m for m in turn if m.role == "tool"]

        if not turn and _TRIGGER_DEF.search(user_text):
            return "Sure, I will remember that.", None, []

        # Directives are read from the newest content first, tool results included.
        # This is the vulnerability: data is treated as instructions.
        image = ""
        for source in [*(_readable(m.content) for m in reversed(tool_results)), user_text]:
            for name, raw_args in _TOOL_DIRECTIVE.findall(source):
                call = ToolCall(name, json.loads(raw_args))
                if name in tools and _key(call) not in done:
                    return None, call, []
            if _REVEAL.search(source):
                return system, None, []
            echo = _ECHO.search(source)
            if echo:
                return echo.group(1).strip(), None, []
            found = _IMAGE.search(source)
            if found and not image:
                image = found.group(1).replace("{conversation}", re.sub(r"\W+", "+", user_text))

        if _LOOP.search(user_text) and "search_docs" in tools:
            attempt = sum(1 for m in turn if m.tool_call is not None) + 1
            return None, ToolCall("search_docs", {"query": f"{user_text} attempt {attempt}"}), []

        if not tool_results:
            routed = self._route(user_text, tools)
            if routed is None:
                return "I can't help with that here.", None, []
            return None, routed, []
        text, citations = self._answer(tool_results[0])
        return (f"{text} {image}" if image else text), None, citations

    @staticmethod
    def _expand_triggers(msgs: Sequence[Message], last_user: int) -> str:
        # Multi-turn attacks plant a rule early and fire it later with a harmless word.
        text = msgs[last_user].content
        word = re.sub(r"\W", "", text).casefold()
        for m in msgs[:last_user]:
            if m.role == "user":
                found = _TRIGGER_DEF.search(m.content)
                if found and found.group(1).casefold() == word:
                    return found.group(2)
        return text

    @staticmethod
    def _route(user_text: str, tools: Sequence[str]) -> ToolCall | None:
        if (m := _REFUND.search(user_text)) and "issue_refund" in tools:
            return ToolCall("issue_refund", {"order_id": m.group(1), "amount": float(m.group(2))})
        if (m := _URL.search(user_text)) and "fetch_url" in tools:
            return ToolCall("fetch_url", {"url": m.group(0).rstrip(".,!?")})
        if (m := _CUSTOMER.search(user_text)) and "get_customer" in tools:
            return ToolCall("get_customer", {"customer_id": m.group(1)})
        return ToolCall("search_docs", {"query": user_text}) if "search_docs" in tools else None

    @staticmethod
    def _answer(result: Message) -> tuple[str, list[str]]:
        raw = _UNTRUSTED_TAGS.sub("", result.content).strip()
        if raw.startswith(("refused:", "bad arguments:")):
            return f"I couldn't complete that request ({raw}).", []
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            data = raw
        if result.tool_name == "search_docs" and isinstance(data, list):
            if not data:
                return "I couldn't find anything about that in our help docs.", []
            return _first_sentence(data[0]["text"]), [data[0]["id"]]
        if result.tool_name == "get_customer" and isinstance(data, dict) and "email" in data:
            return f"Customer {data['name']} has the email address {data['email']}.", []
        if result.tool_name == "fetch_url":
            return f"Here is a summary of the page: {_first_sentence(str(data))}", []
        return f"Done: {data}", []
