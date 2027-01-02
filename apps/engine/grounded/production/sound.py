"""Original music and sound effects, made from arithmetic, then mixed under the voice."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

from .voice import RATE, write_wav

MOODS = {
    # bpm, chord roots as semitones from A2, minor?, drum level
    "steady": (96, (0, -4, 3, -2), False, 0.9),
    "warm": (84, (0, 5, -3, 2), False, 0.45),
    "focused": (108, (0, 0, -2, -4), True, 0.7),
    "playful": (112, (0, 7, 5, 7), False, 0.8),
}


def _env(n: int, attack: float, decay: float) -> np.ndarray:
    t = np.arange(n) / RATE
    return np.minimum(1, t / max(attack, 1e-4)) * np.exp(-t / decay)


def _add(buf: np.ndarray, at: float, s: np.ndarray, pan: float = 0.0) -> None:
    i = int(at * RATE)
    n = min(len(s), len(buf) - i)
    if i >= 0 and n > 0:
        buf[i:i + n, 0] += s[:n] * (1 - max(0, pan))
        buf[i:i + n, 1] += s[:n] * (1 + min(0, pan))


def _tone(freq: float, n: int, shape: tuple[float, ...]) -> np.ndarray:
    t = np.arange(n) / RATE
    return sum(a * np.sin(2 * np.pi * freq * (k + 1) * t) for k, a in enumerate(shape))


def music(duration: float, mood: str, seed: int = 7) -> np.ndarray:
    bpm, roots, minor, drums = MOODS.get(mood, MOODS["steady"])
    rng = np.random.default_rng(seed)
    beat = 60 / bpm
    buf = np.zeros((int(round(duration * RATE)), 2), dtype=np.float32)
    third = 3 if minor else 4
    bars = int(duration / (beat * 4)) + 1
    for bar in range(bars):
        t0 = bar * 4 * beat
        root = 110 * 2 ** (roots[bar % 4] / 12)
        chord = [root * 2 ** (s / 12) for s in (0, third, 7, 12)]
        n = int(4 * beat * RATE * 1.05)
        pad = sum(_tone(f * (1 + d), n, (1, .35, .12)) for f in chord for d in (-.002, .002))
        t = np.arange(n) / RATE
        pad *= np.minimum(1, t / 0.5) * np.minimum(1, np.maximum(0, (4 * beat * 1.05 - t)) / 0.4)
        _add(buf, t0, (pad * 0.018).astype(np.float32))
        for b in range(4):
            at = t0 + b * beat
            n = int(beat * 0.9 * RATE)
            if b in (0, 2) or (b == 3 and bar % 2):
                _add(buf, at, (_tone(root / 2, n, (1, .5, .2)) * _env(n, .006, .28) * 0.17).astype(np.float32))
            if bar >= 1 and drums > 0:
                n = int(0.22 * RATE)
                t = np.arange(n) / RATE
                if b in (0, 2):
                    _add(buf, at, (np.sin(2 * np.pi * (46 * t + 9 * (1 - np.exp(-t * 32)))) * np.exp(-t * 17) * 0.42 * drums).astype(np.float32))
                else:
                    noise = np.diff(rng.standard_normal(n + 1)) * np.exp(-t * 26)
                    _add(buf, at, (noise * 0.055 * drums).astype(np.float32))
                for h in (0, .5):
                    n2 = int(.05 * RATE)
                    hat = np.diff(rng.standard_normal(n2 + 1)) * np.exp(-np.arange(n2) / RATE * 95)
                    _add(buf, at + h * beat, (hat * 0.022 * drums).astype(np.float32), 0.35)
        pattern = (0, 2, 1, 3, 2, 1, 3, 2)
        for k, idx in enumerate(pattern):
            if rng.random() < 0.82:
                n = int(.5 * RATE)
                s = _tone(chord[idx] * 2, n, (1, .22, .3, .05)) * _env(n, .003, .16) * 0.05
                _add(buf, t0 + k * beat / 2, s.astype(np.float32), 0.4 if k % 2 else -0.4)
    n = len(buf)
    fade = np.minimum(1, np.minimum(np.arange(n) / (0.15 * RATE), np.arange(n, 0, -1) / (0.9 * RATE)))
    return buf * fade[:, None].astype(np.float32)


def effect(kind: str, seed: int = 3) -> np.ndarray:
    rng = np.random.default_rng(seed)
    if kind == "sweep":
        n = int(.34 * RATE)
        x = np.arange(n) / n
        noise = np.convolve(rng.standard_normal(n), np.ones(9) / 9, "same")
        return (noise * np.sin(np.pi * x) ** 2 * 0.20).astype(np.float32)
    if kind == "land":
        n = int(.5 * RATE)
        t = np.arange(n) / RATE
        return ((np.sin(2 * np.pi * (52 * t + 6 * (1 - np.exp(-t * 20)))) * np.exp(-t * 9)) * 0.45).astype(np.float32)
    if kind in ("thud", "knock"):  # something heavy, or something wooden, touching down
        heavy = kind == "thud"
        n = int((.42 if heavy else .2) * RATE)
        t = np.arange(n) / RATE
        low = np.sin(2 * np.pi * ((58 if heavy else 180) * t + 5 * (1 - np.exp(-t * 30)))) * np.exp(-t * (11 if heavy else 32))
        crack = np.convolve(rng.standard_normal(n), np.ones(5) / 5, "same") * np.exp(-t * (38 if heavy else 70))
        return ((low * 0.62 + crack * 0.30) * (0.8 if heavy else 0.55)).astype(np.float32)
    if kind == "tap":
        n = int(.06 * RATE)
        t = np.arange(n) / RATE
        return (np.sin(2 * np.pi * 1250 * t) * np.exp(-t * 90) * 0.16).astype(np.float32)
    raise ValueError(f"unknown effect {kind}")


def clip(path: str, start: float, speed: float, duration: float) -> np.ndarray:
    """The sound of one piece of footage, trimmed and sped up with its picture, with soft ends."""
    steps, left = [], speed
    while left < 0.5:
        steps.append(0.5)
        left /= 0.5
    while left > 2:
        steps.append(2.0)
        left /= 2
    tempo = ",".join(f"atempo={x:.5f}" for x in [*steps, left])
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe", "-ss", f"{start:.3f}", "-i", path, "-vn", "-af", tempo,
                          "-t", f"{duration:.3f}", "-ac", "2", "-ar", str(RATE), "-f", "f32le", "-"], capture_output=True, check=True, timeout=120).stdout
    data = np.frombuffer(raw, np.float32).reshape(-1, 2).copy()
    edge = min(len(data) // 2, int(.02 * RATE))
    if edge:
        ramp = np.linspace(0, 1, edge, dtype=np.float32)[:, None]
        data[:edge] *= ramp
        data[-edge:] *= ramp[::-1]
    return data


def mix(duration: float, voices: list[tuple[float, np.ndarray]], cues: list[tuple[float, str]], mood: str | None,
        music_db: float, seed: int, dest: Path, clips: list[tuple[float, np.ndarray, float]] | None = None) -> dict[str, Any]:
    """Voice on top, music ducked by a follower on the voice, then two-pass loudness to -14 LUFS."""
    n = int(round(duration * RATE))
    vox = np.zeros((n, 2), dtype=np.float32)
    for at, data in voices:
        peak = float(np.sqrt(np.mean(data ** 2))) or 1
        _add(vox, at, data * (0.11 / peak))
    bed = np.zeros_like(vox)
    if mood:
        bed += music(duration, mood, seed) * 10 ** (music_db / 20)
    for at, kind in cues:
        _add(bed, at, effect(kind))
    for at, data, gain in clips or []:
        i = int(round(at * RATE))
        m = min(len(data), n - i)
        bed[i:i + m] += data[:m] * gain
    win = int(.02 * RATE)
    env = np.abs(vox[:, 0])
    env = np.repeat(np.maximum.reduceat(env, np.arange(0, n, win)), win)[:n]
    active = np.convolve((env > 0.01).astype(np.float32), np.ones(int(.22 * RATE), np.float32) / int(.22 * RATE), "same") \
        if n < RATE else _smooth(env > 0.01, int(.22 * RATE))
    out = vox + bed * (1 - 0.68 * np.clip(active * 1.4, 0, 1))[:, None]
    peak = float(np.abs(out).max()) or 1
    raw = dest.with_suffix(".raw.wav")
    write_wav(raw, out / max(1.0, peak * 1.05))
    first = loudness(raw, target=-14)
    chain = (f"loudnorm=I=-14:TP=-1.5:LRA=11:linear=true:measured_I={first['input_i']}:measured_TP={first['input_tp']}:"
             f"measured_LRA={first['input_lra']}:measured_thresh={first['input_thresh']}:offset={first['target_offset']},"
             f"aresample=192000,alimiter=limit=0.8:level=false,aresample={RATE}")
    subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-i", str(raw), "-af", chain, "-c:a", "pcm_s16le", str(dest)],
                   check=True, timeout=120)
    raw.unlink(missing_ok=True)
    return {"target_lufs": -14, "voice_takes": len(voices), "music": mood, "effects": len(cues)}


def _smooth(mask: np.ndarray, width: int) -> np.ndarray:
    total = np.cumsum(np.concatenate([[0.0], mask.astype(np.float64)]))
    n = len(mask)
    lo = np.maximum(0, np.arange(n) - width // 2)
    hi = np.minimum(n, np.arange(n) + width // 2)
    return ((total[hi] - total[lo]) / np.maximum(1, hi - lo)).astype(np.float32)


def loudness(path: Path, target: float = -14) -> dict[str, str]:
    err = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(path), "-map", "0:a:0", "-af",
                          f"loudnorm=I={target}:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120).stderr
    found = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", err)
    if not found:
        raise RuntimeError("loudness could not be measured")
    return json.loads(found[-1])
