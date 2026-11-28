# RAG evals

A retrieval-augmented generation (RAG) system has two parts that fail in different ways: the **retriever** finds passages, and the **generator** writes an answer from them. Score them separately. When an answer is wrong, the first question is always: did the right passage reach the model at all?

| Symptom | Retriever problem | Generator problem |
|---|---|---|
| Wrong answer | The right passage was not retrieved | It was retrieved and ignored or misread |
| Answer with no support | Nothing relevant came back, and the model answered anyway | The model added facts that are not in the passages |
| Correct but slow or costly | Too many passages retrieved | Too much context sent per call |

## Retrieval metrics

You need a set of questions where a person has marked which documents are relevant. That labelling is the expensive part; the maths is short. All of these are in [retrieval.py](../src/evalkit/retrieval.py).

| Metric | Question it answers | Watch out for |
|---|---|---|
| Recall@k | Of the relevant documents, how many are in the top k? | The main retriever metric. If it is low, no prompt will save you |
| Precision@k | Of the top k, how many are relevant? | Low by construction when one document is relevant and k is 3 or more |
| Hit rate@k | Did anything relevant make the top k? | Coarse; average it over questions |
| MRR | How high is the first relevant document? | Ignores everything after the first hit |
| nDCG@k | Are relevant documents near the top? | Needs graded relevance to show its full value; binary here |
| Context precision@k | Mean of precision@i at each rank i that holds a relevant item | Rewards putting relevant chunks first |

Run it against the demo's toy keyword retriever:

```bash
.venv/bin/python -m evals.retrieval --k 3
```

Measured on the 10 labelled questions in [evals/retrieval.jsonl](../evals/retrieval.jsonl):

```text
recall@3               1.000
precision@3            0.367
hit@1                  0.900
mrr                    0.950
ndcg@3                 0.963
context_precision@3    0.950
questions              10
```

Two things to read from that. Precision@3 looks poor only because most questions have one relevant article and the retriever returns up to three. And hit@1 is 0.9 because one question, "My parcel has not arrived, when will express delivery come?", ranks the refunds article first: the word "delivery" appears in it. A keyword retriever cannot tell that "delivery" means shipping here. That single labelled question tells you more about the retriever than any amount of reading answers.

## Generation metrics: faithfulness and answer relevance

These definitions are from the [Ragas documentation](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/), checked in November 2026. The pages do not state a version number; they mention a legacy metrics API planned for deprecation in 0.4 and removal in 1.0.

| Metric | Ragas definition | How Ragas computes it |
|---|---|---|
| [Faithfulness](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/) | "measures how factually consistent a `response` is with the `retrieved context`", from 0 to 1 | An LLM splits the response into claims and checks each against the retrieved context. Score = claims supported by the context / total claims |
| [Answer relevancy](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/answer_relevance/) | "measures how relevant a response is to the user input" | Generates questions from the response (three by default, set by `strictness`), embeds them and the user input, and averages the cosine similarities. Usually 0 to 1, but cosine similarity can go negative. It does not measure factual accuracy |
| [Context precision](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_precision/) | "evaluates the retriever's ability to rank relevant chunks higher than irrelevant ones" | Mean of precision@k weighted by whether rank k is relevant. LLM-judged against a reference answer, or a non-LLM variant using string distance against reference contexts |
| [Context recall](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_recall/) | "measures how many of the relevant documents (or pieces of information) were successfully retrieved" | LLM variant: claims in the reference answer supported by the retrieved context / claims in the reference. Non-LLM variant: relevant contexts retrieved / reference contexts |

Note what each one cannot see. Faithfulness rewards an answer that sticks to the context even if the context is wrong. Answer relevancy rewards an on-topic answer even if it is false. You need both, plus a correctness check against a reference where you have one.

### The offline version in this repo

`evalkit.retrieval.faithfulness` computes the same ratio, supported claims over total claims, but with cheap parts: a sentence split stands in for claim extraction, and word overlap stands in for the entailment check. It is a smoke test for obvious hallucinations in unit tests, not a Ragas score, and paraphrases defeat it. Swap in an NLI model or a calibrated judge for real scoring. `context_precision` follows the Ragas formula but takes relevance from your human labels instead of an LLM.

## Checks that need no model at all

- **Citations exist.** Every `[doc-id]` in the answer was in this turn's retrieved set (`cites_only`, and the v2 app drops unknown citations at runtime).
- **Abstains when it should.** Questions with no answer in the corpus ("Do you sell gift cards?") must get "not found", not a guess. Keep a tag for these in the golden set; the demo's is `abstain`.
- **Answer mentions the key fact** from the relevant document (`contains_all`).

## Practical rules

- Evaluate retrieval on its own first, with recall@k on labelled questions. Change the chunking, embedding model or k, and re-run.
- Re-embed the whole index when the embedding model changes; never mix vectors from two models.
- Version the corpus with the eval results. A score from last month's index is not comparable with this month's.
- Include adversarial documents in the eval corpus (see [09-prompt-injection.md](09-prompt-injection.md)). Retrieval is how indirect prompt injection gets in.
