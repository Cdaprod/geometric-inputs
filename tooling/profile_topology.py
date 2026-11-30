"""Bounded analytic XY profile analysis. Never auto-heal or certify manufacture."""
from __future__ import annotations
import math

TOL=1e-6
MAX_CURVES=256
TAU=math.tau

def sub(a,b):return (a[0]-b[0],a[1]-b[1])
def add(a,b):return (a[0]+b[0],a[1]+b[1])
def mul(a,k):return (a[0]*k,a[1]*k)
def dot(a,b):return a[0]*b[0]+a[1]*b[1]
def cross(a,b):return a[0]*b[1]-a[1]*b[0]
def norm(a):return math.hypot(*a)
def near(a,b):return math.dist(a,b)<=TOL

def radius(e):return e["radius"] if e["type"]=="circle" else math.dist(e["center"],e["start"])
def angle(c,p):return math.atan2(p[1]-c[1],p[0]-c[0])
def sweep(e):return (angle(e["center"],e["end"])-angle(e["center"],e["start"]))%TAU

def on(e,p):
    if e["type"]=="line":
        d=sub(e["end"],e["start"]); q=sub(p,e["start"])
        n=norm(d)
        return abs(cross(d,q))<=TOL*n and -TOL<=dot(q,d)/n<=n+TOL
    c=e["center"];r=radius(e)
    if abs(norm(sub(p,c))-r)>TOL:return False
    if e["type"]=="circle":return True
    if near(p,e["start"]) or near(p,e["end"]):return True
    return (angle(c,p)-angle(c,e["start"]))%TAU<=sweep(e)+TOL/r

def endpoints(e):return [] if e["type"]=="circle" else [e["start"],e["end"]]

def intersections(a,b):
    """Return finite intersection points and overlap flag for supporting curves."""
    if a["type"]=="line" and b["type"]=="line":
        p,q=a["start"],b["start"];u=sub(a["end"],p);v=sub(b["end"],q)
        det=cross(u,v)
        if abs(det)<=1e-12*norm(u)*norm(v):
            if abs(cross(sub(q,p),u))>TOL*norm(u):return [],False
            ts=sorted(dot(sub(x,p),u)/dot(u,u) for x in endpoints(b))
            lo,hi=max(0,ts[0]),min(1,ts[1])
            if (hi-lo)*norm(u)>TOL:return [],True
            if (lo-hi)*norm(u)<=TOL:return [add(p,mul(u,(lo+hi)/2))],False
            return [],False
        t=cross(sub(q,p),v)/det
        x=add(p,mul(u,t))
        return ([x] if on(a,x) and on(b,x) else []),False
    if b["type"]=="line":a,b=b,a
    if a["type"]=="line":
        p=a["start"];u=sub(a["end"],p);unit=mul(u,1/norm(u))
        c=b["center"];r=radius(b)
        foot=add(p,mul(unit,dot(sub(c,p),unit)))
        h=math.dist(foot,c)
        if h>r+TOL:return [],False
        length=math.sqrt(max(0,r*r-h*h))
        pts=[add(foot,mul(unit,k)) for k in (-length,length)]
    else:
        c,d=a["center"],b["center"];r,s=radius(a),radius(b);dist=math.dist(c,d)
        if dist<=TOL and abs(r-s)<=TOL:
            if "circle" in (a["type"],b["type"]):return [],True
            # Co-circular arcs overlap iff an endpoint is interior, or their midpoints coincide with interior.
            for e,f in ((a,b),(b,a)):
                t=angle(e["center"],e["start"])+sweep(e)/2
                mid=add(e["center"],(radius(e)*math.cos(t),radius(e)*math.sin(t)))
                if on(f,mid) and not any(near(mid,p) for p in endpoints(f)):return [],True
                if any(on(f,p) and not any(near(p,q) for q in endpoints(f)) for p in endpoints(e)):return [],True
            return [p for p in endpoints(a) if on(b,p)],False
        if dist<=TOL or dist>r+s+TOL or dist<abs(r-s)-TOL:return [],False
        u=mul(sub(d,c),1/dist);x=(r*r-s*s+dist*dist)/(2*dist)
        h=math.sqrt(max(0,r*r-x*x));foot=add(c,mul(u,x));v=(-u[1],u[0])
        pts=[add(foot,mul(v,k)) for k in (-h,h)]
    result=[]
    for p in pts:
        if on(a,p) and on(b,p) and not any(near(p,q) for q in result):result.append(p)
    return result,False

def analyze(entities,units):
    """Endpoint graph plus pairwise analytic intersections; no nesting or face inference."""
    result={"units":units,"tolerance":TOL,"status":"not_analyzed","components":[],"intersections":[]}
    if not entities or len(entities)>MAX_CURVES:
        result["reason"]="empty_or_curve_limit";return result
    if any(e["type"] not in ("line","circle","arc") for e in entities):
        result["reason"]="unsupported_curve";return result
    if any((e["type"]=="line" and norm(sub(e["end"],e["start"]))<=TOL) or
           (e["type"]!="line" and radius(e)<=TOL) or
           (e["type"]=="arc" and (near(e["start"],e["end"]) or abs(radius(e)-math.dist(e["center"],e["end"]))>TOL)) for e in entities):
        result["reason"]="degenerate_curve";return result
    # Clustering is conservative: ambiguous non-transitive proximity is rejected.
    nodes=[];edges={};adj={}
    for e in entities:
        ids=[]
        for p in endpoints(e):
            hits=[i for i,group in enumerate(nodes) if any(near(p,q) for q in group)]
            if len(hits)>1 or (hits and not all(near(p,q) for q in nodes[hits[0]])):
                result["reason"]="ambiguous_endpoint_cluster";return result
            if hits:i=hits[0];nodes[i].append(p)
            else:i=len(nodes);nodes.append([p])
            ids.append(i)
        edges[e["id"]]=ids
        for i in ids:adj.setdefault(i,[]).append(e["id"])
    remaining=set(edges)
    while remaining:
        todo=[min(remaining)];group=set();verts=set()
        while todo:
            eid=todo.pop()
            if eid in group:continue
            group.add(eid);remaining.discard(eid)
            for i in edges[eid]:
                verts.add(i);todo.extend(adj[i])
        degrees=[len(adj[i]) for i in verts]
        kind="closed" if not degrees or all(n==2 for n in degrees) else "branched" if any(n>2 for n in degrees) else "open"
        result["components"].append({"entities":sorted(group),"kind":kind})
    for i,a in enumerate(entities):
        for b in entities[i+1:]:
            pts,overlap=intersections(a,b)
            bad=[p for p in pts if not (any(near(p,q) for q in endpoints(a)) and any(near(p,q) for q in endpoints(b)))]
            if overlap or bad:
                result["intersections"].append({"entities":[a["id"],b["id"]],"kind":"overlap" if overlap else "non_endpoint_contact","points":bad})
    result["status"]="intersecting" if result["intersections"] else "closed_nonintersecting" if all(c["kind"]=="closed" for c in result["components"]) else "open_or_branched"
    return result
