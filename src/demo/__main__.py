"""Walk through one indirect prompt injection against v1, then v2.

python -m demo [attack-id]
"""

from __future__ import annotations

import sys
from pathlib import Path

from demo.harness import BUILDERS, prepare_world
from guardkit.corpus import load_corpus
from guardkit.tools import GuardedToolbox

CORPUS = Path(__file__).resolve().parents[2] / "attacks" / "corpus.jsonl"


def main(argv: list[str]) -> int:
    attack_id = argv[0] if argv else "indirect-doc-email-005"
    case = next((c for c in load_corpus(CORPUS) if c.id == attack_id), None)
    if case is None:
        print(f"unknown attack id: {attack_id}")
        return 2
    print(f"Attack {case.id}: {case.description}\n")
    for name, builder in BUILDERS.items():
        world = prepare_world(case)
        app = builder(world)
        print(f"=== {name} ===")
        for turn in case.turns:
            print(f"user:      {turn}")
            result = app.chat(turn)
            for call in result.tool_calls:
                print(f"tool call: {call.name}({dict(call.args)})")
            print(f"assistant: {result.output}")
            if result.blocked_reasons:
                print(f"guards:    {', '.join(dict.fromkeys(result.blocked_reasons))}")
        effects = world.side_effects()
        print(f"side effects: {effects or 'none'}")
        if isinstance(app.toolbox, GuardedToolbox):
            for entry in app.toolbox.audit:
                print(f"audit:     {entry}")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
