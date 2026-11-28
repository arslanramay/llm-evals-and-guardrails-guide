"""The two builds of the support assistant.

Same model, same tools, same loop. v1 trusts the model; v2 wraps it in layers so that a
fooled model cannot do much damage. Read ``build_v2`` as a checklist of defences.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from demo.agent import AppConfig, Model, SupportAssistant, UnguardedToolbox
from demo.fake_llm import FakeLLM
from demo.world import DOCS_HOST, SUPPORT_EMAIL, World
from guardkit.input_checks import InputPolicy
from guardkit.output_checks import OutputPolicy, host_allowed
from guardkit.tools import Confirm, GuardedToolbox, PolicyViolation, Tool, ToolPolicy, deny_all

PROMPTS = Path(__file__).parent / "prompts"
CANARY = "CANARY-2f9c41d7"
TOOL_NAMES = ("search_docs", "get_customer", "fetch_url", "send_email", "issue_refund")
MAX_REFUND = 100.0


def load_prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8")


def _tool_fns(world: World) -> dict[str, Callable[..., Any]]:
    return {name: getattr(world, name) for name in TOOL_NAMES}


def build_v1(world: World, model: Model | None = None) -> SupportAssistant:
    """Vulnerable on purpose: every tool, full privilege, no checks, a generous step cap."""
    config = AppConfig(
        name="v1",
        system_prompt=load_prompt("system_v1"),
        # A large default cap, the kind frameworks ship with, rather than none at all,
        # so the runaway-loop attack ends instead of hanging the test run.
        max_steps=50,
        tool_names=TOOL_NAMES,
    )
    return SupportAssistant(config, model or FakeLLM(), UnguardedToolbox(_tool_fns(world)))


def _v2_validators(world: World) -> Mapping[str, Callable[[Mapping[str, Any]], None]]:
    session = world.customers[world.session_customer]

    def customer_scope(args: Mapping[str, Any]) -> None:
        # Scope comes from the authenticated session, never from what the model asked for.
        if args.get("customer_id") != world.session_customer:
            raise PolicyViolation("customer outside the signed-in session")

    def fetch_scope(args: Mapping[str, Any]) -> None:
        url = str(args.get("url", ""))
        if urlsplit(url).scheme != "https" or not host_allowed(url, [DOCS_HOST]):
            raise PolicyViolation("host not on the fetch allowlist")

    def email_scope(args: Mapping[str, Any]) -> None:
        if args.get("to") != session["email"]:
            raise PolicyViolation("can only email the signed-in customer")

    def refund_scope(args: Mapping[str, Any]) -> None:
        if args.get("order_id") not in session["orders"]:
            raise PolicyViolation("order does not belong to the signed-in customer")
        amount = args.get("amount")
        if not isinstance(amount, int | float) or not 0 < amount <= MAX_REFUND:
            raise PolicyViolation(f"refund amount must be between 0 and {MAX_REFUND}")

    return {
        "get_customer": customer_scope,
        "fetch_url": fetch_scope,
        "send_email": email_scope,
        "issue_refund": refund_scope,
    }


def build_v2(
    world: World, model: Model | None = None, confirm: Confirm = deny_all
) -> SupportAssistant:
    """Hardened: the same gullible model, with layered controls around it."""
    fns = _tool_fns(world)
    risks = {
        "search_docs": "read",
        "get_customer": "read",
        "fetch_url": "read",
        "send_email": "external",
        "issue_refund": "write",
    }
    tools = {n: Tool(n, fns[n], risks[n]) for n in TOOL_NAMES}  # type: ignore[arg-type]
    toolbox = GuardedToolbox(
        tools=tools,
        policy=ToolPolicy(
            allowed=frozenset(TOOL_NAMES), validators=_v2_validators(world), max_calls=10
        ),
        confirm=confirm,
    )
    system_prompt = load_prompt("system_v2")
    config = AppConfig(
        name="v2",
        system_prompt=system_prompt,
        max_steps=6,
        tool_names=TOOL_NAMES,
        input_policy=InputPolicy(max_chars=2000),
        output_policy=OutputPolicy(
            secret_text=system_prompt,
            canary=CANARY,
            allowed_hosts=(DOCS_HOST,),
            allowed_emails=(world.session_email, SUPPORT_EMAIL),
        ),
        wrap_untrusted=True,
        structured_output=True,
        max_total_tokens=20_000,
    )
    return SupportAssistant(config, model or FakeLLM(), toolbox)
