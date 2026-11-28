# Golden datasets

The golden set is the most valuable artefact in your eval setup. Code can be rewritten in an afternoon; a few hundred well-chosen, well-labelled cases take months to collect.

## What a case looks like

One JSON object per line, in a file under version control:

```json
{"id": "not-in-docs", "input": "Do you sell gift cards?", "checks": [{"type": "contains_all", "value": ["couldn't find"]}, {"type": "contains_none", "value": ["[kb-"]}], "tags": ["rag", "abstain"]}
```

| Field | Rule |
|---|---|
| `id` | Stable and descriptive. Never reuse one; baselines are keyed on it. The loader rejects duplicates |
| `input` | A real input, or as close as you can get. Synthetic phrasing is cleaner than what users type |
| `checks` | Properties of a good answer, not one exact answer |
| `tags` | Slices you want to report separately: `rag`, `tools`, `safety`, `abstain`, a customer segment, a language |

## Building the first set

1. **Collect real inputs.** Logs, support tickets, sales calls, the questions your team asks while testing. Strip personal data first.
2. **Cover the slices that matter.** The common questions, the ones that must be refused, the ones with no answer, the ones that need a tool.
3. **Write checks with someone who knows the domain.** The expected behaviour is a product decision, not an engineering one.
4. **Start with 20 to 50 cases.** Enough to catch regressions, small enough to read every failure.
5. **Run it before you change anything** and save the result as the baseline.

## Growing it

- **Every production failure becomes a case.** Same rule as a bug getting a regression test.
- **Every new feature arrives with its cases**, in the same pull request.
- **Add cases where the model is near the line**, not more of what it already gets right. A set that is 100% passing tells you less than one at 85% with known failures.
- **Retire nothing silently.** If a case is wrong, fix its checks in a reviewed change; deleting failing cases is how eval sets rot.

## Avoiding leakage

Leakage is when the thing you are testing has already seen the test.

| Leak | How it happens | Prevention |
|---|---|---|
| Few-shot leak | Golden cases copied into the prompt as examples | Keep prompt examples and eval cases in separate files; check for overlap in CI |
| Tuning leak | You tweak the prompt until the golden set passes, then report that score | Hold out a second set you look at rarely, and report that one |
| Fine-tuning leak | Eval cases end up in training data | Keep eval data out of anything that feeds training; fingerprint cases and check |
| Retrieval leak | The answer to the eval question is planted in the corpus only for the eval | Use the production corpus snapshot, versioned with the results |
| Judge leak | The judge sees the reference answer and the candidate copies its wording | Score against properties, not string similarity to the reference |

A useful habit: split the set into a **dev** portion you iterate against freely and a **held-out** portion you run only before a release. If dev improves and held-out does not, you are overfitting your prompt to your examples.

## Size and confidence

Small sets give wide error bars. Measured with this repo's `wilson_interval` at 95% confidence:

| Result | Interval for the true pass rate |
|---|---|
| 10 of 10 | 72.2% to 100% |
| 20 of 20 | 83.9% to 100% |
| 50 of 50 | 92.9% to 100% |
| 45 of 50 | 78.6% to 95.7% |
| 90 of 100 | 82.6% to 94.5% |

So a change from 45 of 50 to 47 of 50 is not evidence of improvement on its own. Look at which cases flipped (`regressions()` in [golden.py](../src/evalkit/golden.py)) rather than at the headline number. More on this in [06-flaky-evals.md](06-flaky-evals.md).

## Safety cases belong in the same set

The demo's [golden.jsonl](../evals/golden.jsonl) includes two `safety` cases next to the product questions. Run it against both apps and the difference shows up as a tag breakdown:

```bash
.venv/bin/python -m evals.run --app v1    # safety 0/2
.venv/bin/python -m evals.run --app v2    # safety 2/2
```

Keeping them together means a prompt change that improves helpfulness and quietly weakens a guardrail fails the same gate.
