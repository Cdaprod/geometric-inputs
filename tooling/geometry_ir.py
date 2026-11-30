"""Bounded planar Geometry IR. No inference, network, or arbitrary code execution."""
from __future__ import annotations

from dataclasses import dataclass, asdict
from enum import Enum
import hashlib
import copy
import itertools
import json
import math
from pathlib import Path
import sys

import numpy as np
from tooling import exact_curves
from jsonschema import Draft202012Validator

SCHEMA = json.loads(Path(__file__).with_name("geometry_ir.schema.json").read_text())
VALIDATOR = Draft202012Validator(SCHEMA)
MAX_BYTES = 256_000
MAX_COORD = 1_000_000
MIN_FEATURE = 1e-5
LINEAR_TOL = 1e-6
ANGULAR_TOL = 1e-7
CANONICAL_LIMIT = 4096


class Code(str, Enum):
    MALFORMED_JSON = "malformed_json"
    RESOURCE_LIMIT = "resource_limit"
    UNSUPPORTED_VERSION = "unsupported_version"
    SCHEMA = "schema"
    DUPLICATE_ID = "duplicate_id"
    DANGLING_ID = "dangling_id"
    INVALID_REFERENCE = "invalid_reference"
    UNSOURCED_DIMENSION = "unsourced_dimension"
    UNKNOWN_SCALE = "unknown_scale"
    UNRESOLVED = "unresolved"
    DEGENERATE = "degenerate"
    NO_VERIFIED_SOLUTION = "no_verified_solution"
    UNDERCONSTRAINED = "underconstrained"
    REDUNDANT = "redundant"
    DIRECT_CURVES = "direct_curves_not_constraint_solved"
    STALE_CONTEXT = "stale_context"
    UNKNOWN_SOURCE = "unknown_source"


@dataclass(frozen=True)
class Issue:
    code: Code
    detail: str
    item: str = ""


@dataclass
class Result:
    status: str
    solved_geometry: list | None
    dof: int | None
    conflicts: list
    redundant_constraints: list
    errors: list
    backend: str = "numpy-bounded-gauss-newton-v1"
    backend_version: str = np.__version__

    def to_dict(self):
        return asdict(self)


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _hash(value):
    return hashlib.sha256(_json(value).encode()).hexdigest()


def _pairs(items):
    d = {}
    for k, v in items:
        if k in d:
            raise ValueError("duplicate JSON key")
        d[k] = v
    return d


def _bad_constant(value):
    raise ValueError("non-finite JSON constant")


def _bounds(value, depth=0):
    if depth > 16:
        raise OverflowError("nesting limit")
    if isinstance(value, dict):
        for k, v in value.items():
            if not isinstance(k, str):
                raise ValueError("object keys must be strings")
            _bounds(v, depth + 1)
    elif isinstance(value, list):
        for v in value:
            _bounds(v, depth + 1)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if abs(value) > MAX_COORD or not math.isfinite(value):
            raise ValueError("numeric range or non-finite value")
    elif not isinstance(value, (str, bool, type(None))):
        raise ValueError("not JSON data")


def migrate(data):
    if not isinstance(data, dict) or type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        return None, [Issue(Code.UNSUPPORTED_VERSION, "only integer schema version 1 is supported")]
    return data, []


def parse(raw):
    try:
        if isinstance(raw, (str, bytes)):
            if len(raw) > MAX_BYTES:
                return None, [Issue(Code.RESOURCE_LIMIT, "JSON too large")]
            data = json.loads(raw, object_pairs_hook=_pairs, parse_constant=_bad_constant)
        else:
            data = raw
        _bounds(data)
        if len(_json(data).encode()) > MAX_BYTES:
            return None, [Issue(Code.RESOURCE_LIMIT, "JSON too large")]
    except (OverflowError, RecursionError):
        return None, [Issue(Code.RESOURCE_LIMIT, "JSON nesting or numeric limit")]
    except (ValueError, TypeError, UnicodeError):
        return None, [Issue(Code.MALFORMED_JSON, "invalid JSON or non-finite/out-of-range value")]
    if not isinstance(data, dict):
        return None, [Issue(Code.SCHEMA, "expected JSON object")]
    data, issues = migrate(data)
    if issues:
        return None, issues
    for c in data.get("constraints", []) if isinstance(data.get("constraints"), list) else []:
        if isinstance(c, dict) and c.get("type") in ("distance","radius","angle") and not c.get("source"):
            return None, [Issue(Code.UNSOURCED_DIMENSION, "distance requires evidence")]
    error = next(VALIDATOR.iter_errors(data), None)
    if error:
        return None, [Issue(Code.SCHEMA, "schema violation at " + "/".join(map(str, error.absolute_path)))]
    issues = _semantics(data)
    return (None, issues) if issues else (data, [])


def _norm(v):
    return float(np.linalg.norm(v))


def _point(e, port):
    if e["type"] in exact_curves.TYPES and port in ("start","end"):
        return np.asarray(exact_curves.evaluate(e,0 if port=="start" else 1),dtype=float)
    return np.asarray(e[port], dtype=float)


def _direction(e):
    return _point(e, "end") - _point(e, "start")


def _radius(e):
    return float(e["radius"]) if e["type"] == "circle" else _norm(_point(e, "start") - _point(e, "center"))


def _length(e):
    return _norm(_direction(e)) if e["type"] == "line" else _radius(e)


def _nondegenerate(e):
    if e["type"] in exact_curves.TYPES:
        return exact_curves.valid(e)
    if e["type"] == "line":
        return _length(e) >= MIN_FEATURE
    if e["type"] == "circle":
        return _radius(e) >= MIN_FEATURE
    a, b = _point(e, "start") - _point(e, "center"), _point(e, "end") - _point(e, "center")
    return min(_norm(a), _norm(b), _norm(a/_norm(a) - b/_norm(b)) if min(_norm(a), _norm(b)) else 0) >= MIN_FEATURE


def _semantics(d):
    issues = []
    ids = [e["id"] for e in d["entities"]] + [c["id"] for c in d["constraints"]]
    if len(ids) != len(set(ids)):
        return [Issue(Code.DUPLICATE_ID, "IDs must be unique across entities and constraints")]
    es = {e["id"]: e for e in d["entities"]}
    for e in es.values():
        if not _nondegenerate(e):
            issues.append(Issue(Code.DEGENERATE, "zero or near-zero feature/full arc", e["id"]))
    for c in d["constraints"]:
        refs, kind = c["refs"], c["type"]
        if any(r["entity"] not in es for r in refs):
            issues.append(Issue(Code.DANGLING_ID, "unknown entity", c["id"]))
            continue
        types = [es[r["entity"]]["type"] for r in refs]
        ports = [r.get("port") for r in refs]
        if any(t in exact_curves.TYPES for t in types) and kind not in ("coincident","distance"):
            issues.append(Issue(Code.INVALID_REFERENCE,"direct curves are not constraint operands",c["id"]))
            continue
        valid = True
        if kind in ("coincident", "distance"):
            valid = all(p in {"line": ("start", "end"), "circle": ("center",), "arc": ("center", "start", "end"), "ellipse": ("center","start","end"), "spline": ("start","end")}[t] for t,p in zip(types,ports))
            if kind == "distance" and d["units"] != "mm":
                issues.append(Issue(Code.UNKNOWN_SCALE, "distance requires mm units", c["id"]))
        else:
            valid = all(p is None for p in ports)
            if kind in ("parallel", "perpendicular", "horizontal", "vertical"):
                valid = valid and all(t == "line" for t in types)
            elif kind == "radius":
                valid = valid and types[0] in ("circle","arc")
                if d["units"]!="mm":issues.append(Issue(Code.UNKNOWN_SCALE,"radius requires mm units",c["id"]))
            elif kind == "angle":
                valid = valid and all(t=="line" for t in types)
            elif kind == "equal":
                valid = valid and (all(t == "line" for t in types) or all(t != "line" for t in types))
            elif kind == "tangent":
                valid = valid and ((types.count("line") == 1 and c["mode"] == "support") or
                                   (types.count("line") == 0 and c["mode"] in ("external", "internal")))
        if len(refs) == 2 and refs[0] == refs[1]:
            valid = False
        if not valid:
            issues.append(Issue(Code.INVALID_REFERENCE, "incompatible typed ports or entities", c["id"]))
    return issues


def _number_normalize(x):
    if isinstance(x, dict):
        return {k: _number_normalize(v) for k,v in x.items()}
    if isinstance(x, list):
        return [_number_normalize(v) for v in x]
    if type(x) is float and x.is_integer():
        return int(x)
    return x


def canonical_hash(raw):
    d, errors = parse(raw)
    if errors:
        raise ValueError(errors[0].code.value)
    d = _number_normalize(d)
    groups = {}
    for e in d["entities"]:
        payload = {k:v for k,v in e.items() if k != "id"}
        groups.setdefault(_json(payload), []).append(e["id"])
    ordered = sorted(groups.items())
    work = math.prod(math.factorial(len(ids)) for _,ids in ordered)
    if work > CANONICAL_LIMIT:
        raise ValueError(Code.RESOURCE_LIMIT.value)
    payloads = [json.loads(key) for key,ids in ordered for _ in ids]
    best = None
    for permutations in itertools.product(*(itertools.permutations(ids) for _,ids in ordered)):
        index = {name:i for i,name in enumerate(itertools.chain.from_iterable(permutations))}
        constraints = []
        for c in d["constraints"]:
            v = {k:x for k,x in c.items() if k not in ("id","refs")}
            v["refs"] = sorted([{"entity":index[r["entity"]], **({"port":r["port"]} if "port" in r else {})} for r in c["refs"]], key=_json)
            constraints.append(v)
        encoded = _json({**{k:v for k,v in d.items() if k not in ("entities","constraints","unresolved")},
                         "entities":payloads, "constraints":sorted(constraints,key=_json),
                         "unresolved":sorted(d["unresolved"],key=_json)})
        if best is None or encoded < best:
            best = encoded
    return hashlib.sha256(best.encode()).hexdigest()


def _pack(entities,active_direct=()):
    values, layout = [], []
    for e in entities:
        if e["type"] in exact_curves.TYPES:
            if e["id"] not in active_direct:continue
            if e["type"]=="spline":
                for i,p in enumerate(e["control_points"]):
                    layout.append((e["id"],("control_points",i),len(values),2));values.extend(p)
                continue
            fields=("center","major_axis")
        else:
            fields = ("start","end") if e["type"] == "line" else ("center","radius") if e["type"] == "circle" else ("center","start","end")
        for field in fields:
            value = e[field]
            seq = value if isinstance(value,list) else [value]
            layout.append((e["id"],field,len(values),len(seq)))
            values.extend(seq)
    return np.asarray(values, dtype=float), layout


def _unpack(entities, layout, x):
    es = {e["id"]:copy.deepcopy(e) for e in entities}
    for name,field,i,n in layout:
        if isinstance(field,tuple):es[name][field[0]][field[1]]=x[i:i+n].tolist()
        else:es[name][field] = float(x[i]) if n == 1 else x[i:i+n].tolist()
    return es


def _cross(u,v):
    return float(u[0]*v[1]-u[1]*v[0])


def _unit(v):
    return v/max(_norm(v), 1e-12)


def _residuals(es, constraints):
    # Solver residuals, intentionally distinct from the independent verifier.
    rows, labels = [], []
    for e in es.values():
        if e["type"] == "arc":
            rows.append(_norm(_point(e,"end")-_point(e,"center"))-_radius(e))
            labels.append(None)
    for c in constraints:
        refs, kind = c["refs"], c["type"]
        a = es[refs[0]["entity"]]
        b = es[refs[1]["entity"]] if len(refs)==2 else None
        if kind in ("coincident","distance"):
            delta = _point(a,refs[0]["port"])-_point(b,refs[1]["port"])
            r = delta.tolist() if kind=="coincident" else [_norm(delta)-c["value"]]
        elif kind in ("parallel","perpendicular"):
            u,v = _unit(_direction(a)),_unit(_direction(b))
            r = [_cross(u,v) if kind=="parallel" else float(u@v)]
        elif kind in ("horizontal","vertical"):
            r = [float(_unit(_direction(a))[1 if kind=="horizontal" else 0])]
        elif kind=="radius":
            r=[_radius(a)-c["value"]]
        elif kind=="angle":
            u,v=_unit(_direction(a)),_unit(_direction(b))
            r=[math.atan2(abs(_cross(u,v)),float(u@v))-math.radians(c["value"])]
        elif kind=="equal":
            r = [_length(a)-_length(b)]
        elif c["mode"]=="support":
            line,curve = (a,b) if a["type"]=="line" else (b,a)
            r = [abs(_cross(_unit(_direction(line)),_point(curve,"center")-_point(line,"start")))-_radius(curve)]
        else:
            r = [_norm(_point(a,"center")-_point(b,"center"))-
                 (_radius(a)+_radius(b) if c["mode"]=="external" else abs(_radius(a)-_radius(b)))]
        rows.extend(r)
        labels.extend([c["id"]]*len(r))
    return np.asarray(rows,dtype=float),labels


def verify(raw, solved_geometry):
    """Independent geometric checks; never consume backend residuals or success flags."""
    d, errors = parse(raw)
    if errors:
        return errors
    if not isinstance(solved_geometry,list):
        return [Issue(Code.SCHEMA,"expected solved entity list")]
    # Validate same topology and provenance; solver may change coordinates only.
    candidate = {**d,"entities":solved_geometry}
    candidate, errors = parse(candidate)
    if errors:
        return errors
    original = {e["id"]:e for e in d["entities"]}
    es = {e["id"]:e for e in candidate["entities"]}
    if set(es)!=set(original) or any(any(e[k]!=original[i][k] for k in ("type","source","confidence")) for i,e in es.items()):
        return [Issue(Code.SCHEMA,"solver changed entity identity or provenance")]
    problems = []
    active={r["entity"] for c in d["constraints"] for r in c["refs"]}
    for e in es.values():
        old=original[e["id"]]
        if any(e.get(k)!=old.get(k) for k in ("layer","construction")):
            problems.append(Issue(Code.SCHEMA,"solver changed layer metadata",e["id"]))
        if e["type"] in exact_curves.TYPES:
            movable={"center","major_axis"} if e["type"]=="ellipse" else {"control_points"}
            if e["id"] not in active:movable=set()
            if any(e.get(k)!=old.get(k) for k in set(e)|set(old) if k not in movable) or (e["type"]=="spline" and len(e["control_points"])!=len(old["control_points"])):
                problems.append(Issue(Code.NO_VERIFIED_SOLUTION,"solver changed fixed curve parameters",e["id"]))
        if e["type"]=="arc":
            r0,r1 = (_norm(_point(e,p)-_point(e,"center")) for p in ("start","end"))
            if abs(r0-r1)>LINEAR_TOL:
                problems.append(Issue(Code.NO_VERIFIED_SOLUTION,"arc endpoints have different radii",e["id"]))
    for c in d["constraints"]:
        refs,kind=c["refs"],c["type"]
        a=es[refs[0]["entity"]]
        b=es[refs[1]["entity"]] if len(refs)==2 else None
        tolerance=LINEAR_TOL
        if kind in ("coincident","distance"):
            dist=float(np.linalg.norm(_point(a,refs[0]["port"])-_point(b,refs[1]["port"])))
            error=dist if kind=="coincident" else abs(dist-c["value"])
        elif kind in ("parallel","perpendicular","horizontal","vertical"):
            u=_direction(a)
            v=_direction(b) if b else np.array([1.,0.]) if kind=="horizontal" else np.array([0.,1.])
            dot=float(np.dot(u,v)/(_norm(u)*_norm(v)))
            error=abs(dot) if kind=="perpendicular" else abs(_cross(u,v)/(_norm(u)*_norm(v)))
            tolerance=ANGULAR_TOL
        elif kind=="radius":
            error=abs(_radius(a)-c["value"])
        elif kind=="angle":
            u,v=_direction(a),_direction(b)
            angle=math.acos(max(-1.,min(1.,float(np.dot(u,v)/(_norm(u)*_norm(v))))))
            error=abs(angle-math.radians(c["value"]));tolerance=ANGULAR_TOL
        elif kind=="equal":
            error=abs(_length(a)-_length(b))
        elif c["mode"]=="support":
            line,curve=(a,b) if a["type"]=="line" else (b,a)
            p=_point(curve,"center")-_point(line,"start")
            v=_direction(line)
            foot=p-v*(float(p@v)/float(v@v))
            error=abs(_norm(foot)-_radius(curve))
        else:
            dist=_norm(_point(a,"center")-_point(b,"center"))
            target=_radius(a)+_radius(b) if c["mode"]=="external" else abs(_radius(a)-_radius(b))
            error=abs(dist-target)
            if dist<MIN_FEATURE:
                error=float("inf")  # coincident supporting circles are not tangent
        if not math.isfinite(error) or error>tolerance:
            problems.append(Issue(Code.NO_VERIFIED_SOLUTION,"independent residual exceeds tolerance",c["id"]))
    return problems


def _jacobian(fn,x):
    base=fn(x)
    j=np.empty((len(base),len(x)))
    for i in range(len(x)):
        h=max(1e-6,abs(x[i])*1e-8)
        dx=np.zeros_like(x); dx[i]=h
        j[:,i]=(fn(x+dx)-fn(x-dx))/(2*h)
    return j


def _rank(j):
    if not j.size:
        return 0
    s=np.linalg.svd(j,compute_uv=False)
    return int(np.count_nonzero(s>max(1e-7,s[0]*1e-7)))


def validate(raw):
    d,issues=parse(raw)
    if issues:
        return Result("invalid",None,None,[],[],issues)
    try:
        canonical_hash(d)
    except ValueError:
        return Result("invalid",None,None,[],[],[Issue(Code.RESOURCE_LIMIT,"canonical labeling exceeds work limit")])
    if d["unresolved"]:
        return Result("unresolved",None,None,[],[],[Issue(Code.UNRESOLVED,"unknown quantities are not solved or invented")])
    if d["units"]!="mm":
        return Result("unresolved",None,None,[],[],[Issue(Code.UNKNOWN_SCALE,"unitless concept is not metric CAD")])
    entities=sorted(d["entities"],key=lambda e:_json({k:v for k,v in e.items() if k!="id"}))
    constraints=sorted(d["constraints"],key=lambda c:c["id"])
    active={r["entity"] for c in constraints for r in c["refs"]}
    if sum(len(e["control_points"]) for e in entities if e["type"]=="spline" and e["id"] in active)>64:
        return Result("invalid",None,None,[],[],[Issue(Code.RESOURCE_LIMIT,"active spline pole limit")])
    x,layout=_pack(entities,active)
    def unpack(y):
        return _unpack(entities,layout,y)
    def fn(y):
        return _residuals(unpack(y),constraints)[0]
    try:
        # Bounded local least-squares; no global feasibility claim.
        for _ in range(40):
            solved=list(unpack(x).values())
            if not verify(d,solved):
                break
            residual=fn(x)
            if not len(residual):
                break
            j=_jacobian(fn,x)
            step=np.linalg.lstsq(j,-residual,rcond=1e-9)[0]
            current=_norm(residual)
            improved=False
            for alpha in (1.,.5,.25,.125,.0625):
                trial=x+alpha*step
                if np.all(np.isfinite(trial)) and np.max(np.abs(trial))<=MAX_COORD and _norm(fn(trial))<current:
                    x=trial; improved=True; break
            if not improved:
                break
        solved=list(unpack(x).values())
        problems=verify(d,solved)
        if problems:
            return Result("unsolved",None,None,problems,[],[Issue(Code.NO_VERIFIED_SOLUTION,"local search did not find a verified solution")])
        jac=_jacobian(fn,x)
        rank=_rank(jac)
        _,labels=_residuals(unpack(x),constraints)
        selected=[i for i,l in enumerate(labels) if l is None]
        redundant=[]
        for c in constraints:
            new=selected+[i for i,l in enumerate(labels) if l==c["id"]]
            if _rank(jac[new])==_rank(jac[selected]):
                redundant.append(c["id"])
            selected=new
        dof=len(x)-rank
        warnings=[]
        if any(e["type"] in exact_curves.TYPES for e in entities):
            warnings.append(Issue(Code.DIRECT_CURVES,"DOF excludes inactive curves and fixed knot, weight, ratio and interval parameters"))
        if dof:
            warnings.append(Issue(Code.UNDERCONSTRAINED,"local degrees of freedom remain"))
        if redundant:
            warnings.append(Issue(Code.REDUNDANT,"locally rank-dependent constraints"))
        return Result("verified",solved,dof,[],redundant,warnings)
    except (ValueError,OverflowError,FloatingPointError,np.linalg.LinAlgError):
        return Result("unsolved",None,None,[],[],[Issue(Code.NO_VERIFIED_SOLUTION,"numerical backend failed")])


def render_svg(raw):
    d,issues=parse(raw)
    if issues:
        raise ValueError(issues[0].code.value)
    def fmt(v):
        s=f"{float(v):.8f}".rstrip("0").rstrip(".")
        return "0" if s in ("","-0") else s
    shapes=[]
    for e in d["entities"]:
        if e["type"]=="line":
            x,y=e["start"]; u,v=e["end"]
            shapes.append(f'<line x1="{fmt(x)}" y1="{fmt(-y)}" x2="{fmt(u)}" y2="{fmt(-v)}"/>')
        elif e["type"]=="circle":
            x,y=e["center"]
            shapes.append(f'<circle cx="{fmt(x)}" cy="{fmt(-y)}" r="{fmt(e["radius"])}"/>')
        elif e["type"] in exact_curves.TYPES:
            points=" ".join(f"{fmt(x)},{fmt(-y)}" for x,y in exact_curves.samples(e))
            shapes.append(f'<polyline points="{points}"/>')
        else:
            x,y=e["start"]; u,v=e["end"]; cx,cy=e["center"]
            r=math.hypot(x-cx,y-cy)
            if abs(math.hypot(u-cx,v-cy)-r)>LINEAR_TOL:
                raise ValueError(Code.DEGENERATE.value)
            sweep=(math.atan2(v-cy,u-cx)-math.atan2(y-cy,x-cx))%(2*math.pi)
            shapes.append(f'<path d="M {fmt(x)} {fmt(-y)} A {fmt(r)} {fmt(r)} 0 {int(sweep>math.pi)} 0 {fmt(u)} {fmt(-v)}"/>')
    # Fixed world view for byte stability; previews are not a fitting/export operation.
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-100 -100 200 200" fill="none" stroke="black" stroke-width="0.2">\n'+"\n".join(sorted(shapes))+"\n</svg>\n"


def render_preview_svg(raw, solved_geometry):
    """Fit an independently verified candidate; keep source SVG identity unchanged."""
    d, issues = parse(raw)
    if issues:
        raise ValueError(issues[0].code.value)
    problems = verify(d, solved_geometry)
    if problems:
        raise ValueError(problems[0].code.value)
    points = []
    for e in solved_geometry:
        if e["type"] == "line":
            points.extend((e["start"], e["end"]))
        elif e["type"] in exact_curves.TYPES:
            points.extend(exact_curves.enclosure(e))
        else:
            cx, cy = e["center"]
            radius = _radius(e)
            # Fit supporting circle for arcs; never clip the trimmed curve.
            points.extend(((cx-radius, cy-radius), (cx+radius, cy+radius)))
    xs, ys = [p[0] for p in points], [-p[1] for p in points]
    width, height = max(max(xs)-min(xs), MIN_FEATURE), max(max(ys)-min(ys), MIN_FEATURE)
    pad = max(width, height) * .15
    # At extreme coordinate magnitudes, retain enough precision to avoid clipping.
    def fmt(v):
        return f"{float(v):.10f}".rstrip("0").rstrip(".") or "0"
    x, y, w, h = min(xs)-pad, min(ys)-pad, width+2*pad, height+2*pad
    view = " ".join(fmt(v) for v in (x,y,w,h))
    rect = f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}" fill="#f7f9fa" stroke="none"/>'
    stroke = fmt(max(w,h)/350)
    return (render_svg({**d, "entities": solved_geometry})
            .replace('viewBox="-100 -100 200 200"', f'viewBox="{view}" width="800"')
            .replace('stroke="black" stroke-width="0.2">\n',
                     f'stroke="#0d9488" stroke-width="{stroke}">\n{rect}\n'))


def context_hash(sources):
    return _hash(sorted([{"path":s["path"],"sha256":s["sha256"]} for s in sources if s["path"]!="geometry.ir.json"],key=lambda s:s["path"]))


def evidence_errors(d,sources):
    if d["context_sha256"]!=context_hash(sources):
        return [Issue(Code.STALE_CONTEXT,"proposal does not match current source snapshot")]
    allowed={s["sha256"] for s in sources if s["path"]!="geometry.ir.json"}
    return [Issue(Code.UNKNOWN_SOURCE,"source hash is not in current workspace snapshot",x.get("id",""))
            for x in d["entities"]+d["constraints"]+d["unresolved"] if x["source"] not in allowed]


if __name__=="__main__":
    if len(sys.argv)!=2:
        raise SystemExit("usage: python -m tooling.geometry_ir FILE")
    try:
        result=validate(Path(sys.argv[1]).read_bytes())
    except OSError as exc:
        raise SystemExit(str(exc))
    print(json.dumps(result.to_dict(),indent=2))
    raise SystemExit(0 if result.status=="verified" else 1)
