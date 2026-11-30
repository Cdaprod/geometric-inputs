"""Optional demonstration: generate a parameterized planar face, not a reference interpretation."""
import argparse
from pathlib import Path
import math


def generate(out, width, height, diameter):
    import cadquery as cq
    import ezdxf
    if not all(math.isfinite(v) and v > 0 for v in (width, height, diameter)) or diameter >= min(width, height):
        raise ValueError('Use finite positive dimensions and a hole smaller than both outer dimensions.')
    out.mkdir(parents=True, exist_ok=True)
    paths = [out / f'profile.{ext}' for ext in ('dxf', 'step', 'svg')]
    if any(p.exists() for p in paths):
        raise FileExistsError('Choose an empty output directory to preserve earlier geometry.')
    x, y, r = width / 2, height / 2, diameter / 2
    corners = [(-x, -y), (x, -y), (x, y), (-x, y)]
    outer = cq.Wire.makePolygon([cq.Vector(a, b, 0) for a, b in corners], close=True)
    inner = cq.Wire.makeCircle(r, cq.Vector(0, 0, 0), cq.Vector(0, 0, 1))
    face = cq.Face.makeFromWires(outer, [inner])
    if not face.isValid():
        raise ValueError('Invalid CAD face')
    cq.exporters.export(face, str(paths[1]))
    doc = ezdxf.new('R2010', units=4)  # millimeters
    msp = doc.modelspace()
    msp.add_lwpolyline(corners, close=True)
    msp.add_circle((0, 0), r)
    doc.saveas(paths[0])
    paths[2].write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width+4}mm" height="{height+4}mm" viewBox="{-x-2} {-y-2} {width+4} {height+4}">\n<g fill="none" stroke="#222" stroke-width="0.2"><rect x="{-x}" y="{-y}" width="{width}" height="{height}"/><circle cx="0" cy="0" r="{r}"/></g>\n</svg>\n', encoding='utf-8')
    # Read the interchange outputs back and check analytic area and DXF entity count.
    imported = cq.importers.importStep(str(paths[1])).val()
    assert imported.isValid()
    assert math.isclose(imported.Area(), width * height - math.pi * r*r, rel_tol=1e-8)
    dxf = ezdxf.readfile(paths[0]); assert dxf.units == 4 and len(dxf.modelspace()) == 2
    assert not dxf.audit().errors
    print(f'Validated planar face ({face.Area():.6f} mm²), DXF and SVG in {out}')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--width', type=float, default=30)
    p.add_argument('--height', type=float, default=20)
    p.add_argument('--hole-diameter', type=float, default=6)
    a = p.parse_args()
    generate(a.out, a.width, a.height, a.hole_diameter)
