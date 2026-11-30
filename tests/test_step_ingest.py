import json
from pathlib import Path
import tempfile
import unittest

import cadquery as cq
from tooling.inputs import file_hash
from tooling.step_ingest import ingest
from tooling.catalog import build
from tooling.context_pack import build as context


class StepInputTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        self.folder=self.root/"inputs"/"CLIP"
        self.folder.mkdir(parents=True)

    def test_solid_only_input_and_cache(self):
        p=self.folder/"part.STEP"
        cq.exporters.export(cq.Workplane("XY").box(20,10,5),str(p),exportType="STEP")
        sha=file_hash(p)
        from tooling.reconcile import reconcile
        self.assertEqual(reconcile(self.root,128)["workspaces"][0]["status"],"native_cad_input")
        a=ingest(self.root)
        row=a["sources"][0]
        self.assertEqual(row["status"],"imported")
        target=(self.folder/row["manifest"]).parent
        meta=json.loads((target/"metadata.json").read_text())
        self.assertEqual(meta["topology"]["solids"],1)
        self.assertEqual(meta["topology"]["faces"],6)
        for actual,expected in zip(meta["bounds"]["size"],[20,10,5]):
            self.assertAlmostEqual(actual,expected,places=5)
        self.assertAlmostEqual(meta["sum_solid_volumes_mm3"],1000,places=5)
        self.assertIn("Isometric",(target/"step.preview.svg").read_text())
        self.assertEqual(file_hash(p),sha)
        self.assertEqual(a,ingest(self.root))
        (self.folder/"input.md").write_text("New instruction")
        self.assertEqual(a,ingest(self.root))
        w=build(self.root)["workspaces"][0]
        self.assertEqual(w["cad_sources"][0]["path"],"part.STEP")
        self.assertEqual(w["step_inspections"][0]["metadata"]["topology"]["solids"],1)
        self.assertTrue(any(x.endswith("/step.preview.svg") for x in w["previews"]))
        self.assertEqual(context(self.root,"CLIP")["cad_sources"][0]["sha256"],sha)
        (target/"metadata.json").write_text("corrupt")
        with self.assertRaises(ValueError):
            ingest(self.root)

    def test_replaced_source_has_new_inspection_and_old_history(self):
        p=self.folder/"part.step"
        cq.exporters.export(cq.Workplane("XY").box(10,10,5),str(p))
        a=ingest(self.root)["sources"][0]
        cq.exporters.export(cq.Workplane("XY").box(15,10,5),str(p))
        b=ingest(self.root)["sources"][0]
        self.assertNotEqual(a["source_sha256"],b["source_sha256"])
        self.assertTrue((self.folder/a["manifest"]).is_file())
        w=build(self.root)["workspaces"][0]
        self.assertEqual(len(w["step_inspections"]),1)
        self.assertEqual(w["step_inspections"][0]["source_sha256"],b["source_sha256"])

    def test_wire_only_and_bad_input(self):
        p=self.folder/"line.stp"
        cq.exporters.export(cq.Edge.makeLine(cq.Vector(0,0,0),cq.Vector(2,3,4)),str(p),exportType="STEP")
        (self.folder/"broken.step").write_text("not a step")
        a=ingest(self.root)["sources"]
        self.assertEqual(a[0]["status"],"blocked")
        self.assertEqual(a[1]["status"],"imported")
        m=json.loads(((self.folder/a[1]["manifest"]).parent/"metadata.json").read_text())
        self.assertEqual(m["topology"]["solids"],0)
        self.assertIsNone(m["sum_solid_volumes_mm3"])


if __name__=="__main__":
    unittest.main()
