"""Kokoro narration on this computer: words to sounds, sounds to speech, and when each word starts.

Needs the files listed in docs/guides/natural-voices.md. Nothing is downloaded from here and nothing leaves.
"""
from __future__ import annotations

import json
import os
import re
import wave
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path
from typing import Any

import numpy as np

RATE, FRAME = 24000, 600  # the model speaks at 24 kHz and counts sounds in steps of 600 samples
MODEL = "model_full.onnx"
#: Names used here that no word list has, in the model's sound alphabet.
NAMES = {"lexura": "lɛksˈʊɹə", "ura": "ˈʊɹə", "tola": "tˈOlə"}
LABELS = {"af_heart": "Heart, American woman", "am_michael": "Michael, American man", "bf_emma": "Emma, British woman"}
ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
        "eighteen nineteen").split()
TENS = "zero ten twenty thirty forty fifty sixty seventy eighty ninety".split()
VOWELS = "AIOWYaeiouæɑɐɒɔəɚɛɜɪʊʌᵻ"
TOKEN = re.compile(r"\$?\d[\d,]*(?:\.\d+)?%?|[A-Za-z]+(?:['’][A-Za-z]+)*|[.,!?;:…—]")


class CannotSay(ValueError):
    pass


def home() -> Path:
    own = (os.environ.get("KOKORO_DIR") or "").strip()
    return Path(own) if own else Path(__file__).resolve().parents[4] / "data" / "models" / "kokoro-dd4401a"


def word_lists() -> Path:
    """The lists may sit with the model or in their own folder beside it."""
    return home() if (home() / "us_gold.json").is_file() else home().parent / "misaki-fba1236"


def voices() -> list[dict[str, str]]:
    """Voices that can speak now. Empty unless the model, the word lists and the speech runtime are all here."""
    at = home()
    if not ((at / MODEL).is_file() and (at / "tokenizer.json").is_file() and _runtime()):
        return []
    found = []
    for name in sorted((p.stem for p in (at / "voices").glob("*.bin")), key=lambda n: (n not in LABELS, n)):
        if (word_lists() / f"{_accent(name)}_gold.json").is_file():
            found.append({"id": f"kokoro:{name}", "label": LABELS.get(name, name), "engine": "kokoro",
                          "lang": "en-GB" if name[0] == "b" else "en-US", "timing": "exact",
                          "rights": "Kokoro-82M, Apache-2.0. Synthetic voice"})
    return found


def _runtime() -> bool:
    return find_spec("onnxruntime") is not None


def _accent(voice: str) -> str:
    return "gb" if voice.startswith("b") else "us"


@lru_cache(maxsize=2)
def _lexicon(at: Path, accent: str) -> dict[str, Any]:
    words: dict[str, Any] = {}
    for grade in ("silver", "gold"):  # gold was checked by hand, so it wins
        if (at / f"{accent}_{grade}.json").is_file():
            words.update(json.loads((at / f"{accent}_{grade}.json").read_text(encoding="utf-8")))
    return words


@lru_cache(maxsize=1)
def _session(path: Path) -> Any:
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.enable_cpu_mem_arena = options.enable_mem_pattern = False  # slower to grow, but works on a nearly full computer
    options.intra_op_num_threads = 2
    return onnxruntime.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


def _under_thousand(n: int) -> list[str]:
    out = [ONES[n // 100], "hundred"] if n >= 100 else []
    n %= 100
    if n >= 20:
        return out + [TENS[n // 10]] + ([ONES[n % 10]] if n % 10 else [])
    return out + ([ONES[n]] if n or not out else [])


def number_words(text: str) -> list[str]:
    money, percent = text.startswith("$"), text.endswith("%")
    whole, _, part = text.strip("$%").replace(",", "").partition(".")
    n, out = int(whole), []
    if n >= 10**9:
        out = [ONES[int(c)] for c in whole]
    elif not money and not part and "," not in text and 1100 <= n < 2100 and not 2000 <= n < 2010:  # a year
        low = n % 100
        out = _under_thousand(n // 100) + (["hundred"] if not low else ["oh", ONES[low]] if low < 10 else _under_thousand(low))
    else:
        for size, word in ((10**6, "million"), (1000, "thousand")):
            if n >= size:
                out += _under_thousand(n // size) + [word]
                n %= size
        out += _under_thousand(n) if n or not out else []
    if money:
        out.append("dollar" if int(whole) == 1 and not part else "dollars")
        if part and int(part):
            out += _under_thousand(int(part[:2].ljust(2, "0"))) + ["cents"]
    elif part:
        out += ["point", *(ONES[int(c)] for c in part)]
    return out + (["percent"] if percent else [])


def _look(words: dict[str, Any], word: str) -> str | None:
    for form in (word, word.lower(), word.capitalize()):
        hit = words.get(form)
        if isinstance(hit, dict):
            hit = hit.get("DEFAULT")
        if hit:
            return str(hit)
    return None


def _ending(stem: str, tail: str) -> str:
    last = stem[-1]
    if tail == "s":
        return stem + ("ᵻz" if last in "szʃʒʧʤ" else "s" if last in "ptkfθ" else "z")
    if tail == "d":
        return stem + ("ᵻd" if last in "td" else "t" if last in "pkfθsʃʧ" else "d")
    return stem + "ɪŋ"


def _stems(word: str) -> list[tuple[str, str]]:
    low, out = word.lower(), []
    for suffix, tail in (("'s", "s"), ("es", "s"), ("s", "s"), ("ed", "d"), ("d", "d"), ("ing", "g")):
        if low.endswith(suffix) and len(low) - len(suffix) > 1:
            stem = low[:-len(suffix)]
            out.append((stem, tail))
            if tail == "g":
                out.append((stem + "e", tail))
            if tail in "dg" and len(stem) > 3 and stem[-1] == stem[-2]:
                out.append((stem[:-1], tail))
            if suffix in ("es", "ed") and stem.endswith("i"):
                out.append((stem[:-1] + "y", tail))
    return out


def say_word(words: dict[str, Any], word: str) -> str:
    """One word in the model's own sound alphabet, or CannotSay."""
    word = word.replace("’", "'")
    found = NAMES.get(word.lower()) or _look(words, word)
    if found:
        return found
    for stem, tail in _stems(word):
        found = _look(words, stem)
        if found:
            return _ending(found, tail)
    if word.isupper() and len(word) <= 5:
        letters = [_look(words, c) for c in word]
        if all(letters):
            return "".join(str(x).replace("ˈ", "ˌ") for x in letters[:-1]) + str(letters[-1])
    # a made-up name from two real words, such as PopMiles: the capital shows where it joins, or the longest first word
    joins = [m.start() for m in re.finditer(r"(?<=[a-z])(?=[A-Z])", word)] or range(len(word) - 3, 2, -1)
    for i in joins:
        left, right = _look(words, word[:i]), _look(words, word[i:])
        if not right:
            right = next((_ending(x, t) for s, t in _stems(word[i:]) if (x := _look(words, s))), None)
        if left and right:
            return left + right.replace("ˈ", "ˌ")
    raise CannotSay(f"The voice does not know how to say “{word}”. Add it to the pronunciation list, spelled the way it "
                    "sounds in ordinary words, or choose another voice.")


def sounds(words: dict[str, Any], text: str) -> list[tuple[str, int]]:
    """Each piece of speech or punctuation with its place in the text."""
    parts: list[tuple[str, int]] = []
    found = list(TOKEN.finditer(text.replace("’", "'")))
    for m in found:
        t = m.group()
        if t in ".,!?;:…—":
            parts.append((t, -1))
        elif t[0] == "$" or t[0].isdigit():
            parts.append((" ".join(say_word(words, w) for w in number_words(t)), m.start()))
        else:
            parts.append((say_word(words, t), m.start()))
    for i, m in enumerate(found):
        small = m.group().lower()
        last = i + 1 == len(found) or found[i + 1].group() in ".,!?;:…—"
        if small == "a" and not last and (m.group() == "a" or not found[i + 1].group().isupper()):
            parts[i] = ("ɐ", m.start())  # the word, not the letter
        strong = words.get(small) if last else None
        if isinstance(strong, dict) and (strong.get("None") or strong.get("DT")):  # "the day you actually have."
            parts[i] = (strong.get("None") or strong["DT"], m.start())
        if small in ("the", "to"):
            after = parts[i + 1] if i + 1 < len(parts) else ("", -1)
            vowel = after[0].lstrip("ˈˌ")[:1] in VOWELS and after[1] >= 0 and bool(after[0])
            parts[i] = (("ði" if vowel else "ðə") if small == "the" else "tˈu" if last else "tʊ" if vowel else "tə", m.start())
    return [(s.replace("T", "ɾ").replace("ʔ", "t"), at) for s, at in parts]


def _chunks(parts: list[tuple[str, int]], limit: int = 420) -> list[list[tuple[str, int]]]:
    """Whole sentences, joined until the model's limit, so the tune carries across a line."""
    sentences: list[list[tuple[str, int]]] = [[]]
    size = 0
    for part in parts:
        if size + len(part[0]) + 1 > limit or (size > limit / 2 and sentences[-1] and sentences[-1][-1][0] in ".!?"):
            sentences.append([])
            size = 0
        sentences[-1].append(part)
        size += len(part[0]) + 1
    return [s for s in sentences if any(at >= 0 for _, at in s)]


def speak(text: str, voice: str, rate: int, wav: Path) -> list[dict[str, float]]:
    """Write the line to ``wav`` and return when each word starts."""
    try:
        return _speak(text, voice, rate, wav)
    except Exception as exc:
        # onnxruntime has no error type of its own for this, only the message
        if isinstance(exc, MemoryError) or "allocate memory" in str(exc) or "bad allocation" in str(exc):
            raise CannotSay("This computer ran out of memory while recording the voice. Close other apps and try again.") from None
        raise


def _speak(text: str, voice: str, rate: int, wav: Path) -> list[dict[str, float]]:
    at = home()
    vocab = json.loads((at / "tokenizer.json").read_text(encoding="utf-8"))["model"]["vocab"]
    styles = np.fromfile(at / "voices" / f"{voice}.bin", dtype=np.float32).reshape(-1, 1, 256)
    session, audio, marks, before = _session(at / MODEL), [], [], 0
    for chunk in _chunks(sounds(_lexicon(word_lists(), _accent(voice)), text)):
        ids, starts = [], []
        for sound, pos in chunk:
            if ids and pos >= 0:
                ids.append(vocab[" "])
            if pos >= 0:
                starts.append((len(ids) + 1, pos))  # one silent step comes first
            ids += [vocab[c] for c in sound if c in vocab]
        made, steps = session.run(None, {"input_ids": np.array([[0, *ids, 0]], dtype=np.int64),
                                         "style": styles[min(len(ids), len(styles) - 1)],
                                         "speed": np.array([1 + 0.07 * rate], dtype=np.float32)})
        made = np.asarray(made[0], dtype=np.float32)
        if not len(made) or not np.isfinite(made).all():
            raise CannotSay("The voice produced broken sound for this line. Try rewording it.")
        passed = np.concatenate([[0], np.cumsum(np.maximum(1, np.round(np.asarray(steps[0], dtype=np.float32))))])
        scale = len(made) / (passed[-1] * FRAME)
        marks += [{"at": float((before + passed[i] * FRAME * scale) / RATE), "pos": pos, "len": 1} for i, pos in starts]
        audio.append(made)
        before += len(made)
    if not audio:
        raise CannotSay("There are no words to say in this line.")
    with wave.open(str(wav), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes((np.clip(np.concatenate(audio), -1, 1) * 32767).astype("<i2").tobytes())
    return marks
