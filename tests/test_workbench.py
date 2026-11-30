import copy
import json
from pathlib import Path
import tempfile
import unittest

from tooling.inputs import discover
from tooling.geometry_ir import context_hash, evidence_errors
from tooling.workbench import Workbench, Conflict, payload, sha


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "inputs" / "CLIP"
        self.folder.mkdir(parents=True)
        self.notes = self.folder / "input.md"
        self.notes.write_text("An editable geometry example.\n")
        self.w = Workbench(self.root)
        source = sha(self.notes.read_bytes())
        self.ir = {"schema_version": 1, "units": "mm",
                   "context_sha256": context_hash(discover(self.root)[0]["inputs"]),
                   "entities": [{"id":"l", "type":"line", "start":[0,0], "end":[5,0],
                                 "source":source, "confidence":1}],
                   "constraints":[], "unresolved":[]}
        (self.folder / "geometry.ir.json").write_bytes(payload(self.ir))

    def request(self):
        request = self.w.load("CLIP", "geometry.ir.json")
        request["ir"]["entities"][0]["end"] = [8,0]
        request["note"] = "Extend the line to 8 mm."
        return request

    def test_save_preserves_evidence_and_output(self):
        self.folder.joinpath("output").mkdir()
        old = self.folder / "output" / "historic.svg"
        old.write_text("old")
        request = self.request()
        check = self.w.check(request)
        self.assertEqual(check["validation"]["status"], "verified")
        self.assertEqual(len(discover(self.root)[0]["inputs"]), 2)
        saved = self.w.save(request)
        self.assertEqual(saved["validation"]["status"], "verified")
        self.assertEqual(old.read_text(), "old")
        self.assertEqual(self.notes.read_text(), "An editable geometry example.\n")
        self.assertFalse((self.folder / "output" / "accepted.json").exists())
        sources = discover(self.root)[0]["inputs"]
        self.assertFalse(evidence_errors(saved["loaded"]["ir"], sources))
        self.assertEqual(saved["loaded"]["ir"]["entities"][0]["end"], [8,0])
        edit = next(self.folder.glob("workbench-edit-*.json"))
        self.assertEqual(saved["loaded"]["ir"]["entities"][0]["source"], sha(edit.read_bytes()))
        self.assertEqual(json.loads(edit.read_text())["parent"]["sha256"], request["sha256"])
        with self.assertRaises(Conflict):
            self.w.save(request)

    def test_context_change_rejected(self):
        request = self.request()
        self.notes.write_text("changed")
        with self.assertRaises(Conflict):
            self.w.save(request)
        self.assertFalse(list(self.folder.glob("workbench-edit-*")))

    def test_changed_proposal_rejected(self):
        request = self.request()
        (self.folder / "geometry.ir.json").write_bytes(payload({**self.ir, "units":"unitless"}))
        with self.assertRaises(Conflict):
            self.w.save(request)

    def test_invalid_and_noop(self):
        r = self.request()
        r["ir"]["entities"][0]["end"] = [0,0]
        with self.assertRaises(ValueError):
            self.w.save(r)
        r = self.request()
        r["ir"] = copy.deepcopy(self.ir)
        with self.assertRaises(ValueError):
            self.w.save(r)

    def test_new_draft(self):
        (self.folder / "geometry.ir.json").unlink()
        r = self.w.load("CLIP")
        r["ir"]["entities"] = self.ir["entities"]
        r["note"] = "Explore this profile without a measured scale"
        saved = self.w.save(r)
        self.assertEqual(saved["validation"]["status"], "unresolved")
        self.assertFalse(saved["loaded"]["stale"])

    def test_historical_revision_binding(self):
        key = "a"*64
        directory = self.folder / "output" / "revisions" / key
        directory.mkdir(parents=True)
        ir = directory / "geometry.ir.json"
        ir.write_bytes(payload(self.ir))
        rel = ir.relative_to(self.folder).as_posix()
        with self.assertRaises(ValueError):
            self.w.load("CLIP", rel)
        (directory / "manifest.json").write_bytes(payload({"revision":key,
            "geometry":{"files":{"geometry.ir.json":sha(ir.read_bytes())}}}))
        from tooling.geometry_ir import validate
        result = payload(validate(self.ir).to_dict())
        (directory / "geometry.validation.json").write_bytes(result)
        (directory / "manifest.json").write_bytes(payload({"revision":key,
            "geometry":{"files":{"geometry.ir.json":sha(ir.read_bytes()),
                                 "geometry.validation.json":sha(result)}}}))
        r = self.w.load("CLIP",rel)
        self.assertEqual(r["solved_geometry"],self.ir["entities"])
        self.assertFalse(r["stale"])
        r["ir"]["entities"][0]["end"] = [9,0]
        r["note"] = "Branch from historical geometry"
        self.w.save(r)
        self.assertEqual(ir.read_bytes(),payload(self.ir))
        self.assertTrue(self.w.load("CLIP",rel)["stale"])

    def test_create_notes_only_and_append(self):
        created = self.w.create({"workspace":"NEWIDEA","note":"A new design without images."})
        folder = self.root / "inputs" / "NEWIDEA"
        self.assertEqual(list(folder.iterdir()), [folder / "input.md"])
        before = (folder / "input.md").read_bytes()
        self.assertEqual(created["loaded"]["ir"]["entities"], [])
        self.assertEqual(created["loaded"]["ir"]["units"], "unitless")
        with self.assertRaises(Conflict):
            self.w.create({"workspace":"NEWIDEA","note":"Do not overwrite"})
        for name in ("../ESCAPE", "bad", "BAD-NAME", "A B", "A1", ""):
            with self.assertRaises(ValueError):
                self.w.create({"workspace":name,"note":"invalid"})
        with self.assertRaises(ValueError):
            self.w.create({"workspace":"EMPTY","note":"  "})
        request = {"workspace":"NEWIDEA","context_sha256":created["loaded"]["context_sha256"],"note":"## Correction\nUse a different interface."}
        self.w.append_note(request)
        self.assertTrue((folder / "input.md").read_bytes().startswith(before))
        self.assertIn("different interface", (folder / "input.md").read_text())
        with self.assertRaises(Conflict):
            self.w.append_note(request)
        self.assertFalse((folder / "output").exists())

    def test_catalog_and_path_boundaries(self):
        (self.root / "inputs" / "index.html").write_text("editor")
        self.assertEqual([w["name"] for w in self.w.catalog()["workspaces"]], ["CLIP"])
        with self.assertRaises(ValueError):
            self.w.load("CLIP", "../index.html")
        with self.assertRaises(ValueError):
            self.w.image("CLIP","input.md")


if __name__ == "__main__":
    unittest.main()
