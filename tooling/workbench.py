"""Loopback-only visual editor; save proposals, never accept or commit automatically."""
from __future__ import annotations

import argparse
import copy
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import tempfile
import threading
from urllib.parse import parse_qs, urlsplit

from tooling.inputs import ROOT, NAME, discover, file_hash
from tooling.geometry_ir import (context_hash, evidence_errors, parse, validate,
                                 canonical_hash, verify, MAX_BYTES)

REVISION = re.compile(r"output/revisions/[0-9a-f]{64}/geometry\.ir\.json\Z")
SKETCH_DRAFT = re.compile(r"output/revisions/[0-9a-f]{64}/sketches/[0-9a-f]{64}/geometry\.draft\.json\Z")
from tooling.catalog import DXF_DRAFT, dxf_inspections

IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".webp": "image/webp", ".svg": "image/svg+xml"}
MAX_BODY = 512_000
MAX_IMAGE = 24_000_000


class Conflict(ValueError):
    pass


def payload(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_small(path, limit=MAX_BYTES):
    with path.open("rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError("file exceeds workbench size limit")
    return data


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


class Workbench:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.lock = threading.RLock()

    def item(self, name):
        for item in discover(self.root):
            if item["input"] == name:
                return item
        raise ValueError("unknown workspace")

    def folder(self, name):
        return self.root / "inputs" / name

    def catalog(self):
        with self.lock:
            result = []
            for item in discover(self.root):
                name = item["input"]
                known = {s["path"]: s for s in item["inputs"] + item["outputs"]}
                accepted = None
                if "output/accepted.json" in known:
                    try:
                        candidate = json.loads(read_small(self.folder(name) / "output/accepted.json"))
                        key = candidate.get("revision") if isinstance(candidate, dict) else None
                        if isinstance(key, str) and re.fullmatch(r"[0-9a-f]{64}", key):
                            accepted = key
                    except (ValueError, OSError):
                        pass
                dxfs = dxf_inspections(self.folder(name), {s["path"]:s for s in item["inputs"]}, {s["path"]:s for s in item["outputs"]})
                active_drafts = {x["draft"] for x in dxfs}
                choices = []
                for path, record in sorted(known.items()):
                    if path == "geometry.ir.json" or REVISION.fullmatch(path) or SKETCH_DRAFT.fullmatch(path) or path in active_drafts:
                        rev = path.split("/")[2] if path != "geometry.ir.json" else None
                        choices.append({"path": path, "sha256": record["sha256"],
                                        "kind": "proposal" if rev is None else "dxf" if DXF_DRAFT.fullmatch(path) else "sketch" if SKETCH_DRAFT.fullmatch(path) else "revision",
                                        "baseline_pointer": rev is not None and rev == accepted and not SKETCH_DRAFT.fullmatch(path) and not DXF_DRAFT.fullmatch(path)})
                images = [s["path"] for s in item["inputs"]
                          if Path(s["path"]).suffix.lower() in IMAGE_TYPES and s["size_bytes"] <= MAX_IMAGE]
                from tooling.catalog import step_inspections
                sources = {s["path"]: s for s in item["inputs"]}
                outputs = {s["path"]: s for s in item["outputs"]}
                result.append({"name": name,
                               "cad_sources": [s for s in sources.values() if Path(s["path"]).suffix.lower() in (".step", ".stp", ".dxf")],
                               "step_inspections": step_inspections(self.folder(name), sources, outputs), "dxf_inspections": dxfs, "context_sha256": context_hash(item["inputs"]),
                               "proposal_sha256": known.get("geometry.ir.json", {}).get("sha256"),
                               "choices": choices, "images": images,
                               "has_notes": "input.md" in known,
                               "files": [s["path"] for s in item["inputs"]],
                               "outputs": [s["path"] for s in item["outputs"] if s["size_bytes"] <= MAX_IMAGE]})
            return {"workspaces": result}

    def load(self, name, path=None):
        with self.lock:
            item = self.item(name)
            folder = self.folder(name)
            sources = item["inputs"]
            known = {s["path"]: s for s in sources + item["outputs"]}
            current = known.get("geometry.ir.json", {}).get("sha256")
            context = context_hash(sources)
            if path is None:
                return {"workspace": name, "path": None, "sha256": None,
                        "proposal_sha256": current, "context_sha256": context, "stale": False,
                        "ir": {"schema_version": 1, "units": "unitless", "context_sha256": context,
                               "entities": [], "constraints": [], "unresolved": []}}
            if path not in known or not (path == "geometry.ir.json" or REVISION.fullmatch(path) or SKETCH_DRAFT.fullmatch(path) or DXF_DRAFT.fullmatch(path)):
                raise ValueError("not a selectable IR")
            raw = read_small(folder / path)
            if sha(raw) != known[path]["sha256"]:
                raise Conflict("IR changed; reload")
            if REVISION.fullmatch(path):
                manifest_path = Path(path).with_name("manifest.json").as_posix()
                if manifest_path not in known:
                    raise ValueError("revision manifest missing")
                manifest = json.loads(read_small(folder / manifest_path))
                if manifest.get("revision") != path.split("/")[2] or manifest.get("geometry", {}).get("files", {}).get("geometry.ir.json") != sha(raw):
                    raise ValueError("revision IR is not bound to its manifest")
            if SKETCH_DRAFT.fullmatch(path):
                manifest_path = "/".join(path.split("/")[:3]) + "/manifest.json"
                if manifest_path not in known:
                    raise ValueError("sketch revision manifest missing")
                manifest = json.loads(read_small(folder / manifest_path))
                if manifest.get("revision") != path.split("/")[2] or not any(
                        x.get("source_sha256") == path.split("/")[4] and x.get("files", {}).get(path) == sha(raw)
                        for x in manifest.get("interpretations", [])):
                    raise ValueError("sketch IR is not bound to its manifest")
            if DXF_DRAFT.fullmatch(path):
                active=dxf_inspections(folder,{s["path"]:s for s in sources},{s["path"]:s for s in item["outputs"]})
                if not any(x["draft"]==path for x in active):
                    raise ValueError("DXF draft is stale or fails manifest integrity")
            ir, issues = parse(raw)
            if issues:
                raise ValueError("IR cannot be opened: " + issues[0].code.value)
            solved = None
            if REVISION.fullmatch(path):
                validation_path = Path(path).with_name("geometry.validation.json").as_posix()
                expected = manifest.get("geometry", {}).get("files", {}).get("geometry.validation.json")
                if expected is not None:
                    if validation_path not in known:
                        raise ValueError("revision validation missing")
                    validation_raw = read_small(folder / validation_path, MAX_BODY)
                    if sha(validation_raw) != expected:
                        raise ValueError("revision validation hash mismatch")
                    validation = json.loads(validation_raw)
                    if validation.get("status") == "verified":
                        solved = validation.get("solved_geometry")
                        if verify(ir, solved):
                            raise ValueError("revision solved geometry failed independent verification")
            stale = bool(evidence_errors(ir, sources))
            return {"workspace": name, "path": path, "sha256": sha(raw),
                    "proposal_sha256": current, "context_sha256": context, "stale": stale, "ir": ir,
                    "solved_geometry": solved}

    def create(self, request):
        with self.lock:
            name = request.get("workspace")
            note = request.get("note")
            if not isinstance(name, str) or not NAME.fullmatch(name):
                raise ValueError("workspace must contain uppercase ASCII letters only")
            if not isinstance(note, str) or not note.strip() or len(note) > 16000:
                raise ValueError("initial design notes are required (1–16000 characters)")
            discover(self.root)
            folder = self.folder(name)
            try:
                folder.mkdir()
            except FileExistsError:
                raise Conflict("workspace already exists")
            try:
                with (folder / "input.md").open("xb") as f:
                    f.write(("# " + name + "\n\n" + note.strip() + "\n").encode("utf-8"))
            except BaseException:
                (folder / "input.md").unlink(missing_ok=True)
                folder.rmdir()
                raise
            return {"workspace": name, "loaded": self.load(name),
                    "saved": [f"inputs/{name}/input.md"]}

    def append_note(self, request):
        with self.lock:
            name = request.get("workspace")
            note = request.get("note")
            if not isinstance(note, str) or not note.strip() or len(note) > 16000:
                raise ValueError("journal entry required (1–16000 characters)")
            item = self.item(name)
            if context_hash(item["inputs"]) != request.get("context_sha256"):
                raise Conflict("workspace changed; reload before appending")
            path = self.folder(name) / "input.md"
            old = read_small(path) if path.exists() else b""
            addition = ("\n\n" if old else "# " + name + "\n\n") + note.strip() + "\n"
            if len(old) + len(addition.encode()) > MAX_BYTES:
                raise ValueError("journal exceeds workbench size limit")
            atomic_write(path, old + addition.encode("utf-8"))
            return {"workspace": name, "saved": [f"inputs/{name}/input.md"],
                    "context_sha256": context_hash(self.item(name)["inputs"])}

    def save_ink(self, request):
        from tooling.ink import parse_ink, encode, svg_for
        with self.lock:
            name = request.get("workspace")
            if not isinstance(name, str) or not NAME.fullmatch(name):
                raise ValueError("invalid workspace name")
            raw = encode(request["ink"])
            d = parse_ink(raw)
            folder = self.folder(name)
            existing = {item["input"] for item in discover(self.root)}
            if name not in existing:
                self.create({"workspace": name, "note": request.get("initial_note")})
            stem = "sketch-" + sha(raw)
            sources = {s["path"] for s in self.item(name)["inputs"]}
            saved = []
            for filename, data in ((stem+".ink.json", raw), (stem+".svg", svg_for(d["strokes"]).encode())):
                path = folder / filename
                if filename in sources:
                    if read_small(path, MAX_BODY) != data:
                        raise Conflict("immutable sketch file differs")
                else:
                    with path.open("xb") as f:
                        f.write(data)
                saved.append(f"inputs/{name}/{filename}")
            return {"saved": saved}

    def notes(self, name):
        with self.lock:
            item = self.item(name)
            if not any(s["path"] == "input.md" for s in item["inputs"]):
                return ""
            return read_small(self.folder(name) / "input.md").decode("utf-8", errors="replace")

    def image(self, name, path):
        with self.lock:
            item = self.item(name)
            if not any(s["path"] == path for s in item["inputs"]):
                raise ValueError("not a reference")
            media = IMAGE_TYPES.get(Path(path).suffix.lower())
            if not media:
                raise ValueError("unsupported preview format")
            return read_small(self.folder(name) / path, MAX_IMAGE), media

    def step_asset(self, name, path, preview=False):
        with self.lock:
            item = self.item(name)
            records = item["outputs"] if preview else item["inputs"]
            if not any(s["path"] == path for s in records):
                raise ValueError("unknown STEP asset")
            if preview:
                if not re.fullmatch(r"output/(?:step/[0-9a-f]{64}/step\.preview|dxf/[0-9a-f]{64}/(?:dxf\.preview|dimensioned))\.svg",path):
                    raise ValueError("not a STEP preview")
            elif Path(path).suffix.lower() not in (".step",".stp",".dxf"):
                raise ValueError("not a STEP source")
            return read_small(self.folder(name)/path, 25_000_000)

    def artifact(self, name, path):
        with self.lock:
            item = self.item(name)
            if not any(s["path"] == path for s in item["outputs"]):
                raise ValueError("not a generated artifact")
            return read_small(self.folder(name) / path, MAX_IMAGE)

    def prepare(self, request):
        """Validate optimistic concurrency and build immutable human-edit evidence."""
        name = request["workspace"]
        loaded = self.load(name, request.get("path"))
        for key in ("sha256", "proposal_sha256", "context_sha256"):
            if loaded[key] != request.get(key):
                raise Conflict("workspace changed; reload before editing")
        if loaded["stale"]:
            raise Conflict("historical IR has stale evidence; re-interpret against current sources first")
        if loaded["path"] is None and loaded["proposal_sha256"] is not None:
            raise Conflict("open the existing proposal instead of replacing it with a blank draft")
        note = request.get("note")
        if not isinstance(note, str) or not note.strip() or len(note) > 4000:
            raise ValueError("describe the correction (1–4000 characters)")
        draft = copy.deepcopy(request["ir"])
        if not isinstance(draft, dict):
            raise ValueError("expected IR object")
        # Only the server establishes evidence and context for explicit human changes.
        draft["context_sha256"] = loaded["context_sha256"]
        base = loaded["ir"]
        changed = {}
        for field in ("entities", "constraints", "unresolved"):
            values = draft.get(field)
            if not isinstance(values, list) or not all(isinstance(x, dict) for x in values):
                raise ValueError("expected IR item arrays")
            old = {x.get("id", x.get("quantity")): x for x in base[field]}
            if len(old) != len(base[field]):
                raise ValueError("base contains ambiguous item keys")
            new_keys = [x.get("id", x.get("quantity")) for x in values]
            if not all(isinstance(x, str) for x in new_keys) or len(set(new_keys)) != len(new_keys):
                raise ValueError("duplicate or invalid item identity")
            edited = []
            for x, key in zip(values, new_keys):
                prior = old.get(key)
                comparable = {k: v for k, v in x.items() if k != "source"}
                if prior is not None and comparable == {k: v for k, v in prior.items() if k != "source"}:
                    x["source"] = prior["source"]
                else:
                    edited.append(key)
                    x["source"] = "0" * 64
            changed[field] = {"edited": edited, "removed": sorted(set(old) - set(new_keys))}
        # Validate structure before using it as evidence. A unitless sketch can be a draft.
        parsed, issues = parse(draft)
        if issues:
            raise ValueError("IR rejected: " + ", ".join(i.code.value for i in issues))
        if not any(v["edited"] or v["removed"] for v in changed.values()) and draft["units"] == base["units"] and not (loaded["path"] and (SKETCH_DRAFT.fullmatch(loaded["path"]) or DXF_DRAFT.fullmatch(loaded["path"]))):
            raise ValueError("no geometric change to save")
        evidence = {"schema_version": 1, "kind": "human-workbench-edit", "workspace": name,
                    "parent": {"path": loaded["path"], "sha256": loaded["sha256"],
                               "context_sha256": loaded["context_sha256"],
                               "previous_proposal_sha256": loaded["proposal_sha256"]},
                    "note": note.strip(), "changes": changed, "draft_before_evidence": draft}
        evidence_bytes = payload(evidence)
        evidence_sha = sha(evidence_bytes)
        evidence_name = "workbench-edit-" + evidence_sha + ".json"
        for field, info in changed.items():
            for x in draft[field]:
                if x.get("id", x.get("quantity")) in info["edited"]:
                    x["source"] = evidence_sha
        sources = self.item(name)["inputs"]
        if context_hash(sources) != loaded["context_sha256"]:
            raise Conflict("source context changed during edit")
        if any(s["path"] == evidence_name for s in sources):
            raise Conflict("edit evidence already exists; reload")
        new_sources = sources + [{"path": evidence_name, "sha256": evidence_sha}]
        draft["context_sha256"] = context_hash(new_sources)
        errors = evidence_errors(draft, new_sources)
        if errors:
            raise ValueError("evidence rejected: " + ", ".join(i.code.value for i in errors))
        result = validate(draft).to_dict()
        # Force bounded canonicalization even for unsolved proposals.
        identity = canonical_hash(draft)
        return loaded, draft, evidence_name, evidence_bytes, result, identity

    def check(self, request):
        with self.lock:
            _, draft, _, _, result, identity = self.prepare(request)
            return {"validation": result, "canonical_hash": identity, "ir": draft}

    def save(self, request):
        with self.lock:
            loaded, draft, name, evidence, result, identity = self.prepare(request)
            # Refuse drafts that failed numerical verification; unitless/unresolved are
            # legitimate exploratory input, but CI will block metric promotion.
            if result["status"] not in ("verified", "unresolved"):
                raise ValueError("proposal is not verified or an explicit unresolved draft")
            latest = self.load(loaded["workspace"], loaded["path"])
            if any(latest[k] != loaded[k] for k in ("sha256", "proposal_sha256", "context_sha256")):
                raise Conflict("workspace changed before write")
            folder = self.folder(loaded["workspace"])
            proposal = folder / "geometry.ir.json"
            evidence_path = folder / name
            # Exclusive create, then atomic proposal replacement. Roll back evidence
            # if replacement raises; Git remains the durable transaction boundary.
            with evidence_path.open("xb") as f:
                f.write(evidence)
                f.flush()
                os.fsync(f.fileno())
            try:
                atomic_write(proposal, payload(draft))
            except BaseException:
                evidence_path.unlink(missing_ok=True)
                raise
            return {"saved": [f"inputs/{loaded['workspace']}/{name}",
                              f"inputs/{loaded['workspace']}/geometry.ir.json"],
                    "validation": result, "canonical_hash": identity,
                    "loaded": self.load(loaded["workspace"], "geometry.ir.json")}


def handler_for(workbench, host, port):
    expected_host = f"{host}:{port}"
    expected_origin = "http://" + expected_host
    assets = {"": ("index.html", "text/html; charset=utf-8"),
              "index.html": ("index.html", "text/html; charset=utf-8"),
              "workbench.js": ("workbench.js", "text/javascript; charset=utf-8"),
              "ink.js": ("ink.js", "text/javascript; charset=utf-8"),
              "catalog.js": ("catalog.js", "text/javascript; charset=utf-8"),
              "workbench.css": ("workbench.css", "text/css; charset=utf-8")}

    class Handler(BaseHTTPRequestHandler):
        def send(self, status, data, media="application/json", attachment=False):
            self.send_response(status)
            self.send_header("Content-Type", media)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            if attachment:
                self.send_header("Content-Disposition", "attachment")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if media == "image/svg+xml":
                self.send_header("Content-Security-Policy", "sandbox; default-src 'none'")
            else:
                self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(data)

        def error(self, exc):
            status = 409 if isinstance(exc, Conflict) else 400
            self.send(status, payload({"error": str(exc)}))

        def allowed(self):
            return self.headers.get("Host") == expected_host

        def do_GET(self):
            if not self.allowed():
                self.send(403, payload({"error": "invalid host"})); return
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            get = lambda k: query.get(k, [None])[0]
            try:
                path = url.path.removeprefix("/").removeprefix("inputs/")
                if path in assets:
                    name, media = assets[path]
                    self.send(200, read_small(workbench.root / "inputs" / name, 32_000_000 if name == "catalog.js" else MAX_BODY), media)
                elif url.path == "/api/catalog":
                    self.send(200, payload(workbench.catalog()))
                elif url.path == "/api/load":
                    self.send(200, payload(workbench.load(get("workspace"), get("path"))))
                elif url.path == "/api/notes":
                    self.send(200, payload({"text": workbench.notes(get("workspace"))}))
                elif url.path == "/api/image":
                    data, media = workbench.image(get("workspace"), get("path"))
                    self.send(200, data, media)
                elif url.path == "/api/step-source":
                    self.send(200, workbench.step_asset(get("workspace"), get("path")), "application/octet-stream", attachment=True)
                elif url.path == "/api/step-preview":
                    self.send(200, workbench.step_asset(get("workspace"), get("path"), True), "image/svg+xml")
                elif url.path == "/api/artifact":
                    self.send(200, workbench.artifact(get("workspace"), get("path")), "application/octet-stream", attachment=True)
                else:
                    self.send(404, payload({"error": "not found"}))
            except (ValueError, TypeError, KeyError, OSError) as exc:
                self.error(exc)

        def do_POST(self):
            if (not self.allowed() or self.headers.get("Origin") != expected_origin
                    or self.headers.get("X-Workbench") != "1"
                    or self.headers.get("Content-Type") != "application/json"):
                self.send(403, payload({"error": "invalid origin or request"})); return
            try:
                count = int(self.headers.get("Content-Length", "0"))
                if not 0 < count <= MAX_BODY:
                    raise ValueError("invalid body size")
                request = json.loads(self.rfile.read(count))
                if not isinstance(request, dict):
                    raise ValueError("expected JSON object")
                if self.path == "/api/check":
                    response = workbench.check(request)
                elif self.path == "/api/save":
                    response = workbench.save(request)
                elif self.path == "/api/ink":
                    response = workbench.save_ink(request)
                elif self.path == "/api/create":
                    response = workbench.create(request)
                elif self.path == "/api/append-note":
                    response = workbench.append_note(request)
                else:
                    self.send(404, payload({"error": "not found"})); return
                self.send(200, payload(response))
            except (ValueError, TypeError, KeyError, OSError) as exc:
                self.error(exc)

    return Handler


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--port", type=int, default=8765)
    a = p.parse_args()
    if not 1024 <= a.port <= 65535:
        p.error("port must be 1024–65535")
    host = "127.0.0.1"
    server = ThreadingHTTPServer((host, a.port), handler_for(Workbench(a.root), host, a.port))
    print(f"Open http://{host}:{a.port}/inputs/index.html (Ctrl-C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
