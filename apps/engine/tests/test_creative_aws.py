import importlib.util
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from grounded import creative_voice

path = Path(__file__).resolve().parents[3] / "infra/aws/creative/handler.py"
spec = importlib.util.spec_from_file_location("creative_handler", path)
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)


class CreativeWorkerTests(unittest.TestCase):
    def test_invalid_requests_do_not_access_storage(self):
        client = Mock()
        for event in ({"job": "../other"}, {"clips": 13}, {"fps": 0}, {"aspect": "anything"}):
            with self.assertRaises(ValueError):
                worker.process({"job": "a"*32, **event}, client, "test")
        self.assertFalse(client.mock_calls)

    def test_input_too_large(self):
        client = Mock()
        client.get_object.return_value = {"ContentLength": 513 * 1024**2}
        with self.assertRaises(ValueError):
            worker.process({"job": "b"*32}, client, "test")
        client.put_object.assert_not_called()

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
    def test_smoke_render(self):
        client = Mock()
        result = worker.process({"job": "a"*32, "selftest": True}, client, "test")
        self.assertEqual(result["width"], 320)
        self.assertEqual(result["seconds"], "1.000000")
        self.assertTrue(result["key"].startswith("scratch/"))
        self.assertEqual(client.put_object.call_args.kwargs["IfNoneMatch"], "*")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
    def test_real_input_paths_with_captions_and_voice(self):
        import subprocess
        with tempfile.TemporaryDirectory() as folder:
            clip = Path(folder) / "test.mp4"
            voice = Path(folder) / "voice.wav"
            for source, path in [("color=blue:s=160x90:d=0.5:r=24", clip), ("sine=d=1", voice)]:
                subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                                source, str(path)], check=True)
            files = {"0.mp4": clip.read_bytes(), "1.mp4": clip.read_bytes(),
                     "captions.srt": b"1\n00:00:00,000 --> 00:00:00,400\nTest\n",
                     "voice.wav": voice.read_bytes()}

            def get(Bucket, Key):
                data = files[Key.split("/")[-1]]
                body = Mock()
                body.iter_chunks.return_value = [data]
                return {"ContentLength": len(data), "Body": body}

            client = Mock()
            client.get_object.side_effect = get
            result = worker.process(dict(job="c"*32, clips=2, voice=True, captions=True),
                                    client, "test")
            self.assertTrue(result["audio"])
            self.assertEqual(result["seconds"], "1.000000")
            self.assertEqual(result["key"], "masters/" + "c"*32 + ".mp4")

    def test_voice_adapter(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "text"
            script.write_text("Hello")
            output = Path(folder) / "track"
            with patch.dict(os.environ, GROUNDED_CREATIVE_ENABLED="1"), \
                    patch.object(sys, "argv", ["voice", str(script), str(output)]), \
                    patch.object(creative_voice.guard, "install"), \
                    patch("grounded.local_voice.synthesize", side_effect=lambda t, p: p.write_bytes(b"test")), \
                    patch("grounded.providers.local.LocalWhisper.transcribe",
                          return_value=[dict(text="Hello", t_start_ms=45, t_end_ms=1250)]):
                creative_voice.main()
            self.assertEqual((output / "voice.wav").read_bytes(), b"test")
            self.assertIn("00:00:00,045 --> 00:00:01,250", (output / "captions.srt").read_text())


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
class ReviewTests(unittest.TestCase):
    def test_black_and_frozen_footage_flagged(self):
        import subprocess
        from grounded.creative_qa import inspect
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "black.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=black:s=160x90:d=2", str(path)], check=True)
            report = inspect(path)
            self.assertIn("black_start at 0s", report["review"])
            self.assertIn("freeze_start at 0s", report["review"])
