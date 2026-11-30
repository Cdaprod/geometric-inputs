import json
from pathlib import Path
import tempfile
import unittest
from PIL import Image, ImageDraw
from tooling.reconcile import reconcile
from tooling.constraints import gate


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "inputs" / "CLIP"
        self.folder.mkdir(parents=True)
        self.notes = self.folder / "input.md"
        self.notes.write_text("# Clip\n")
        self.image("ref.png")

    def image(self, name, offset=0):
        image = Image.new("RGB", (128, 128), "white")
        ImageDraw.Draw(image).rectangle((15 + offset, 20, 70 + offset, 90), outline="black", width=3)
        image.save(self.folder / name)

    def run_once(self):
        return reconcile(self.root, 128)["workspaces"][0]

    def accept(self, revision):
        (self.folder / "output" / "accepted.json").write_text(json.dumps({"revision": revision}))

    def test_repeat_and_output_only(self):
        a = self.run_once()
        (self.folder / "output" / "manual.svg").write_text("extra")
        self.assertEqual(a, self.run_once())

    def test_append_notes_reuses_controls(self):
        a = self.run_once()
        self.accept(a["revision"])
        self.assertEqual(self.run_once()["status"], "accepted")
        with self.notes.open("a") as f:
            f.write("## Correction\nMake the jaws symmetric.\n")
        b = self.run_once()
        self.assertNotEqual(a["revision"], b["revision"])
        self.assertEqual(a["controls"], b["controls"])
        self.assertEqual(b["changes_from_accepted"]["modified"], ["input.md"])
        self.assertEqual(b["accepted_revision"], a["revision"])
        self.assertTrue((self.folder / a["manifest"]).is_file())

    def test_new_image_reuses_existing(self):
        a = self.run_once()
        self.accept(a["revision"])
        self.image("side.png", 10)
        b = self.run_once()
        self.assertEqual(a["controls"][0], b["controls"][0])
        self.assertEqual(b["changes_from_accepted"]["added"], ["side.png"])
        self.assertEqual(len(b["controls"]), 2)

    def test_deleted_reference_preserves_history(self):
        a = self.run_once()
        self.accept(a["revision"])
        (self.folder / "ref.png").unlink()
        b = self.run_once()
        self.assertEqual(b["status"], "awaiting_reference")
        self.assertEqual(b["changes_from_accepted"]["removed"], ["ref.png"])
        self.assertTrue((self.folder / a["manifest"]).is_file())

    def test_bad_baseline_is_rejected(self):
        self.run_once()
        self.accept("0" * 64)
        with self.assertRaises(ValueError):
            self.run_once()

    def test_cache_corruption_is_rejected(self):
        a = self.run_once()
        path = (self.folder / a["controls"][0]["manifest"]).parent / "edges.png"
        path.write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            self.run_once()

    def test_unsupported_camera_reported(self):
        (self.folder / "camera.heic").write_bytes(b"fixture")
        self.assertEqual(self.run_once()["status"], "blocked")

    def test_gate_is_explicit(self):
        self.image("shift.png", 30)
        self.assertTrue(gate(self.folder / "ref.png", self.folder / "ref.png", .01, 128)["pass"])
        self.assertFalse(gate(self.folder / "ref.png", self.folder / "shift.png", .01, 128)["pass"])
        (self.folder / "constraints-gates.json").write_text(json.dumps([
            {"reference": "ref.png", "generated": "shift.png", "max_chamfer": .01}]))
        self.assertEqual(self.run_once()["status"], "blocked")


if __name__ == "__main__":
    unittest.main()
