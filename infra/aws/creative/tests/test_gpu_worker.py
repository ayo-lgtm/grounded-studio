"""The GPU worker, without a GPU and without AWS.

The startup script runs here with stand-ins for aws, docker, curl and shutdown.
The state machine is walked by a small reader that fails on anything it does not know.
"""
import importlib.util
import json
import os
import re
import stat
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

from test_templates import ROOT, load

spec = importlib.util.spec_from_file_location("run_job", ROOT / "gpu_worker" / "run_job.py")
run_job = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_job)
JOB = json.loads((ROOT / "gpu_worker/jobs/first-test.json").read_text(encoding="utf-8"))
TALK = json.loads((ROOT / "gpu_worker/jobs/popmiles-talking-test.json").read_text(encoding="utf-8"))
FILES = {Path(f["path"]).name for f in json.loads((ROOT / "gpu_worker/models.json").read_text(encoding="utf-8"))["files"]}
TEMPLATE = load("gpu-worker.yaml")["Resources"]


class Job(unittest.TestCase):
    def test_every_model_named_by_the_job_is_stored(self):
        graphs = [run_job.graph("x", 1, 720, 1280, mode="full", frames=1, name="still")]
        graphs += [run_job.graph("x", 1, 720, 1280, mode=m, frames=81, name="c", image="still.png") for m in run_job.MODES]
        used = {v for g in graphs for n in g.values() for v in n["inputs"].values() if isinstance(v, str) and v.endswith(".safetensors")}
        talking = run_job.models_for(TALK)
        self.assertEqual(used | talking, FILES)
        self.assertEqual(run_job.models_for({**JOB, "clips": [c for c in JOB["clips"] if c["mode"] == "fast"]}), used)
        self.assertFalse(any("i2v_high" in name or "i2v_low" in name for name in talking))

    def test_every_step_points_at_a_real_step(self):
        for seconds in (1, 3.24, 3.25, 11.7, 20):
            g = run_job.talk_graph(TALK["clips"][0], "a.png", "a.wav", seconds)
            for n in g.values():
                for v in n["inputs"].values():
                    if isinstance(v, list):
                        self.assertIn(v[0], g)
            frames, pieces = run_job.talk_length(seconds)
            self.assertEqual(sum(n["class_type"] == "WanInfiniteTalkToVideo" for n in g.values()), pieces)
            self.assertGreaterEqual(81 + 72 * (pieces - 1), frames)
            self.assertLess(81 + 72 * (pieces - 2), frames)
            self.assertEqual(g["cut"]["inputs"]["length"], frames)

    def test_a_line_is_padded_and_bad_ones_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.wav", Path(tmp) / "b.wav"
            for seconds in (0.5, 21, 4):
                with wave.open(str(a), "wb") as w:
                    w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000)
                    w.writeframes(b"\x01\x00" * int(24000 * seconds))
                if seconds != 4:
                    with self.assertRaises(ValueError):
                        run_job.pad_line(a, b)
            self.assertEqual(run_job.pad_line(a, b), 4)
            with wave.open(str(b)) as w:
                sound = w.readframes(w.getnframes())
                self.assertGreaterEqual(w.getnframes() / 24000, (81 + 72) / 25)
            self.assertEqual(sound[:192000], b"\x01\x00" * 96000)
            self.assertEqual(set(sound[192000:]), {0})

    def test_a_talking_job_redraws_the_picture_then_speaks(self):
        for broken in (False, True):
            with self.subTest(broken), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                for name in ("input", "output", "out", "pick"):
                    (root / name).mkdir()
                (root / "pick/pick.txt").write_text("still-3")
                (root / "her-chest-up.png").write_bytes(b"small")
                with wave.open(str(root / "line.wav"), "wb") as w:
                    w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000)
                    w.writeframes(bytes(48000 * 5))
                made, used = [], []

                def make(workflow, comfy, deadline):
                    name = workflow["save"]["inputs"]["filename_prefix"]
                    if broken and name.startswith("still"):
                        raise RuntimeError("bad")
                    made.append(workflow)
                    used.append((root / "input/still.png").read_bytes())
                    path = comfy / "output" / name
                    path.write_bytes(name.encode())
                    return path
                status = run_job.run(TALK, root, root, root / "out", 3000, make=make, clock=lambda: 0, sleep=lambda s: self.fail("no wait"))
                self.assertEqual(status["state"], "done")
                self.assertEqual(used[-1], b"small" if broken else b"still-3")
                if not broken:
                    self.assertEqual((made[0]["sized"]["inputs"]["width"], made[0]["sized"]["inputs"]["height"]), (720, 1280))

    def test_both_motion_and_detail_models_run(self):
        g = run_job.graph("x", 1, 720, 1280, mode="fast", frames=81, name="c", image="still.png")
        self.assertEqual((g["motion"]["inputs"]["end_at_step"], g["detail"]["inputs"]["start_at_step"], g["detail"]["inputs"]["end_at_step"]), (2, 2, 4))
        self.assertIn("high", g["high"]["inputs"]["unet_name"])
        self.assertIn("low", g["low"]["inputs"]["unet_name"])

    def test_bad_jobs_are_refused(self):
        for path in sorted((ROOT / "gpu_worker/jobs").glob("*.json")):
            run_job.check_job(json.loads(path.read_text(encoding="utf-8")))
        for change in ({"clips": []}, {"still": {}}, {"still": {"file": "../secret.png"}},
                       {"clips": [dict(JOB["clips"][0], name="../x")]}, {"clips": [dict(JOB["clips"][0], seconds=60)]},
                       {"clips": [JOB["clips"][0], JOB["clips"][0]]}, {"clips": [dict(JOB["clips"][0], width=4096)]}):
            with self.assertRaises(ValueError, msg=str(change)):
                run_job.check_job({**JOB, **change})

    def run_batch(self, make, clock):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("input", "output", "out"):
                (root / name).mkdir()
            status = run_job.run(JOB, root, root, root / "out", 100, make=make, clock=clock)
            return status, {p.name for p in (root / "out").iterdir()}

    def test_one_bad_clip_does_not_lose_the_others(self):
        def make(workflow, comfy, deadline):
            name = workflow["save"]["inputs"]["filename_prefix"]
            if name == "closes-laptop":
                raise RuntimeError("out of memory")
            path = comfy / "output" / name
            path.write_bytes(b"x")
            return path
        status, files = self.run_batch(make, lambda: 0)
        self.assertEqual(status["state"], "partly done")
        self.assertEqual(files, {"still.png", "looks-up.mp4", "explains.mp4", "looks-up-full.mp4", "status.json"})

    def test_a_person_can_choose_the_still(self):
        job = {**JOB, "still": {"prompt": "x", "seeds": [1, 2, 3]}}
        run_job.check_job(job)
        for answer, expected, clips in (("still-2", b"still-2", 4), ("none", None, 0), (None, b"still-1", 4)):
            with self.subTest(answer), tempfile.TemporaryDirectory() as tmp:
                root, now = Path(tmp), [0]
                for name in ("input", "output", "out", "pick"):
                    (root / name).mkdir()

                def make(workflow, comfy, deadline):
                    name = workflow["save"]["inputs"]["filename_prefix"]
                    path = comfy / "output" / name
                    path.write_bytes(name.encode())
                    return path

                def sleep(seconds):
                    now[0] += seconds
                    if answer and now[0] == 2:
                        (root / "pick/pick.txt").write_text("stil-2")  # a typo is ignored until it is corrected
                    if answer and now[0] == 5:
                        (root / "pick/pick.txt").write_text(answer + "\n")
                status = run_job.run(job, root, root, root / "out", 3000, make=make, clock=lambda: now[0], sleep=sleep)
                self.assertEqual(now[0], 5 if answer else run_job.PICK_MINUTES * 60)
                self.assertEqual(len([i for i in status["items"] if not i["name"].startswith("still")]), clips)
                picture = root / "input/still.png"
                self.assertEqual(picture.read_bytes() if picture.exists() else None, expected)
        for change in ({"still": {"file": "a.png", "redraw": [{"prompt": "x", "strength": 1}]}}, {"still": {"prompt": "x", "redraw": [{"prompt": "x", "strength": 0.5}]}},
                       {"clips": [dict(TALK["clips"][0], audio="../x.wav")]}, {"clips": [{k: v for k, v in TALK["clips"][0].items() if k != "audio"}]}):
            with self.assertRaises(ValueError, msg=str(change)):
                run_job.check_job({**TALK, **change})
        for bad in ([1] * 7, ["1"], [-1]):
            with self.assertRaises(ValueError):
                run_job.check_job({**JOB, "still": {"prompt": "x", "seeds": bad}})

    def test_no_clip_starts_after_the_deadline(self):
        now = [0]

        def make(workflow, comfy, deadline):
            now[0] += 60
            path = comfy / "output" / "f"
            path.write_bytes(b"x")
            return path
        status, _ = self.run_batch(make, lambda: now[0])
        self.assertEqual([i["state"] for i in status["items"]], ["done", "done", "skipped", "skipped", "skipped"])


@unittest.skipIf(os.name == "nt", "the worker's startup script needs Linux; GitHub runs this")
class Startup(unittest.TestCase):
    def boot(self, job="first-test", **fail):
        """Run the real startup script with its folders moved into a temporary one."""
        text = TEMPLATE["LaunchTemplate"]["Properties"]["LaunchTemplateData"]["UserData"]["Fn::Base64"]["Sub"]
        for name, value in {"MaxRunMinutes": "60", "AWS::Region": "us-east-2", "Store": "store"}.items():
            text = text.replace("${%s}" % name, value)
        with tempfile.TemporaryDirectory() as tmp:
            for real in ("/var/log/grounded.log", "/opt/grounded", "/opt/dlami/nvme"):
                text = text.replace(real, tmp + real)
            for folder in ("bin", "var/log", "opt/dlami/nvme"):
                (Path(tmp) / folder).mkdir(parents=True)
            tools = {
                "shutdown": 'echo "shutdown $*" >> $CALLS',
                "curl": 'case "$*" in *tags/instance/Job) echo -n "$JOBNAME";; *tags/instance/Run) echo -n run-1;; *) echo -n token;; esac',
                "nvidia-smi": "exit ${NO_GPU:-0}", "mountpoint": "exit 0", "chown": "exit 0",
                "aws": 'echo "aws $*" >> $CALLS\n'
                       'case "$*" in *code/models.json*) cp "$MODELS" "${@: -1}";; *code/run_job.py*) cp "$CODE" "${@: -1}";; *"jobs/$JOBNAME.json"*) cp "$JOBS/$JOBNAME.json" "${@: -1}";; *worker.log*) exit ${NO_LOG:-0};; *jobs/run-1.pick*) [ -n "$PICKS" ] || exit 1; '
                       '[ -e "$CALLS.typo" ] && echo still-2 > "${@: -1}" || { touch "$CALLS.typo"; echo stil-2 > "${@: -1}"; };; *image/worker.tar*) [ -z "$NO_IMAGE" ] && touch "${@: -1}";; esac',
                "sleep": "exec /bin/sleep 0.1",
                "docker": 'echo "docker $*" >> $CALLS\n'
                          'if [ "$1" = run ] && [ -n "$PICKS" ]; then for _ in {1..50}; do /bin/sleep 0.1; '
                          'grep -qx still-2 "$PICKFILE" 2>/dev/null && echo "saw still-2" >> $CALLS && break; done; fi\n'
                          '[ "$1" = run ] && { echo v > "$OUTDIR/clip.mp4"; exit ${BAD_JOB:-0}; }; exit 0'}
            for name, body in tools.items():
                tool = Path(tmp) / "bin" / name
                tool.write_text("#!/bin/bash\n" + body + "\n")
                tool.chmod(tool.stat().st_mode | stat.S_IEXEC)
            calls = Path(tmp) / "calls"
            subprocess.run(["bash", "-c", text], timeout=60, env={
                **os.environ, "PATH": f"{tmp}/bin:{os.environ['PATH']}", "CALLS": str(calls), "JOBNAME": job,
                "MODELS": str(ROOT / "gpu_worker/models.json"), "CODE": str(ROOT / "gpu_worker/run_job.py"), "JOBS": str(ROOT / "gpu_worker/jobs"), "OUTDIR": tmp + "/opt/grounded/out",
                "PICKFILE": tmp + "/opt/dlami/nvme/job/pick/pick.txt", **fail})
            return calls.read_text().replace(tmp, "").splitlines()

    def check_ends(self, calls):
        self.assertEqual(calls[0], "shutdown -P +60")
        self.assertEqual(calls[-1], "shutdown -P now")
        self.assertIn("results/run-1/worker.log", calls[-2])

    def test_good_run_saves_clips_then_powers_off(self):
        calls = self.boot()
        self.check_ends(calls)
        self.assertEqual(sum("/models/" in c and "s3 cp" in c for c in calls), len(run_job.models_for(JOB)))
        self.assertTrue(any("results/run-1/clip.mp4" in c for c in calls))
        docker = next(c for c in calls if c.startswith("docker run"))
        self.assertIn("--network none", docker)
        self.assertIn("--minutes 57", docker)

    def test_a_talking_job_brings_its_picture_and_recording(self):
        calls = self.boot("popmiles-talking-test")
        self.check_ends(calls)
        for name in ("her-chest-up.png", "line.wav"):
            self.assertTrue(any(f"jobs/popmiles-talking-test/{name} " in c for c in calls), name)
        self.assertEqual(sum("/models/" in c and "s3 cp" in c for c in calls), len(run_job.models_for(TALK)))

    def test_a_mistyped_still_can_be_corrected_during_the_run(self):
        calls = self.boot(PICKS="1")
        self.check_ends(calls)
        self.assertIn("saw still-2", calls)

    def test_it_powers_off_after_every_kind_of_failure(self):
        for fail in ({"BAD_JOB": "1"}, {"NO_GPU": "1"}, {"NO_IMAGE": "1"}, {"NO_LOG": "1"}):
            with self.subTest(fail):
                self.check_ends(self.boot(**fail))
        calls = self.boot(job="$(reboot)")
        self.check_ends(calls)
        self.assertFalse(any(c.startswith("docker") for c in calls))


def walk(states, describe):
    """Follow the state machine. describe(seconds, terminated) gives the GPU's state. Returns how it ended."""
    data, at, clock, launched, ended = {"gpu": None}, "AnyRunning", 0, 0, None
    for _ in range(2000):
        s = states[at]
        if s["Type"] in ("Succeed", "Fail"):
            return {"end": at, "minutes": clock / 60, "launched": launched, "terminate_at": ended}
        if s["Type"] == "Wait":
            clock += s["Seconds"]
        elif s["Type"] == "Pass":
            data["gpu"] = {"checks": data["gpu"]["checks"] + 1, "limit": 62}
        elif s["Type"] == "Choice":
            values = {"$.before.found": data.get("found"), "$.now.state": data.get("state"),
                      "$.gpu.checks": (data["gpu"] or {}).get("checks")}
            for c in s["Choices"]:
                v = values[c["Variable"]]
                if (("StringEquals" in c and v == c["StringEquals"]) or ("NumericGreaterThan" in c and v > c["NumericGreaterThan"])
                        or ("NumericGreaterThanEqualsPath" in c and v >= data["gpu"]["limit"])):
                    at = c["Next"]
                    break
            else:
                at = s["Default"]
            continue
        else:
            action = s["Resource"].split(":")[-1]
            if action == "runInstances":
                launched, data["gpu"] = launched + 1, {"checks": 0}
            elif action == "terminateInstances":
                ended = clock / 60 if ended is None else ended
            elif at == "AnyRunning":
                data["found"] = describe(None, False)
            else:
                try:
                    data["state"] = describe(clock, ended is not None)
                except ConnectionError:
                    at = s["Catch"][0]["Next"]
                    continue
        at = s["Next"]
    raise AssertionError("never ended")


class Stop(unittest.TestCase):
    states = TEMPLATE["Run"]["Properties"]["Definition"]["States"]

    def test_names_survive_yaml(self):
        self.assertTrue(all(isinstance(k, str) for k in self.states))  # a state called Off turns into False

    def test_nothing_is_null(self):
        """CloudFormation refuses a template with a null anywhere, and cfn-lint does not say so."""
        self.assertNotRegex(json.dumps(TEMPLATE, default=str), r'(: |\[|, )null[],}]')

    def test_normal_run(self):
        r = walk(self.states, lambda t, x: 0 if t is None else "terminated" if t > 2400 else "running")
        self.assertEqual((r["end"], r["launched"], r["terminate_at"]), ("Finished", 1, None))

    def test_a_stuck_worker_is_terminated_from_outside(self):
        r = walk(self.states, lambda t, x: 0 if t is None else "terminated" if x else "running")
        self.assertEqual(r["end"], "StoppedFromOutside")
        self.assertLessEqual(r["terminate_at"], 63)

    def test_losing_sight_of_the_worker_terminates_it(self):
        def describe(t, terminated):
            if t is None:
                return 0
            if terminated:
                return "terminated"
            raise ConnectionError
        self.assertEqual(walk(self.states, describe)["terminate_at"], 1)

    def test_a_second_run_is_refused(self):
        self.assertEqual(walk(self.states, lambda t, x: 1)["launched"], 0)


class Permissions(unittest.TestCase):
    def test_nothing_can_start_a_gpu_until_enabled(self):
        starters = [n for n, r in TEMPLATE.items() if r["Type"].startswith("AWS::IAM") and "ec2:RunInstances" in json.dumps(r)]
        self.assertEqual(starters, ["LaunchPermission"])
        for name in ("LaunchPermission", "Run"):
            self.assertEqual(TEMPLATE[name]["Condition"], "GpuAllowed")
        self.assertEqual(TEMPLATE["LaunchTemplate"]["Properties"]["LaunchTemplateData"]["InstanceInitiatedShutdownBehavior"], "terminate")

    def test_the_monthly_limit_also_blocks_new_gpu_runs(self):
        r = load("guardrails.yaml")["Resources"]
        self.assertIn("ec2:RunInstances", r["StopNewWork"]["Properties"]["PolicyDocument"]["Statement"][0]["Action"])
        self.assertIn("GpuRole", json.dumps(r["StopAtLimit"]["Properties"]["Definition"]))

    def test_gpu_costs_are_seen_by_the_budget(self):
        tags = TEMPLATE["Run"]["Properties"]["Definition"]["States"]["Launch"]["Parameters"]["TagSpecifications"]
        self.assertTrue(all({"Key": "Project", "Value": "GroundedStudio"} in t["Tags"] for t in tags))

    def test_models_are_pinned(self):
        models = json.loads((ROOT / "gpu_worker/models.json").read_text(encoding="utf-8"))
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{64}", f["sha256"]) for f in models["files"]))
        self.assertTrue(all(re.search(r"/resolve/[0-9a-f]{40}/", u) for u in models["repos"].values()))


if __name__ == "__main__":
    unittest.main()
