"""Conservative DXF inspection and exact planar IR import; source stays native."""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from tooling.inputs import ROOT, discover, file_hash
from tooling.geometry_ir import context_hash, parse
from tooling import profile_topology, dimensioned, exact_curves

MAX_BYTES = 25_000_000
MAX_ENTITIES = 5000
MAX_POINTS = 100_000
TOL = 1e-8
# DXF INSUNITS values: explicit units only; 0 is unspecified.
MM = {1:25.4, 2:304.8, 3:1609344., 4:1., 5:10., 6:1000.,
      7:1e6, 8:0.0000254, 9:0.0254, 10:914.4, 11:1e-7,
      12:1e-6, 13:.001, 14:100., 15:10000., 16:100000.,
      17:1e12, 18:149597870700000., 19:9.4607304725808e18,
      20:3.085677581491367e19}
ANNOTATIONS = {"TEXT","MTEXT","DIMENSION","LEADER","MLEADER","POINT","ATTDEF","ATTRIB"}

def encode(v):
    return (json.dumps(v,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()

def point(p,scale):
    v=[float(p.x)*scale,float(p.y)*scale,float(p.z)*scale]
    if not all(math.isfinite(x) and abs(x)<=1e9 for x in v):
        raise ValueError("invalid coordinate")
    if abs(v[2])>TOL:
        raise ValueError("not on world XY plane")
    return v[:2]

def analytic(e,scale):
    t=e.dxftype()
    if e.dxf.get("thickness",0)!=0:
        raise ValueError("nonzero thickness")
    if t=="LINE":
        return {"type":"line","start":point(e.dxf.start,scale),"end":point(e.dxf.end,scale)}
    normal=e.dxf.extrusion
    if abs(normal.x)>TOL or abs(normal.y)>TOL or abs(abs(normal.z)-1)>TOL:
        raise ValueError("tilted OCS")
    center=point(e.ocs().to_wcs(e.dxf.center),scale)
    r=float(e.dxf.radius)*scale
    if not math.isfinite(r) or not 0<r<=1e9:
        raise ValueError("invalid radius")
    if t=="CIRCLE":
        return {"type":"circle","center":center,"radius":r}
    a,b=point(e.start_point,scale),point(e.end_point,scale)
    if normal.z<0:
        a,b=b,a
    return {"type":"arc","center":center,"start":a,"end":b}

def sample(e):
    if e["type"] in exact_curves.TYPES:return exact_curves.samples(e)
    if e["type"]=="line":
        return [e["start"],e["end"]]
    x,y=e["center"]
    if e["type"]=="circle":
        r=e["radius"]; a=0.; sweep=math.tau
    else:
        r=math.dist(e["center"],e["start"])
        a=math.atan2(e["start"][1]-y,e["start"][0]-x)
        b=math.atan2(e["end"][1]-y,e["end"][0]-x)
        sweep=(b-a)%math.tau
    return [[x+r*math.cos(a+sweep*i/64),y+r*math.sin(a+sweep*i/64)] for i in range(65)]

def svg(paths,omitted):
    pts=[p for path in paths for p in path]
    if pts:
        xs,ys=zip(*pts)
        cx,cy=(min(xs)+max(xs))/2,(min(ys)+max(ys))/2
        scale=min(900/max(max(xs)-min(xs),1e-9),475/max(max(ys)-min(ys),1e-9))
    else:
        cx=cy=0;scale=1
    lines=['<svg xmlns="http://www.w3.org/2000/svg" width="960" height="560" viewBox="0 0 960 560">',
           '<rect width="960" height="560" fill="#f7fafb"/>',
           '<g fill="none" stroke="#168479" stroke-width="1.5" stroke-linejoin="round">']
    for path in paths:
        coords=" ".join(f"{480+(x-cx)*scale:.4f},{260-(y-cy)*scale:.4f}" for x,y in path)
        lines.append(f'<polyline points="{coords}"/>')
    lines+=['</g>',f'<text x="20" y="545" font-family="sans-serif" font-size="14" fill="#253642">Model-space curve preview; {omitted} entities omitted; not a manufacturing drawing.</text>','</svg>','']
    return "\n".join(lines)

def expanded(model):
    """Bounded planar block expansion, using native virtual-entity transformations."""
    count=0
    def walk(e, chain, inherited, depth):
        nonlocal count
        count+=1
        if count>MAX_ENTITIES or depth>8:raise ValueError("block expansion limit")
        layer=e.dxf.layer if e.dxf.layer!="0" or inherited is None else inherited
        if e.dxftype()!="INSERT":
            yield e,chain,layer,None
            return
        name=e.dxf.name
        block=e.block()
        sx,sy,sz=e.dxf.xscale,e.dxf.yscale,e.dxf.zscale
        if (block is None or name in chain or block.block.is_xref or block.block.is_xref_overlay or
            not all(math.isfinite(s) and 1e-9<=abs(s)<=1e6 for s in (sx,sy,sz)) or
            tuple(e.dxf.extrusion)!=(0.,0.,1.) or e.mcount!=1):
            yield e,chain,layer,"unsupported block transform, array, recursion or xref"
            return
        skipped=[]
        children=list(e.virtual_entities(skipped_entity_callback=lambda entity,reason:skipped.append(reason)))
        if skipped:
            yield e,chain,layer,"block expansion skipped entities"
            return
        for child in children:
            yield from walk(child,chain+[name],layer,depth+1)
    for e in model:
        yield from walk(e,[],None,0)


def inspect(source,out,context):
    import ezdxf
    from ezdxf.path import make_path
    doc=ezdxf.readfile(source)
    audit=doc.audit()
    # Audit may repair in memory. Do not present repaired drawings as exact.
    if audit.errors or audit.fixes:
        raise ValueError("DXF requires audit repair")
    model=list(doc.modelspace())
    if not model or len(model)>MAX_ENTITIES:
        raise ValueError("empty or excessive model space")
    units=int(doc.header.get("$INSUNITS",0))
    scale=MM.get(units)
    factor=scale if scale is not None else 1.
    entities=[]; paths=[]; records=[]; unsupported=[]; closed=[]; dims=[]
    count=0
    native_curves=[]; reconstructed=[]
    for e,chain,layer,block_error in expanded(model):
        t=e.dxftype(); handle=str(e.dxf.handle) if e.dxf.handle else "virtual-"+str(len(records)+1)
        record={"handle":handle,"type":t,"layer":layer,"block_path":chain,"ir_ids":[]}
        records.append(record)
        try:
            if block_error:raise ValueError(block_error)
            if t in ("LINE","CIRCLE","ARC"):
                parts=[analytic(e,factor)]
                if t=="CIRCLE":closed.append(handle)
            elif t in ("LWPOLYLINE","POLYLINE"):
                if (t=="LWPOLYLINE" and e.has_width) or (t=="POLYLINE" and not e.is_2d_polyline):
                    raise ValueError("wide or non-2D polyline")
                if t=="POLYLINE" and any(v.dxf.get("start_width",0) or v.dxf.get("end_width",0) for v in e.vertices):
                    raise ValueError("wide polyline")
                if t=="POLYLINE" and (e.dxf.get("default_start_width",0) or e.dxf.get("default_end_width",0)):
                    raise ValueError("wide polyline")
                parts=[analytic(v,factor) for v in e.virtual_entities()]
                if not parts:raise ValueError("empty polyline")
                if (e.closed if t=="LWPOLYLINE" else e.is_closed):closed.append(handle)
                record["segment_count"]=len(parts)
            elif t in ("SPLINE","ELLIPSE"):
                # Preserve native parameters separately; do not mislabel as solvable IR.
                if t=="ELLIPSE":
                    native={"center":list(e.dxf.center),"major_axis":list(e.dxf.major_axis),
                            "ratio":e.dxf.ratio,"start_param":e.dxf.start_param,"end_param":e.dxf.end_param,
                            "extrusion":list(e.dxf.extrusion)}
                else:
                    native={"degree":e.dxf.degree,"flags":e.dxf.flags,
                            "control_points":[[float(x) for x in p] for p in e.control_points],
                            "fit_points":[[float(x) for x in p] for p in e.fit_points],
                            "knots":[float(x) for x in e.knots],"weights":[float(x) for x in e.weights]}
                native_curves.append({"handle":handle,"layer":layer,"type":t,"parameters":native})
                try:
                    parts=[exact_curves.from_dxf(e,factor,point)]
                    if t=="SPLINE" and not len(e.control_points):reconstructed.append(handle)
                except ValueError:
                    p=make_path(e)
                    raw=[]
                    for v in p.flattening(distance=.05/factor,segments=8):
                        raw.append(point(v,factor))
                        if len(raw)+count>MAX_POINTS:raise ValueError("preview point limit")
                    if len(raw)<2:raise ValueError("empty curve")
                    paths.append(raw);count+=len(raw)
                    unsupported.append({"handle":handle,"type":t,"reason":"preview_only"})
                    continue
            elif t in ANNOTATIONS:
                if t=="DIMENSION":
                    annotation={"handle":handle,"layer":layer,"text":str(e.dxf.get("text",""))[:1000],
                                 "dimension_type":int(e.dxf.dimtype)}
                    if not chain and scale is not None and (e.dxf.dimtype&7) in (0,1) and annotation["text"] in ("","<>"):
                        try:
                            a,b=point(e.dxf.defpoint2,scale),point(e.dxf.defpoint3,scale)
                            measure=float(e.get_measurement())*scale
                            if measure>1e-5 and abs(measure-math.dist(a,b))<=1e-6:
                                annotation["distance_candidate"]={"value":measure,"points":[a,b]}
                        except (ValueError,TypeError,AttributeError,ArithmeticError):
                            pass
                    dims.append(annotation)
                unsupported.append({"handle":handle,"type":t,"reason":"annotation_not_geometry"})
                continue
            else:
                raise ValueError("unsupported native entity")
            local=[sample(p) for p in parts]
            n=sum(map(len,local))
            if count+n>MAX_POINTS or len(entities)+len(parts)>MAX_ENTITIES:
                raise ValueError("geometry limit")
            for i,p in enumerate(parts):
                eid=f"dxf{len(entities)+1}"
                entities.append({**p,"id":eid,"source":context["source_sha256"],"confidence":.5 if handle in reconstructed else 1,"layer":layer})
                record["ir_ids"].append(eid)
            paths.extend(local);count+=n
        except (ValueError,TypeError,ArithmeticError,AttributeError,NotImplementedError) as exc:
            unsupported.append({"handle":handle,"type":t,"reason":str(exc)[:200]})
    # Match measured dimension definition points to explicit IR ports. No implicit constraint.
    for annotation in dims:
        candidate=annotation.get("distance_candidate")
        if not candidate:continue
        refs=[]
        for p in candidate["points"]:
            matches=[{"entity":e["id"],"port":port} for e in entities if e["type"] not in exact_curves.TYPES
                     for port in ("start","end","center") if port in e and math.dist(e[port],p)<=1e-6]
            refs.append(matches)
        if all(refs):candidate["refs"]=refs
        else:annotation.pop("distance_candidate")
    # A draft may omit annotations only, never unsupported geometry.
    blockers=[x for x in unsupported if x["reason"]!="annotation_not_geometry"]
    unresolved=[] if scale is not None else [{"quantity":"DXF physical units","source":context["source_sha256"],"confidence":0}]
    unresolved.extend({"quantity":"Confirm reconstructed fit-only spline "+h,"source":context["source_sha256"],"confidence":0} for h in reconstructed)
    draft={"schema_version":1,"units":"mm" if scale is not None else "unitless",
           "context_sha256":context["context_sha256"],"entities":entities,"constraints":[],"unresolved":unresolved}
    parsed,issues=parse(draft)
    available=bool(parsed is not None and not blockers)
    topology=profile_topology.analyze(entities,draft["units"]) if not blockers else {"status":"not_analyzed","reason":"unsupported_geometry"}
    metadata={"schema_version":1,"status":"imported","representation":"native_dxf_modelspace",
              "dxf_version":doc.dxfversion,"insunits":units,"units":draft["units"],"mm_per_source_unit":scale,
              "entity_types":dict(Counter(e.dxftype() for e in model)),
              "layers":[{"name":l.dxf.name,"color":l.dxf.color,"linetype":l.dxf.linetype,
                         "off":l.is_off(),"frozen":l.is_frozen()} for l in doc.layers],
              "blocks":[{"name":b.name,"entity_count":len(b)} for b in doc.blocks],
              "entities":records,"dimensions":dims,"explicit_closed_entities":closed,
              "unsupported":unsupported,"draft_available":available,"profile_topology":topology,"native_curves":native_curves,"reconstructed_fit_splines":reconstructed,
              "limitations":["World XY model space only; layers are inventoried, not filtered",
                             "Closed flags do not prove valid nonintersecting profiles",
                             "Planar block transforms with representable native curves only; no paper-space import, inferred constraints or solid reconstruction",
                             "Spline and ellipse previews are sampled; original native curves remain in source"]}
    (out/"metadata.json").write_bytes(encode(metadata))
    (out/"dxf.preview.svg").write_text(svg(paths,len(unsupported)),encoding="utf-8")
    if available:
        (out/"geometry.draft.json").write_bytes(encode(parsed))
        if not any(e["type"] in exact_curves.TYPES for e in parsed["entities"]):
            (out/"dimensioned.svg").write_text(dimensioned.measured_svg(parsed),encoding="utf-8")
            if parsed["units"]=="mm":dimensioned.measured_dxf(parsed,out/"dimensioned.dxf")

def check(dest,ident):
    m=json.loads((dest/"manifest.json").read_text())
    names=set(m["files"])
    if m["identity"]!=ident or names not in ({"metadata.json","dxf.preview.svg"},{"metadata.json","dxf.preview.svg","geometry.draft.json"},{"metadata.json","dxf.preview.svg","geometry.draft.json","dimensioned.svg"},{"metadata.json","dxf.preview.svg","geometry.draft.json","dimensioned.svg","dimensioned.dxf"}):
        raise ValueError("invalid DXF manifest")
    for n,h in m["files"].items():
        p=dest/n
        if p.is_symlink() or file_hash(p)!=h:raise ValueError("DXF cache corrupt")
    return m

def ingest(root):
    report=[]
    for item in discover(root):
        folder=root/"inputs"/item["input"]
        for s in item["inputs"]:
            path=folder/s["path"]
            if path.suffix.lower()!=".dxf":continue
            row={"workspace":item["input"],"source":s["path"],"source_sha256":s["sha256"]}
            if s["size_bytes"]>MAX_BYTES:
                report.append({**row,"status":"blocked","reason":"size_limit"});continue
            ident={"schema_version":1,"source_sha256":s["sha256"],"context_sha256":context_hash(item["inputs"]),
                   "implementation_sha256":file_hash(Path(__file__)),
                   "ir_sha256":file_hash(Path(__file__).with_name("geometry_ir.py")),
                   "exact_curves_sha256":file_hash(Path(exact_curves.__file__)),
                   "topology_sha256":file_hash(Path(profile_topology.__file__)),
                   "dimensioned_sha256":file_hash(Path(dimensioned.__file__)),
                   "schema_sha256":file_hash(Path(__file__).with_name("geometry_ir.schema.json")),
                   "ezdxf":importlib.metadata.version("ezdxf")}
            key=hashlib.sha256(encode(ident)).hexdigest()
            dest=folder/"output"/"dxf"/key
            if not dest.exists():
                dest.parent.mkdir(parents=True,exist_ok=True)
                with tempfile.TemporaryDirectory() as tmp:
                    copy=Path(tmp)/"source.dxf"
                    shutil.copyfile(path,copy)
                    if file_hash(copy)!=s["sha256"]:raise ValueError("DXF changed during import")
                    stage=Path(tempfile.mkdtemp(prefix=".dxf-",dir=dest.parent))
                    try:
                        try:
                            run=subprocess.run([sys.executable,"-m","tooling.dxf_ingest","--worker",str(copy),str(stage),json.dumps(ident)],
                                               stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=90)
                        except subprocess.TimeoutExpired:
                            report.append({**row,"status":"blocked","reason":"timeout"});continue
                        if run.returncode:
                            report.append({**row,"status":"blocked","reason":"read_or_audit_failed"});continue
                        (stage/"manifest.json").write_bytes(encode({"identity":ident,"files":{p.name:file_hash(p) for p in stage.iterdir()}}))
                        check(stage,ident)
                        if file_hash(path)!=s["sha256"]:raise ValueError("DXF changed during import")
                        stage.rename(dest)
                    finally:
                        if stage.exists():shutil.rmtree(stage)
            check(dest,ident)
            report.append({**row,"status":"imported","manifest":(dest/"manifest.json").relative_to(folder).as_posix()})
    return {"schema_version":1,"sources":report}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=ROOT)
    p.add_argument("--worker",nargs=3)
    p.add_argument("--allow-blocked",action="store_true")
    a=p.parse_args()
    if a.worker:
        inspect(Path(a.worker[0]),Path(a.worker[1]),json.loads(a.worker[2]));return 0
    report=ingest(a.root)
    print(json.dumps(report,indent=2,sort_keys=True))
    return int(not a.allow_blocked and any(x["status"]=="blocked" for x in report["sources"]))

if __name__=="__main__":
    raise SystemExit(main())
