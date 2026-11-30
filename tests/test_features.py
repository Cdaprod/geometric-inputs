import json
import math
import tempfile
import unittest
from pathlib import Path
from tooling import geometry_ir as gir
from tooling.features import construct,realize
from tooling.inputs import discover,file_hash
from tooling.reconcile import reconcile

def fixture():
    meta=dict(source="a"*64,confidence=1)
    pts=[[0,0],[20,0],[20,10],[0,10]]
    es=[dict(id="edge"+str(i),type="line",start=p,end=pts[(i+1)%4],**meta) for i,p in enumerate(pts)]
    es.append(dict(id="hole",type="circle",center=[10,5],radius=2,**meta))
    es.append(dict(id="guide",type="line",start=[0,5],end=[20,5],construction=True,**meta))
    ir=dict(schema_version=1,units="mm",context_sha256="b"*64,entities=es,constraints=[],unresolved=[])
    op=dict(schema_version=1,type="extrude",height_mm=5,outer=["edge"+str(i) for i in range(4)],holes=[["hole"]])
    return ir,op
class FeatureTests(unittest.TestCase):
    def test_hole_solid(self):
        ir,op=fixture()
        with tempfile.TemporaryDirectory() as tmp:
            info=construct(ir,gir.validate(ir).solved_geometry,op,Path(tmp))
            self.assertAlmostEqual(info["volume_mm3"],(200-4*math.pi)*5,places=5)
            self.assertTrue(info["roundtrip_verified"])
            self.assertFalse(info["manufacturing_approved"])
    def test_open_and_outside(self):
        ir,op=fixture()
        ir["entities"][4]["center"]=[40,5]
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):construct(ir,gir.validate(ir).solved_geometry,op,Path(tmp))
        ir,op=fixture();op["outer"].pop()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):construct(ir,gir.validate(ir).solved_geometry,op,Path(tmp))
    def test_pipeline(self):
        ir,op=fixture()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);folder=root/"inputs"/"TEST";folder.mkdir(parents=True)
            src=folder/"feature.json";src.write_text(json.dumps(op))
            ir["context_sha256"]=gir.context_hash(discover(root)[0]["inputs"])
            for e in ir["entities"]:e["source"]=file_hash(src)
            (folder/"geometry.ir.json").write_text(json.dumps(ir))
            report=reconcile(root,128)
            a=realize(root,report)
            self.assertEqual(a["features"][0]["status"],"candidate")
            self.assertEqual(a,realize(root,report))
            self.assertFalse((folder/"output/accepted.json").exists())
if __name__=="__main__":unittest.main()
