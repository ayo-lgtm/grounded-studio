"""The library's own rules: contracts, permissions, releases, rollback and the private boundary. No rendering."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from skills.creative import library as L

ROOT = L.ROOT
NEEDS = {  # the eight collections and the outputs each must really return
    "Strategy and research": {"audience-brief": ["angles", "proof"], "research-log": ["kept"]},
    "Writing and direction": {"opening-lines": ["openings"], "edit-request": ["understood"], "script-tighten": ["lines"], "localization-pack": ["rows"]},
    "Instagram and distribution": {"reel-structure": ["beats"], "carousel-kit": ["slides"], "platform-copy": ["posts"], "posting-calendar": ["slots"], "publishing-check": ["checks"]},
    "Animation and cinematography": {"shot-direction": ["cards"], "tap-zooms": ["zooms"]},
    "Editing and postproduction": {"footage-scout": ["windows"], "reframe-focus": ["crops"], "cut-rhythm": ["joins"], "footage-repair": ["file", "did"]},
    "Speech and audio": {"narration-prep": ["lines"], "caption-check": ["srt", "vtt"], "align-script": ["words"], "sound-cues": ["cues"]},
    "Product and business content": {"recording-chapters": ["chapters"], "data-brief": ["figures", "slides", "claims"]},
    "Quality and growth": {"claim-check": ["sourced_lines"], "rights-check": ["items"], "experiment-plan": ["versions"], "performance-review": ["rows", "verdict"]},
}


class FakeStore:
    """Just enough of the studio store to check the boundary without ffmpeg."""

    def __init__(self, root):
        self.root = Path(root)
        self.rows = {"ast_own": "creative", "ast_private": "private"}

    def check_boundary(self, payload):
        if "ast_private" in json.dumps(payload, default=str):
            raise PermissionError("Private briefing material cannot be used in Creative Studio.")

    def asset(self, aid):
        if aid not in self.rows:
            raise KeyError("asset not found")
        return {"id": aid, "name": "x", "file": "/secret/path.mp4", "sha256": "0", "workspace": self.rows[aid], "rights": "own", "rights_note": "", "concept": 0,
                "probe": {"width": 10, "height": 10, "duration": 5.0}}


class LibraryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.lib = L.Library(self.tmp / "choices.json")

    def copy(self):
        root = self.tmp / "copy"
        root.mkdir()
        shutil.copytree(ROOT / "collections" / "cut-rhythm", root / "collections" / "cut-rhythm")
        return root

    def relock(self, root):
        (root / "library.lock.json").write_text(json.dumps({f"{f.parent.parent.name}@{f.parent.name}": L.fingerprint(f.parent)
                                                            for f in (root / "collections").glob("*/*/skill.json")}))

    def test_every_collection_has_its_outputs(self):
        self.assertEqual({(m["collection"], m["id"]) for m in self.lib.search()}, {(c, i) for c, x in NEEDS.items() for i in x})
        for skills in NEEDS.values():
            for sid, fields in skills.items():
                p = self.lib.preview(sid)
                for f in fields:
                    self.assertIn(f, p["output"]["properties"], sid)
                    self.assertTrue(p["sample"]["output"][f], f"{sid} sample has an empty {f}")
                self.assertTrue(p["provenance"]["origin"] and p["limits"] and p["fails_when"])

    def test_every_released_version_is_locked_and_unchanged(self):
        found = {f"{f.parent.parent.name}@{f.parent.name}": L.fingerprint(f.parent) for f in (ROOT / "collections").glob("*/*/skill.json")}
        self.assertEqual(found, self.lib.lock)

    def test_a_changed_skill_will_not_run(self):
        root = self.copy()
        self.relock(root)
        code = root / "collections/cut-rhythm/1.0.0/skill.py"
        code.write_text(code.read_text() + "\n# edited\n")
        with self.assertRaisesRegex(L.SkillError, "changed since it was released"):
            L.Library(root=root).preview("cut-rhythm")

    def test_windows_line_endings_do_not_count_as_a_change(self):
        root = self.copy()
        self.relock(root)
        code = root / "collections/cut-rhythm/1.0.0/skill.py"
        code.write_bytes(code.read_bytes().replace(b"\n", b"\r\n"))
        L.Library(root=root).preview("cut-rhythm")

    def test_code_outside_the_allowed_list_is_refused(self):
        for bad in ("import os", "import socket", "from subprocess import run", "open('x')", "().__class__", "ctx._ctx"):
            self.assertTrue(L.review(bad), bad)
        root = self.copy()
        code = root / "collections/cut-rhythm/1.0.0/skill.py"
        code.write_text("import socket\n" + code.read_text())
        self.relock(root)
        with self.assertRaisesRegex(L.SkillError, "socket"):
            L.Library(root=root).preview("cut-rhythm")

    def test_rollback_and_roll_forward_survive_a_restart(self):
        root = self.copy()
        new = root / "collections/cut-rhythm/1.10.0"
        shutil.copytree(root / "collections/cut-rhythm/1.0.0", new)
        (new / "skill.json").write_text((new / "skill.json").read_text().replace('"1.0.0"', '"1.10.0"'))
        self.relock(root)
        lib = L.Library(self.tmp / "s.json", root)
        doc = {"doc": self.lib.sample("cut-rhythm")["input"]["doc"]}
        self.assertEqual(lib.run("cut-rhythm", doc)["provenance"]["version"], "1.10.0")
        lib.use_version("cut-rhythm", "1.0.0")
        self.assertEqual(L.Library(self.tmp / "s.json", root).run("cut-rhythm", doc)["provenance"]["version"], "1.0.0")
        lib.use_version("cut-rhythm", None)
        self.assertEqual(lib.active("cut-rhythm"), "1.10.0")
        with self.assertRaises(L.SkillError):
            lib.use_version("cut-rhythm", "9.9.9")

    def test_turning_a_skill_off_is_remembered(self):
        self.lib.enable("claim-check", False)
        again = L.Library(self.tmp / "choices.json")
        self.assertFalse(next(s for s in again.search("claim") if s["id"] == "claim-check")["enabled"])
        with self.assertRaisesRegex(L.SkillError, "turned off"):
            again.run("claim-check", again.sample("claim-check")["input"])

    def test_search(self):
        self.assertEqual([s["id"] for s in self.lib.search("carousel")][0], "carousel-kit")
        self.assertEqual(len(self.lib.search(collection="Speech and audio")), 4)
        self.assertEqual(self.lib.search("nothing matches this"), [])

    def test_private_material_is_refused_before_a_skill_runs(self):
        ctx = L.LocalContext(FakeStore(self.tmp))
        doc = self.lib.sample("rights-check")["input"]["doc"]
        doc["shots"][2]["scene"]["asset"] = "ast_private"
        for sid in ("rights-check", "claim-check"):  # one that opens media and one that does not
            with self.assertRaises(PermissionError):
                self.lib.run(sid, {"doc": doc}, ctx)
        with self.assertRaises(PermissionError):
            ctx.media("ast_private")
        doc["workspace"] = "private"
        with self.assertRaises(L.SkillError):
            self.lib.run("claim-check", {"doc": doc})

    def test_a_skill_gets_only_what_it_declared(self):
        m = self.lib.skills["claim-check"]["1.0.0"]
        box = L.Access(L.LocalContext(FakeStore(self.tmp)), m)
        for call in (lambda: box.media("ast_own"), lambda: box.ffmpeg("ast_own"), lambda: box.write("a.png", b"")):
            with self.assertRaisesRegex(L.SkillError, "did not declare"):
                call()
        box = L.Access(L.LocalContext(FakeStore(self.tmp)), self.lib.skills["footage-repair"]["1.0.0"])
        self.assertNotIn("/secret", json.dumps(box.media("ast_own")))
        for name in ("../x.png", "x.exe", "/etc/x.png"):
            with self.assertRaises(L.SkillError):
                box.write(name, b"")
        for args in (("-vf", "movie=/etc/passwd"), ("-i", "/etc/passwd"), ("-f", "null", "http://example.com/x")):
            with self.assertRaisesRegex(L.SkillError, "not allowed"):
                box.ffmpeg("ast_own", *args)

    def test_wrong_input_names_the_field(self):
        with self.assertRaisesRegex(L.SkillError, "today"):
            self.lib.run("research-log", {"entries": [{"kind": "trend", "statement": "abc"}]})
        with self.assertRaises(L.SkillError):
            self.lib.run("no-such-skill", {})

    def test_changes_respect_locks_and_cannot_touch_facts(self):
        doc = self.lib.sample("claim-check")["input"]["doc"]
        a, b = doc["shots"][0]["id"], doc["shots"][1]["id"]
        doc["shots"][0]["locked"] = True
        edit = [{"shot": s, "path": "line", "value": "New.", "why": ""} for s in (a, b, "shot_gone")]
        r = L.apply(doc, edit)
        self.assertEqual([x["shot"] for x in r["applied"]], [b])
        self.assertEqual([x["reason"] for x in r["skipped"]], ["this shot is locked", "this shot no longer exists"])
        self.assertNotEqual(doc["shots"][1]["line"], "New.")
        for path in ("brand.facts", "workspace", "brief.budget_usd", "shots"):
            with self.assertRaisesRegex(L.SkillError, "may not change"):
                L.apply(doc, [{"shot": None, "path": path, "value": "x", "why": ""}])
        with self.assertRaises(L.SkillError):
            L.apply(doc, [{"shot": b, "path": "locked", "value": False, "why": ""}])
        with self.assertRaises(ValueError):
            L.apply(doc, [{"shot": b, "path": "hold", "value": 9999, "why": ""}])


class RegisterTest(unittest.TestCase):
    def test_register_is_complete(self):
        reg = json.loads((ROOT.parents[1] / "architecture/integrations/creative_resource_register.json").read_text(encoding="utf-8"))
        self.assertGreater(sum(e["decision"] == "selected" for e in reg["entries"]), 3)
        self.assertGreater(sum(e["decision"] == "rejected" for e in reg["entries"]), 3)
        for e in reg["entries"]:
            for k in ("name", "source", "pin", "license", "checked", "why", "tested", "remove"):
                self.assertTrue(e[k], f"{e['name']} has no {k}")


if __name__ == "__main__":
    unittest.main()
