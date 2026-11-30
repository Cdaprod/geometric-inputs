"""Produce an auditable context pack for a future multimodal interpretation provider."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from tooling.inputs import ROOT, discover, file_hash
from tooling.geometry_ir import context_hash


def build(root,name):
    item=next((x for x in discover(root) if x["input"]==name),None)
    if item is None:
        raise ValueError("unknown workspace")
    folder=root/"inputs"/name
    sources=item["inputs"]
    notes=[]
    for s in sources:
        if Path(s["path"]).suffix.lower() not in (".md",".txt") or s["size_bytes"]>256_000:
            continue
        raw=(folder/s["path"]).read_bytes()
        if __import__("hashlib").sha256(raw).hexdigest()!=s["sha256"]:
            raise ValueError("source changed")
        notes.append({"path":s["path"],"sha256":s["sha256"],"text":raw.decode("utf-8",errors="replace")})
    outputs={x["path"]:x for x in item["outputs"]}
    return {"schema_version":1,"workspace":name,"context_sha256":context_hash(sources),
            "sources":sources,"journals":notes,
            "references":[x for x in sources if Path(x["path"]).suffix.lower() in (".png",".jpg",".jpeg",".webp",".svg",".tif",".tiff") or x["path"].endswith(".ink.json")],
            "cad_sources":[x for x in sources if Path(x["path"]).suffix.lower() in (".step",".stp",".dxf")],
            "dxf_inspection_manifests":[x for p,x in outputs.items() if p.startswith("output/dxf/") and p.endswith("/manifest.json")],
            "step_inspection_manifests":[x for p,x in outputs.items() if p.startswith("output/step/") and p.endswith("/manifest.json")],
            "existing_proposal":next((s for s in sources if s["path"]=="geometry.ir.json"),None),
            "accepted_pointer":outputs.get("output/accepted.json"),
            "candidate_manifests":[x for p,x in outputs.items() if p.startswith("output/revisions/") and p.endswith("/manifest.json") and len(p.split("/"))==4],
            "contract":{"schema":"tooling/geometry_ir.schema.json","physical_scale":"unknown unless sourced",
                        "source_hash_required":True,"no_execution":True,"human_acceptance_required":True}}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("workspace")
    p.add_argument("--root",type=Path,default=ROOT)
    a=p.parse_args()
    print(json.dumps(build(a.root,a.workspace),indent=2,sort_keys=True))


if __name__=="__main__":
    main()
