import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from grounded.motion_studio import probe


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
class MotionStudioTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.silent = root / "silent clip.mp4"
        self.sound = root / "audio.mp4"
        self.master = root / "final.mp4"
        self.wav = root / "voice.wav"
        self.srt = root / "speaker's captions.srt"
        self.srt.write_text("1\n00:00:00,000 --> 00:00:00,400\nTest\n")
        cmd = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i"]
        subprocess.run(cmd + ["color=black:s=160x90:d=0.5:r=24", self.silent], check=True)
        subprocess.run(cmd + ["sine=d=0.5", self.wav], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-i", self.silent, "-i", self.wav,
                        "-c:v", "copy", self.sound], check=True)

    def cli(self, *args, enabled="1", success=True):
        result = subprocess.run([sys.executable, "-m", "grounded.motion_studio",
                                 *args, "--output", self.master],
                                env=dict(os.environ, GROUNDED_CREATIVE_ENABLED=enabled),
                                capture_output=True, timeout=45)
        self.assertEqual(result.returncode == 0, success, result.stderr)

    def test_mixed_audio_preserves_duration_and_existing_master(self):
        self.cli(self.sound, self.silent)
        video, audio = probe(self.master)
        self.assertAlmostEqual(float(video["duration"]), 1, delta=0.05)
        self.assertAlmostEqual(float(audio["duration"]), 1, delta=0.08)
        self.assertEqual(audio["codec_name"], "aac")
        original = self.master.read_bytes()
        self.cli(self.silent, success=False)
        self.assertEqual(original, self.master.read_bytes())

    def test_narrated_vertical_with_captions(self):
        self.cli(self.silent, "--narration", self.wav, "--srt", self.srt,
                 "--aspect", "9:16", "--fps", "24")
        video, audio = probe(self.master)
        self.assertEqual((video["width"], video["height"]), (1080, 1920))
        self.assertEqual(video["avg_frame_rate"], "24/1")
        self.assertEqual(audio["sample_rate"], "48000")
        pixels = subprocess.check_output(["ffmpeg", "-v", "error", "-i", self.master,
                                          "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"])
        self.assertGreater(max(pixels), 150)  # caption visible over black

    def test_no_audio(self):
        self.cli(self.silent)
        self.assertIsNone(probe(self.master)[1])

    def test_refusals_leave_no_output(self):
        self.cli(self.sound, enabled="0", success=False)
        self.cli(self.silent, "--whisper-model", self.wav, success=False)
        self.cli(self.wav, success=False)
        self.assertFalse(self.master.exists())
