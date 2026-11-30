import copy
import hashlib
import json
from pathlib import Path
import unittest

from hypothesis import given, settings, strategies as st

from tooling.geometry_ir import (Code, canonical_hash, context_hash, evidence_errors,
                                 parse, render_svg, render_preview_svg, validate, verify)

SOURCE = "a"*64
CONTEXT = "b"*64
def ent(id, type, **kw):
    return dict(id=id,type=type,confidence=1,source=SOURCE,**kw)
def ref(entity, port=None):
    return dict(entity=entity,**({"port":port} if port else {}))
def con(id,type,*refs,**kw):
    return dict(id=id,type=type,refs=list(refs),confidence=1,source=SOURCE,**kw)
def ir(entities, constraints=(), **kw):
    return dict(schema_version=1,units="mm",context_sha256=CONTEXT,
                entities=entities,constraints=list(constraints),unresolved=[],**kw)
def sketch():
    return ir([ent("a","line",start=[0,0],end=[3,0]),
               ent("b","line",start=[3,0],end=[3,3]),
               ent("c","circle",center=[0,3],radius=1)],
              [con("join","coincident",ref("a","end"),ref("b","start")),
               con("right","perpendicular",ref("a"),ref("b")),
               con("length","distance",ref("a","start"),ref("a","end"),value=3),
               con("same","equal",ref("a"),ref("b"))])
def rename(d):
    d=copy.deepcopy(d)
    mapping={e["id"]:"renamed_"+str(i) for i,e in enumerate(d["entities"])}
    for e in d["entities"]:
        e["id"]=mapping[e["id"]]
    for i,c in enumerate(d["constraints"]):
        c["id"]="constraint_"+str(i)
        c["refs"].reverse()
        for r in c["refs"]:
            r["entity"]=mapping[r["entity"]]
    d["entities"].reverse()
    d["constraints"].reverse()
    d["unresolved"].reverse()
    return d

class GeometryTests(unittest.TestCase):
    def test_verified_and_dof(self):
        d=sketch()
        r=validate(d)
        self.assertEqual(r.status,"verified")
        self.assertEqual(r.dof,6)
        self.assertFalse(verify(d,r.solved_geometry))
        self.assertEqual(r.to_dict(),validate(d).to_dict())

    def test_repair(self):
        d=sketch()
        d["entities"][1]["start"]=[3.2,.2]
        d["entities"][1]["end"]=[3.3,3.1]
        r=validate(d)
        self.assertEqual(r.status,"verified")
        self.assertFalse(verify(d,r.solved_geometry))

    def test_corrupted_solution(self):
        d=sketch()
        r=validate(d)
        next(e for e in r.solved_geometry if e["id"]=="a")["end"][0]+=2
        self.assertTrue(verify(d,r.solved_geometry))

    def test_unknown_never_solved(self):
        d=sketch()
        d["unresolved"]=[dict(quantity="actual slot width",source=SOURCE,confidence=.2)]
        self.assertEqual(validate(d).status,"unresolved")
        self.assertIsNone(validate(d).solved_geometry)
        self.assertEqual(validate(d).errors[0].code,Code.UNRESOLVED)

    def test_unitless(self):
        d=ir([ent("a","line",start=[0,0],end=[2,0])])
        d["units"]="unitless"
        self.assertEqual(validate(d).errors[0].code,Code.UNKNOWN_SCALE)

    def test_invalids(self):
        cases=[]
        d=sketch(); d["constraints"][2].pop("source"); cases.append((d,Code.UNSOURCED_DIMENSION))
        d=sketch(); d["entities"][1]["id"]="a"; cases.append((d,Code.DUPLICATE_ID))
        d=sketch(); d["constraints"][0]["refs"][0]["entity"]="missing"; cases.append((d,Code.DANGLING_ID))
        d=sketch(); d["constraints"][0]["refs"][0]["port"]="center"; cases.append((d,Code.INVALID_REFERENCE))
        d=sketch(); d["entities"][0]["end"]=[0,0]; cases.append((d,Code.DEGENERATE))
        d=sketch(); d["entities"][0]["end"]=[float("nan"),0]; cases.append((d,Code.MALFORMED_JSON))
        d=sketch(); d["entities"][0]["end"]=[float("inf"),0]; cases.append((d,Code.MALFORMED_JSON))
        d=sketch(); d["entities"][0]["end"]=[1e9,0]; cases.append((d,Code.MALFORMED_JSON))
        d=sketch(); d["schema_version"]=2; cases.append((d,Code.UNSUPPORTED_VERSION))
        cases.extend([("{",Code.MALFORMED_JSON),('{"schema_version":1,"schema_version":1}',Code.MALFORMED_JSON)])
        for value,code in cases:
            with self.subTest(code=code):
                self.assertEqual(validate(value).errors[0].code,code)

    def test_contradictory_and_redundant(self):
        d=sketch()
        d["constraints"].append(con("opposite","parallel",ref("a"),ref("b")))
        self.assertEqual(validate(d).status,"unsolved")
        d=sketch()
        d["constraints"].append(con("length2","distance",ref("a","start"),ref("a","end"),value=3))
        r=validate(d)
        self.assertEqual(r.status,"verified")
        self.assertEqual(len(r.redundant_constraints),1)

    def test_all_constraint_families(self):
        d=ir([ent("l","line",start=[0,0],end=[4,0]),ent("m","line",start=[0,2],end=[4,2]),
              ent("v","line",start=[4,0],end=[4,4]),ent("c","circle",center=[2,1],radius=1),
              ent("a","arc",center=[4,1],start=[5,1],end=[4,2])],
             [con("h","horizontal",ref("l")),con("vert","vertical",ref("v")),
              con("p","parallel",ref("l"),ref("m")),con("t","tangent",ref("l"),ref("c"),mode="support"),
              con("t2","tangent",ref("c"),ref("a"),mode="external"),
              con("r","equal",ref("c"),ref("a"))])
        r=validate(d)
        self.assertEqual(r.status,"verified")
        self.assertFalse(verify(d,r.solved_geometry))
        damaged=copy.deepcopy(r.solved_geometry)
        next(e for e in damaged if e["id"]=="a")["end"]=[4,2.2]
        self.assertTrue(verify(d,damaged))
        self.assertIn("<path",render_svg(d))

    def test_internal_tangent_and_coincident_rejected(self):
        d=ir([ent("a","circle",center=[0,0],radius=3),ent("b","circle",center=[2,0],radius=1)],
             [con("t","tangent",ref("a"),ref("b"),mode="internal")])
        self.assertEqual(validate(d).status,"verified")
        d["entities"][1]["center"]=[0,0]
        d["entities"][1]["radius"]=3
        self.assertTrue(verify(d,d["entities"]))

    def test_hash_ambiguity_and_limit(self):
        d=ir([ent("a","line",start=[0,0],end=[1,0]),ent("b","line",start=[0,0],end=[1,0]),
              ent("c","line",start=[0,1],end=[1,1])],
             [con("p","parallel",ref("a"),ref("c"))])
        self.assertEqual(canonical_hash(d),canonical_hash(rename(d)))
        d["entities"]=[ent("x"+str(i),"line",start=[0,0],end=[1,0]) for i in range(8)]
        d["constraints"]=[]
        self.assertEqual(validate(d).errors[0].code,Code.RESOURCE_LIMIT)

    def test_evidence(self):
        sources=[{"path":"input.md","sha256":SOURCE}]
        d=sketch()
        d["context_sha256"]=context_hash(sources)
        self.assertFalse(evidence_errors(d,sources))
        self.assertEqual(evidence_errors(d,sources+[{"path":"new.jpg","sha256":CONTEXT}])[0].code,Code.STALE_CONTEXT)
        d["entities"][0]["source"]=CONTEXT
        self.assertEqual(evidence_errors(d,sources)[0].code,Code.UNKNOWN_SOURCE)

    def test_preview_fits_far_geometry_and_rejects_corruption(self):
        d=ir([ent("a","line",start=[1000,2000],end=[1050,2000])],
             [con("h","horizontal",ref("a"))])
        result=validate(d)
        preview=render_preview_svg(d,result.solved_geometry)
        self.assertIn('viewBox="992.5 -2007.5 65 15.00001"',preview)
        result.solved_geometry[0]["end"]=[1050,2002]
        with self.assertRaises(ValueError):
            render_preview_svg(d,result.solved_geometry)

    def test_direct_curve_invariants(self):
        e=ent("ellipse","ellipse",center=[0,0],major_axis=[4,0],ratio=.5,start_param=0,sweep=6.283185307179586)
        s=ent("spline","spline",degree=2,control_points=[[0,0],[1,2],[2,0]],knots=[0,0,0,1,1,1],weights=[1,1,1])
        d=ir([e,s])
        result=validate(d)
        self.assertEqual(result.status,"verified")
        self.assertEqual(result.dof,0)
        self.assertEqual(canonical_hash(d),canonical_hash(rename(d)))
        self.assertIn("<polyline",render_svg(d))
        next(x for x in result.solved_geometry if x["id"]=="spline")["control_points"][1][1]=9
        self.assertTrue(verify(d,result.solved_geometry))
        bad=copy.deepcopy(d);bad["entities"][1]["degree"]=2.0
        self.assertEqual(validate(bad).status,"invalid")
        bad=copy.deepcopy(d);bad["constraints"]=[con("c","horizontal",ref("ellipse"))]
        self.assertEqual(validate(bad).errors[0].code,Code.INVALID_REFERENCE)

    def test_golden(self):
        folder=Path(__file__).with_name("fixtures")
        d=json.loads((folder/"geometry-line.json").read_text())
        self.assertEqual(canonical_hash(d),(folder/"geometry-line.sha256").read_text().strip())
        self.assertEqual(render_svg(d),(folder/"geometry-line.svg").read_text())

    @settings(max_examples=25,deadline=None)
    @given(st.integers(-30,30),st.integers(-30,30),st.integers(1,12))
    def test_solvable_property(self,x,y,n):
        d=sketch()
        for e in d["entities"]:
            for field in ("start","end","center"):
                if field in e:
                    p,q=e[field]
                    e[field]=[n*p+x,n*q+y]
            if "radius" in e:
                e["radius"]*=n
        for c in d["constraints"]:
            if "value" in c:
                c["value"]*=n
        result=validate(d)
        self.assertEqual(result.status,"verified")
        self.assertEqual(result.dof,6)
        self.assertFalse(verify(d,result.solved_geometry))
        self.assertEqual(canonical_hash(d),canonical_hash(rename(d)))
        self.assertEqual(result.to_dict(),validate(d).to_dict())

    def test_rotate_intrinsic(self):
        d=sketch()
        for e in d["entities"]:
            for f in ("start","end","center"):
                if f in e:
                    x,y=e[f]
                    e[f]=[-y,x]
        self.assertEqual(validate(d).dof,validate(sketch()).dof)
        self.assertEqual(validate(d).status,"verified")

    def test_near_degenerate(self):
        d=ir([ent("a","line",start=[0,0],end=[1e-8,0])])
        self.assertEqual(validate(d).errors[0].code,Code.DEGENERATE)

    @settings(max_examples=100,deadline=None)
    @given(st.binary(max_size=512))
    def test_parser_fuzz(self,raw):
        d,errors=parse(raw)
        self.assertTrue(d is not None or errors)
        self.assertTrue(all(isinstance(e.code,Code) for e in errors))

    @settings(max_examples=100,deadline=None)
    @given(st.recursive(st.none()|st.booleans()|st.integers()|st.text(max_size=30),
           lambda children:st.lists(children,max_size=4)|st.dictionaries(st.text(max_size=15),children,max_size=4),max_leaves=15))
    def test_structured_parser_fuzz(self,raw):
        d,errors=parse(raw)
        self.assertTrue(d is not None or errors)


if __name__=="__main__":
    unittest.main()
