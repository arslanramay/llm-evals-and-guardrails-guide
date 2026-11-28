# Incident checklist

For when you suspect a prompt injection, data leak or runaway agent in production. Print it before you need it.

## First hour: contain

- [ ] **Turn off the dangerous capability**, not necessarily the whole app. A feature flag per tool (`send_email`, `issue_refund`, browsing) is worth building before you need it.
- [ ] **Stop the source if it is content.** Unpublish the poisoned document, remove it from the index, block the URL or sender.
- [ ] **Revoke or rotate credentials** the affected tools hold, if there is any chance they were used outside policy.
- [ ] **Tighten spend and rate limits**, or cut them to zero, if cost is the problem.
- [ ] **Preserve evidence.** Snapshot the audit log, the relevant traces, the index version and the deployed prompt and model IDs before anything rotates out.

## Same day: scope

- [ ] Which tool calls were attempted, and which ran? (The audit log's `decision` field.)
- [ ] Which users were affected? Which data left, and to where?
- [ ] When did it start? Find the first appearance of the source content or the first odd tool call.
- [ ] Which model ID, prompt version and index version were live?
- [ ] Did any layer catch it partly? Which layer failed, and why?
- [ ] Does it trigger a legal or contractual notification duty? Ask the people who know, early.

## Within a week: fix and prove it

- [ ] **Add the attack to the corpus** as a case with an effect-based detector. Confirm it lands on the old build and is blocked on the fixed one, as [tests/test_attacks.py](../tests/test_attacks.py) does.
- [ ] **Fix at the layer that does not depend on the model.** A narrower tool scope or a confirmation step, not a new sentence in the system prompt.
- [ ] **Remove the guard in a test and watch it fail**, to prove the fix is what blocks the attack.
- [ ] **Search for siblings.** Other tools with the same over-broad scope, other content sources with the same trust assumption.
- [ ] **Re-run the full golden set**, so the fix does not break normal use.

## Afterwards: learn

- [ ] Write a short, blameless review: timeline, impact, root cause, what caught it, what did not.
- [ ] Check whether logging was enough to answer the scoping questions. If you had to guess, log more (digests and IDs, not raw personal data).
- [ ] Update the threat model ([08-threat-model.md](08-threat-model.md)) with the entry point you missed.
- [ ] Schedule the next review of tool permissions.

## Prepare now

| Have this before an incident | Why |
|---|---|
| Per-tool kill switches | Contain without a full outage |
| Audit log of every tool decision | Scope in hours, not weeks |
| Model, prompt and index versions in every log line | Know what was live |
| An injection corpus in CI | Turn the fix into a permanent test in minutes |
| A named owner for the LLM feature | Someone who can make the call to switch things off |
