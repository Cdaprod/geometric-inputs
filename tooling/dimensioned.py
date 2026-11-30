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


def measured_dxf(ir,path):
    """Native DIMENSION annotations of overall measured extents (metric analytic curves)."""
    import ezdxf
    if ir["units"]!="mm":raise ValueError("metric drawing required")
    x,y,u,v=bounds(ir["entities"]);w,h=u-x,v-y
    doc=ezdxf.new("R2010",units=4)
    doc.layers.new("MEASURED_EXTENTS")
    model=doc.modelspace()
    for e in ir["entities"]:
        if e["type"]=="line":model.add_line(e["start"],e["end"])
        elif e["type"]=="circle":model.add_circle(e["center"],e["radius"])
        else:
            a=math.degrees(angle(e["center"],e["start"]))%360
            model.add_arc(e["center"],radius(e),a,(a+math.degrees(sweep(e)))%360)
    offset=max(w,h)*.15
    expected=[]
    for extent,base,p1,p2,theta in ((w,(x,v+offset),(x,v),(u,v),0),
                                    (h,(u+offset,y),(u,y),(u,v),90)):
        if extent<=1e-8:continue
        annot=model.add_linear_dim(base=base,p1=p1,p2=p2,angle=theta,
                                   dxfattribs={"layer":"MEASURED_EXTENTS"})
        annot.render()
        expected.append(extent)
    doc.saveas(path)
    reopened=ezdxf.readfile(path)
    if reopened.units!=4 or reopened.audit().errors:raise ValueError("invalid measured DXF")
    actual=[float(e.get_measurement()) for e in reopened.modelspace().query("DIMENSION")]
    if len(actual)!=len(expected) or any(abs(a-b)>1e-6 for a,b in zip(actual,expected)):
        raise ValueError("dimension annotation roundtrip mismatch")
