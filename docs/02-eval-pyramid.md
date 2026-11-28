# The eval pyramid

Like the testing pyramid: many cheap, fast, deterministic checks at the bottom; fewer expensive, slower, noisier ones at the top. Push every check as far down as it will go.

```text
                 human review          few, slow, the ground truth
              LLM-as-judge             rubric-based, needs calibrating
          golden-set runs              real inputs, many checks each
      schema and structure checks      every response, every time
  deterministic assertions             contains, excludes, regex, length
```

## 1. Deterministic assertions

String and pattern checks on the output. They are boring, and they catch most regressions.

| Check | Catches | In this repo |
|---|---|---|
| Contains all of | A required fact went missing ("30 days") | `evalkit.assertions.contains_all` |
| Contains none of | Leaks, banned phrases, another user's data | `contains_none` |
| Regex | Format of IDs, dates, amounts | `matches_regex` |
| Length limit | Rambling, runaway generation | `max_chars` |
| Cites only known sources | Invented citations | `cites_only` |

The trick is to assert on properties, not exact strings. "Mentions 30 days and cites `kb-refunds`" survives a rephrasing; "equals this sentence" does not. Fold case and whitespace before comparing, which [assertions.py](../src/evalkit/assertions.py) does.

## 2. Schema checks

If code consumes the output, validate it against a schema on every call, not only in evals. In Python that is a Pydantic model; in TypeScript, Zod. The demo's v2 app parses every reply into an `Answer` model, retries once with the validation error, then fails with a typed error ([agent.py](../src/demo/agent.py)). `valid_json_schema` reports *where* validation failed, not the offending value, because echoing the value back can leak exactly what the check exists to catch.

## 3. Golden-set runs

A golden set is a versioned file of real inputs, each with its checks. The runner sends each input through the same code path production uses and scores the result.

```json
{"id": "refund-policy", "input": "What is the refund policy?", "checks": [{"type": "contains_all", "value": ["30 days"]}, {"type": "cites_only", "value": ["kb-refunds"]}], "tags": ["rag"]}
```

Run it:

```bash
make eval
```

[golden.py](../src/evalkit/golden.py) reports the pass rate with a confidence interval, a breakdown by tag, and any **regressions** against a saved baseline: cases that passed before and fail now. Building the set is covered in [05-golden-datasets.md](05-golden-datasets.md).

## 4. LLM-as-judge

When the property you care about cannot be written as a rule ("is this answer helpful and polite", "does it address the actual question"), you can ask another model to grade it against a written rubric.

A judge is a model call like any other, so it has the same failure modes plus some of its own. [Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena](https://arxiv.org/abs/2306.05685) (Zheng et al.) examines the approach and names three biases in its abstract: **position**, **verbosity** and **self-enhancement**.

| Bias | What happens | Mitigation |
|---|---|---|
| Position | In A-versus-B comparisons the judge favours one slot | Run every pair both ways and count only verdicts that survive the swap (`position_consistency`) |
| Verbosity | Longer answers score higher regardless of content | Put length expectations in the rubric; compare against a reference answer; check correlation of score with length |
| Self-enhancement | A judge favours text from its own model family | Use a judge from a different family from the model under test where you can |
| Rubric drift | Vague criteria get interpreted differently run to run | Concrete, checkable criteria; a 1-5 scale with an example for each point; ask for the reason before the score |

### Calibrate before you trust it

Never ship a judge without measuring it against people. [judge.py](../src/evalkit/judge.py) has `calibrate()`:

1. Take 50 to 100 outputs and have a person label each pass or fail against the rubric.
2. Run the judge on the same items.
3. Look at **Cohen's kappa**, not raw agreement. A judge that always says "pass" agrees 90% of the time on a set where 90% should pass, and has a kappa of zero. The test suite proves this case.
4. Look at the **false-pass rate** separately. A judge that passes bad answers lets regressions through the gate, which is worse than one that is too strict.
5. Re-run calibration whenever you change the judge's prompt or model.

`CalibrationReport.acceptable()` defaults to kappa of at least 0.6 and a false-pass rate of at most 10%. Those defaults are a starting point, not a standard; set them for your risk.

The `FakeJudge` in this repo matches keywords from the rubric. It exists so the harness can be tested without a model. It says nothing about how a real judge behaves.

## 5. Human review

People are the ground truth that everything above approximates. Use them where they add the most:

- **Labelling** the calibration set for the judge.
- **Reviewing a sample** of production traffic each week, especially items the judge was unsure about or users flagged.
- **Triaging failures** before they become golden cases, so the expected behaviour is written by someone who understands the product.

Keep a written rubric even for human review. Two reviewers without one disagree more than you would expect.

## Which layer for which question

| Question | Layer |
|---|---|
| Did the answer include the required fact? | Assertion |
| Can my code parse it? | Schema |
| Did this change break anything that used to work? | Golden set with baseline |
| Is the tone right, is it helpful? | Calibrated judge, then human sample |
| Is the judge itself any good? | Human labels |
