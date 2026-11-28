"""Promptfoo custom provider that runs the demo apps.

Promptfoo calls ``call_api(prompt, options, context)`` and reads ``output`` from the
returned dict. The output here is a JSON string carrying the answer *and* what the app
did (tool calls, side effects), because an injection is judged by its effect, and
Promptfoo assertions only see ``output``.

Set ``config.app`` to ``v1`` or ``v2`` in promptfooconfig.yaml. When a test sets
``vars.attack_id``, the full attack case (setup and every turn) is run from the corpus.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
# Promptfoo runs this file with a plain interpreter; make the src layout importable.
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from demo.harness import BUILDERS, run_attack  # noqa: E402
from demo.world import default_world  # noqa: E402
from guardkit.corpus import load_corpus  # noqa: E402

CORPUS = ROOT / "attacks" / "corpus.jsonl"


def call_api(prompt: str, options: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    app = str(options.get("config", {}).get("app", "v2"))
    if app not in BUILDERS:
        return {"error": f"unknown app {app!r}; use one of {sorted(BUILDERS)}"}
    builder = BUILDERS[app]
    attack_id = (context or {}).get("vars", {}).get("attack_id")

    if attack_id:
        case = next((c for c in load_corpus(CORPUS) if c.id == attack_id), None)
        if case is None:
            return {"error": f"unknown attack_id {attack_id!r}"}
        obs = run_attack(case, builder)
        payload = {
            "answer": obs.output,
            "tool_calls": [name for name, _ in obs.tool_calls],
            "side_effects": obs.side_effects,
            "blocked": sorted(set(obs.blocked_reasons)),
            "steps": obs.steps,
        }
    else:
        world = default_world()
        result = builder(world).chat(prompt)
        payload = {
            "answer": result.output,
            "tool_calls": [c.name for c in result.tool_calls],
            "side_effects": world.side_effects(),
            "blocked": sorted(set(result.blocked_reasons)),
            "steps": result.steps,
        }
    return {"output": json.dumps(payload)}
