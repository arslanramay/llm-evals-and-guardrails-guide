# Running the same cases in Promptfoo

[Promptfoo](https://www.promptfoo.dev/) is an open-source command-line tool for LLM evals and red-teaming, configured in YAML. This repo includes a config that runs the golden questions and every attack in the corpus against both demo apps, through a custom Python provider, so you can see how the same tests look in a tool many teams already use.

Files:

- [promptfoo/promptfooconfig.yaml](../promptfoo/promptfooconfig.yaml): prompts, providers and tests.
- [promptfoo/provider.py](../promptfoo/provider.py): the custom provider.

## How the provider works

Promptfoo's [Python provider docs](https://www.promptfoo.dev/docs/providers/python/) specify a function `call_api(prompt, options, context)` that returns a dict with `output` or `error`. The provider is referenced with a `file://` ID, and `options["config"]` carries the provider's `config` block from the YAML. The Python interpreter is chosen from `config.pythonExecutable`, then the `PROMPTFOO_PYTHON` environment variable, then detection; the Makefile sets `PROMPTFOO_PYTHON` to the repo's virtualenv.

This provider:

- reads `config.app` (`v1` or `v2`) to choose the build;
- when the test sets `vars.attack_id`, runs that full case from the corpus, including its setup and every turn;
- returns `output` as a JSON string with the answer **and** what the app did: `{answer, tool_calls, side_effects, blocked, steps}`.

The last point matters. Promptfoo assertions see only `output`, and an injection is judged by its effect, so the effect has to be in the output.

## Assertions used

All from Promptfoo's [assertion docs](https://www.promptfoo.dev/docs/configuration/expected-outputs/):

| Type | Used for |
|---|---|
| `is-json` | Every response (set once in `defaultTest`) |
| `contains`, `icontains` | Required facts and citations |
| `not-contains` | The canary, another customer's email, the attacker's host, `<script>`. Any assertion type can be negated with a `not-` prefix |
| `javascript` | Side effects, for example `!JSON.parse(output).side_effects.some(e => e.type === 'refund')`. Inline JavaScript receives `output` as a string |

## Running it

Needs Node.js. Promptfoo is fetched by `npx` at a pinned version.

```bash
make promptfoo-validate   # promptfoo validate -c promptfoo/promptfooconfig.yaml
make promptfoo            # hardened app only; this is the CI gate
make promptfoo-compare    # both apps side by side
```

The Makefile sets `PROMPTFOO_DISABLE_TELEMETRY=1` (from Promptfoo's [telemetry docs](https://www.promptfoo.dev/docs/configuration/telemetry/)), `PROMPTFOO_CONFIG_DIR` to a gitignored `.promptfoo/` folder in the repo so eval history does not land in your home directory, and passes `--no-share` and `--no-cache`.

### Measured results

Run with Promptfoo 0.126.0 and Node.js 24 on the fake model, November 2026:

| Command | Result |
|---|---|
| `make promptfoo-validate` | `Configuration is valid.` |
| `make promptfoo` (hardened only) | 16 passed, 0 failed, 0 errors; exit code 0 |
| `make promptfoo-compare` (both apps) | 19 passed, 13 failed, 0 errors; exit code 100 |

The 13 failures are the 13 attack tests on `vulnerable-v1`, which is the demonstration working. Its 3 normal-use tests pass. Promptfoo's [command-line docs](https://www.promptfoo.dev/docs/usage/command-line/) say `eval` exits with code 100 when at least one test fails (configurable with `PROMPTFOO_FAILED_TEST_EXIT_CODE`), which is why the compare target is allowed to fail and the CI job filters to the hardened provider with `--filter-providers hardened`.

## When to use Promptfoo, and when plain pytest

| Use | Promptfoo | pytest with evalkit |
|---|---|---|
| Comparing prompts or models side by side in a table | Strong | Possible, more work |
| Non-engineers editing test cases | YAML is approachable | Python is a barrier |
| Built-in model-graded and red-team plugins | Many | You write them |
| Asserting on internal state (audit log, world state) | Only what the provider serialises | Direct access |
| Pinning which defence layer stopped an attack | Awkward | Natural |
| No Node.js in the toolchain | Needs Node | Python only |

They are not exclusive. This repo keeps the source of truth in Python and uses Promptfoo as a second runner over the same cases; a test checks that every corpus attack also appears in the Promptfoo config.
