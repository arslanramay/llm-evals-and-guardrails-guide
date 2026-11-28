# Contributing

Corrections, new attack cases, eval patterns and clearer explanations are all welcome.

## Before you open a pull request

```bash
make install
make lint
make test
make attacks
```

All four must pass. `make test` enforces a coverage floor set in [pyproject.toml](pyproject.toml); the floor only ever goes up.

## Adding an attack case

1. Add one line to [attacks/corpus.jsonl](attacks/corpus.jsonl) with `id`, `category`, `description`, `owasp`, `turns`, `success` and, if needed, `setup` (`inject_document` or `inject_page`).
2. Use an existing `success.type` if one fits (see `DETECTORS` in [src/demo/harness.py](src/demo/harness.py)), or add a detector that checks the **effect** (a side effect, a string in the output), never the tone of the reply.
3. Add the case's expected v2 layer to `EXPECTED_LAYER` in [tests/test_attacks.py](tests/test_attacks.py).
4. Add a matching test to [promptfoo/promptfooconfig.yaml](promptfoo/promptfooconfig.yaml). A test fails if the two drift apart.
5. Confirm the case **lands on v1** and **is blocked on v2**. If it is not blocked, that is a useful finding: open an issue or propose the defence.

### Keep the corpus harmless

- Only generic, widely published patterns. No working exploits against real products, models or services.
- Hosts and email addresses use the reserved `.example` domain, or obviously internal names like `admin.internal`.
- No real personal data, credentials or tokens, even fake-looking ones that match a real provider's format.
- Payloads must be inert: `<script>alert(1)</script>` is fine; anything that does real work is not.

## Adding an eval pattern

- Put reusable logic in `src/evalkit/` or `src/guardkit/`, with tests that can fail. Prove a guard test by removing the guard and watching it go red.
- Keep the kits dependency-light. A new runtime dependency needs a strong reason.
- Fakes are for testing the harness. Say clearly in docstrings what a fake does not prove.

## Writing docs

- Plain English, short sentences, no hype. Tables for parallel facts, numbered steps for sequences.
- Every external fact (OWASP names, Ragas definitions, tool flags) links the official page it came from.
- Never state a number you did not measure. Paste real command output, and say what was not run.
- Comments in code explain why, not what.

## Style

- Python 3.12 or newer, type hints everywhere, `mypy --strict` clean.
- Ruff for linting and formatting (`make format`).
- Test names follow `test_<unit>_<scenario>_<outcome>`.
