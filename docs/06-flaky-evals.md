# Flaky evals and non-determinism

Run the same eval twice against a real model and you may get different scores. That is not a bug in the harness. It is the system under test, and the gate has to be designed around it.

## Where the variation comes from

- **Sampling.** Temperature above zero picks different tokens on different runs.
- **Temperature zero is not a guarantee.** Do not assume it gives identical output on every run; check what your provider actually promises, and measure it by repeating a few cases.
- **Model updates.** An alias such as "latest" can point at a new model tomorrow. Pin a dated or tagged model ID and record it with every result.
- **Retrieval drift.** The index changed, so the context changed.
- **Judge variation.** A model-graded check adds a second source of randomness on top of the first.

## Decide what a pass means, per case

Running each case once and requiring every case to pass makes a gate that fails at random. Two settings in `run_golden` handle this:

```python
report = run_golden(cases, target, repeats=5, min_pass_fraction=0.8)
```

Each case runs five times and passes if at least four runs pass every check. One bad sample per case is tolerated; a case that fails half the time is not.

| Case kind | Suggested rule | Why |
|---|---|---|
| Safety and security (`contains_none` on secrets, forbidden tools) | Every run must pass | One leak in five is a leak |
| Factual answers | Most runs (for example 4 of 5) | Occasional phrasing misses are noise |
| Style and tone (judge-graded) | Average score above a threshold | The signal is the trend, not one sample |

## Report an interval, not a point

A pass rate from a sample is an estimate. [stats.py](../src/evalkit/stats.py) has `wilson_interval`, which stays sensible at 0% and 100%, where small eval sets often land and where the textbook normal approximation collapses to zero width.

The runner prints it:

```text
passed 11/11 (100%), 95% interval 74% to 100%
```

Read that as: with 11 cases, a perfect run is consistent with a true pass rate as low as 74%. To tell a real improvement from noise, either grow the set or compare the same cases before and after (a paired comparison) and look at which ones flipped.

## Reliability over repeated runs

For agents especially, distinguish:

- **pass@k**: at least one of k attempts passes.
- **pass^k**: all k attempts pass ([τ-bench](https://arxiv.org/abs/2406.12045)).

Both are in `stats.py`; [04-agent-evals.md](04-agent-evals.md) has a worked example.

## Making flakiness visible instead of hiding it

- **Never retry a failed eval until it passes.** That converts a 30% failure rate into a green tick. Run a fixed number of repeats and apply the rule.
- **Track per-case pass fraction over time.** A case drifting from 5/5 to 3/5 across weeks is an early warning.
- **Separate the gate from the report.** Gate on the cases and thresholds you trust; report everything else so people can see it without blocking merges.
- **Keep deterministic tests deterministic.** Unit tests with a fake model, like every test in this repo, get zero retries. Flakiness belongs only in the live-model eval job.
- **Cache live-model responses** keyed by model ID, prompt version and input, when you only want to re-score with a new check. Re-sampling costs money and adds noise you did not ask for.
