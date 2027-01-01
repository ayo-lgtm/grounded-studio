"""A changed number reaches every place that uses it, and nothing else. Offline, with invented sources."""
import importlib.util
import json
import shutil
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from grounded import briefing_demo as demo


@unittest.skipUnless(importlib.util.find_spec("openpyxl"), "needs openpyxl")
class BriefingDemo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        block = mock.patch.object(socket.socket, "connect", side_effect=AssertionError("tried to use the network"))
        block.start()
        self.addCleanup(block.stop)

    def test_one_cell_changes_only_what_depends_on_it(self):
        report = demo.run(self.out, video=False)
        scripts = {k: json.loads((self.out / k / "script.json").read_text(encoding="utf-8")) for k in ("before", "after")}
        using = {b["ord"] for b in scripts["before"]["beats"]
                 if any((c.get("sheet"), c.get("addr")) == ("KPI", "B5") for c in b.get("claims") or [])}
        self.assertEqual(set(report["changed_slides"]), using)
        self.assertGreater(len(using), 1)
        self.assertIn("350 below the 15,000 target", report["said"]["after"][0])
        self.assertTrue(all(b["citations"] for s in scripts.values() for b in s["beats"]))

    def test_unsupported_claims_stay_out(self):
        report = demo.run(self.out, video=False)
        self.assertEqual(len(report["refused"]), len(demo.UNSUPPORTED))
        with mock.patch.object(demo, "UNSUPPORTED", ("Net revenue is $4,820,000, $220,000 above the $4,600,000 target.",)):
            with self.assertRaises(ValueError):
                demo.run(self.out, video=False)

    @unittest.skipUnless(shutil.which("ffmpeg") and importlib.util.find_spec("PIL"), "needs ffmpeg and Pillow")
    def test_the_video_and_its_captions_follow_the_workbook(self):
        short = [b for b in demo.compiled(demo.workbook())["beats"] if b["ord"] in (1, 4)]
        made = demo.render_narrated_video({"title": demo.TITLE, "beats": short}, self.out)
        self.assertTrue(made["video"].stat().st_size > 10_000)
        self.assertIn("15,200", made["vtt"].read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
