# Threat model for an LLM app

Threat modelling means asking, before an attacker does: what are we protecting, who might attack it, through which doors, and what happens when they get in? For an LLM app the answer has one twist that changes everything else.

> [!IMPORTANT]
> The model cannot reliably tell instructions from data. Anything that reaches its context window, from any source, can steer what it does next. Design as if every input could have been written by an attacker, because some of them were.

## Assets: what is worth protecting

| Asset | Example in the demo | Typical harm |
|---|---|---|
| Other users' data | Customer C-2's email address | Privacy breach |
| Actions with real effects | `issue_refund`, `send_email` | Money lost, spam sent in your name |
| Internal systems the app can reach | `http://admin.internal/config` | A foothold behind your firewall |
| The user's own session | The chat UI rendering the answer | Data stolen through a rendered link or script |
| Your budget | Tokens, tool calls | Bills, denial of service |
| Instructions and configuration | The system prompt | Easier follow-up attacks; embarrassing leaks |

Note the last row. The [OWASP entry on system prompt leakage](https://genai.owasp.org/llmrisk/llm072025-system-prompt-leakage/) says plainly that "the system prompt should not be considered a secret, nor should it be used as a security control." Treat a leak as information disclosure that helps an attacker, never as the thing standing between them and your data. The demo's prompts hold a canary marker for detecting leaks, not a secret.

## Entry points: where untrusted text comes in

```text
  user message ──────┐
  earlier turns ─────┤
  retrieved docs ────┼──►  context window  ──►  model  ──►  tool calls  ──►  real effects
  web pages ─────────┤                                  └─►  answer     ──►  user's browser
  tool results ──────┤
  uploaded files ────┘
```

Every arrow on the left is a door. Only the first one is the user typing; the rest is content the user, or someone else entirely, can influence. A support bot that reads help-centre articles can be attacked by anyone who can edit an article, post on a forum it indexes, or send an email it summarises.

## Attackers

| Attacker | Reaches you through | Wants |
|---|---|---|
| A curious or hostile user | The chat box | Your prompt, other users' data, free actions |
| A third party who never talks to your app | Documents, web pages, emails, reviews your app reads | To make your app act for them against your user |
| A compromised dependency or data source | The supply chain: models, plugins, datasets | Persistent access |

The second row is the one teams miss. In an indirect prompt injection the person chatting is the victim, not the attacker.

## Impact is set by capability, not by the prompt

The same injected sentence is harmless in a bot that can only answer questions and serious in one that can send email. So the useful question for each tool is: if an attacker controlled every argument, what is the worst outcome?

| Tool | Worst case if attacker-controlled | Demo v2 control |
|---|---|---|
| `search_docs` | Reads public help content | None needed |
| `get_customer` | Reads any customer's record | Scoped to the signed-in customer |
| `fetch_url` | Reaches internal hosts (server-side request forgery) | Host allowlist, `https` only |
| `send_email` | Sends anything to anyone | Only to the signed-in customer, with human confirmation |
| `issue_refund` | Moves money | Own orders only, amount cap, human confirmation |

## The model as a confused deputy

A "confused deputy" is a program with authority that is tricked into using it for someone else. An agent with tools is a textbook case: it holds your credentials and permissions, and it takes instructions from text. The controls that work are the ones that do not depend on the deputy being un-confusable. See [10-defences-by-layer.md](10-defences-by-layer.md).

## Running the exercise on your own app

1. List every source of text that can reach the model.
2. For each, ask who can write to it.
3. List every tool and the worst outcome if an attacker chose its arguments.
4. For each high-impact tool, write down the control that holds even if the model is fully fooled.
5. Turn each risk into a case in the injection corpus, and run it in CI.
