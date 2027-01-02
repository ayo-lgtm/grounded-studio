"""Narration from voices on this computer, with word times for captions.

There is no placeholder tone. If no voice is available the caller gets a clear
error and can choose captions only, or record a take.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any

import numpy as np

from .. import local_voice
from . import kokoro

RATE = 48000
VOICE_VERSION = "3"


class VoiceUnavailable(RuntimeError):
    pass


_sapi_cache: list[str] | None = None


def _sapi_voices() -> list[str]:
    global _sapi_cache
    if _sapi_cache is None:
        _sapi_cache = []
        if sys.platform == "win32":
            script = ("Add-Type -AssemblyName System.Speech;"
                      "(New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices()|"
                      "Where-Object{$_.Enabled}|ForEach-Object{$_.VoiceInfo.Name+'|'+$_.VoiceInfo.Culture}")
            try:
                out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                                     capture_output=True, text=True, timeout=30).stdout
                _sapi_cache = [x.strip() for x in out.splitlines() if "|" in x]
            except (OSError, subprocess.TimeoutExpired):
                _sapi_cache = []
    return _sapi_cache


def available() -> list[dict[str, str]]:
    """Voices that can speak right now, best first, with what is known about their licence."""
    found: list[dict[str, str]] = kokoro.voices()
    if all(local_voice.piper_paths()):
        found.append({"id": "piper", "label": "Piper", "engine": "piper", "lang": "en", "timing": "estimated",
                      "rights": "Check the licence of the staged Piper voice"})
    names = sorted(_sapi_voices(), key=lambda s: "Zira" not in s)
    for item in names:
        name, lang = item.split("|")
        found.append({"id": f"sapi:{name}", "label": name.replace(" Desktop", ""), "engine": "sapi", "lang": lang,
                      "timing": "exact",
                      "rights": "Windows built-in voice. Confirm Microsoft's terms before using it in a paid ad"})
    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    if espeak:
        found.append({"id": "espeak", "label": "eSpeak NG", "engine": "espeak", "lang": "en", "timing": "estimated",
                      "rights": "eSpeak NG, GPL-3.0 program. Generated speech is yours"})
    return found


def resolve(voice_id: str | None) -> dict[str, str]:
    voices = available()
    if not voices:
        raise VoiceUnavailable("No voice is installed on this computer. Turn narration off, or install a local voice.")
    if not voice_id or voice_id == "auto":
        return voices[0]
    for v in voices:
        if v["id"] == voice_id:
            return v
    raise VoiceUnavailable(f"The voice {voice_id} is not installed on this computer.")


def spoken_form(text: str, pronounce: dict[str, str]) -> tuple[str, list[tuple[int, int]]]:
    """Apply the pronunciation list. Returns the spoken text and each display word's span in it."""
    table = {k.lower(): v for k, v in pronounce.items()}
    out, spans = "", []
    for word in text.split():
        m = re.match(r"^(\W*)(.*?)(\W*)$", word, re.S)
        core = table.get(m.group(2).lower(), m.group(2)) if m else word
        said = f"{m.group(1)}{core}{m.group(3)}" if m else word
        if out:
            out += " "
        spans.append((len(out), len(out) + len(said)))
        out += said
    return out, spans


def key_for(text: str, voice_id: str, rate: int, pronounce: dict[str, str]) -> str:
    said, _ = spoken_form(text, pronounce)
    return hashlib.sha256(json.dumps([VOICE_VERSION, said, text, voice_id, rate]).encode()).hexdigest()[:32]


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        if w.getframerate() != RATE or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError("expected 48 kHz mono 16-bit audio")
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768


def write_wav(path: Path, data: np.ndarray) -> None:
    channels = 1 if data.ndim == 1 else data.shape[1]
    pcm = (np.clip(data, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())


def _trim(data: np.ndarray) -> tuple[np.ndarray, float]:
    """Cut leading and trailing silence. Returns the audio and how much came off the front."""
    loud = np.flatnonzero(np.abs(data) > 0.008)
    if not len(loud):
        raise VoiceUnavailable("The voice produced silence.")
    a = max(0, loud[0] - int(0.03 * RATE))
    b = min(len(data), loud[-1] + int(0.09 * RATE))
    return data[a:b], a / RATE


def _estimate(words: list[str], total: float) -> list[dict[str, Any]]:
    weights = [len(re.sub(r"\W", "", w)) + 1.6 + (3.0 if w[-1:] in ".?!" else 1.6 if w[-1:] in ",;:" else 0) for w in words]
    at, out = 0.0, []
    for w, k in zip(words, weights):
        d = total * k / sum(weights)
        out.append({"word": w, "start": round(at, 3), "end": round(at + d, 3)})
        at += d
    return out


def speak(lines: list[str], voice_id: str | None, rate: int, pronounce: dict[str, str], cache: Path) -> list[dict[str, Any]]:
    """Return a take for each line, reusing any take already on disk."""
    voice = resolve(voice_id)
    cache.mkdir(parents=True, exist_ok=True)
    jobs = []
    keys = [key_for(line, voice["id"], rate, pronounce) for line in lines]
    for line, key in dict(zip(lines, keys)).items():
        if not (cache / f"{key}.json").is_file():
            jobs.append((line, key))
    if jobs:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            _run(voice, rate, pronounce, jobs, Path(tmp), cache)
    made = {key for _, key in jobs}
    takes = []
    for key in keys:
        take = json.loads((cache / f"{key}.json").read_text(encoding="utf-8"))
        takes.append({**take, "key": key, "wav": str(cache / f"{key}.wav"), "reused": key not in made})
    return takes


def _run(voice: dict[str, str], rate: int, pronounce: dict[str, str], jobs: list[tuple[str, str]], tmp: Path, cache: Path) -> None:
    spoken = [spoken_form(line, pronounce) for line, _ in jobs]
    raws = [tmp / f"{i}.wav" for i in range(len(jobs))]
    if voice["engine"] == "sapi":
        job = {"voice": voice["id"][5:], "rate": rate, "lines": [
            {"text": s[0], "wav": str(r), "marks": str(r.with_suffix(".json"))} for s, r in zip(spoken, raws)]}
        (tmp / "job.json").write_text(json.dumps(job), encoding="utf-8")
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
             str(Path(__file__).with_name("sapi.ps1")), "-JobPath", str(tmp / "job.json")],
            capture_output=True, text=True, timeout=180)
        if proc.returncode:
            raise VoiceUnavailable("The Windows voice could not speak this script.")
    elif voice["engine"] == "kokoro":
        for (text, _), raw in zip(spoken, raws):
            try:
                marks = kokoro.speak(text, voice["id"].partition(":")[2], rate, raw)
            except kokoro.CannotSay as exc:
                raise VoiceUnavailable(str(exc)) from None
            raw.with_suffix(".json").write_text(json.dumps(marks), encoding="utf-8")
    elif voice["engine"] == "espeak":
        binary = shutil.which("espeak-ng") or shutil.which("espeak")
        for (text, _), raw in zip(spoken, raws):
            subprocess.run([binary, "-v", "en-us", "-s", str(165 + rate * 12), "-w", str(raw), "--stdin"],
                           input=text.encode(), check=True, timeout=60)
    else:
        for (text, _), raw in zip(spoken, raws):
            local_voice.synthesize(text, raw)
    for (line, key), (text, spans), raw in zip(jobs, spoken, raws):
        norm = raw.with_suffix(".48k.wav")
        subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-i", str(raw), "-af", "highpass=f=70", "-ar", str(RATE),
                        "-ac", "1", "-c:a", "pcm_s16le", str(norm)], check=True, timeout=60)
        data, cut = _trim(read_wav(norm))
        total = len(data) / RATE
        words = line.split()
        timing = "estimated"
        timed = _estimate(words, total)
        marks_file = raw.with_suffix(".json")
        if marks_file.is_file():
            marks = json.loads(marks_file.read_text(encoding="utf-8") or "[]")
            starts = []
            for a, b in spans:
                hit = [m["at"] for m in marks if a <= m["pos"] < b]
                starts.append(min(hit) - cut if hit else None)
            # times outside the recording, or out of order, are wrong: fall back and say they are estimates
            if starts and all(s is not None and -0.3 < s < total for s in starts) and starts == sorted(starts):
                timing = "exact"
                timed = []
                for i, w in enumerate(words):
                    st = max(0.0, starts[i])
                    en = starts[i + 1] if i + 1 < len(words) else total
                    timed.append({"word": w, "start": round(st, 3), "end": round(max(st + 0.04, en), 3)})
        write_wav(cache / f"{key}.wav", data)
        (cache / f"{key}.json").write_text(json.dumps({
            "text": line, "voice": voice["id"], "rate": rate, "duration": round(total, 3), "timing": timing, "words": timed,
        }), encoding="utf-8")
