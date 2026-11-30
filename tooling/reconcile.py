"""Reconcile source snapshots without accepting or overwriting design output."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from tooling.inputs import ROOT, discover, file_hash
from tooling.constraints import FORMATS, UNSUPPORTED, digest, extract, settings, gate
from tooling import ink

KEY = re.compile(r"[0-9a-f]{64}\Z")


def pipeline(size):
    return {"schema_version": 1, "controls": settings(size),
            "reconciler_sha256": file_hash(Path(__file__)),
            "discovery_sha256": file_hash(Path(__file__).with_name("inputs.py")),
            "ink_sha256": file_hash(Path(ink.__file__)),
            "geometry_ir_sha256": file_hash(Path(__file__).with_name("geometry_ir.py")),
            "geometry_schema_sha256": file_hash(Path(__file__).with_name("geometry_ir.schema.json")),
            "exact_curves_sha256": file_hash(Path(__file__).with_name("exact_curves.py"))}


def snapshot(item, size):
    return {"workspace": item["input"], "sources": item["inputs"], "pipeline": pipeline(size)}


def write_once(path, record):
    payload = json.dumps(record, indent=2, sort_keys=True, allow_nan=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_text() != payload:
            raise ValueError(f"immutable revision differs: {path}")
        return
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as f:
        f.write(payload)
        temp = Path(f.name)
    try:
        try:
            os.link(temp, path)
        except FileExistsError:
            if path.read_text() != payload:
                raise ValueError(f"immutable revision differs: {path}")
    finally:
        temp.unlink()


def write_text_once(path, content):
    payload = content.encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != payload:
            raise ValueError(f"immutable preview differs: {path}")
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(payload)
        temp = Path(f.name)
    try:
        try:
            os.link(temp, path)
        except FileExistsError:
            if path.read_bytes() != payload:
                raise ValueError(f"immutable preview differs: {path}")
    finally:
        temp.unlink()


def baseline(folder, allowed):
    pointer = "output/accepted.json"
    if pointer not in allowed:
        return None
    key = json.loads((folder / pointer).read_text())["revision"]
    if not isinstance(key, str) or not KEY.fullmatch(key):
        raise ValueError("invalid accepted revision")
    rel = f"output/revisions/{key}/manifest.json"
    if rel not in allowed:
        raise ValueError("accepted revision manifest is missing")
    manifest = json.loads((folder / rel).read_text())
    if (manifest["revision"] != key or digest(manifest["snapshot"]) != key
            or manifest["snapshot"]["workspace"] != folder.name):
        raise ValueError("accepted revision identity is invalid")
    if manifest.get("blocked") or not manifest.get("controls") or not all(g["pass"] for g in manifest.get("gates", [])):
        raise ValueError("accepted revision is incomplete or failed a gate")
    if "geometry" in manifest:
        geometry = manifest["geometry"]
        if geometry.get("status") != "verified":
            raise ValueError("accepted revision has no verified geometry candidate")
        for name, sha in geometry.get("files", {}).items():
            p = f"output/revisions/{key}/{name}"
            if name not in ("geometry.ir.json", "geometry.validation.json", "geometry.preview.svg") or p not in allowed or file_hash(folder / p) != sha:
                raise ValueError("accepted geometry artifact missing or corrupt")
        if not {"geometry.ir.json", "geometry.validation.json"} <= set(geometry.get("files", {})):
            raise ValueError("accepted geometry record incomplete")
    for control in manifest["controls"]:
        rel = control["manifest"]
        if rel not in allowed or file_hash(folder / rel) != control["sha256"]:
            raise ValueError("accepted control manifest missing or corrupt")
        control_path = folder / rel
        data = json.loads(control_path.read_text())
        if set(data["files"]) != {"normalized.png", "edges.png"}:
            raise ValueError("invalid accepted control manifest")
        for name, sha in data["files"].items():
            p = control_path.parent / name
            if p.relative_to(folder).as_posix() not in allowed or file_hash(p) != sha:
                raise ValueError("accepted control artifact missing or corrupt")
    return manifest


def changes(previous, current):
    a = {s["path"]: s["sha256"] for s in previous}
    b = {s["path"]: s["sha256"] for s in current}
    return {"added": sorted(b.keys() - a.keys()), "removed": sorted(a.keys() - b.keys()),
            "modified": sorted(k for k in a.keys() & b.keys() if a[k] != b[k])}


def reconcile(root, size=1024):
    report = []
    for item in discover(root):
        folder = root / "inputs" / item["input"]
        allowed = {s["path"] for s in item["inputs"] + item["outputs"]}
        prior = baseline(folder, allowed)
        state = snapshot(item, size)
        key = digest(state)
        controls, blocked, gates = [], [], []
        for source in item["inputs"]:
            path = folder / source["path"]
            if path.suffix.lower() in UNSUPPORTED:
                blocked.append({"source": source["path"], "reason": "export to PNG or JPEG"})
            if path.suffix.lower() not in FORMATS:
                continue
            manifest = extract(path, folder / "output" / "constraints", size, source["sha256"])
            controls.append({"source": source["path"], "manifest": manifest.relative_to(folder).as_posix(),
                             "sha256": file_hash(manifest)})
        if "constraints-gates.json" in allowed:
            pairs = json.loads((folder / "constraints-gates.json").read_text())
            if not isinstance(pairs, list):
                raise ValueError("constraints-gates.json must be an array")
            # Gate targets must be declared source files or immutable committed output files.
            # Include their hashes in the revision so changes cannot masquerade as an old run.
            for pair in pairs:
                ref, gen = pair["reference"], pair["generated"]
                if ref not in allowed or gen not in allowed:
                    raise ValueError("gate paths must be existing workspace files")
                result = gate(folder / ref, folder / gen, float(pair["max_chamfer"]), size)
                gates.append({"reference": ref, "generated": gen,
                              "reference_sha256": file_hash(folder / ref),
                              "generated_sha256": file_hash(folder / gen), **result})
        proposal = next((s for s in item["inputs"] if s["path"] == "geometry.ir.json"), None)
        step_sources = [s for s in item["inputs"] if Path(s["path"]).suffix.lower() in (".step", ".stp", ".dxf")]
        geometry = None
        geometry_ir = None
        if proposal:
            from tooling import geometry_ir as gir
            raw = (folder / proposal["path"]).read_bytes()
            if file_hash(folder / proposal["path"]) != proposal["sha256"]:
                raise ValueError("geometry proposal changed during reconciliation")
            geometry_ir, errors = gir.parse(raw)
            if not errors:
                errors = gir.evidence_errors(geometry_ir, item["inputs"])
            result = gir.Result("invalid", None, None, [], [], errors) if errors else gir.validate(geometry_ir)
            geometry = result.to_dict()
            try:
                geometry["canonical_hash"] = gir.canonical_hash(geometry_ir) if geometry_ir is not None else None
            except ValueError:
                geometry["canonical_hash"] = None
            state["geometry_pipeline"] = {"implementation": file_hash(Path(gir.__file__)),
                                          "schema": file_hash(Path(gir.__file__).with_name("geometry_ir.schema.json")),
                                          "exact_curves": file_hash(Path(gir.__file__).with_name("exact_curves.py")),
                                          "backend": result.backend, "backend_version": result.backend_version}
            if result.status != "verified":
                blocked.append({"source": proposal["path"], "reason": "geometry proposal " + result.status})
            key = digest(state)
        if gates:
            state["gate_inputs"] = [{k: g[k] for k in ("reference", "generated", "reference_sha256", "generated_sha256")} for g in gates]
            key = digest(state)
        # Verify that source bytes did not change during processing.
        latest = next(x for x in discover(root) if x["input"] == folder.name)
        if latest["inputs"] != item["inputs"]:
            raise ValueError("workspace changed during reconciliation")
        record = {"revision": key, "snapshot": state, "controls": controls, "blocked": blocked, "gates": gates}
        manifest = folder / "output" / "revisions" / key / "manifest.json"
        if geometry is not None:
            revision_dir = manifest.parent
            write_once(revision_dir / "geometry.validation.json", geometry)
            files = {"geometry.validation.json": file_hash(revision_dir / "geometry.validation.json")}
            if geometry_ir is not None:
                write_once(revision_dir / "geometry.ir.json", geometry_ir)
                files["geometry.ir.json"] = file_hash(revision_dir / "geometry.ir.json")
            if geometry["status"] == "verified":
                preview = gir.render_preview_svg(geometry_ir, geometry["solved_geometry"])
                write_text_once(revision_dir / "geometry.preview.svg", preview)
                files["geometry.preview.svg"] = file_hash(revision_dir / "geometry.preview.svg")
            record["geometry"] = {"status": geometry["status"], "canonical_hash": geometry["canonical_hash"], "files": files}
        interpretations = []
        for source in item["inputs"]:
            if not source["path"].endswith(".ink.json"):
                continue
            source_path = folder / source["path"]
            if source["size_bytes"] > ink.MAX_BYTES:
                raise ValueError("ink source too large")
            raw = source_path.read_bytes()
            if ink.hashlib.sha256(raw).hexdigest() != source["sha256"]:
                raise ValueError("ink source changed during reconciliation")
            candidate, preview = ink.interpret(raw)
            dest = manifest.parent / "sketches" / source["sha256"]
            draft_ir = ink.as_ir(candidate, item["inputs"])
            candidate["draft_status"] = "available" if draft_ir is not None else "too_complex_or_invalid_for_ir_v1"
            write_once(dest / "interpretation.json", candidate)
            write_text_once(dest / "interpretation.svg", preview)
            files = [dest/"interpretation.json",dest/"interpretation.svg"]
            if draft_ir is not None:
                write_once(dest/"geometry.draft.json", draft_ir)
                files.append(dest/"geometry.draft.json")
            interpretations.append({"source": source["path"], "source_sha256": source["sha256"],
                                    "files": {p.relative_to(folder).as_posix(): file_hash(p)
                                              for p in files}})
        if interpretations:
            record["interpretations"] = interpretations
        if controls or blocked or gates or geometry is not None or interpretations:
            write_once(manifest, record)
        status = ("blocked" if blocked or any(not g["pass"] for g in gates) else
                  "native_cad_input" if step_sources and not controls and geometry is None and not interpretations else
                  "awaiting_reference" if not controls and geometry is None and not interpretations else
                  "accepted" if prior and prior["revision"] == key else "candidate")
        report.append({"workspace": folder.name, "revision": key, "status": status,
                       "accepted_revision": prior["revision"] if prior else None,
                       "changes_from_accepted": changes(prior["snapshot"]["sources"] if prior else [], item["inputs"]),
                       "controls": controls, "blocked": blocked, "gates": gates,
                       **({"geometry": record["geometry"]} if geometry is not None else {}),
                       **({"interpretations": interpretations} if interpretations else {}),
                       **({"step_sources": step_sources} if step_sources else {}),
                       "manifest": manifest.relative_to(folder).as_posix() if manifest.exists() else None})
    return {"schema_version": 1, "workspaces": report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--size", type=int, default=1024)
    parser.add_argument("--allow-blocked", action="store_true", help="publish blocked diagnostic candidates without accepting them")
    args = parser.parse_args()
    try:
        report = reconcile(args.root, args.size)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 1 if not args.allow_blocked and any(w["status"] == "blocked" for w in report["workspaces"]) else 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Reconciliation failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
