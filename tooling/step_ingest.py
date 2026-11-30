"""Inspect native STEP inputs without reconstructing or modifying source geometry."""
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

SUFFIXES = {".step", ".stp"}
MAX_BYTES = 25_000_000
MAX_EDGES = 5000
MAX_ROOTS = 256
FILES = {"metadata.json", "step.preview.svg"}


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def identity(source):
    return {"schema_version": 1, "source_sha256": source["sha256"],
            "implementation_sha256": file_hash(Path(__file__)),
            "cadquery": importlib.metadata.version("cadquery"),
            "ocp": importlib.metadata.version("cadquery-ocp"),
            "target_units": "mm", "preview": "sampled-wireframe-v1"}


def preview(paths):
    views = [("Isometric", lambda x,y,z: ((x-y)*.7071067811865476, (x+y)*.408248290463863-z*.816496580927726)),
             ("Front · XZ", lambda x,y,z: (x,-z)),
             ("Top · XY", lambda x,y,z: (x,-y)),
             ("Right · YZ", lambda x,y,z: (y,-z))]
    result = ['<svg xmlns="http://www.w3.org/2000/svg" width="960" height="720" viewBox="0 0 960 720">',
              '<rect width="960" height="720" rx="12" fill="#f7fafb"/>',
              '<g font-family="system-ui,sans-serif" font-size="18" fill="#253642">']
    for i,(name,project) in enumerate(views):
        x0,y0=(i%2)*480,(i//2)*350
        projected=[[project(*p) for p in line] for line in paths]
        pts=[p for line in projected for p in line]
        if not pts:
            raise ValueError("empty preview")
        xs,ys=zip(*pts)
        cx,cy=(min(xs)+max(xs))/2,(min(ys)+max(ys))/2
        scale=min(428/max(max(xs)-min(xs),1e-9),270/max(max(ys)-min(ys),1e-9))
        result.append(f'<text x="{x0+24}" y="{y0+30}" font-weight="600">{name}</text>')
        result.append('<g fill="none" stroke="#168479" stroke-width="1.25" stroke-linejoin="round" stroke-linecap="round">')
        for line in projected:
            points=" ".join(f"{x0+240+(x-cx)*scale:.3f},{y0+180+(y-cy)*scale:.3f}" for x,y in line)
            result.append(f'<polyline points="{points}"/>')
        result.append('</g>')
    result.append('<text x="24" y="708" font-size="12">Sampled wireframe · hidden edges visible · independently fitted views · not a dimensioned drawing</text>')
    return "\n".join(result+["</g>","</svg>",""])


def inspect(source, out):
    """Worker: native kernel import in millimeters. Never executes source as code."""
    import cadquery as cq
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GeomAbs import GeomAbs_Line
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib

    if source.stat().st_size > MAX_BYTES:
        raise ValueError("STEP source exceeds 25 MB limit")
    with source.open("rb") as stream:
        if not stream.read(1024).lstrip().startswith(b"ISO-10303-21;"):
            raise ValueError("expected STEP Part 21 text")
    shapes=cq.importers.importStep(str(source), unit="MM").vals()
    if not shapes or len(shapes)>MAX_ROOTS or not all(s.isValid() for s in shapes):
        raise ValueError("empty, excessive or invalid imported roots")
    shape=shapes[0] if len(shapes)==1 else cq.Compound.makeCompound(shapes)
    edges=shape.Edges()
    if not edges or len(edges)>MAX_EDGES:
        raise ValueError("unsupported edge count")
    box=Bnd_Box()
    BRepBndLib.AddOptimal_s(shape.wrapped, box, False, False)
    if box.IsVoid() or box.IsOpen():
        raise ValueError("unbounded or empty shape")
    limits=list(box.Get())
    if not all(math.isfinite(x) and abs(x)<=1e9 for x in limits):
        raise ValueError("nonfinite or excessive coordinate range")
    solids=shape.Solids()
    faces=shape.Faces()
    paths=[]
    for edge in edges:
        curve=BRepAdaptor_Curve(edge.wrapped)
        a,b=curve.FirstParameter(),curve.LastParameter()
        if not math.isfinite(a) or not math.isfinite(b):
            raise ValueError("unbounded edge")
        n=1 if curve.GetType()==GeomAbs_Line else 48
        pts=[]
        for i in range(n+1):
            p=curve.Value(a+(b-a)*i/n)
            coords=[p.X(),p.Y(),p.Z()]
            if not all(math.isfinite(v) and abs(v)<=1e9 for v in coords):
                raise ValueError("invalid curve coordinates")
            pts.append(coords)
        paths.append(pts)
    data={"schema_version":1,"status":"imported","units":"mm",
          "representation":"imported_brep","root_count":len(shapes),
          "topology":{"solids":len(solids),"shells":len(shape.Shells()),
                      "faces":len(faces),"wires":len(shape.Wires()),
                      "edges":len(edges),"vertices":len(shape.Vertices())},
          "bounds":{"min":limits[:3],"max":limits[3:],
                    "size":[limits[i+3]-limits[i] for i in range(3)]},
          "edge_types":dict(Counter(e.geomType() for e in edges)),
          "face_types":dict(Counter(f.geomType() for f in faces)),
          "surface_area_mm2":sum(f.Area() for f in faces),
          "sum_solid_volumes_mm3":sum(s.Volume() for s in solids) if solids else None,
          "limitations":["No original feature tree or assembly hierarchy reconstructed",
                         "Wireframe views are sampled, not hidden-line drawings",
                         "No manufacturing acceptance or automatic mesh generation"]}
    (out/"metadata.json").write_bytes(encoded(data))
    (out/"step.preview.svg").write_text(preview(paths),encoding="utf-8")


def check(dest, ident):
    manifest=json.loads((dest/"manifest.json").read_text())
    if manifest["identity"]!=ident or set(manifest["files"])!=FILES:
        raise ValueError("invalid STEP inspection manifest")
    for name,sha in manifest["files"].items():
        path=dest/name
        if path.is_symlink() or file_hash(path)!=sha:
            raise ValueError("STEP inspection artifact corrupt")
    return manifest


def ingest(root):
    report=[]
    for item in discover(root):
        folder=root/"inputs"/item["input"]
        for s in item["inputs"]:
            path=folder/s["path"]
            if path.suffix.lower() not in SUFFIXES:
                continue
            entry={"workspace":item["input"],"source":s["path"],"source_sha256":s["sha256"]}
            if s["size_bytes"]>MAX_BYTES:
                report.append({**entry,"status":"blocked","reason":"size_limit"})
                continue
            ident=identity(s)
            key=hashlib.sha256(encoded(ident)).hexdigest()
            dest=folder/"output"/"step"/key
            if dest.exists():
                check(dest,ident)
            else:
                dest.parent.mkdir(parents=True,exist_ok=True)
                with tempfile.TemporaryDirectory(prefix="step-ingest-") as tmp:
                    tmp=Path(tmp)
                    copy=tmp/"source.step"
                    shutil.copyfile(path,copy)
                    if file_hash(copy)!=s["sha256"]:
                        raise ValueError("STEP source changed during inspection")
                    stage=Path(tempfile.mkdtemp(prefix=".step-",dir=dest.parent))
                    try:
                        try:
                            result=subprocess.run([sys.executable,"-m","tooling.step_ingest","--worker",str(copy),str(stage)],
                                                  stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=90)
                        except subprocess.TimeoutExpired:
                            report.append({**entry,"status":"blocked","reason":"kernel_timeout"})
                            continue
                        if result.returncode:
                            report.append({**entry,"status":"blocked","reason":"kernel_import_or_preview_failed"})
                            continue
                        if {p.name for p in stage.iterdir()}!=FILES:
                            raise ValueError("worker did not produce complete artifacts")
                        (stage/"manifest.json").write_bytes(encoded({"identity":ident,"files":{n:file_hash(stage/n) for n in sorted(FILES)}}))
                        if file_hash(path)!=s["sha256"]:
                            raise ValueError("STEP source changed during inspection")
                        stage.rename(dest)
                    finally:
                        if stage.exists():
                            shutil.rmtree(stage)
                check(dest,ident)
            report.append({**entry,"status":"imported","manifest":(dest/"manifest.json").relative_to(folder).as_posix()})
    return {"schema_version":1,"sources":report}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=ROOT)
    p.add_argument("--worker",nargs=2,type=Path,help=argparse.SUPPRESS)
    p.add_argument("--allow-blocked",action="store_true")
    a=p.parse_args()
    if a.worker:
        inspect(*a.worker)
        return 0
    report=ingest(a.root)
    print(json.dumps(report,indent=2,sort_keys=True))
    return int(not a.allow_blocked and any(x["status"]=="blocked" for x in report["sources"]))


if __name__=="__main__":
    raise SystemExit(main())
