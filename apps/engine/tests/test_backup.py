"""Backup, restore, deleting footage, and hidden details in uploaded files."""
from __future__ import annotations

import io
import json
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from grounded.production import backup, brands
from grounded.production.store import Conflict, Store

READY = bool(shutil.which("ffmpeg"))


@unittest.skipUnless(READY, "needs ffmpeg")
class BackupTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        self.store = Store(self.dir / "one")
        self.addCleanup(self.store.close)
        clip = self.dir / "clip.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=128x128:d=1", "-pix_fmt", "yuv420p", "-metadata", "title=<script>alert(1)</script>",
                        "-metadata", "location=+40.7128-074.0060/", str(clip)], check=True)
        self.clip = self.store.add_asset(clip, "clip.mp4", "own")
        self.doc = {"name": "Kora", "brand": brands.custom("Kora", "#2456a6"), "shots": [{"scene": {"asset": self.clip["id"]}}]}
        self.project = self.store.create(self.doc)
        (self.store.root / "exports" / "exp_1").mkdir()
        (self.store.root / "exports" / "exp_1" / "video.mp4").write_bytes(b"film")

    def test_backup_while_open_and_restore_elsewhere(self):
        out = self.dir / "b.zip"
        self.assertEqual(backup.save(self.store.root, out)["projects"], 1)
        with self.assertRaisesRegex(ValueError, "already exists"):
            backup.save(self.store.root, out)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir() if p.is_file()), ["b.zip", "clip.mp4"])
        backup.restore(out, self.dir / "two")
        again = Store(self.dir / "two")
        self.addCleanup(again.close)
        self.assertEqual(again.project(self.project["id"])["doc"], self.doc)
        self.assertEqual(Path(again.asset(self.clip["id"])["file"]).read_bytes(), Path(self.clip["file"]).read_bytes())
        self.assertEqual((again.root / "exports" / "exp_1" / "video.mp4").read_bytes(), b"film")
        with self.assertRaisesRegex(ValueError, "not empty"):
            backup.restore(out, self.dir / "two")

    def test_bad_backups_restore_nothing(self):
        good = self.dir / "b.zip"
        backup.save(self.store.root, good)
        asset = f"assets/{Path(self.clip['file']).name}"

        def rebuilt(change):
            buf = io.BytesIO()
            with zipfile.ZipFile(good) as src, zipfile.ZipFile(buf, "w") as z:
                for name, data in change({n: src.read(n) for n in src.namelist()}).items():
                    z.writestr(name, data)
            return buf.getvalue()

        cases = [(b"not a zip", "damaged or is not"), (rebuilt(lambda f: f | {"../evil.txt": b"x"}), "does not belong"), (rebuilt(lambda f: f | {"assets/../../evil": b"x"}), "does not belong"),
                 (rebuilt(lambda f: f | {asset: b"swapped"}), "missing or damaged"), (rebuilt(lambda f: {k: v for k, v in f.items() if k != asset}), "missing or damaged"),
                 (rebuilt(lambda f: f | {"studio.db": b"junk" * 100}), "damaged"), (rebuilt(lambda f: {"hello.txt": b"hi"}), "not a Grounded Studio backup"), (good.read_bytes()[:-200], "damaged or is not")]
        for n, (data, why) in enumerate(cases):
            with self.subTest(why=why, n=n):
                bad = self.dir / f"bad{n}.zip"
                bad.write_bytes(data)
                with self.assertRaisesRegex(ValueError, why):
                    backup.restore(bad, self.dir / f"r{n}")
                self.assertFalse((self.dir / f"r{n}").exists())
                self.assertFalse((self.dir / f"r{n}.restoring").exists())
        self.assertFalse((self.dir / "evil.txt").exists())

    def test_footage_in_use_or_in_history_is_kept(self):
        path = Path(self.clip["file"])
        twin = self.store.add_asset(path, "twin.mp4", "own")
        with self.assertRaisesRegex(Conflict, "Kora"):
            self.store.delete_asset(self.clip["id"])
        self.store.save(self.project["id"], self.doc | {"shots": []}, 1, "Removed the clip")
        with self.assertRaisesRegex(Conflict, "Kora"):
            self.store.delete_asset(self.clip["id"])
        self.store.delete(self.project["id"])
        self.store.delete_asset(self.clip["id"])
        self.assertTrue(path.is_file(), "the same file is still used by the twin")
        self.store.delete_asset(twin["id"])
        self.assertFalse(path.exists())
        with self.assertRaises(KeyError):
            self.store.asset(twin["id"])

    def test_hidden_details_are_not_kept(self):
        self.assertNotIn("script", json.dumps(self.clip["probe"]))
        self.assertNotIn("40.71", json.dumps(self.clip["probe"]))


class TotalsTest(unittest.TestCase):
    def test_totals_hold_no_names_or_words_and_overwrite_nothing(self):
        from grounded.production import document, planner, totals
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            data = Path(tmp) / "studio"
            store = Store(data)
            doc = planner.new_ad("Secret launch name", {"channel": "youtube", "duration": 20}, brands.get("popmiles"))
            pid = store.create(document.clean(doc))["id"]
            dest = Path(tmp) / "totals.json"
            made = totals.write(data, dest)
            self.assertEqual((made["projects"], made["full_quality_exports"], made["paid_providers"]["known"]), (1, 0, False))
            words = dest.read_text(encoding="utf-8")
            for private in ("Secret launch", pid, str(data), "Popmiles"):
                self.assertNotIn(private, words)
            totals.write(data, dest)  # its own file may be refreshed
            dest.write_text(json.dumps({"mine": 1}), encoding="utf-8")
            with self.assertRaises(ValueError):
                totals.write(data, dest)
            with self.assertRaises(ValueError):
                totals.collect(Path(tmp) / "nowhere")
            store.close()


if __name__ == "__main__":
    unittest.main()
