"""Dimensioned overview: measured extents, not design requirements."""
from __future__ import annotations
import math
from tooling.profile_topology import angle,sweep,radius

def bounds(entities):
    pts=[]
    for e in entities:
        if e["type"]=="line":pts.extend([e["start"],e["end"]]);continue
        if e["type"] in ("ellipse","spline"):
            # Exact overall extents for these curves require extremum solving, not sampling.
            raise ValueError("extent drawing supports line/circle/arc only")
        c=e["center"];r=radius(e)
        if e["type"]=="arc":pts.extend([e["start"],e["end"]])
        for t in (0,math.pi/2,math.pi,3*math.pi/2):
            if e["type"]=="circle" or (t-angle(c,e["start"]))%math.tau<=sweep(e):
                pts.append([c[0]+r*math.cos(t),c[1]+r*math.sin(t)])
    if not pts:raise ValueError("empty drawing")
    x,y=zip(*pts);return min(x),min(y),max(x),max(y)

def measured_svg(ir):
    from tooling.geometry_ir import render_svg
    x,y,u,v=bounds(ir["entities"]);w,h=u-x,v-y
    s=max(w,h,1e-5);pad=s*.24;stroke=s/420;text=s/26
    # Render exact SVG analytic paths, then add dimension marks outside geometry.
    inner=render_svg(ir).split("\n",1)[1].rsplit("</svg>",1)[0]
    top=-v-pad*.48;right=u+pad*.48
    f=lambda n:format(n,".10g")
    unit=" mm" if ir["units"]=="mm" else " units (scale unknown)"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="960" viewBox="{f(x-pad)} {f(-v-pad)} {f(w+2*pad)} {f(h+2*pad)}">\\n'
            f'<rect x="{f(x-pad)}" y="{f(-v-pad)}" width="{f(w+2*pad)}" height="{f(h+2*pad)}" fill="white"/>\\n'
            f'<g fill="none" stroke="#17252d" stroke-width="{f(stroke)}">{inner}</g>\\n'
            f'<g fill="none" stroke="#168479" stroke-width="{f(stroke)}"><path d="M {f(x)} {f(-v)} V {f(top)} H {f(u)} V {f(-v)} M {f(u)} {f(-v)} H {f(right)} V {f(-y)} H {f(u)}"/></g>\\n'
            f'<g fill="#168479" font-family="sans-serif" font-size="{f(text)}"><text x="{f((x+u)/2)}" y="{f(top-text*.3)}" text-anchor="middle">{w:.6g}{unit}</text>'
            f'<text x="{f(right+text*.3)}" y="{f((-v-y)/2)}" transform="rotate(-90 {f(right+text*.3)} {f((-v-y)/2)})" text-anchor="middle">{h:.6g}{unit}</text></g>\\n'
            '</svg>\\n').replace("\\n","\n")
