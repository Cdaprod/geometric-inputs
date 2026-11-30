"""Explicit, source-bound planar extrusion. Never infer thickness or fabrication intent."""
from __future__ import annotations
import json
import math
from pathlib import Path
import shutil
import tempfile

import cadquery as cq
from OCP.BRepClass import BRepClass_FaceClassifier
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_IN

from tooling import geometry_ir as gir, profile_topology as topo
from tooling.cad_realize import v, signature
from tooling.inputs import discover, file_hash, ROOT
from tooling.constraints import digest

TOL=1e-6

def request(raw):
    if len(raw)>16000:raise ValueError("feature request exceeds limit")
    d=json.loads(raw)
    if not isinstance(d,dict) or set(d)!={"schema_version","type","height_mm","outer","holes"} or type(d["schema_version"]) is not int or d["schema_version"]!=1 or d["type"]!="extrude":
        raise ValueError("expected explicit extrusion request")
    h=d["height_mm"]
    if type(h) not in (int,float) or not math.isfinite(h) or not 1e-5<=h<=10000:raise ValueError("invalid extrusion height")
    if not isinstance(d["holes"],list) or len(d["holes"])>16:raise ValueError("invalid holes")
    groups=[d["outer"],*d["holes"]]
    if any(not isinstance(g,list) or not g or len(g)>32 or any(not isinstance(x,str) or not x for x in g) for g in groups):raise ValueError("invalid profile identity")
    ids=[i for g in groups for i in g]
    if len(ids)!=len(set(ids)):raise ValueError("duplicate profile entity")
    return d

def edge(e):
    if e["type"]=="line":return cq.Edge.makeLine(v(e["start"]),v(e["end"]))
    if e["type"]=="circle":return cq.Edge.makeCircle(e["radius"],v(e["center"]))
    if e["type"]=="arc":return cq.Edge.makeThreePointArc(v(e["start"]),v(signature(e)[5]),v(e["end"]))
    raise ValueError("feature profile supports line, arc and circle only")

def inside(face,point):
    q=point.toTuple()
    return BRepClass_FaceClassifier(face.wrapped,gp_Pnt(*q),TOL).State()==TopAbs_IN

def construct(ir,solved,operation,out):
    op=request(json.dumps(operation).encode())
    if ir["units"]!="mm" or ir["unresolved"] or gir.verify(ir,solved):raise ValueError("verified metric geometry required")
    es={e["id"]:e for e in solved if not e.get("construction",False)}
    groups=[op["outer"],*op["holes"]]
    if {i for g in groups for i in g}!=set(es):raise ValueError("explicit profile groups must cover every non-construction entity")
    report=topo.analyze(list(es.values()),"mm")
    if report["status"]!="closed_nonintersecting":raise ValueError("profile is not closed and nonintersecting")
    if {frozenset(c["entities"]) for c in report["components"]}!={frozenset(g) for g in groups}:raise ValueError("profile group mismatch")
    wires=[];faces=[]
    for group in groups:
        w=cq.Wire.assembleEdges([edge(es[i]) for i in group])
        if not w.isValid() or not w.IsClosed():raise ValueError("invalid closed wire")
        face=cq.Face.makeFromWires(w)
        if not face.isValid() or face.Area()<=TOL:raise ValueError("invalid planar face")
        wires.append(w);faces.append(face)
    for i in range(1,len(wires)):
        p=wires[i].Edges()[0].startPoint()
        if not inside(faces[0],p):raise ValueError("hole outside outer profile")
        for j in range(1,i):
            if inside(faces[j],p) or inside(faces[i],wires[j].Edges()[0].startPoint()):
                raise ValueError("nested holes unsupported")
    face=cq.Face.makeFromWires(wires[0],wires[1:])
    expected=faces[0].Area()-sum(f.Area() for f in faces[1:])
    if expected<=TOL or not face.isValid() or abs(face.Area()-expected)>max(TOL,expected*1e-8):raise ValueError("face area mismatch")
    h=op["height_mm"]
    solid=cq.Solid.extrudeLinear(wires[0],wires[1:],cq.Vector(0,0,h))
    volume=expected*h
    def check(s):
        if not s.isValid() or len(s.Solids())!=1 or abs(s.Volume()-volume)>max(TOL,volume*1e-8):
            raise ValueError("solid validity or volume mismatch")
        b=s.BoundingBox()
        if abs(b.zmin)>TOL or abs(b.zmax-h)>TOL:raise ValueError("extrusion bounds mismatch")
        return [b.xmin,b.ymin,b.zmin,b.xmax,b.ymax,b.zmax]
    bounds=check(solid)
    out.mkdir(parents=True,exist_ok=True)
    cq.exporters.export(face,str(out/"profile.face.step"))
    cq.exporters.export(solid,str(out/"solid.step"))
    reopened=cq.importers.importStep(str(out/"solid.step")).vals()
    if len(reopened)!=1 or any(abs(a-b)>TOL for a,b in zip(check(reopened[0]),bounds)):raise ValueError("STEP solid roundtrip mismatch")
    rf=cq.importers.importStep(str(out/"profile.face.step")).vals()
    if len(rf)!=1 or not rf[0].isValid() or len(rf[0].Faces())!=1 or abs(rf[0].Area()-expected)>max(TOL,expected*1e-8):raise ValueError("STEP face roundtrip mismatch")
    return {"representation":"explicit_planar_extrusion","height_mm":h,"area_mm2":expected,
            "volume_mm3":volume,"bounds_mm":bounds,"holes":len(wires)-1,"roundtrip_verified":True,
            "manufacturing_approved":False}

def realize(root,report):
    items={x["input"]:x for x in discover(root)}
    result=[]
    for row in report["workspaces"]:
        item=items[row["workspace"]];sources={s["path"]:s for s in item["inputs"]}
        if "feature.json" not in sources:continue
        name=row["workspace"];folder=root/"inputs"/name
        if row.get("geometry",{}).get("status")!="verified" or row["status"] not in ("candidate","accepted"):
            result.append({"workspace":name,"status":"blocked","reason":"verified metric proposal required"});continue
        rev=row["revision"];path=folder/"output"/"revisions"/rev
        manifest=json.loads((path/"manifest.json").read_text())
        if manifest["revision"]!=rev or digest(manifest["snapshot"])!=rev or manifest["snapshot"]["sources"]!=item["inputs"]:raise ValueError("stale feature snapshot")
        g=manifest["geometry"]
        for n in ("geometry.ir.json","geometry.validation.json"):
            if file_hash(path/n)!=g["files"][n]:raise ValueError("geometry integrity failed")
        raw=(folder/"feature.json").read_bytes()
        if file_hash(folder/"feature.json")!=sources["feature.json"]["sha256"]:raise ValueError("feature source changed")
        ir,issues=gir.parse((path/"geometry.ir.json").read_bytes())
        if issues or gir.evidence_errors(ir,item["inputs"]):raise ValueError("invalid feature evidence")
        solved=json.loads((path/"geometry.validation.json").read_text())["solved_geometry"]
        identity={"schema_version":1,"revision":rev,"source_sha256":sources["feature.json"]["sha256"],
                  "implementation_sha256":file_hash(Path(__file__)),"topology_sha256":file_hash(Path(topo.__file__)),
                  "cadquery":cq.__version__,"validation_sha256":g["files"]["geometry.validation.json"]}
        dest=path/"features"/digest(identity)
        if not dest.exists():
            dest.parent.mkdir(parents=True,exist_ok=True)
            stage=Path(tempfile.mkdtemp(prefix=".feature-",dir=dest.parent))
            try:
                try:details=construct(ir,solved,request(raw),stage)
                except (ValueError,TypeError,RuntimeError,ArithmeticError) as exc:
                    result.append({"workspace":name,"status":"blocked","reason":str(exc)[:250]});continue
                (stage/"manifest.json").write_text(json.dumps({"identity":identity,"validation":details,
                    "files":{p.name:file_hash(p) for p in stage.iterdir()}},sort_keys=True,indent=2)+"\n")
                stage.rename(dest)
            finally:
                if stage.exists():shutil.rmtree(stage)
        m=json.loads((dest/"manifest.json").read_text())
        if m["identity"]!=identity or set(m["files"])!={"solid.step","profile.face.step"} or any(file_hash(dest/n)!=h for n,h in m["files"].items()):raise ValueError("feature cache corrupt")
        result.append({"workspace":name,"status":"candidate","manifest":(dest/"manifest.json").relative_to(root).as_posix()})
    return {"schema_version":1,"features":result}

def main():
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,default=ROOT);p.add_argument("--report",type=Path,required=True)
    a=p.parse_args();print(json.dumps(realize(a.root,json.loads(a.report.read_text())),indent=2))
if __name__=="__main__":main()
