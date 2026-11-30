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
        from ezdxf.math import Vec3
        if not len(e.control_points):
            if e.dxf.flags&3 or not 2<=len(e.fit_points)<=64:raise ValueError("unsupported fit-only spline")
            tool=e.construction_tool()
            pts=[point(Vec3(p),scale) for p in tool.control_points]
            result={"type":"spline","degree":int(tool.degree),"control_points":pts,
                    "knots":[float(x) for x in tool.knots()],"weights":[float(x) for x in tool.weights()] or [1.]*len(pts)}
        else:
            pts=[point(Vec3(p),scale) for p in e.control_points]
            result={"type":"spline","degree":int(e.dxf.degree),"control_points":pts,
                    "knots":[float(x) for x in e.knots],"weights":[float(x) for x in e.weights] or [1.]*len(pts)}
            if e.dxf.flags&3:
                result=clamp_closed(result)

    if not valid(result):raise ValueError("unsupported or degenerate exact curve")
    return result


def clamp_closed(e):
    """Normalize explicitly supplied closed wrapped-pole curves to a clamped interval.
    Retain original periodic flags/poles in native inspection; verify sampled equivalence.
    """
    from itertools import groupby
    from OCP.gp import gp_Pnt
    from OCP.Geom import Geom_BSplineCurve
    from OCP.TColgp import TColgp_Array1OfPnt
    from OCP.TColStd import TColStd_Array1OfReal,TColStd_Array1OfInteger
    pts=e["control_points"];n=len(pts);p=e["degree"];k=e["knots"];w=e["weights"]
    if not 1<=p<=11 or not p<n<=128 or len(k)!=n+p+1 or len(w)!=n or any(x<1e-9 for x in w) or any(a>b for a,b in zip(k,k[1:])) or k[p]>=k[n]:
        raise ValueError("unsupported closed spline knot structure")
    if k[p+1]<=k[p] or k[n-1]>=k[n]:raise ValueError("ambiguous closed spline boundary span")
    if math.dist(evaluate(e,0),evaluate(e,1))>1e-6:raise ValueError("closed spline endpoints disagree")
    if valid(e):return e
    poles=TColgp_Array1OfPnt(1,n);weights=TColStd_Array1OfReal(1,n)
    for i,((x,y),weight) in enumerate(zip(pts,w),1):poles.SetValue(i,gp_Pnt(x,y,0));weights.SetValue(i,weight)
    groups=[(x,len(list(g))) for x,g in groupby(k)]
    knots=TColStd_Array1OfReal(1,len(groups));mult=TColStd_Array1OfInteger(1,len(groups))
    for i,(x,m) in enumerate(groups,1):knots.SetValue(i,x);mult.SetValue(i,m)
    try:
        curve=Geom_BSplineCurve(poles,weights,knots,mult,p,False)
        curve.Segment(k[p],k[n])
        new={"type":"spline","degree":p,
             "control_points":[[curve.Pole(i).X(),curve.Pole(i).Y()] for i in range(1,curve.NbPoles()+1)],
             "weights":[curve.Weight(i) for i in range(1,curve.NbPoles()+1)],
             "knots":[curve.Knot(i) for i in range(1,curve.NbKnots()+1) for _ in range(curve.Multiplicity(i))]}
    except Exception as exc:
        raise ValueError("closed spline normalization failed") from exc
    if not valid(new) or any(math.dist(evaluate(e,i/128),evaluate(new,i/128))>1e-6 for i in range(129)):
        raise ValueError("closed spline normalization changed curve")
    return new
