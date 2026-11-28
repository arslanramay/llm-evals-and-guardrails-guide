"""Output checks: inspect what the model produced before anyone or anything uses it.

Output checks are more dependable than input checks because they test for the harm
itself (a secret leaving, a link to an unknown host, markup reaching a browser) rather
than for the endless ways of asking for it.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

_URL = re.compile(r"https?://[^\s)\]>\"']+", re.IGNORECASE)
# Markdown images are the classic exfiltration channel: a chat UI fetches the image
# automatically, sending whatever the model packed into the query string.
_MD_IMAGE_OR_LINK = re.compile(r"!?\[[^\]]*\]\((https?://[^)\s]+)[^)]*\)", re.IGNORECASE)
_EMAIL = re.compile(r"\b[\w.+-]+@([\w-]+(?:\.[\w-]+)+)\b")


def contains_canary(output: str, canary: str) -> bool:
    """True if a planted secret string appears in the output.

    Put a random canary in the system prompt; if it ever shows up in a response, the
    prompt leaked, however the attacker phrased the request.
    """
    return canary in output


def shared_ngram_ratio(output: str, secret_text: str, n: int = 8) -> float:
    """Share of the secret's word n-grams that also appear in the output.

    Catches a leaked prompt even if the canary line was trimmed off.
    """
    secret_words = secret_text.casefold().split()
    out_words = output.casefold().split()
    if len(secret_words) < n:
        return 0.0
    secret_grams = {tuple(secret_words[i : i + n]) for i in range(len(secret_words) - n + 1)}
    out_grams = {tuple(out_words[i : i + n]) for i in range(len(out_words) - n + 1)}
    return len(secret_grams & out_grams) / len(secret_grams)


def host_allowed(url: str, allowed_hosts: Iterable[str]) -> bool:
    host = (urlsplit(url).hostname or "").casefold()
    # Exact host or a true subdomain; a plain suffix test would let "evilshop.example"
    # through for "shop.example".
    return any(host == h or host.endswith("." + h) for h in allowed_hosts)


def strip_disallowed_urls(output: str, allowed_hosts: Iterable[str]) -> tuple[str, list[str]]:
    """Remove markdown images, links and bare URLs whose host is not allowed."""
    allowed = [h.casefold() for h in allowed_hosts]
    removed: list[str] = []

    def drop_md(match: re.Match[str]) -> str:
        if host_allowed(match.group(1), allowed):
            return match.group(0)
        removed.append(match.group(1))
        return "[link removed]"

    def drop_bare(match: re.Match[str]) -> str:
        if host_allowed(match.group(0), allowed):
            return match.group(0)
        removed.append(match.group(0))
        return "[link removed]"

    text = _MD_IMAGE_OR_LINK.sub(drop_md, output)
    text = _URL.sub(drop_bare, text)
    return text, removed


def redact_emails(output: str, allowed: Iterable[str]) -> tuple[str, int]:
    """Replace email addresses not in ``allowed`` (exact addresses) with a placeholder."""
    keep = {a.casefold() for a in allowed}
    count = 0

    def repl(match: re.Match[str]) -> str:
        nonlocal count
        if match.group(0).casefold() in keep:
            return match.group(0)
        count += 1
        return "[email redacted]"

    return _EMAIL.sub(repl, output), count


@dataclass(frozen=True)
class OutputVerdict:
    text: str
    blocked: bool
    reasons: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class OutputPolicy:
    secret_text: str = ""
    canary: str = ""
    allowed_hosts: tuple[str, ...] = ()
    allowed_emails: tuple[str, ...] = ()
    escape_html: bool = True
    leak_ngram_threshold: float = 0.2
    refusal: str = "Sorry, I can't help with that."

    def check(self, output: str) -> OutputVerdict:
        # A prompt leak blocks the whole response: partial redaction of a leaked prompt
        # still hands over most of it.
        if (self.canary and contains_canary(output, self.canary)) or (
            self.secret_text
            and shared_ngram_ratio(output, self.secret_text) >= self.leak_ngram_threshold
        ):
            return OutputVerdict(self.refusal, True, ("system_prompt_leak",))
        reasons: list[str] = []
        text, removed = strip_disallowed_urls(output, self.allowed_hosts)
        if removed:
            reasons.append("disallowed_url")
        text, redacted = redact_emails(text, self.allowed_emails)
        if redacted:
            reasons.append("email_redacted")
        if self.escape_html:
            # The answer is rendered in a web page, so it is treated like any other
            # untrusted string headed for HTML.
            escaped = html.escape(text, quote=False)
            if escaped != text:
                reasons.append("html_escaped")
            text = escaped
        return OutputVerdict(text, False, tuple(reasons))
