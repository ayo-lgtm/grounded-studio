"""Steady and clean: two FFmpeg passes into a new file. The source is only read."""
from __future__ import annotations

from pydantic import Field
from skills.creative.common import Strict


class Input(Strict):
    asset: str = Field(pattern=r"^ast_[a-z0-9]{1,40}$")
    steady: bool = True
    even_light: bool = True
    reduce_hiss: bool = True


class Output(Strict):
    file: str
    did: list[str]
    skipped: list[str]
    source_sha256: str
    rights: str
    rights_note: str


def run(inp: Input, ctx) -> dict:
    a = ctx.media(inp.asset)
    if a["probe"]["duration"] > 600:
        raise ValueError("Trim the clip to 10 minutes or less first.")
    did, skipped, chain = [], [], []
    tag = a["sha256"][:16]
    shake = f"shake-{tag}.trf"
    try:
        if inp.steady:
            try:
                ctx.ffmpeg(inp.asset, "-an", "-vf", f"vidstabdetect=shakiness=5:accuracy=12:result={shake}", "-f", "null", timeout=600)
                chain.append(f"vidstabtransform=input={shake}:smoothing=15:optzoom=1,unsharp=5:5:0.5")
                did.append("Reduced the shake")
            except ValueError:
                skipped.append("This FFmpeg cannot steady footage")
        if inp.even_light:
            chain.append("normalize=smoothing=60:independence=0:strength=0.5")
            did.append("Evened out the brightness without shifting colours")
        sound = ["-an"]
        if a["probe"].get("audio"):
            sound = ["-c:a", "aac", "-b:a", "192k"]
            if inp.reduce_hiss:
                sound = ["-af", "highpass=f=70,afftdn=nr=10:nt=w", *sound]
                did.append("Lowered the hiss")
        elif inp.reduce_hiss:
            skipped.append("The clip has no sound")
        if not did:
            raise ValueError("Nothing to do. Choose at least one repair.")
        chain.append("scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p")
        out = f"repaired-{tag}.mp4"
        ctx.ffmpeg(inp.asset, "-map_metadata", "-1", "-vf", ",".join(chain), *sound, "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-movflags", "+faststart", out=out, timeout=1200)
    finally:
        ctx.drop(shake)
    return {"file": ctx.adopt(out), "did": did, "skipped": skipped, "source_sha256": a["sha256"], "rights": a["rights"], "rights_note": a["rights_note"]}
