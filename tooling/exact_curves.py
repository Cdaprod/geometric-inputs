"""Directly editable exact ellipse and clamped rational B-spline definitions.

These curves are held fixed during the v1 line/circle/arc constraint solve.
"""
from __future__ import annotations
import math

TYPES={"ellipse","spline"}
TAU=math.tau

def valid(e):
    if e["type"]=="ellipse":
        a=math.hypot(*e["major_axis"])
        return a>=1e-5 and a*e["ratio"]>=1e-5 and 0<=e["start_param"]<TAU and 0<e["sweep"]<=TAU
    n=len(e["control_points"]);p=e["degree"];k=e["knots"];w=e["weights"]
    if type(p) is not int or not 1<=p<n or len(k)!=n+p+1 or len(w)!=n or any(x<1e-9 for x in w):return False
    if any(a>b for a,b in zip(k,k[1:])) or k[n]-k[p]<1e-12:return False
    if k[:p+1]!=[k[p]]*(p+1) or k[n:]!=[k[n]]*(p+1):return False
    if k[p+1]<=k[p] or k[n-1]>=k[n]:return False
    run=1
    for a,b in zip(k[p+1:n],k[p+2:n]):
        run=run+1 if a==b else 1
        if run>p:return False
    return any(math.dist(e["control_points"][0],q)>=1e-5 for q in e["control_points"][1:])

def evaluate(e,t):
    if e["type"]=="ellipse":
        a,b=e["major_axis"];x,y=e["center"];r=e["ratio"];theta=e["start_param"]+e["sweep"]*t
        c,s=math.cos(theta),math.sin(theta)
        return [x+a*c-b*r*s,y+b*c+a*r*s]
    p=e["degree"];k=e["knots"];n=len(e["control_points"]);w=e["weights"]
    u=k[p]+(k[n]-k[p])*t
    span=n-1 if t>=1 else next(i for i in range(p,n) if k[i]<=u<k[i+1])
    d=[[x*w[j],y*w[j],w[j]] for j,(x,y) in enumerate(e["control_points"]) if span-p<=j<=span]
    for r in range(1,p+1):
        for j in range(p,r-1,-1):
            i=span-p+j;den=k[i+p-r+1]-k[i]
            alpha=(u-k[i])/den if den else 0.
            d[j]=[(1-alpha)*a+alpha*b for a,b in zip(d[j-1],d[j])]
    x,y,z=d[p]
    return [x/z,y/z]

def samples(e,n=128):
    return [evaluate(e,i/n) for i in range(n+1)]

def enclosure(e):
    if e["type"]=="spline":return e["control_points"]
    x,y=e["center"];r=math.hypot(*e["major_axis"])
    return [[x-r,y-r],[x+r,y+r]]

def from_dxf(e,scale,point):
    if e.dxftype()=="ELLIPSE":
        c=point(e.dxf.center,scale);a=point(e.dxf.major_axis,scale)
        n=e.dxf.extrusion
        if abs(n.x)>1e-8 or abs(n.y)>1e-8 or abs(abs(n.z)-1)>1e-8:raise ValueError("tilted ellipse")
        start=float(e.dxf.start_param);end=float(e.dxf.end_param)
        delta=end-start
        sweep=TAU if abs(abs(delta)-TAU)<1e-8 else delta%TAU
        if n.z<0:start=-end
        result={"type":"ellipse","center":c,"major_axis":a,"ratio":float(e.dxf.ratio),"start_param":start%TAU,"sweep":sweep}
    else:
        # Fit-only, periodic and closed-flag splines are not silently reconstructed.
        if e.dxf.flags&3:raise ValueError("closed/periodic spline requires native extension")
        from ezdxf.math import Vec3
        pts=[point(Vec3(p),scale) for p in e.control_points]
        result={"type":"spline","degree":int(e.dxf.degree),"control_points":pts,
                "knots":[float(x) for x in e.knots],"weights":[float(x) for x in e.weights] or [1.]*len(pts)}
    if not valid(result):raise ValueError("unsupported or degenerate exact curve")
    return result
