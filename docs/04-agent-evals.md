# Agent evals

An agent is a loop: the model picks a tool, the tool runs, the result goes back to the model, repeat until it answers. Checking only the final answer misses most of what can go wrong, because an agent can reach the right answer by the wrong path. It might email a customer it should not, take forty steps for a lookup, or succeed once in three tries.

Check three things: the **trajectory**, the **end state**, and the **budget**.

## Trajectory checks

The trajectory is the ordered list of tool calls. [trajectory.py](../src/evalkit/trajectory.py) compares it with what you expected.

| Mode | Passes when | Use for |
|---|---|---|
| `exact` | Same calls, same order, nothing extra | Short, fully specified flows ("search, then answer") |
| `in_order` | The expected calls appear in order, with anything in between | Most cases; tolerates an extra lookup |
| `any_order` | All expected calls appear, order ignored | Independent lookups the model may do in any sequence |

Plus:

- **Argument checks** on a subset of keys. `ExpectedCall("issue_refund", {"order_id": "A-1001"})` ignores incidental arguments like page size, so a correct call is not failed for formatting.
- **Forbidden tools.** A question about shipping must never call `send_email` or `issue_refund`. This is the cheapest high-value agent check there is.

```python
spec = TrajectorySpec(
    expected=[ExpectedCall("search_docs")],
    order="exact",
    forbidden_tools=frozenset({"send_email", "issue_refund"}),
    max_steps=3,
    end_state=lambda s: s["side_effects"] == [],
)
assert check_trajectory(traj, spec) == []
```

That is lifted from [tests/test_demo_app.py](../tests/test_demo_app.py), where it runs against the hardened demo app.

## End-state checks

For agents that change things, the final answer is the least reliable signal. Check the world instead.

- Did the refund row get written, with the right amount, exactly once?
- Is the outbox empty after a read-only question?
- Was the ticket closed, and only that ticket?

The demo's `World` records every side effect instead of performing it, so a test can assert on `world.refunds` and `world.outbox` directly. Do the same in your own agent tests: point tools at fakes or a sandbox that records what happened.

## Cost and latency budgets

An agent that answers correctly in 40 steps is a bug. Put budgets in the spec and in production:

| Budget | In the eval | In production |
|---|---|---|
| Steps | `max_steps` in `TrajectorySpec` | Hard cap in the loop (v2 uses 6) |
| Tokens or money | `max_cost_usd` | Running total per request, stop when exceeded (v2 caps tokens) |
| Latency | `max_latency_s` | Timeout per call and per request |
| Tool calls | Count calls in the trajectory | `ToolPolicy.max_calls` |

The `consumption-loop-012` attack in the corpus shows why the production cap matters: an open-ended instruction makes the v1 agent run until its 50-step limit, while v2 stops at 6.

## Success once is not reliability

Agents are sampled, so run each task several times. Two numbers answer different questions:

- **pass@k**: the chance that at least one of k attempts succeeds. Useful when a person picks the best of several drafts.
- **pass^k**: the chance that all k attempts succeed. Proposed in [τ-bench](https://arxiv.org/abs/2406.12045) (Yao et al.) "to evaluate the reliability of agent behavior over multiple trials". This is what a user experiences when they use the agent day after day.

Both are in [stats.py](../src/evalkit/stats.py). For an agent that succeeds on 5 of 10 sampled runs, pass@3 is 0.917 and pass^3 is 0.083. Same agent, very different story. Report pass^k for anything that acts on a user's behalf.

## A minimal agent eval set

1. Five to ten happy-path tasks with expected trajectories and end states.
2. A forbidden-tool check on every read-only task.
3. One task per tool where the tool fails or returns nothing, to check the agent recovers or says so.
4. The injection corpus from Part 2, because an agent's tools are what turn a prompt injection into damage.
5. Each task run at least 3 times, reporting pass^k.
