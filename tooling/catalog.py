"""Build a deterministic, static browser catalog from the existing workspace inventory."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re

from tooling.inputs import ROOT, discover

REVISION = re.compile(r"output/revisions/[0-9a-f]{64}/geometry\.ir\.json\Z")
SKETCH_DRAFT = re.compile(r"output/revisions/[0-9a-f]{64}/sketches/[0-9a-f]{64}/geometry\.draft\.json\Z")
DXF_DRAFT = re.compile(r"output/dxf/[0-9a-f]{64}/geometry\.draft\.json\Z")
IMAGE_SUFFIXES = {".png", ".jpeg", ".jpg", ".webp", ".svg"}
MAX_INLINE = 256_000
MAX_CATALOG = 16_000_000


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def inline(folder, record, as_json=False):
    if record is None or record["size_bytes"] > MAX_INLINE:
        return None
    raw = (folder / record["path"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != record["sha256"]:
        raise ValueError("source changed during catalog generation")
    try:
        if as_json:
            value = json.loads(raw, parse_constant=lambda _: None)
            if not isinstance(value, dict):
                return None
            encode(value)
            return value
        return raw.decode("utf-8")
    except (ValueError, UnicodeError, RecursionError):
        return None


def step_inspections(folder, sources, outputs):
    active = {s["sha256"] for s in sources.values() if Path(s["path"]).suffix.lower() in (".step", ".stp")}
    result = []
    for path, record in outputs.items():
        if not re.fullmatch(r"output/step/[0-9a-f]{64}/manifest\.json", path):
            continue
        manifest = inline(folder, record, True)
        if not manifest or manifest.get("identity", {}).get("source_sha256") not in active:
            continue
        prefix = path.rsplit("/", 1)[0]
        files = manifest.get("files", {})
        if set(files) != {"metadata.json", "step.preview.svg"}:
            continue
        if any(outputs.get(prefix+"/"+n, {}).get("sha256") != h for n,h in files.items()):
            continue
        metadata = inline(folder, outputs[prefix+"/metadata.json"], True)
        if metadata and metadata.get("status") == "imported":
            result.append({"source_sha256": manifest["identity"]["source_sha256"],
                           "manifest": path, "preview": prefix+"/step.preview.svg",
                           "metadata": metadata})
    return result


def dxf_inspections(folder,sources,outputs):
    active={s["sha256"] for s in sources.values() if Path(s["path"]).suffix.lower()==".dxf"}
    context=hashlib.sha256(json.dumps(sorted([{"path":s["path"],"sha256":s["sha256"]} for s in sources.values() if s["path"]!="geometry.ir.json"],key=lambda x:x["path"]),sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    result=[]
    for path,record in outputs.items():
        if not re.fullmatch(r"output/dxf/[0-9a-f]{64}/manifest\.json",path):continue
        m=inline(folder,record,True)
        if not m:continue
        ident=m.get("identity",{})
        if ident.get("source_sha256") not in active or ident.get("context_sha256")!=context:continue
        prefix=path.rsplit("/",1)[0]
        files=m.get("files",{})
        if set(files) not in ({"metadata.json","dxf.preview.svg"},{"metadata.json","dxf.preview.svg","geometry.draft.json"},{"metadata.json","dxf.preview.svg","geometry.draft.json","dimensioned.svg"},{"metadata.json","dxf.preview.svg","geometry.draft.json","dimensioned.svg","dimensioned.dxf"}):continue
        if any(outputs.get(prefix+"/"+n,{}).get("sha256")!=h for n,h in files.items()):continue
        metadata=inline(folder,outputs[prefix+"/metadata.json"],True)
        if metadata and metadata.get("status")=="imported":
            result.append({"source_sha256":ident["source_sha256"],"manifest":path,"preview":prefix+"/dxf.preview.svg",
                           "metadata":metadata,"dimensioned":prefix+"/dimensioned.svg" if "dimensioned.svg" in files else None,"draft":prefix+"/geometry.draft.json" if "geometry.draft.json" in files else None})
    return result


def build(root):
    inventory = discover(root)
    workspaces = []
    for item in inventory:
        name = item["input"]
        folder = root / "inputs" / name
        sources = {s["path"]: s for s in item["inputs"]}
        outputs = {s["path"]: s for s in item["outputs"]}
        known = {**sources, **outputs}
        pointer = inline(folder, outputs.get("output/accepted.json"), True)
        accepted = pointer.get("revision") if pointer else None
        dxfs = dxf_inspections(folder,sources,outputs)
        active_drafts = {x["draft"] for x in dxfs}
        choices = []
        for path, record in sorted(known.items()):
            if path != "geometry.ir.json" and not (REVISION.fullmatch(path) or SKETCH_DRAFT.fullmatch(path) or path in active_drafts):
                continue
            rev = path.split("/")[2] if path != "geometry.ir.json" else None
            choices.append({"path": path, "sha256": record["sha256"],
                            "kind": "proposal" if rev is None else "dxf" if DXF_DRAFT.fullmatch(path) else "sketch" if SKETCH_DRAFT.fullmatch(path) else "revision",
                            "baseline_pointer": rev is not None and rev == accepted and not SKETCH_DRAFT.fullmatch(path) and not DXF_DRAFT.fullmatch(path),
                            "draft": inline(folder, record, True)})
        inspections = step_inspections(folder, sources, outputs)
        workspaces.append({"name": name,
                           "cad_sources": [s for s in sources.values() if Path(s["path"]).suffix.lower() in (".step", ".stp", ".dxf")],
                           "step_inspections": inspections,
                           "dxf_inspections": dxfs,
                           "inputs": item["inputs"], "artifacts": item["outputs"],
                           "choices": choices,
                           "images": [p for p in sources if Path(p).suffix.lower() in IMAGE_SUFFIXES],
                           "outputs": list(outputs),
                           "notes": inline(folder, sources.get("input.md")),
                           "has_notes": "input.md" in sources,
                           "previews": [p for p in outputs if p.endswith("/geometry.preview.svg") or p.endswith("/interpretation.svg")] + [x["preview"] for x in inspections+dxfs]})
    return {"schema_version": 1,
            "inventory_sha256": hashlib.sha256(encode(inventory).encode()).hexdigest(),
            "workspaces": workspaces}


def files(root):
    data = encode(build(root))
    if len(data.encode()) > MAX_CATALOG:
        raise ValueError("catalog exceeds 16 MB; split catalog before publishing")
    return {"catalog.json": data + "\n",
            "catalog.js": "globalThis.GEOMETRIC_CATALOG = JSON.parse(" + encode(data) + ");\n"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for name, content in files(args.root).items():
        path = args.root / "inputs" / name
        if args.check:
            if not path.is_file() or path.read_bytes() != content.encode():
                raise SystemExit(f"Stale catalog: {path}")
        else:
            path.write_bytes(content.encode())
    print("Static workspace catalog is current.")


if __name__ == "__main__":
    main()
