"""Unified Audio, Local Speech (eSpeak NG / pluggable neural TTS), Procedural Foley & Subtitle Engine."""
from __future__ import annotations

import math
import random
import shutil
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any


SAMPLE_RATE = 48000


def _write_wav(path: Path, samples: list[float], sample_rate: int = SAMPLE_RATE) -> float:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        packed = bytearray()
        for s in samples:
            val = int(max(-1.0, min(1.0, s)) * 32767)
            packed.extend(struct.pack("<h", val))
        wf.writeframes(bytes(packed))
    return len(samples) / sample_rate


def probe_duration(path: Path) -> float:
    if not shutil.which("ffprobe"):
        if path.suffix.lower() == ".wav" and path.is_file():
            with wave.open(str(path), "rb") as wf:
                return wf.getnframes() / max(1, wf.getframerate())
        return 0.0
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        ],
        text=True,
        timeout=30,
    ).strip()
    return float(out) if out else 0.0


def active_tts_engine() -> str:
    """Return highest-quality locally staged TTS engine available offline."""
    try:
        import os
        from ..local_voice import piper_paths
        if (os.environ.get("KOKORO_VOICE") or "").strip():
            return "kokoro"
        binary, model = piper_paths()
        if binary is not None and model is not None:
            return "piper"
    except Exception:  # noqa: BLE001
        pass
    if shutil.which("espeak-ng") or shutil.which("espeak"):
        return "espeak-ng"
    return "fallback-tone"


def synthesize_narration(text: str, output_wav: Path, *, speed_wpm: int = 160, voice: str = "en-us") -> float:
    """Synthesize speech locally using staged Kokoro/Piper first, then eSpeak NG (zero cloud egress)."""
    clean = " ".join((text or "").strip().split())
    if not clean:
        return _write_wav(output_wav, [0.0] * int(SAMPLE_RATE * 0.25))
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    engine = active_tts_engine()
    if engine in ("kokoro", "piper"):
        try:
            from ..local_voice import synthesize as local_synth
            raw_wav = output_wav.with_suffix(".neural.wav")
            local_synth(clean, raw_wav)
            if shutil.which("ffmpeg"):
                subprocess.run(
                    ["ffmpeg", "-y", "-v", "error", "-i", str(raw_wav), "-ar", str(SAMPLE_RATE), "-ac", "1", str(output_wav)],
                    check=True,
                    timeout=60,
                )
                raw_wav.unlink(missing_ok=True)
            else:
                raw_wav.replace(output_wav)
            return probe_duration(output_wav)
        except Exception:  # noqa: BLE001
            pass
    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    if espeak:
        raw_wav = output_wav.with_suffix(".raw.wav")
        subprocess.run(
            [espeak, "-v", voice, "-s", str(max(100, min(260, speed_wpm))), "-w", str(raw_wav), clean],
            check=True,
            timeout=60,
        )
        if shutil.which("ffmpeg"):
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(raw_wav), "-ar", str(SAMPLE_RATE), "-ac", "1", str(output_wav)],
                check=True,
                timeout=60,
            )
            raw_wav.unlink(missing_ok=True)
        else:
            raw_wav.replace(output_wav)
        return probe_duration(output_wav)
    # Minimal fallback tone cadence if no TTS binary installed
    dur = max(1.0, len(clean.split()) * 0.35)
    n = int(SAMPLE_RATE * dur)
    samples = [0.08 * math.sin(2 * math.pi * 220 * i / SAMPLE_RATE) * (0.5 + 0.5 * math.sin(2 * math.pi * 3 * i / SAMPLE_RATE)) for i in range(n)]
    return _write_wav(output_wav, samples)


def synthesize_sfx_bed(
    duration_sec: float,
    output_wav: Path,
    *,
    cues: list[dict[str, Any]] | None = None,
    mood: str = "cinematic",
    seed: int = 42,
) -> float:
    """Generate procedural Foley SFX (whoosh, impact, footsteps, spark) + ambient/musical bed."""
    rng = random.Random(seed)
    total = max(1, int(SAMPLE_RATE * duration_sec))
    buf = [0.0] * total

    # Subtle ambient harmonic pad
    base_freq = {"action": 55.0, "cinematic": 65.41, "corporate": 110.0, "uplifting": 130.81}.get(mood, 65.41)
    for i in range(total):
        t = i / SAMPLE_RATE
        env = min(1.0, t / 0.4) * min(1.0, (duration_sec - t) / 0.5)
        pad = 0.06 * math.sin(2 * math.pi * base_freq * t)
        pad += 0.03 * math.sin(2 * math.pi * base_freq * 1.5 * t)
        if mood == "action":
            pulse = max(0.0, math.sin(2 * math.pi * 2.0 * t)) ** 6
            pad += 0.05 * pulse * math.sin(2 * math.pi * base_freq * 2 * t)
        elif mood in ("corporate", "uplifting"):
            pulse = max(0.0, math.sin(2 * math.pi * 1.5 * t)) ** 4
            pad += 0.03 * pulse * math.sin(2 * math.pi * base_freq * 2.5 * t)
        buf[i] = pad * max(0.0, env)

    for cue in cues or []:
        kind = cue.get("kind", "impact")
        at = float(cue.get("t", 0.0))
        start = max(0, min(total - 1, int(at * SAMPLE_RATE)))
        if kind == "impact":
            length = min(total - start, int(0.45 * SAMPLE_RATE))
            for k in range(length):
                dt = k / SAMPLE_RATE
                decay = math.exp(-dt * 9.0)
                boom = 0.55 * math.sin(2 * math.pi * (120 * math.exp(-dt * 5.0) + 35) * dt)
                crack = 0.25 * (rng.random() * 2 - 1) * math.exp(-dt * 30.0)
                buf[start + k] += (boom + crack) * decay
        elif kind == "whoosh":
            length = min(total - start, int(0.55 * SAMPLE_RATE))
            for k in range(length):
                dt = k / SAMPLE_RATE
                env = math.sin(math.pi * k / max(1, length)) ** 1.5
                noise = (rng.random() * 2 - 1)
                sweep = math.sin(2 * math.pi * (200 + 800 * (k / max(1, length))) * dt)
                buf[start + k] += 0.22 * env * (0.65 * noise + 0.35 * sweep)
        elif kind == "footstep":
            length = min(total - start, int(0.10 * SAMPLE_RATE))
            for k in range(length):
                dt = k / SAMPLE_RATE
                buf[start + k] += 0.18 * (rng.random() * 2 - 1) * math.exp(-dt * 45.0)
        elif kind == "stinger":
            length = min(total - start, int(0.8 * SAMPLE_RATE))
            for k in range(length):
                dt = k / SAMPLE_RATE
                env = math.exp(-dt * 3.5)
                chord = (
                    math.sin(2 * math.pi * 261.63 * dt)
                    + math.sin(2 * math.pi * 329.63 * dt)
                    + math.sin(2 * math.pi * 392.00 * dt)
                ) / 3.0
                buf[start + k] += 0.20 * env * chord

    return _write_wav(output_wav, buf)


def build_word_timings(text: str, total_duration_sec: float, *, start_offset: float = 0.0) -> list[dict[str, Any]]:
    words = [w for w in (text or "").strip().split() if w]
    if not words:
        return []
    weights = [max(1.0, len(w) * 0.8 + (2.0 if w.endswith((".", "!", "?")) else 0.0)) for w in words]
    wsum = sum(weights)
    cursor = start_offset
    out: list[dict[str, Any]] = []
    for word, wt in zip(words, weights):
        dur = total_duration_sec * (wt / wsum)
        out.append({"word": word, "start": round(cursor, 3), "end": round(cursor + dur, 3)})
        cursor += dur
    return out


def _srt_time(sec: float) -> str:
    ms = int(round(max(0.0, sec) * 1000))
    s, ms = divmod(ms, 1000)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def _vtt_time(sec: float) -> str:
    return _srt_time(sec).replace(",", ".")


def _ass_time(sec: float) -> str:
    cs = int(round(max(0.0, sec) * 100))
    s, cs = divmod(cs, 100)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02}:{s:02}.{cs:02}"


def write_subtitles(
    word_timings: list[dict[str, Any]],
    out_dir: Path,
    *,
    stem: str = "captions",
    words_per_cue: int = 5,
    width: int = 1280,
    height: int = 720,
) -> dict[str, Path]:
    """Write SRT, VTT, and ASS (safe-area word-highlighted) subtitle files."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cues: list[tuple[float, float, list[dict[str, Any]]]] = []
    for i in range(0, len(word_timings), words_per_cue):
        chunk = word_timings[i : i + words_per_cue]
        cues.append((chunk[0]["start"], chunk[-1]["end"], chunk))

    srt_lines = []
    vtt_lines = ["WEBVTT", ""]
    for idx, (st, en, chunk) in enumerate(cues, 1):
        line = " ".join(w["word"] for w in chunk)
        srt_lines.append(f"{idx}\n{_srt_time(st)} --> {_srt_time(en)}\n{line}\n")
        vtt_lines.append(f"{_vtt_time(st)} --> {_vtt_time(en)}\n{line}\n")

    margin_v = int(height * 0.08)
    font_size = max(22, int(height * 0.048))
    ass_lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,DejaVu Sans,{font_size},&H00FFFFFF,&H006CF0C2,&H00101218,&H80000000,1,0,0,0,100,100,0,0,1,3,1,2,40,40,{margin_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for st, en, chunk in cues:
        karaoke = " ".join(f"{{\\k{max(10, int((w['end'] - w['start']) * 100))}}}{w['word']}" for w in chunk)
        ass_lines.append(f"Dialogue: 0,{_ass_time(st)},{_ass_time(en)},Default,,0,0,0,,{karaoke}")

    srt_path = out_dir / f"{stem}.srt"
    vtt_path = out_dir / f"{stem}.vtt"
    ass_path = out_dir / f"{stem}.ass"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")
    vtt_path.write_text("\n".join(vtt_lines), encoding="utf-8")
    ass_path.write_text("\n".join(ass_lines) + "\n", encoding="utf-8")
    return {"srt": srt_path, "vtt": vtt_path, "ass": ass_path}


def mix_and_master(
    video_path: Path,
    output_mp4: Path,
    *,
    voice_wav: Path | None = None,
    sfx_wav: Path | None = None,
    subtitle_path: Path | None = None,
    duck_db: float = -10.0,
    target_lufs: float = -14.0,
) -> Path:
    """Mux video + ducked SFX bed + voiceover + optional burned-in subtitles at -14 LUFS."""
    duration = probe_duration(video_path)
    cmd = ["ffmpeg", "-y", "-nostdin", "-v", "error", "-i", str(video_path)]
    filters: list[str] = []
    idx = 1
    voice_idx = None
    sfx_idx = None
    if voice_wav and voice_wav.is_file():
        cmd.extend(["-i", str(voice_wav)])
        voice_idx = idx
        idx += 1
    if sfx_wav and sfx_wav.is_file():
        cmd.extend(["-i", str(sfx_wav)])
        sfx_idx = idx
        idx += 1

    if voice_idx is not None and sfx_idx is not None:
        gain = 10 ** (duck_db / 20.0)
        filters.append(f"[{sfx_idx}:a]volume={gain:.3f},apad=whole_dur={duration:.3f}[bed]")
        filters.append(f"[{voice_idx}:a]apad=whole_dur={duration:.3f}[vox]")
        filters.append(f"[bed][vox]amix=inputs=2:duration=first:dropout_transition=0,loudnorm=I={target_lufs}:TP=-1.5:LRA=11[aout]")
    elif voice_idx is not None:
        filters.append(f"[{voice_idx}:a]apad=whole_dur={duration:.3f},loudnorm=I={target_lufs}:TP=-1.5:LRA=11[aout]")
    elif sfx_idx is not None:
        filters.append(f"[{sfx_idx}:a]apad=whole_dur={duration:.3f},loudnorm=I={target_lufs}:TP=-1.5:LRA=11[aout]")

    if subtitle_path and subtitle_path.is_file():
        escaped = str(subtitle_path.resolve()).replace("\\", "/").replace(":", "\\:")
        if subtitle_path.suffix.lower() == ".ass":
            filters.append(f"[0:v]ass='{escaped}'[vout]")
        else:
            filters.append(f"[0:v]subtitles='{escaped}':force_style='FontSize=20,Outline=2,MarginV=36'[vout]")
        vmap = "[vout]"
        vcodec = ["-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    else:
        vmap = "0:v"
        vcodec = ["-c:v", "copy", "-movflags", "+faststart"]

    if filters:
        cmd.extend(["-filter_complex", ";".join(filters)])
    cmd.extend(["-map", vmap])
    if voice_idx is not None or sfx_idx is not None:
        cmd.extend(["-map", "[aout]", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"])
    else:
        cmd.append("-an")
    cmd.extend([*vcodec, "-t", f"{duration:.3f}", str(output_mp4)])
    subprocess.run(cmd, check=True, timeout=300)
    return output_mp4


def transcode_webm_preview(mp4_path: Path, webm_path: Path) -> Path:
    """Transcode master MP4 into VP8/Opus WebM so open-source Chromium plays inline reliably."""
    webm_path.parent.mkdir(parents=True, exist_ok=True)
    has_audio = False
    if shutil.which("ffprobe"):
        out = subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-select_streams", "a",
                "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(mp4_path),
            ],
            text=True,
            timeout=20,
        ).strip()
        has_audio = "audio" in out
    cmd = [
        "ffmpeg", "-y", "-nostdin", "-v", "error", "-i", str(mp4_path),
        "-c:v", "libvpx", "-b:v", "1M", "-deadline", "realtime", "-cpu-used", "6",
        "-pix_fmt", "yuv420p",
    ]
    if has_audio:
        cmd.extend(["-c:a", "libopus", "-b:a", "96k"])
    else:
        cmd.append("-an")
    cmd.append(str(webm_path))
    subprocess.run(cmd, check=True, timeout=300)
    return webm_path

