import json
from pathlib import Path
import tempfile
import unittest
import ezdxf

from tooling.dxf_ingest import ingest
from tooling.inputs import file_hash
from tooling.catalog import build
from tooling.workbench import Workbench
from tooling.geometry_ir import validate, evidence_errors
from tooling.inputs import discover

class DXFTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.root=Path(t.name);self.folder=self.root/"inputs"/"CLIP";self.folder.mkdir(parents=True)
    def save(self,doc,name="part.dxf"):
        p=self.folder/name;doc.saveas(p);return p
    def result(self):
        row=ingest(self.root)["sources"][0]
        self.assertEqual(row["status"],"imported")
        dest=(self.folder/row["manifest"]).parent
        return dest,json.loads((dest/"metadata.json").read_text())
    def test_bulge_units_layers_and_editor(self):
        d=ezdxf.new("R2010",units=1)
        d.layers.new("PROFILE")
        m=d.modelspace()
        m.add_lwpolyline([(0,0,0),(2,0,1),(2,2,0),(0,2,0)],format="xyb",close=True,dxfattribs={"layer":"PROFILE"})
        m.add_circle((1,1),.25)
        p=self.save(d,"part.DXF");h=file_hash(p)
        dest,meta=self.result()
        self.assertEqual(meta["mm_per_source_unit"],25.4)
        self.assertEqual(len(meta["explicit_closed_entities"]),2)
        self.assertTrue(meta["draft_available"])
        ir=json.loads((dest/"geometry.draft.json").read_text())
        self.assertEqual([e["type"] for e in ir["entities"]].count("arc"),1)
        self.assertAlmostEqual(next(e["radius"] for e in ir["entities"] if e["type"]=="circle"),6.35)
        self.assertEqual(validate(ir).status,"verified")
        self.assertFalse(evidence_errors(ir,discover(self.root)[0]["inputs"]))
        path=(dest/"geometry.draft.json").relative_to(self.folder).as_posix()
        self.assertEqual(Workbench(self.root).load("CLIP",path)["ir"],ir)
        self.assertIn(path,[x["path"] for x in build(self.root)["workspaces"][0]["choices"]])
        self.assertEqual(file_hash(p),h)
        self.assertEqual(self.result()[0],dest)
        (self.folder/"input.md").write_text("Change requested")
        new,_=self.result()
        self.assertNotEqual(new,dest)
        self.assertTrue(dest.exists())
        self.assertEqual(len(build(self.root)["workspaces"][0]["dxf_inspections"]),1)
    def test_unknown_units_and_unsupported(self):
        d=ezdxf.new("R2010",units=0)
        d.modelspace().add_line((0,0),(10,0));self.save(d)
        dest,meta=self.result()
        self.assertEqual(meta["units"],"unitless")
        self.assertEqual(validate(json.loads((dest/"geometry.draft.json").read_text())).status,"unresolved")
        d.modelspace().add_ellipse((4,4),major_axis=(2,0),ratio=.5)
        self.save(d)
        dest,meta=self.result()
        self.assertTrue(meta["draft_available"])
        self.assertEqual(json.loads((dest/"geometry.draft.json").read_text())["entities"][1]["type"],"ellipse")
        self.assertEqual(meta["native_curves"][0]["parameters"]["ratio"],.5)
    def test_tilt_and_bad_file(self):
        d=ezdxf.new("R2010",units=4)
        d.modelspace().add_line((0,0,2),(1,1,3))
        self.save(d)
        dest,meta=self.result()
        self.assertFalse(meta["draft_available"])
        (self.folder/"bad.dxf").write_text("not dxf")
        self.assertEqual(ingest(self.root)["sources"][0]["status"],"blocked")
    def test_nested_uniform_block_and_dimensioned_preview(self):
        d=ezdxf.new("R2010",units=4)
        b=d.blocks.new("SQUARE")
        b.add_lwpolyline([(0,0),(10,0),(10,10),(0,10)],close=True)
        parent=d.blocks.new("PARENT")
        parent.add_blockref("SQUARE",(5,0))
        d.layers.new("PROFILE")
        d.modelspace().add_blockref("PARENT",(20,30),dxfattribs={"xscale":2,"yscale":2,"rotation":90,"layer":"PROFILE"})
        self.save(d)
        dest,meta=self.result()
        self.assertTrue(meta["draft_available"])
        self.assertEqual(meta["profile_topology"]["status"],"closed_nonintersecting")
        self.assertEqual(meta["entities"][0]["layer"],"PROFILE")
        self.assertEqual(meta["entities"][0]["block_path"],["PARENT","SQUARE"])
        self.assertIn("20 mm",(dest/"dimensioned.svg").read_text())
        self.assertTrue(build(self.root)["workspaces"][0]["dxf_inspections"][0]["dimensioned"])
    def test_nonuniform_block_preserves_ellipse(self):
        d=ezdxf.new("R2010",units=4)
        b=d.blocks.new("C")
        b.add_circle((0,0),2)
        d.modelspace().add_blockref("C",(0,0),dxfattribs={"xscale":2})
        self.save(d)
        dest,meta=self.result()
        self.assertTrue(meta["draft_available"])
        e=json.loads((dest/"geometry.draft.json").read_text())["entities"][0]
        self.assertEqual(e["type"],"ellipse")
        self.assertAlmostEqual(e["ratio"],.5)
        self.assertAlmostEqual(__import__("math").hypot(*e["major_axis"]),4)
    def test_rational_spline_import(self):
        d=ezdxf.new("R2010",units=4)
        d.modelspace().add_rational_spline([(0,0),(5,8),(10,0)],[1,.7,1],degree=2,knots=[0,0,0,1,1,1])
        self.save(d)
        dest,meta=self.result()
        self.assertTrue(meta["draft_available"])
        e=json.loads((dest/"geometry.draft.json").read_text())["entities"][0]
        self.assertEqual(e["type"],"spline")
        self.assertEqual(e["weights"],[1,.7,1])
        self.assertEqual(e["knots"],[0,0,0,1,1,1])
    def test_fit_only_candidate_requires_confirmation(self):
        d=ezdxf.new("R2010",units=4)
        d.modelspace().add_spline([(0,0),(3,5),(7,4),(10,0)])
        self.save(d)
        dest,meta=self.result()
        self.assertTrue(meta["draft_available"])
        ir=json.loads((dest/"geometry.draft.json").read_text())
        self.assertEqual(ir["entities"][0]["confidence"],.5)
        self.assertEqual(validate(ir).status,"unresolved")
        self.assertTrue(meta["reconstructed_fit_splines"])
    def test_closed_spline_candidate(self):
        d=ezdxf.new("R2010",units=4)
        d.modelspace().add_spline().set_closed([(0,0,0),(10,0,0),(10,10,0),(0,10,0)],degree=2)
        self.save(d)
        dest,meta=self.result()
        self.assertTrue(meta["draft_available"],meta)
        ir=json.loads((dest/"geometry.draft.json").read_text())
        from tooling.exact_curves import evaluate
        import math
        self.assertLess(math.dist(evaluate(ir["entities"][0],0),evaluate(ir["entities"][0],1)),1e-6)
    def test_mirrored_block_line(self):
        d=ezdxf.new("R2010",units=4)
        b=d.blocks.new("M");b.add_line((1,2),(3,4))
        d.modelspace().add_blockref("M",(10,0),dxfattribs={"xscale":-1})
        self.save(d)
        dest,meta=self.result()
        self.assertTrue(meta["draft_available"])
        e=json.loads((dest/"geometry.draft.json").read_text())["entities"][0]
        self.assertEqual(e["start"],[9,2]);self.assertEqual(e["end"],[7,4])
    def test_dimension_mapping_and_native_drawing(self):
        d=ezdxf.new("R2010",units=4)
        m=d.modelspace();m.add_line((0,0),(10,0))
        m.add_aligned_dim(p1=(0,0),p2=(10,0),distance=2).render()
        self.save(d)
        dest,meta=self.result()
        candidate=meta["dimensions"][0]["distance_candidate"]
        self.assertEqual(candidate["value"],10)
        self.assertEqual(candidate["refs"],[[{"entity":"dxf1","port":"start"}],[{"entity":"dxf1","port":"end"}]])
        ir=json.loads((dest/"geometry.draft.json").read_text())
        self.assertEqual(ir["constraints"],[])
        native=ezdxf.readfile(dest/"dimensioned.dxf")
        self.assertEqual(native.units,4)
        self.assertEqual(float(native.modelspace().query("DIMENSION")[0].get_measurement()),10)
    def test_negative_bulge_and_ocs(self):
        d=ezdxf.new("R2010",units=4)
        d.modelspace().add_lwpolyline([(0,0,-1),(10,0,0)],format="xyb")
        d.modelspace().add_arc((10,10),3,0,90,dxfattribs={"extrusion":(0,0,-1)})
        self.save(d)
        dest,meta=self.result()
        self.assertTrue(meta["draft_available"])
        ir=json.loads((dest/"geometry.draft.json").read_text())
        self.assertEqual(validate(ir).status,"verified")
        self.assertEqual(ir["entities"][1]["center"],[-10,10])
        self.assertAlmostEqual(ir["entities"][1]["start"][0],-10)
        self.assertAlmostEqual(ir["entities"][1]["start"][1],13)
if __name__=="__main__":unittest.main()
