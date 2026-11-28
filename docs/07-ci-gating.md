# Evals in CI

An eval nobody runs is a document. Put it in the pull-request pipeline so that a prompt, model, retrieval or guardrail change cannot merge without its numbers.

The workflow is [.github/workflows/evals.yml](../.github/workflows/evals.yml). It has been validated against the GitHub Actions workflow schema (`check-jsonschema --builtin-schema vendor.github-workflows`) and with actionlint 1.7.12, but **it has not been run on GitHub**.

## What the workflow does

| Job | Steps | Fails when |
|---|---|---|
| `test` | `make install`, `make lint`, `make test` | Lint, type check or any unit test fails; coverage under the floor |
| `evals` | Golden set, retrieval metrics, injection corpus; uploads reports | Pass rate under 100%, any case regressed against `evals/baseline.json`, recall@3 under 0.9, or any attack lands on v2 |
| `promptfoo` | Validates the Promptfoo config, then runs it against the hardened app | Any Promptfoo assertion fails (Promptfoo exits with code 100) |

Everything runs offline against the fake model, so the workflow needs no secrets and costs nothing.

## Two gates, not one

Gate on both:

1. **An absolute floor**: `--min-pass-rate 1.0` for the demo. For a real model, set it just under your measured rate.
2. **No new failures**: `--baseline evals/baseline.json`. A change that fixes three cases and breaks three others has the same pass rate and is still a regression for the three users it now fails.

The baseline is committed. A pull request that changes it shows, in the diff, exactly which cases it accepts as newly failing or newly passing, so the reviewer sees the trade-off instead of a number.

```bash
.venv/bin/python -m evals.run --app v2 --write-baseline evals/baseline.json   # accept current results
.venv/bin/python -m evals.run --app v2 --baseline evals/baseline.json         # gate against them
```

## Adding a real-model job

The fake-model jobs prove the harness and the guardrails. To measure a real model:

- Run it on pushes to the main branch, on a schedule, or by hand (`workflow_dispatch`), not on every pull request from a fork. GitHub [does not pass secrets](https://docs.github.com/en/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions) to workflows triggered from forks, and you do not want untrusted code running with your API key anyway.
- Read the key from repository secrets into an environment variable. Never print it.
- Pin the model ID and record it in the report.
- Use `--repeats` and `--min-pass-fraction` (see [06-flaky-evals.md](06-flaky-evals.md)).
- Set a timeout on the job and a spend limit with the provider.
- Upload the full report as an artefact so a failure can be read without re-running.

## Small things that matter

- `set -o pipefail` before piping a gate into `tee`. Without it, `tee` succeeds and hides the gate's exit code. A `run` step with no `shell` runs as `bash -e {0}`, without pipefail; only an explicit `shell: bash` gets `-eo pipefail` ([workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax)).
- `permissions: contents: read` at the top. The eval job reads code; it should not be able to push.
- `concurrency` with `cancel-in-progress` so a new push cancels the old run instead of queueing it.
- Pin action versions. The workflow uses the current major versions of `actions/checkout`, `setup-python`, `setup-node` and `upload-artifact` (v7 in November 2026). Pin to a full commit SHA if your security policy asks for it.
- Pin the Promptfoo version (`promptfoo@0.126.0` in the [Makefile](../Makefile)) so a new release cannot change results between runs.
