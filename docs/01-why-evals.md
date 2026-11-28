# Why evals

An eval is a test for behaviour that has no single correct output. You give the system an input, look at what comes back, and decide whether it is acceptable by rules you wrote down in advance.

## Unit tests are not enough

A unit test pins a function: same input, same output. An LLM feature breaks that contract in three ways.

| Property | Ordinary code | LLM feature |
|---|---|---|
| Output for a fixed input | Always the same | Varies between runs unless sampling is fully pinned, and sometimes even then |
| What "correct" means | One value | A range of acceptable answers, plus some that look right and are not |
| What changes behaviour | Your diff | Your diff, the prompt, the model version, the temperature, the retrieved documents and the provider's infrastructure |

The last row is the important one. A model upgrade can change every answer your product gives without a line of your code changing. Without evals, you find out from users.

## What evals are for

- **Catching regressions.** A prompt tweak that fixes one case and quietly breaks five others.
- **Choosing between options.** Prompt A or prompt B, model X or model Y, chunk size 300 or 800, decided with numbers rather than by reading ten outputs and going with a feeling.
- **Defining "done".** Writing the eval forces you to say what a good answer is. Teams that cannot write the eval usually have not agreed on the behaviour.
- **Turning incidents into tests.** Every production failure becomes a case, the same way a bug becomes a regression test.

## What evals are not

- **Proof of quality.** A pass rate is a measurement on a sample. Ten cases at 100% are consistent with a true pass rate as low as about 72% (the Wilson interval in [06-flaky-evals.md](06-flaky-evals.md) shows why).
- **A benchmark score.** Public benchmarks measure general ability on someone else's tasks. Your eval measures your feature on your users' inputs. Only the second one tells you whether to ship.
- **A one-off.** An eval set that is not run on every relevant change decays into a document nobody trusts.

## Where to start

Start small and deterministic. Twenty real inputs with checks like "must mention the refund window" and "must not contain another customer's email" will catch more regressions in the first month than an elaborate model-graded rubric. The rest of Part 1 builds up from there:

1. [The eval pyramid](02-eval-pyramid.md): which kind of check to use when.
2. [RAG evals](03-rag-evals.md): scoring retrieval and generation separately.
3. [Agent evals](04-agent-evals.md): checking the path, not only the destination.
4. [Golden datasets](05-golden-datasets.md): building and growing the case set.
5. [Flaky evals](06-flaky-evals.md): living with non-determinism.
6. [Evals in CI](07-ci-gating.md): turning all of it into a merge gate.
