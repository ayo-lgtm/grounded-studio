"""Make one batch of clips, then exit. Runs inside the GPU worker container.

Makes a still of an invented character (or uses or redraws a supplied picture), then
animates it with Wan 2.2, or makes it speak a recorded line with InfiniteTalk. Each finished file is saved at once, so stopping early only loses the clip in
progress. Nothing here can reach the internet or AWS.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import wave
from pathlib import Path

URL = "http://127.0.0.1:8188"
FPS = 16  # the speed Wan 2.2 14B was made for
AVOID = ("static, still image, blurry, low quality, jpeg artifacts, subtitles, text, watermark, overexposed, "
         "extra fingers, fused fingers, deformed hands, deformed face, extra limbs, three legs, walking backwards")
MODES = {"fast": {"steps": 4, "cfg": 1.0}, "full": {"steps": 20, "cfg": 3.5}}
TALK_FPS, PIECE, OVERLAP = 25, 81, 9  # InfiniteTalk speaks in 81-frame pieces; each new piece starts from the last 9 frames
TALK_STEPS, MAX_TALK_SECONDS = 6, 20
PICK_MINUTES = 6  # how long a paid GPU may wait for a person to choose a still
SIZES = {(720, 1280), (1280, 720), (480, 832), (832, 480)}


def check_job(job: dict) -> dict:
    """Refuse a bad job in the first second, not after the GPU has warmed up."""
    still = job.get("still") or {}
    if bool(still.get("prompt")) == bool(still.get("file")):
        raise ValueError("still needs either a prompt or a file")
    if still.get("file") and not re.fullmatch(r"[\w-]{1,60}\.(png|jpg)", still["file"]):
        raise ValueError("still file must be a plain png or jpg name")
    seeds = still.get("seeds", [])
    if not isinstance(seeds, list) or len(seeds) > 6 or any(type(s) is not int or not 0 <= s < 2**63 for s in seeds) or (seeds and still.get("file")):
        raise ValueError("seeds must be up to 6 whole numbers, and only for a still made from a prompt")
    redraw = still.get("redraw", [])
    if not isinstance(redraw, list) or len(redraw) > 6 or (redraw and not still.get("file")):
        raise ValueError("redraw lists up to 6 new versions of a supplied picture")
    for version in redraw:
        # The detail model only knows the last part of the work, so it cannot start from more than 87% noise.
        if not isinstance(version.get("strength"), (int, float)) or not 0.1 <= version["strength"] <= 0.87 or not version.get("prompt"):
            raise ValueError("each redraw needs a prompt and a strength from 0.1 to 0.87")
    clips = job.get("clips")
    if not isinstance(clips, list) or not 1 <= len(clips) <= 12:
        raise ValueError("a job has 1 to 12 clips")
    names = set()
    for clip in clips:
        name = clip.get("name", "")
        if not re.fullmatch(r"[a-z0-9-]{1,40}", name) or name in names | {"still", "status"} or re.fullmatch(r"still-\d+", name):
            raise ValueError("each clip needs its own short name in lowercase letters, numbers and dashes")
        names.add(name)
        if clip.get("mode") not in {*MODES, "talk"} or (clip.get("width"), clip.get("height")) not in SIZES:
            raise ValueError(f"{name}: unsupported mode or size")
        if clip["mode"] == "talk":
            if not re.fullmatch(r"[\w-]{1,60}\.wav", clip.get("audio", "")):
                raise ValueError(f"{name}: a talking clip needs a plain wav name")
        elif type(clip.get("seconds")) is not int or not 1 <= clip["seconds"] <= 5:
            raise ValueError(f"{name}: seconds must be 1 to 5")
    for part in [still, *redraw, *clips]:
        if part.get("prompt") is not None and not 1 <= len(str(part["prompt"]).strip()) <= 3000:
            raise ValueError("a prompt must be 1 to 3000 characters")
        if type(part.get("seed", 0)) is not int or not 0 <= part.get("seed", 0) < 2**63:
            raise ValueError("a seed must be a whole number of zero or more")
    if any(not c.get("prompt") for c in clips):
        raise ValueError("every clip needs a prompt")
    return job


def graph(prompt: str, seed: int, width: int, height: int, *, mode: str, frames: int, name: str,
          image: str | None = None) -> dict:
    """ComfyUI's own Wan 2.2 14B recipe: one model for the rough motion, a second for the detail."""
    kind, steps, cfg = ("i2v" if image else "t2v"), MODES[mode]["steps"], MODES[mode]["cfg"]
    node = lambda cls, **inputs: {"class_type": cls, "inputs": inputs}
    g = {"clip": node("CLIPLoader", clip_name="umt5_xxl_fp8_e4m3fn_scaled.safetensors", type="wan", device="default"),
         "vae": node("VAELoader", vae_name="wan_2.1_vae.safetensors"),
         "yes": node("CLIPTextEncode", text=prompt, clip=["clip", 0]),
         "no": node("CLIPTextEncode", text=AVOID, clip=["clip", 0])}
    for noise in ("high", "low"):
        g[noise] = node("UNETLoader", unet_name=f"wan2.2_{kind}_{noise}_noise_14B_fp8_scaled.safetensors", weight_dtype="default")
        source = noise
        if mode == "fast":
            if kind != "i2v":
                raise ValueError("fast mode is only set up for animating a picture")
            source = noise + "_fast"
            g[source] = node("LoraLoaderModelOnly", model=[noise, 0], strength_model=1.0,
                             lora_name=f"wan2.2_i2v_lightx2v_4steps_lora_v1_{noise}_noise.safetensors")
        g[noise + "_model"] = node("ModelSamplingSD3", model=[source, 0], shift=5.0)
    if image:
        g["picture"] = node("LoadImage", image=image)
        g["start"] = node("WanImageToVideo", positive=["yes", 0], negative=["no", 0], vae=["vae", 0], width=width,
                          height=height, length=frames, batch_size=1, start_image=["picture", 0])
        yes, no, latent = ["start", 0], ["start", 1], ["start", 2]
    else:
        g["start"] = node("EmptyHunyuanLatentVideo", width=width, height=height, length=frames, batch_size=1)
        yes, no, latent = ["yes", 0], ["no", 0], ["start", 0]
    common = dict(steps=steps, cfg=cfg, sampler_name="euler", scheduler="simple", positive=yes, negative=no)
    g["motion"] = node("KSamplerAdvanced", model=["high_model", 0], add_noise="enable", noise_seed=seed, start_at_step=0,
                       end_at_step=steps // 2, return_with_leftover_noise="enable", latent_image=latent, **common)
    g["detail"] = node("KSamplerAdvanced", model=["low_model", 0], add_noise="disable", noise_seed=0, start_at_step=steps // 2,
                       end_at_step=steps, return_with_leftover_noise="disable", latent_image=["motion", 0], **common)
    g["frames"] = node("VAEDecode", samples=["detail", 0], vae=["vae", 0])
    if frames == 1:
        g["save"] = node("SaveImage", images=["frames", 0], filename_prefix=name)
    else:
        g["video"] = node("CreateVideo", images=["frames", 0], fps=float(FPS))
        g["save"] = node("SaveVideo", video=["video", 0], filename_prefix=name, format="mp4", codec="h264")
    return g


def node(cls: str, **inputs) -> dict:
    return {"class_type": cls, "inputs": inputs}


def redraw_graph(image: str, version: dict, width: int, height: int, name: str) -> dict:
    """Sharpen or change a small picture. A low strength keeps the person; a high one follows the prompt more."""
    return {
        "clip": node("CLIPLoader", clip_name="umt5_xxl_fp8_e4m3fn_scaled.safetensors", type="wan", device="default"),
        "vae": node("VAELoader", vae_name="wan_2.1_vae.safetensors"),
        "yes": node("CLIPTextEncode", text=version["prompt"], clip=["clip", 0]),
        "no": node("CLIPTextEncode", text=AVOID.removeprefix("static, still image, "), clip=["clip", 0]),
        "picture": node("LoadImage", image=image),
        "sized": node("ImageScale", image=["picture", 0], upscale_method="lanczos", width=width, height=height, crop="center"),
        "start": node("VAEEncode", pixels=["sized", 0], vae=["vae", 0]),
        "low": node("UNETLoader", unet_name="wan2.2_t2v_low_noise_14B_fp8_scaled.safetensors", weight_dtype="default"),
        "model": node("ModelSamplingSD3", model=["low", 0], shift=1.0),  # at 1, strength is the share of noise added
        "draw": node("KSampler", model=["model", 0], seed=version.get("seed", 1), steps=20, cfg=3.5, sampler_name="euler",
                     scheduler="simple", positive=["yes", 0], negative=["no", 0], latent_image=["start", 0], denoise=version["strength"]),
        "frames": node("VAEDecode", samples=["draw", 0], vae=["vae", 0]),
        "save": node("SaveImage", images=["frames", 0], filename_prefix=name)}


def talk_graph(clip: dict, image: str, audio: str, seconds: float) -> dict:
    """ComfyUI's own InfiniteTalk recipe for one speaker. audio is the line padded by pad_line."""
    frames, pieces = talk_length(seconds)
    g = {"clip": node("CLIPLoader", clip_name="umt5_xxl_fp8_e4m3fn_scaled.safetensors", type="wan", device="default"),
         "vae": node("VAELoader", vae_name="wan_2.1_vae.safetensors"),
         "yes": node("CLIPTextEncode", text=clip["prompt"], clip=["clip", 0]),
         "no": node("ConditioningZeroOut", conditioning=["yes", 0]),
         "picture": node("LoadImage", image=image),
         "line": node("LoadAudio", audio=audio),
         "ear": node("AudioEncoderLoader", audio_encoder_name="wav2vec2-chinese-base_fp16.safetensors"),
         "heard": node("AudioEncoderEncode", audio_encoder=["ear", 0], audio=["line", 0]),
         "base": node("UNETLoader", unet_name="wan2.1_i2v_480p_14B_fp8_scaled.safetensors", weight_dtype="default"),
         "fast": node("LoraLoaderModelOnly", model=["base", 0], strength_model=1.0,
                      lora_name="Wan21_I2V_14B_lightx2v_cfg_step_distill_lora_rank64.safetensors"),
         "patch": node("ModelPatchLoader", name="wan2.1_infiniteTalk_single_fp16.safetensors"),
         "sampler": node("KSamplerSelect", sampler_name="euler")}
    so_far = None
    for n in range(pieces):
        extra = {"previous_frames": so_far} if so_far else {}
        g[f"talk{n}"] = node("WanInfiniteTalkToVideo", mode="single_speaker", model=["fast", 0], model_patch=["patch", 0],
                             positive=["yes", 0], negative=["no", 0], vae=["vae", 0], width=clip["width"], height=clip["height"],
                             length=PIECE, start_image=["picture", 0], audio_encoder_output_1=["heard", 0],
                             motion_frame_count=OVERLAP, audio_scale=1.0, **extra)
        g[f"guide{n}"] = node("CFGGuider", model=[f"talk{n}", 0], positive=[f"talk{n}", 1], negative=[f"talk{n}", 2], cfg=1.0)
        g[f"steps{n}"] = node("BasicScheduler", model=[f"talk{n}", 0], scheduler="normal", steps=TALK_STEPS, denoise=1.0)
        g[f"noise{n}"] = node("RandomNoise", noise_seed=clip.get("seed", 1) + n)
        g[f"draw{n}"] = node("SamplerCustomAdvanced", noise=[f"noise{n}", 0], guider=[f"guide{n}", 0], sampler=["sampler", 0],
                             sigmas=[f"steps{n}", 0], latent_image=[f"talk{n}", 3])
        g[f"frames{n}"] = node("VAEDecode", samples=[f"draw{n}", 0], vae=["vae", 0])
        if so_far:
            g[f"new{n}"] = node("ImageFromBatch", image=[f"frames{n}", 0], batch_index=OVERLAP, length=PIECE)
            g[f"joined{n}"] = node("ImageBatch", image1=so_far, image2=[f"new{n}", 0])
            so_far = [f"joined{n}", 0]
        else:
            so_far = [f"frames{n}", 0]
    g["cut"] = node("ImageFromBatch", image=so_far, batch_index=0, length=frames)
    g["sound"] = node("TrimAudioDuration", audio=["line", 0], start_index=0.0, duration=frames / TALK_FPS)
    g["video"] = node("CreateVideo", images=["cut", 0], fps=float(TALK_FPS), audio=["sound", 0])
    g["save"] = node("SaveVideo", video=["video", 0], filename_prefix=clip["name"], format="mp4", codec="h264")
    return g


def talk_length(seconds: float) -> tuple[int, int]:
    """Frames in the finished clip, and how many pieces it takes to cover them."""
    frames = math.ceil(round(seconds * TALK_FPS, 6))
    return frames, 1 + max(0, math.ceil((frames - PIECE) / (PIECE - OVERLAP)))


def line_seconds(path: Path) -> float:
    with wave.open(str(path)) as sound:
        seconds = sound.getnframes() / sound.getframerate()
    if not 1 <= seconds <= MAX_TALK_SECONDS:
        raise ValueError(f"a spoken line must last 1 to {MAX_TALK_SECONDS} seconds")
    return seconds


def pad_line(source: Path, target: Path) -> float:
    """Add silence so the last piece has sound to listen to. Returns the length of the line itself."""
    seconds = line_seconds(source)
    frames, pieces = talk_length(seconds)
    whole = (PIECE + (pieces - 1) * (PIECE - OVERLAP)) / TALK_FPS + 0.5
    with wave.open(str(source)) as sound, wave.open(str(target), "wb") as padded:
        padded.setparams(sound.getparams())
        padded.writeframes(sound.readframes(sound.getnframes()))
        silence = b"\x80" if sound.getsampwidth() == 1 else bytes(sound.getsampwidth())
        padded.writeframes(silence * sound.getnchannels() * math.ceil((whole - seconds) * sound.getframerate()))
    return seconds


def job_files(job: dict) -> list[str]:
    """The pictures and recordings a job brings with it."""
    return sorted({f for f in [job["still"].get("file"), *(c.get("audio") for c in job["clips"])] if f})


def models_for(job: dict) -> set[str]:
    """Every model file this job will open, so the paid GPU waits for no others."""
    still, graphs = job["still"], []
    if still.get("prompt"):
        graphs.append(graph("x", 1, 720, 1280, mode="full", frames=1, name="still"))
    if still.get("redraw"):
        graphs.append(redraw_graph("x", still["redraw"][0], 720, 1280, "still"))
    for c in job["clips"]:
        graphs.append(talk_graph(c, "x", "x", 1) if c["mode"] == "talk" else
                      graph("x", 1, c["width"], c["height"], mode=c["mode"], frames=17, name="x", image="x"))
    return {v for g in graphs for n in g.values() for v in n["inputs"].values() if isinstance(v, str) and v.endswith(".safetensors")}


def call(path: str, body: dict | None = None) -> dict:
    request = urllib.request.Request(URL + path, json.dumps(body).encode() if body is not None else None,
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as reply:
        return json.loads(reply.read() or b"{}")


def make(workflow: dict, comfy: Path, deadline: float) -> Path:
    """Run one workflow and return the file it saved."""
    job = call("/prompt", {"prompt": workflow})["prompt_id"]
    while time.monotonic() < deadline:
        done = call(f"/history/{job}").get(job)
        if done:
            if done["status"].get("status_str") != "success":
                errors = [m[1].get("exception_type", "error") for m in done["status"].get("messages", []) if m[0] == "execution_error"]
                raise RuntimeError(f"ComfyUI failed: {errors}")
            for files in done["outputs"]["save"].values():
                for item in files:
                    if isinstance(item, dict) and item.get("type") == "output":
                        return comfy / "output" / item.get("subfolder", "") / item["filename"]
            raise RuntimeError("ComfyUI finished without a file")
        time.sleep(1)
    call("/interrupt", {})
    raise TimeoutError("out of time")


def publish(source: Path, target: Path) -> None:
    """Appear in the output folder only when complete, so a half-written file is never uploaded."""
    part = target.with_name("." + target.name)
    shutil.copyfile(source, part)
    part.replace(target)


def choose(pick: Path, options: dict, until: float, clock=time.monotonic, sleep=time.sleep) -> Path | None:
    """Wait for a still's name in the pick file. "none" ends the run. No answer means the first still."""
    while clock() < until:
        answer = pick.read_text().strip() if pick.exists() else ""
        if answer == "none":
            return None
        if answer in options:
            return options[answer]
        sleep(1)
    return next(iter(options.values()))


def run(job: dict, comfy: Path, job_dir: Path, out: Path, deadline: float, make=make, clock=time.monotonic,
        sleep=time.sleep) -> dict:
    status = {"started": time.time(), "state": "running", "items": []}

    def save():
        text = out / ".status.json"
        text.write_text(json.dumps(status, indent=2))
        text.replace(out / "status.json")

    def one(name, workflow, suffix):
        start, item = clock(), {"name": name, "state": "done"}
        try:
            made = make(workflow, comfy, deadline)
            publish(made, out / (name + suffix))
            return made
        except Exception as exc:  # one bad clip must not waste the rest of the paid hour
            item.update(state="failed", why=f"{type(exc).__name__}: {exc}"[:300])
        finally:
            item["seconds"] = round(clock() - start, 1)
            status["items"].append(item)
            save()

    save()
    still = job["still"]
    width, height = max(((c["width"], c["height"]) for c in job["clips"]), key=lambda size: size[0] * size[1])
    picture = comfy / "input" / "still.png"
    if still.get("file"):
        shutil.copyfile(job_dir / still["file"], picture)
    if still.get("prompt") or still.get("redraw"):
        if still.get("redraw"):
            tries = [lambda name, v=v: redraw_graph("still.png", v, width, height, name) for v in still["redraw"]]
        else:
            tries = [lambda name, seed=seed: graph(still["prompt"], seed, width, height, mode="full", frames=1, name=name)
                     for seed in still.get("seeds") or [still.get("seed", 1)]]
        options = {}
        for n, workflow in enumerate(tries, 1):
            name = f"still-{n}" if len(tries) > 1 else "still"
            made = one(name, workflow(name), ".png")
            if made:
                options[name] = made
        made = next(iter(options.values()), None)
        if len(options) > 1:
            status["state"] = "waiting for a choice of still"
            save()
            made = choose(job_dir / "pick" / "pick.txt", options, min(deadline, clock() + PICK_MINUTES * 60), clock, sleep)
            status.update(state="running", still=next((n for n, p in options.items() if p == made), "none"))
            save()
        if options or not still.get("file"):  # if every redraw failed, the supplied picture is still usable
            picture.unlink(missing_ok=True)
        if made:
            shutil.copyfile(made, picture)
    for clip in job["clips"] if picture.exists() else []:
        if clock() >= deadline:
            status["items"].append({"name": clip["name"], "state": "skipped", "why": "out of time"})
            continue
        if clip["mode"] == "talk":
            line = f"{clip['name']}.wav"
            seconds = pad_line(job_dir / clip["audio"], comfy / "input" / line)
            one(clip["name"], talk_graph(clip, "still.png", line, seconds), ".mp4")
            continue
        one(clip["name"], graph(clip["prompt"], clip.get("seed", 1), clip["width"], clip["height"], mode=clip["mode"],
                                frames=clip["seconds"] * FPS + 1, name=clip["name"], image="still.png"), ".mp4")
    good = sum(i["state"] == "done" and not i["name"].startswith("still") for i in status["items"])
    status.update(state="done" if good == len(job["clips"]) else "partly done" if good else "failed", finished=time.time())
    save()
    return status


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--comfy", type=Path, default=Path("/comfy"))
    parser.add_argument("--job-dir", type=Path, default=Path("/job"))
    parser.add_argument("--out", type=Path, default=Path("/out"))
    parser.add_argument("--minutes", type=float, default=0, help="Stop starting work after this long")
    parser.add_argument("--list", choices=["models", "files"], help="Only print what this job needs, then exit")
    parser.add_argument("--models", type=Path, help="models.json, for --list models")
    parser.add_argument("--comfy-args", nargs="*", default=[])
    args = parser.parse_args()
    deadline = time.monotonic() + args.minutes * 60
    job = check_job(json.loads((args.job_dir / "job.json").read_text()))
    if args.list == "files":
        print(*job_files(job), sep="\n")
        return 0
    if args.list == "models":
        stored = {Path(f["path"]).name: f["path"] for f in json.loads(args.models.read_text())["files"]}
        print(*(stored[name] for name in sorted(models_for(job))), sep="\n")
        return 0
    for name in job_files(job):  # a bad recording must fail before the models load
        if name.endswith(".wav"):
            line_seconds(args.job_dir / name)
    server = subprocess.Popen([sys.executable, "main.py", "--listen", "127.0.0.1", "--port", "8188", "--offline",
                               "--disable-all-custom-nodes", "--disable-metadata", "--disable-auto-launch", *args.comfy_args], cwd=args.comfy)
    try:
        while True:
            try:
                call("/system_stats")
                break
            except OSError:
                if server.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("ComfyUI did not start") from None
                time.sleep(1)
        return 0 if run(job, args.comfy, args.job_dir, args.out, deadline)["state"] == "done" else 1
    finally:
        server.terminate()
        try:
            server.wait(20)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    raise SystemExit(main())
