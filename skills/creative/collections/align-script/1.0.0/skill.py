"""Match script to recording: heard words lend their times to the written words."""
from __future__ import annotations

import difflib
import re

from pydantic import Field
from skills.creative.common import Strict, Word


class Input(Strict):
    script: str = Field(min_length=1, max_length=20000)
    heard: list[Word] = Field(min_length=1, max_length=10000)


class Timed(Strict):
    word: str
    start: float
    end: float
    timing: str


class Output(Strict):
    words: list[Timed]
    match: float
    not_said: list[str]
    extra: list[str]
    usable: bool


def plain(w: str) -> str:
    return re.sub(r"[^\w]", "", w.lower())


def run(inp: Input, ctx) -> dict:
    script, heard = inp.script.split(), inp.heard
    if any(b.start < a.start for a, b in zip(heard, heard[1:])) or any(w.end < w.start for w in heard):
        raise ValueError("The heard words are not in time order.")
    times: list[tuple[float, float, str] | None] = [None] * len(script)
    missing, extra, hits = [], [], 0
    sm = difflib.SequenceMatcher(None, [plain(w) for w in script], [plain(w.word) for w in heard], autojunk=False)
    for op, a, b, c, d in sm.get_opcodes():
        if op == "equal":
            hits += b - a
            for i, j in zip(range(a, b), range(c, d)):
                times[i] = (heard[j].start, heard[j].end, "heard")
        elif op == "replace":  # a different spelling of the same moment: share the time out by word length
            span, size = (heard[c].start, heard[d - 1].end), [len(plain(w)) + 1 for w in script[a:b]]
            at = span[0]
            for i, n in zip(range(a, b), size):
                step = (span[1] - span[0]) * n / sum(size)
                times[i] = (at, at + step, "shared")
                at += step
        elif op == "delete":
            missing += script[a:b]
        else:
            extra += [w.word for w in heard[c:d]]
    words = [{"word": w, "start": round(t[0], 3), "end": round(t[1], 3), "timing": t[2]} for w, t in zip(script, times) if t]
    match = round(hits / len(script), 2)
    return {"words": words, "match": match, "not_said": missing, "extra": extra, "usable": match >= 0.7 and not missing}
