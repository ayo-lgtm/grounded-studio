"""Make one batch of Wan 2.2 clips, then exit. Runs inside the GPU worker container.

Makes a still of an invented character (or uses a supplied picture), then animates
it. Each finished file is saved at once, so stopping early only loses the clip in
progress. Nothing here can reach the internet or AWS.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

URL = "http://127.0.0.1:8188"
FPS = 16  # the speed Wan 2.2 14B was made for
AVOID = ("static, still image, blurry, low quality, jpeg artifacts, subtitles, text, watermark, overexposed, "
         "extra fingers, fused fingers, deformed hands, deformed face, extra limbs, three legs, walking backwards")
MODES = {"fast": {"steps": 4, "cfg": 1.0}, "full": {"steps": 20, "cfg": 3.5}}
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
    clips = job.get("clips")
    if not isinstance(clips, list) or not 1 <= len(clips) <= 12:
        raise ValueError("a job has 1 to 12 clips")
    names = set()
    for clip in clips:
        name = clip.get("name", "")
        if not re.fullmatch(r"[a-z0-9-]{1,40}", name) or name in names | {"still", "status"} or re.fullmatch(r"still-\d+", name):
            raise ValueError("each clip needs its own short name in lowercase letters, numbers and dashes")
        names.add(name)
        if clip.get("mode") not in MODES or (clip.get("width"), clip.get("height")) not in SIZES:
            raise ValueError(f"{name}: unsupported mode or size")
        if type(clip.get("seconds")) is not int or not 1 <= clip["seconds"] <= 5:
            raise ValueError(f"{name}: seconds must be 1 to 5")
    for part in [still, *clips]:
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
    still, first = job["still"], job["clips"][0]
    picture = comfy / "input" / "still.png"
    if still.get("file"):
        shutil.copyfile(job_dir / still["file"], picture)
    else:
        seeds = still.get("seeds") or [still.get("seed", 1)]
        options = {}
        for n, seed in enumerate(seeds, 1):
            name = f"still-{n}" if len(seeds) > 1 else "still"
            made = one(name, graph(still["prompt"], seed, first["width"], first["height"], mode="full", frames=1, name=name), ".png")
            if made:
                options[name] = made
        made = next(iter(options.values()), None)
        if len(options) > 1:
            status["state"] = "waiting for a choice of still"
            save()
            made = choose(job_dir / "pick" / "pick.txt", options, min(deadline, clock() + PICK_MINUTES * 60), clock, sleep)
            status.update(state="running", still=next((n for n, p in options.items() if p == made), "none"))
            save()
        if made:
            shutil.copyfile(made, picture)
    for clip in job["clips"] if picture.exists() else []:
        if clock() >= deadline:
            status["items"].append({"name": clip["name"], "state": "skipped", "why": "out of time"})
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
    parser.add_argument("--minutes", type=float, required=True, help="Stop starting work after this long")
    parser.add_argument("--comfy-args", nargs="*", default=[])
    args = parser.parse_args()
    deadline = time.monotonic() + args.minutes * 60
    job = check_job(json.loads((args.job_dir / "job.json").read_text()))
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
