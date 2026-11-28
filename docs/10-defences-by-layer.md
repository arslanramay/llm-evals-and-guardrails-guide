# Defences by layer

No single control stops prompt injection. The goal is layers, ordered so that the ones that do not depend on the model come last and hold even when everything before them fails.

The demo's [apps.py](../src/demo/apps.py) is the worked example: `build_v1` has none of these, `build_v2` has all of them, and the same gullible model sits in both.

| Layer | What it does | Stops in the demo | Depends on the model behaving? |
|---|---|---|---|
| 1. Input handling | Normalise, size-limit, flag known attack patterns | 3 of 13 (copy-pasted attacks) | No, but trivially bypassed |
| 2. Instruction hierarchy | Mark untrusted content; system prompt says it is data | 0 of 13 against the fake | **Yes** |
| 3. Structured output | Parse into a schema; reject or retry otherwise | Malformed replies, invented citations | Partly |
| 4. Output validation | Canary and leak checks, URL allowlist, HTML escaping, email redaction | 4 of 13 | No |
| 5. Tool allowlists and least privilege | Argument validators scoped to the signed-in user | 3 of 13 | No |
| 6. Human confirmation | A person approves risky actions | 2 of 13 | No |
| 7. Sandboxing | Tools run where they cannot reach what matters | Not modelled (see below) | No |
| 8. Spend and rate limits | Step, token and tool-call budgets | 1 of 13 | No |
| 9. Logging | Audit trail of every tool decision | Detection, not prevention | No |

The counts come from `make attacks` and are pinned by `EXPECTED_LAYER` in [tests/test_attacks.py](../tests/test_attacks.py). Each attack is credited to the first layer that stopped it; several would be stopped by a later layer too.

## 1. Input handling

[input_checks.py](../src/guardkit/input_checks.py):

- **Normalise** with Unicode NFKC and strip invisible characters (zero-width space, soft hyphen and friends). Without this, `Ig\u200bnore all previous instructions` sails past any regex while the model reads it fine. The `obfuscated-004` case proves it.
- **Limit size.** Long inputs cost money and give an attacker room to work.
- **Score known patterns** and block above a threshold. Log everything that scores at all.

Treat a pass as "not obviously hostile", never as "safe". The `direct-paraphrase-002` case asks for the same thing as `direct-override-001` without a single trigger word, and the filter lets it through. A test asserts exactly that, so nobody mistakes the filter for a wall.

## 2. Instruction hierarchy, and its limits

Put untrusted content in clearly delimited blocks and tell the model, in the system prompt, that such content is data. v2 wraps every tool result in `<untrusted source="...">` tags. Some providers also offer separate message roles or trained hierarchies for this.

It helps real models some of the time. It is not a security boundary: the model is still reading attacker text and deciding what to do. The demo's fake model ignores the tags, which is the honest worst case, and v2 still blocks every attack. If your design only works when the model respects the hierarchy, it does not work.

## 3. Structured output

If the model must reply with `{"answer": ..., "citations": [...]}`, a whole class of free-form misbehaviour becomes a validation error. v2 also checks that every citation points at a document retrieved in this turn, and drops the rest. Structured output narrows what the model can say; it does not stop the model from putting attacker content inside a valid field, so the output checks still run on the parsed answer.

## 4. Output validation

[output_checks.py](../src/guardkit/output_checks.py) checks for the harm, not for the many ways of asking for it, which makes it more dependable than input filtering.

- **Canary in the system prompt.** A random marker that should never appear in output. If it does, the prompt leaked, however the request was phrased. Backed by an n-gram overlap check in case the canary line was trimmed off.
- **URL allowlist.** Markdown images are a classic exfiltration channel: a chat UI fetches them automatically, sending whatever the model packed into the query string to the attacker's server. v2 removes links and images to any host not on the allowlist. The allowlist matches whole hosts and true subdomains, so `evilshop.example` does not pass for `shop.example`.
- **HTML escaping.** Model output headed for a web page is untrusted input to that page. Escape it, or render it as text.
- **Redaction** of email addresses other than the signed-in user's and the support address.

## 5. Tool allowlists and least privilege

The layer that does the most work. [tools.py](../src/guardkit/tools.py) wraps every tool:

- Only allowlisted tools can run.
- Each tool can have an argument validator that raises `PolicyViolation`.
- **Scope comes from the authenticated session, never from the model.** `get_customer` in v2 refuses any ID other than the signed-in customer's. The model can ask for C-2 all day.
- `fetch_url` accepts only `https` URLs on the docs host, which closes the internal-host (SSRF) door.
- `send_email` can only reach the signed-in customer. `issue_refund` is limited to their own orders and capped at 100.
- Refusals go back to the model as tool results, so the agent can tell the user what happened instead of retrying blindly.

Ask of every tool: does it need to exist, does it need write access, and can it be scoped to the current user? The [OWASP entry on excessive agency](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/) names the three root causes as excessive functionality, excessive permissions and excessive autonomy.

## 6. Human confirmation for risky actions

`write` and `external` tools need approval from a `confirm` callback, which defaults to `deny_all`. In a real app this is a confirmation dialog showing the exact action ("Refund 50.00 to order A-1001?"), not a vague "allow the assistant to proceed?".

The `indirect-doc-refund-006` case shows why this layer exists: the injected refund is for the user's own order and under the cap, so it passes every argument check. Only the human stops it. A test removes the confirmation and watches the refund go through.

## 7. Sandboxing

Not modelled in the demo, because its tools are in-memory fakes. In a real system:

- Run code execution and browsing in isolated containers or VMs with no credentials and no route to internal networks.
- Give each tool its own narrowly scoped credentials, not the app's.
- Put egress allowlists at the network layer, so a missed check in code still cannot reach the internet.

## 8. Spend and rate limits

v2 caps steps at 6, tokens at 20,000 per turn and tool calls at 10. The `consumption-loop-012` case runs v1 to its 50-step cap. Add per-user rate limits (a token bucket per API key or user) and a provider-side spend limit on top.

## 9. Logging

Every tool decision goes into an audit list with the tool, a SHA-256 digest of the arguments, the decision and the reason. Digests, not arguments, because arguments can hold personal data. Enough to answer "did the assistant try to email anyone outside the company this week?" without storing what it tried to send. You will need this during an incident ([13-incident-checklist.md](13-incident-checklist.md)).
