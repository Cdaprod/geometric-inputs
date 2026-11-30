import copy
import json
from pathlib import Path
import tempfile
import unittest

from tooling import geometry_ir as gir
from tooling.cad_realize import export_geometry, realize
from tooling.inputs import discover, file_hash
from tooling.reconcile import reconcile


class CADTests(unittest.TestCase):
    def fixture(self):
        sha="a"*64
        return {"schema_version":1,"units":"mm","context_sha256":"b"*64,
                "entities":[{"id":"line","type":"line","start":[1,2],"end":[6,7],"confidence":1,"source":sha},
                            {"id":"circle","type":"circle","center":[20,8],"radius":3,"confidence":1,"source":sha},
                            {"id":"arc","type":"arc","center":[10,10],"start":[15,10],"end":[10,5],"confidence":1,"source":sha}],
                "constraints":[],"unresolved":[]}

    def test_export_roundtrip(self):
        d=self.fixture()
        result=gir.validate(d)
        self.assertEqual(result.status,"verified")
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)
            checked=export_geometry(d,result.solved_geometry,out)
            self.assertTrue(checked["roundtrip_verified"])
            self.assertFalse(checked["solid"])
            self.assertEqual(checked["entity_count"],3)
            self.assertTrue((out/"geometry.step").is_file())
            self.assertTrue((out/"geometry.dxf").is_file())
            self.assertEqual(json.loads((out/"geometry.solved.json").read_text())["units"],"mm")
            with self.assertRaises(ValueError):
                export_geometry(d,result.solved_geometry,out)

    def test_exact_curves_roundtrip(self):
        import math
        d=self.fixture()
        meta={"source":"a"*64,"confidence":1}
        d["entities"]=[{"id":"ellipse","type":"ellipse","center":[0,0],"major_axis":[4,3],"ratio":.5,"start_param":.3,"sweep":4.,**meta},
                       {"id":"spline","type":"spline","degree":2,"control_points":[[0,0],[5,10],[10,0]],"knots":[0,0,0,1,1,1],"weights":[1,.7,1],**meta}]
        result=gir.validate(d)
        self.assertEqual(result.status,"verified")
        self.assertEqual(result.dof,0)
        self.assertIn(gir.Code.DIRECT_CURVES,[x.code for x in result.errors])
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(export_geometry(d,result.solved_geometry,Path(tmp))["roundtrip_verified"])
        next(e for e in result.solved_geometry if e["id"]=="ellipse")["center"]=[1,1]
        self.assertTrue(gir.verify(d,result.solved_geometry))

    def test_reject_unitless_and_corruption(self):
        d=self.fixture()
        result=gir.validate(d)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                export_geometry({**d,"units":"unitless"},result.solved_geometry,Path(tmp))
            bad=copy.deepcopy(result.solved_geometry)
            next(e for e in bad if e["id"]=="arc")["end"]=[10,4]
            with self.assertRaises(ValueError):
                export_geometry(d,bad,Path(tmp))

    def test_reconcile_realize_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/"inputs"/"PLATE"
            folder.mkdir(parents=True)
            notes=folder/"input.md"
            notes.write_text("Synthetic metric fixture")
            d=self.fixture()
            d["context_sha256"]=gir.context_hash(discover(root)[0]["inputs"])
            for e in d["entities"]:
                e["source"]=file_hash(notes)
            (folder/"geometry.ir.json").write_text(json.dumps(d))
            report=reconcile(root,128)
            a=realize(root,report)
            self.assertEqual(len(a["realizations"]),1)
            manifest=root/a["realizations"][0]["manifest"]
            self.assertEqual(a,realize(root,reconcile(root,128)))
            (manifest.parent/"geometry.dxf").write_text("corrupt")
            with self.assertRaises(ValueError):
                realize(root,report)


if __name__=="__main__":
    unittest.main()
