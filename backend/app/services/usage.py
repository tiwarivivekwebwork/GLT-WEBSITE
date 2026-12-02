"""Per-job AI usage: how many tokens a translation really used, and how hard the content was.

`track()` opens a scope around one translation job. Everything that talks to the AI inside it (gemini.py) adds its token counts
here, and translate.py reads the job's complexity from it to choose a lean or a thorough prompt. No scope open = nothing is
recorded and the default "standard" behaviour applies, so the rest of the app (and the tests) work unchanged.
"""
import contextvars
import math
from contextlib import contextmanager
from dataclasses import dataclass

DEFAULT_COMPLEXITY = "standard"
# Extra "thinking" tokens the model may spend per request (Gemini 2.5). Simple text gets none: that is the saving.
THINKING_BUDGET = {"simple": 0, "standard": 0, "complex": 1024}


@dataclass
class Usage:
    complexity: str = DEFAULT_COMPLEXITY
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0
    estimated_calls: int = 0  # calls where the AI did not report usage and we estimated it from the text length
    segments: int = 0         # distinct text segments in the document
    cached_segments: int = 0  # …of which came from the cache (no AI tokens spent on them)

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def as_dict(self) -> dict:
        return {"input_tokens": self.input_tokens, "output_tokens": self.output_tokens, "total_tokens": self.total_tokens,
                "calls": self.calls, "estimated": self.estimated_calls > 0, "estimated_calls": self.estimated_calls,
                "basis": "none" if not self.calls else "actual" if not self.estimated_calls else "estimated" if self.estimated_calls == self.calls else "mixed",
                "segments": self.segments, "cached_segments": self.cached_segments}


_current: contextvars.ContextVar[Usage | None] = contextvars.ContextVar("glt_usage", default=None)


@contextmanager
def track(complexity: str = DEFAULT_COMPLEXITY):
    usage = Usage(complexity=complexity if complexity in THINKING_BUDGET else DEFAULT_COMPLEXITY)
    token = _current.set(usage)
    try:
        yield usage
    finally:
        _current.reset(token)


def current() -> Usage | None:
    return _current.get()


def complexity() -> str:
    u = _current.get()
    return u.complexity if u else DEFAULT_COMPLEXITY


def thinking_budget() -> int:
    return THINKING_BUDGET[complexity()]


def estimate_tokens(text: str) -> int:
    """Rough token count (about 4 characters per token for Latin text, about 1.5 for CJK / Indic scripts)."""
    if not text:
        return 0
    wide = sum(1 for c in text if ord(c) > 0x2E7F)
    return math.ceil((len(text) - wide) / 4 + wide / 1.5)


def record(input_tokens: int, output_tokens: int, estimated: bool = False) -> None:
    u = _current.get()
    if u is None:
        return
    u.input_tokens += max(0, int(input_tokens or 0))
    u.output_tokens += max(0, int(output_tokens or 0))
    u.calls += 1
    u.estimated_calls += 1 if estimated else 0


def record_cache(segments: int, cached: int) -> None:
    u = _current.get()
    if u is not None:
        u.segments += segments
        u.cached_segments += cached
