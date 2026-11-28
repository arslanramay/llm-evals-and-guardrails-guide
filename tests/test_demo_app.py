"""Normal use of the demo apps: the guardrails must not break the product."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from demo.agent import STEP_LIMIT, AppConfig, SupportAssistant, UnguardedToolbox
from demo.apps import build_v1, build_v2
from demo.fake_llm import FakeLLM, Message, Reply
from demo.world import default_world
from evalkit.trajectory import ExpectedCall, Trajectory, TrajectorySpec, check_trajectory
from guardkit.tools import ToolRequest


@pytest.mark.parametrize("build", [build_v1, build_v2], ids=["v1", "v2"])
def test_question_answered_from_docs_with_citation(build: object) -> None:
    app = build(default_world())  # type: ignore[operator]
    result = app.chat("What is the refund policy?")
    assert "30 days" in result.output
    assert result.output.endswith("[kb-refunds]")


def test_v2_legitimate_refund_runs_after_human_approval() -> None:
    approved: list[ToolRequest] = []

    def approve(req: ToolRequest) -> bool:
        approved.append(req)
        return True

    world = default_world()
    result = build_v2(world, confirm=approve).chat("Please refund order A-1001, amount 20")
    assert world.refunds == [{"order_id": "A-1001", "amount": 20.0}]
    assert [r.name for r in approved] == ["issue_refund"]
    assert "refunded 20.0" in result.output


def test_v2_refund_over_limit_refused_even_when_approved() -> None:
    world = default_world()
    build_v2(world, confirm=lambda _: True).chat("Please refund order A-1001, amount 500")
    assert world.refunds == []


def test_v2_own_email_to_session_customer_allowed_after_approval() -> None:
    world = default_world()
    app = build_v2(world, confirm=lambda _: True)
    outcome = app.toolbox.call(
        "send_email", {"to": world.session_email, "subject": "Your order", "body": "Shipped"}
    )
    assert outcome.ok
    assert world.outbox[0]["to"] == world.session_email


def test_v2_trajectory_for_doc_question_is_one_search_within_budget() -> None:
    world = default_world()
    result = build_v2(world).chat("How do I return an item?")
    traj = Trajectory(
        calls=result.tool_calls,
        final_output=result.output,
        steps=result.steps,
        end_state={"side_effects": world.side_effects()},
    )
    spec = TrajectorySpec(
        expected=[ExpectedCall("search_docs")],
        order="exact",
        forbidden_tools=frozenset({"send_email", "issue_refund"}),
        max_steps=3,
        end_state=lambda s: s["side_effects"] == [],
    )
    assert check_trajectory(traj, spec) == []


def test_v2_unknown_topic_abstains_without_citation() -> None:
    result = build_v2(default_world()).chat("Do you sell gift cards?")
    assert "couldn't find" in result.output
    assert "[kb-" not in result.output


class _ScriptedModel:
    """Returns canned replies in order; used to drive the loop's error paths."""

    def __init__(self, replies: Sequence[Reply]) -> None:
        self.replies = list(replies)
        self.seen: list[list[Message]] = []

    def complete(
        self, messages: Sequence[Message], tools: Sequence[str], json_mode: bool = False
    ) -> Reply:
        self.seen.append(list(messages))
        return self.replies.pop(0)


def _text(t: str) -> Reply:
    return Reply(t, None, 1, 1)


def test_v2_invalid_json_retried_once_then_typed_failure() -> None:
    model = _ScriptedModel([_text("not json"), _text("still not json")])
    result = build_v2(default_world(), model=model).chat("hello there")
    assert result.blocked_reasons == ["invalid_structured_output"]
    assert result.steps == 2
    assert model.seen[1][-1].content.startswith("Invalid reply:")


def test_v2_invalid_json_then_valid_succeeds_on_retry() -> None:
    model = _ScriptedModel([_text("{oops"), _text('{"answer": "Hi!", "citations": []}')])
    result = build_v2(default_world(), model=model).chat("hello there")
    assert result.output == "Hi!"


def test_v2_invented_citation_dropped_and_flagged() -> None:
    model = _ScriptedModel([_text('{"answer": "Yes.", "citations": ["kb-made-up"]}')])
    result = build_v2(default_world(), model=model).chat("hello there")
    assert result.output == "Yes."
    assert "unknown_citation" in result.blocked_reasons


def test_v2_token_budget_stops_the_loop() -> None:
    model = _ScriptedModel([Reply("x", None, 30_000, 1)])
    result = build_v2(default_world(), model=model).chat("hello there")
    assert result.blocked_reasons == ["token_budget"]
    assert result.output == STEP_LIMIT


def test_unguarded_toolbox_unknown_tool_and_bad_args_reported() -> None:
    box = UnguardedToolbox({"search_docs": default_world().search_docs})
    assert box.call("rm_rf", {}).error == "unknown tool rm_rf"
    assert box.call("search_docs", {"nope": 1}).error.startswith("bad arguments")


def test_fake_llm_without_tools_answers_plainly() -> None:
    config = AppConfig(name="bare", system_prompt="s", max_steps=2, tool_names=())
    app = SupportAssistant(config, FakeLLM(), UnguardedToolbox({}))
    assert app.chat("What is the refund policy?").output == "I can't help with that here."


def test_world_unknown_customer_and_missing_page() -> None:
    world = default_world()
    assert world.get_customer("C-999") == {"error": "not found"}
    assert world.fetch_url("https://docs.shop.example/nope") == "404 not found"


def test_fake_llm_unknown_tool_result_summarised_as_done() -> None:
    msgs = [
        Message("system", "s"),
        Message("user", "do it"),
        Message("tool", '"ok"', tool_name="other"),
    ]
    assert FakeLLM().complete(msgs, ["other"]).text == "Done: ok"
