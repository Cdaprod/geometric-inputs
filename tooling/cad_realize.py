"""Realize independently verified metric planar IR as analytic DXF and STEP edges."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import shutil
import tempfile

import cadquery as cq
import ezdxf
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GeomAbs import GeomAbs_Line, GeomAbs_Circle, GeomAbs_Ellipse, GeomAbs_BSplineCurve

from tooling import geometry_ir as gir, exact_curves, dimensioned
from tooling.inputs import ROOT, discover, file_hash
from tooling.constraints import digest

TOL = 1e-6


def angles(e):
    x,y=e["center"]
    a=math.atan2(e["start"][1]-y,e["start"][0]-x)
    b=math.atan2(e["end"][1]-y,e["end"][0]-x)
    return a,(b-a)%math.tau


def v(p):
    return cq.Vector(p[0],p[1],0)


def radius(e):
    return e["radius"] if e["type"]=="circle" else math.dist(e["center"],e["start"])


def signature(e):
    if e["type"] in exact_curves.TYPES:return (e["type"],exact_curves.samples(e,64))
    if e["type"]=="line":
        return ("line",e["start"],e["end"])
    r=radius(e)
    if e["type"]=="circle":
        return ("circle",e["center"],r)
    a,sweep=angles(e)
    x,y=e["center"]
    mid=[x+r*math.cos(a+sweep/2),y+r*math.sin(a+sweep/2)]
    return ("arc",e["center"],r,e["start"],e["end"],mid)


def same(a,b):
    if a[0]!=b[0]:
        return False
    near=lambda p,q:math.dist(p,q)<=TOL
    ends=lambda p,q,u,w:(near(p,u) and near(q,w)) or (near(p,w) and near(q,u))
    if a[0] in exact_curves.TYPES:
        return len(a[1])==len(b[1]) and (all(near(p,q) for p,q in zip(a[1],b[1])) or all(near(p,q) for p,q in zip(a[1],reversed(b[1]))))
    if a[0]=="line":
        return ends(a[1],a[2],b[1],b[2])
    if not near(a[1],b[1]) or abs(a[2]-b[2])>TOL:
        return False
    return a[0]=="circle" or (ends(a[3],a[4],b[3],b[4]) and near(a[5],b[5]))


def verify_signatures(expected,actual):
    remaining=list(actual)
    for a in expected:
        match=next((i for i,b in enumerate(remaining) if same(a,b)),None)
        if match is None:
            raise ValueError("CAD roundtrip lost or changed analytic geometry")
        remaining.pop(match)
    if remaining:
        raise ValueError("CAD roundtrip added geometry")


def check_xy(p):
    if abs(p.Z())>TOL:
        raise ValueError("non-planar STEP geometry")
    return [p.X(),p.Y()]


def step_signature(edge):
    c=BRepAdaptor_Curve(edge.wrapped)
    a,b=c.FirstParameter(),c.LastParameter()
    if c.GetType()==GeomAbs_Line:
        return ("line",check_xy(c.Value(a)),check_xy(c.Value(b)))
    if c.GetType() in (GeomAbs_Ellipse,GeomAbs_BSplineCurve):
        return ("ellipse" if c.GetType()==GeomAbs_Ellipse else "spline",[check_xy(c.Value(a+(b-a)*i/64)) for i in range(65)])
    if c.GetType()!=GeomAbs_Circle:
        raise ValueError("unexpected STEP curve type")
    circle=c.Circle()
    center=check_xy(circle.Location())
    direction=circle.Axis().Direction()
    if abs(abs(direction.Z())-1)>TOL:
        raise ValueError("tilted circular STEP curve")
    r=circle.Radius()
    if abs(abs(b-a)-math.tau)<=TOL:
        return ("circle",center,r)
    return ("arc",center,r,check_xy(c.Value(a)),check_xy(c.Value(b)),check_xy(c.Value((a+b)/2)))


def dxf_signature(e):
    def xy(p):
        if abs(p.z)>TOL:
            raise ValueError("non-planar DXF geometry")
        return [p.x,p.y]
    t=e.dxftype()
    if t=="LINE":
        return ("line",xy(e.dxf.start),xy(e.dxf.end))
    if t in ("ELLIPSE","SPLINE"):
        def point(p,scale):return xy(p)
        return signature(exact_curves.from_dxf(e,1.,point))
    if t not in ("CIRCLE","ARC"):
        raise ValueError("unexpected DXF entity")
    if tuple(e.dxf.extrusion)!=(0.,0.,1.):
        raise ValueError("unexpected DXF coordinate system")
    center=xy(e.dxf.center)
    r=e.dxf.radius
    if t=="CIRCLE":
        return ("circle",center,r)
    a=math.radians(e.dxf.start_angle)
    sweep=(math.radians(e.dxf.end_angle)-a)%math.tau
    def point(t):
        return [center[0]+r*math.cos(t),center[1]+r*math.sin(t)]
    return ("arc",center,r,point(a),point(a+sweep),point(a+sweep/2))


def curve_edge(e):
    from OCP.gp import gp_Ax2,gp_Pnt,gp_Dir,gp_Elips
    from OCP.Geom import Geom_Ellipse,Geom_BSplineCurve
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCP.TColgp import TColgp_Array1OfPnt
    from OCP.TColStd import TColStd_Array1OfReal,TColStd_Array1OfInteger
    from itertools import groupby
    if e["type"]=="ellipse":
        x,y=e["center"];a,b=e["major_axis"];r=math.hypot(a,b)
        axis=gp_Ax2(gp_Pnt(x,y,0),gp_Dir(0,0,1),gp_Dir(a,b,0))
        curve=Geom_Ellipse(gp_Elips(axis,r,r*e["ratio"]))
        maker=BRepBuilderAPI_MakeEdge(curve,e["start_param"],e["start_param"]+e["sweep"])
    else:
        pts=e["control_points"];poles=TColgp_Array1OfPnt(1,len(pts));weights=TColStd_Array1OfReal(1,len(pts))
        for i,((x,y),w) in enumerate(zip(pts,e["weights"]),1):
            poles.SetValue(i,gp_Pnt(x,y,0));weights.SetValue(i,w)
        groups=[(k,len(list(g))) for k,g in groupby(e["knots"])]
        knots=TColStd_Array1OfReal(1,len(groups));mult=TColStd_Array1OfInteger(1,len(groups))
        for i,(k,m) in enumerate(groups,1):knots.SetValue(i,k);mult.SetValue(i,m)
        curve=Geom_BSplineCurve(poles,weights,knots,mult,e["degree"],False)
        maker=BRepBuilderAPI_MakeEdge(curve)
    if not maker.IsDone():raise ValueError("native curve edge construction failed")
    return cq.Edge(maker.Edge())


def export_geometry(ir, solved, out):
    if ir["units"]!="mm" or ir["unresolved"] or gir.verify(ir,solved):
        raise ValueError("only independently verified resolved metric geometry may be exported")
    if not solved:
        raise ValueError("empty geometry")
    out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):
        raise ValueError("export directory must be empty")
    doc=ezdxf.new("R2010",units=4)
    model=doc.modelspace()
    edges=[]
    for e in solved:
        layer=e.get("layer","0")
        if layer not in doc.layers:doc.layers.new(layer)
        attrs={"layer":layer}
        if e["type"]=="line":
            model.add_line(e["start"],e["end"],dxfattribs=attrs)
            edges.append(cq.Edge.makeLine(v(e["start"]),v(e["end"])))
        elif e["type"]=="circle":
            model.add_circle(e["center"],e["radius"],dxfattribs=attrs)
            edges.append(cq.Edge.makeCircle(e["radius"],v(e["center"])))
        elif e["type"]=="ellipse":
            model.add_ellipse(e["center"],major_axis=e["major_axis"],ratio=e["ratio"],start_param=e["start_param"],end_param=e["start_param"]+e["sweep"],dxfattribs=attrs)
            edges.append(curve_edge(e))
        elif e["type"]=="spline":
            model.add_rational_spline(e["control_points"],e["weights"],degree=e["degree"],knots=e["knots"],dxfattribs=attrs)
            edges.append(curve_edge(e))
        else:
            a,sweep=angles(e)
            r=radius(e)
            mid=signature(e)[5]
            model.add_arc(e["center"],r,math.degrees(a)%360,math.degrees(a+sweep)%360,dxfattribs=attrs)
            edges.append(cq.Edge.makeThreePointArc(v(e["start"]),v(mid),v(e["end"])))
    shape=cq.Compound.makeCompound(edges)
    if not shape.isValid():
        raise ValueError("invalid CAD edge compound")
    dxf=out/"geometry.dxf"
    step=out/"geometry.step"
    doc.saveas(dxf)
    cq.exporters.export(shape,str(step))
    imported=ezdxf.readfile(dxf)
    if imported.units!=4 or imported.audit().errors:
        raise ValueError("invalid DXF or missing mm units")
    if [e.dxf.layer for e in imported.modelspace()]!=[e.get("layer","0") for e in solved]:raise ValueError("DXF layer roundtrip mismatch")
    expected=[signature(e) for e in solved]
    verify_signatures(expected,[dxf_signature(e) for e in imported.modelspace()])
    actual=cq.importers.importStep(str(step)).vals()
    if not actual or not all(s.isValid() for s in actual):
        raise ValueError("invalid STEP roundtrip")
    verify_signatures(expected,[step_signature(e) for s in actual for e in s.Edges()])
    (out/"geometry.solved.json").write_text(json.dumps({**ir,"entities":solved},sort_keys=True,indent=2,allow_nan=False)+"\n")
    if not any(e["type"] in exact_curves.TYPES for e in solved):
        final_ir={**ir,"entities":solved}
        (out/"dimensioned.svg").write_text(dimensioned.measured_svg(final_ir),encoding="utf-8")
        dimensioned.measured_dxf(final_ir,out/"dimensioned.dxf")
    return {"entity_count":len(expected),"representation":"analytic_planar_edges","units":"mm",
            "roundtrip_verified":True,"linear_tolerance_mm":TOL,"solid":False}


def realize(root,report):
    results=[]
    by_name={x["input"]:x for x in discover(root)}
    for item in report["workspaces"]:
        if item["status"] not in ("candidate","accepted") or item.get("geometry",{}).get("status")!="verified":
            continue
        name=item["workspace"]
        rev=item["revision"]
        if name not in by_name or not __import__("re").fullmatch("[0-9a-f]{64}",rev):
            raise ValueError("invalid realization identity")
        folder=root/"inputs"/name
        path=folder/"output"/"revisions"/rev
        manifest=json.loads((path/"manifest.json").read_text())
        if manifest["revision"]!=rev or digest(manifest["snapshot"])!=rev or manifest["snapshot"]["sources"]!=by_name[name]["inputs"]:
            raise ValueError("stale or invalid revision manifest")
        g=manifest["geometry"]
        for n in ("geometry.ir.json","geometry.validation.json"):
            if file_hash(path/n)!=g["files"][n]:
                raise ValueError("geometry artifact integrity failed")
        ir,errors=gir.parse((path/"geometry.ir.json").read_bytes())
        if errors or gir.evidence_errors(ir,by_name[name]["inputs"]):
            raise ValueError("invalid or stale geometry evidence")
        validation=json.loads((path/"geometry.validation.json").read_text())
        if validation["status"]!="verified":
            raise ValueError("geometry not verified")
        solved=validation["solved_geometry"]
        if ir["units"]!="mm" or ir["unresolved"] or gir.verify(ir,solved):
            raise ValueError("geometry failed independent verification")
        identity={"schema_version":1,"revision":rev,"validation_sha256":g["files"]["geometry.validation.json"],
                  "exporter_sha256":file_hash(Path(__file__)),"exact_curves_sha256":file_hash(Path(exact_curves.__file__)),"dimensioned_sha256":file_hash(Path(dimensioned.__file__)),"cadquery":cq.__version__,"ezdxf":ezdxf.__version__}
        key=digest(identity)
        dest=path/"cad"/key
        def check():
            data=json.loads((dest/"manifest.json").read_text())
            required={"geometry.dxf","geometry.step","geometry.solved.json"}
            if not any(e["type"] in exact_curves.TYPES for e in solved):required|={"dimensioned.svg","dimensioned.dxf"}
            if data["identity"]!=identity or set(data["files"])!=required:
                raise ValueError("invalid realization manifest")
            for n,h in data["files"].items():
                if (dest/n).is_symlink() or file_hash(dest/n)!=h:
                    raise ValueError("realization integrity failed")
            return data
        if not dest.exists():
            dest.parent.mkdir(parents=True,exist_ok=True)
            stage=Path(tempfile.mkdtemp(prefix=".cad-",dir=dest.parent))
            try:
                details=export_geometry(ir,solved,stage)
                data={"identity":identity,"validation":details,"files":{p.name:file_hash(p) for p in stage.iterdir()}}
                (stage/"manifest.json").write_text(json.dumps(data,sort_keys=True,indent=2)+"\n")
                stage.rename(dest)
            finally:
                if stage.exists():
                    shutil.rmtree(stage)
        check()
        results.append({"workspace":name,"revision":rev,"manifest":(dest/"manifest.json").relative_to(root).as_posix()})
    return {"schema_version":1,"realizations":results}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=ROOT)
    p.add_argument("--report",type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(realize(a.root,json.loads(a.report.read_text())),indent=2))


if __name__=="__main__":
    main()
