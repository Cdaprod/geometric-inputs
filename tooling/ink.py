"""Portable human-authored ink evidence and conservative, unitless vector interpretation."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

MAX_BYTES = 240_000
WIDTH, HEIGHT = 1000, 600
MAX_POINTS = 8000
MAX_STROKES = 128


def parse_ink(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError("ink source too large")
    try:
        d = json.loads(raw)
        if not isinstance(d, dict) or set(d) != {"schema_version", "stage", "note", "strokes"}:
            raise ValueError("invalid ink document")
        if type(d["schema_version"]) is not int or d["schema_version"] != 1 or d["stage"] not in ("freehand", "drafted"):
            raise ValueError("unsupported ink version or stage")
        if not isinstance(d["note"], str) or len(d["note"]) > 4000:
            raise ValueError("invalid sketch note")
        strokes = d["strokes"]
        if not isinstance(strokes, list) or not 1 <= len(strokes) <= MAX_STROKES:
            raise ValueError("invalid stroke count")
        count = 0
        for stroke in strokes:
            if not isinstance(stroke, list) or len(stroke) < 2:
                raise ValueError("stroke must have two or more points")
            count += len(stroke)
            if count > MAX_POINTS:
                raise ValueError("too many ink points")
            for p in stroke:
                if not isinstance(p, list) or len(p) != 2 or any(type(v) is not int for v in p):
                    raise ValueError("integer pixel coordinates required")
                if not 0 <= p[0] <= WIDTH or not 0 <= p[1] <= HEIGHT:
                    raise ValueError("point outside ink surface")
            if len({tuple(p) for p in stroke}) < 2:
                raise ValueError("zero-length stroke")
        return d
    except (TypeError, KeyError, RecursionError, UnicodeError) as exc:
        raise ValueError("invalid ink document") from exc


def encode(d):
    return (json.dumps(d, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def svg_for(strokes, circles=()):
    lines = ['<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="600" viewBox="0 0 1000 600">',
             '<rect width="1000" height="600" fill="white"/>',
             '<g fill="none" stroke="#142832" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">']
    for stroke in strokes:
        points = " ".join(f"{x},{y}" for x,y in stroke)
        lines.append(f'<polyline points="{points}"/>')
    for x,y,r in circles:
        lines.append(f'<circle cx="{x}" cy="{y}" r="{r}"/>')
    return "\n".join(lines + ["</g>", "</svg>", ""])


def distance(p,a,b):
    dx,dy=b[0]-a[0],b[1]-a[1]
    denom=dx*dx+dy*dy
    t=max(0,min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/denom)) if denom else 0
    return math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy)


def simplify(points, tolerance=4):
    # Iterative RDP avoids recursion overflow; preserves endpoint order.
    keep={0,len(points)-1}
    stack=[(0,len(points)-1)]
    while stack:
        lo,hi=stack.pop()
        if hi-lo<2:
            continue
        err,idx=max((distance(points[i],points[lo],points[hi]),i) for i in range(lo+1,hi))
        if err>tolerance:
            keep.add(idx)
            stack.extend(((lo,idx),(idx,hi)))
    return [points[i] for i in sorted(keep)]


def circle_candidate(points):
    # A closed, densely sampled, approximately circular stroke only.
    if len(points)<12:
        return None
    xs,ys=zip(*points)
    x,y=(max(xs)+min(xs))/2,(max(ys)+min(ys))/2
    r=(max(xs)-min(xs)+max(ys)-min(ys))/4
    if r<12 or math.dist(points[0],points[-1])>max(6,r*.15):
        return None
    if abs((max(xs)-min(xs))-(max(ys)-min(ys)))>r*.18:
        return None
    if max(abs(math.hypot(a-x,b-y)-r) for a,b in points)>max(3,r*.10):
        return None
    angles=[math.atan2(b-y,a-x) for a,b in points]
    turns=[(b-a+math.pi)%(2*math.pi)-math.pi for a,b in zip(angles,angles[1:])]
    if abs(sum(turns))<math.tau*.85 or sum(abs(t) for t in turns)>math.tau*1.25:
        return None
    return [round(x,3),round(y,3),round(r,3)]


def interpret(raw):
    d=parse_ink(raw)
    sha=hashlib.sha256(raw).hexdigest()
    lines,circles,entities=[],[],[]
    for stroke in d["strokes"]:
        c=circle_candidate(stroke)
        if c:
            circles.append(c)
            entities.append({"type":"circle","center":[c[0],HEIGHT-c[1]],"radius":c[2]})
        else:
            s=simplify(stroke)
            lines.append(s)
            for a,b in zip(s,s[1:]):
                if a!=b:
                    entities.append({"type":"line","start":[a[0],HEIGHT-a[1]],"end":[b[0],HEIGHT-b[1]]})
    # No scale, no guessed constraints, no claim of semantic correctness.
    result={"schema_version":1,"source_sha256":sha,"source_stage":d["stage"],
            "units":"unitless","status":"interpretation_candidate",
            "algorithm":"rdp-circle-v1","unresolved":["physical scale","intended constraints"],
            "entities":entities}
    return result,svg_for(lines,circles)


def as_ir(candidate, sources):
    """Convert a bounded interpretation into the existing neutral editable IR."""
    from tooling.geometry_ir import context_hash, parse
    entities = candidate["entities"]
    if not 1 <= len(entities) <= 32:
        return None
    source = candidate["source_sha256"]
    ir = {"schema_version":1, "units":"unitless", "context_sha256":context_hash(sources),
          "entities":[{**e, "id":f"ink{i+1}", "confidence":0.5, "source":source}
                      for i,e in enumerate(entities)],
          "constraints":[],
          "unresolved":[{"quantity":q,"source":source,"confidence":0}
                        for q in candidate["unresolved"]]}
    parsed, issues = parse(ir)
    return parsed if not issues else None
