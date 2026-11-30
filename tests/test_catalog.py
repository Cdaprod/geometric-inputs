import json
from pathlib import Path
import tempfile
import unittest

from tooling.catalog import build, files


class CatalogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "inputs" / "NEWIDEA"
        self.folder.mkdir(parents=True)
        (self.folder / "input.md").write_text("Concept </script> and \u03c0\n", encoding="utf-8")

    def test_notes_only_and_stable(self):
        a = files(self.root)
        for name, content in a.items():
            (self.root / "inputs" / name).write_text(content, encoding="utf-8")
        self.assertEqual(a, files(self.root))
        data = json.loads(a["catalog.json"])
        w = data["workspaces"][0]
        self.assertEqual(w["name"], "NEWIDEA")
        self.assertEqual(w["notes"], "Concept </script> and \u03c0\n")
        self.assertEqual(w["images"], [])
        self.assertEqual(w["outputs"], [])
        wrapper = a["catalog.js"].removeprefix("globalThis.GEOMETRIC_CATALOG = JSON.parse(").removesuffix(");\n")
        self.assertEqual(json.loads(json.loads(wrapper)), data)

    def test_changes_and_outputs(self):
        a = build(self.root)
        (self.folder / "ref.png").write_bytes(b"reference")
        b = build(self.root)
        self.assertNotEqual(a["inventory_sha256"], b["inventory_sha256"])
        self.assertEqual(b["workspaces"][0]["images"], ["ref.png"])
        out = self.folder / "output" / "revisions" / ("a"*64)
        out.mkdir(parents=True)
        (out / "geometry.ir.json").write_text('{"schema_version":1}')
        (out / "geometry.preview.svg").write_text("<svg/>")
        c = build(self.root)["workspaces"][0]
        self.assertEqual(c["choices"][0]["draft"], {"schema_version":1})
        self.assertTrue(c["previews"][0].endswith("geometry.preview.svg"))
        self.assertEqual(len(c["inputs"]), 2)
        self.assertEqual(len(c["artifacts"]), 2)

    def test_malformed_inline_is_not_executed(self):
        (self.folder / "geometry.ir.json").write_text("not json")
        self.assertIsNone(build(self.root)["workspaces"][0]["choices"][0]["draft"])


if __name__ == "__main__":
    unittest.main()
