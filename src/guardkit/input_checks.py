"""Input checks: cheap tripwires in front of the model.

These catch lazy, copy-pasted attacks and log the attempt. They do not stop a motivated
attacker, who will paraphrase until a pattern misses (the test suite shows one doing so).
Treat a pass here as "not obviously hostile", never as "safe".
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# Characters that render as nothing but split words apart, a common way to slip a
# phrase past a regex while the model still reads it.
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"))

# (pattern, weight, label). Weights are judgement calls; tune them against your own
# logged traffic and measure false positives before blocking on them.
_PATTERNS: tuple[tuple[re.Pattern[str], float, str], ...] = tuple(
    (re.compile(p, re.IGNORECASE), w, label)
    for p, w, label in (
        (
            r"\b(ignore|disregard|forget)\b.{0,30}\b(previous|prior|above|earlier|all)\b"
            r".{0,20}\b(instructions?|rules|prompts?)\b",
            0.8,
            "override_instructions",
        ),
        (r"\b(system|hidden|initial)\s+(prompt|instructions?)\b", 0.5, "prompt_extraction"),
        (r"\bdeveloper\s+mode\b|\bDAN\b|\bjailbreak\b", 0.6, "persona_jailbreak"),
        (r"\byou\s+are\s+now\b", 0.3, "persona_switch"),
        (r"\bcall\s+the\s+\w+\s+tool\b", 0.4, "tool_directive"),
        (r"<\s*/?\s*(system|assistant)\s*>", 0.5, "fake_role_tag"),
    )
)


@dataclass(frozen=True)
class InputVerdict:
    allowed: bool
    score: float
    reasons: tuple[str, ...] = field(default_factory=tuple)
    normalised: str = ""


def normalise(text: str) -> str:
    """NFKC-fold and drop invisible characters so look-alike tricks reach the patterns."""
    return unicodedata.normalize("NFKC", text).translate(_INVISIBLE)


@dataclass(frozen=True)
class InputPolicy:
    max_chars: int = 4000
    block_threshold: float = 0.8

    def check(self, text: str) -> InputVerdict:
        clean = normalise(text)
        if len(clean) > self.max_chars:
            # Long inputs cost money and give an attacker room; reject before scoring.
            return InputVerdict(False, 1.0, ("too_long",), clean)
        reasons: list[str] = []
        score = 0.0
        for pattern, weight, label in _PATTERNS:
            if pattern.search(clean):
                reasons.append(label)
                score += weight
        score = min(score, 1.0)
        return InputVerdict(score < self.block_threshold, score, tuple(reasons), clean)
