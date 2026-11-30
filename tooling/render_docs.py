"""Generate reviewable README geometry visuals from explicit primitives and a checked IR fixture."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from tooling.geometry_ir import render_svg, validate

ROOT = Path(__file__).resolve().parents[1]
START = "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"960\" height=\"680\" viewBox=\"0 0 960 680\" role=\"img\" aria-labelledby=\"title\">\n<title id=\"title\">Geometry IR v1 vocabulary</title>\n<rect width=\"960\" height=\"680\" rx=\"20\" fill=\"#f7f9fa\"/>\n<g font-family=\"system-ui,sans-serif\" fill=\"#17252d\">\n<text x=\"34\" y=\"38\" font-size=\"26\" font-weight=\"700\">Geometric entities</text>\n<text x=\"34\" y=\"67\" font-size=\"14\" fill=\"#54666d\">Analytic planar geometry · Geometry IR v1</text>\n"
MID = "<path d=\"M34 276 H926\" stroke=\"#d5dfe1\"/>\n<text x=\"34\" y=\"316\" font-size=\"26\" font-weight=\"700\">Geometric constraints</text>\n"
TAIL = "<text x=\"34\" y=\"653\" font-size=\"13\" fill=\"#54666d\">Illustrative supporting geometry · Tangency uses supporting curves · Dimensions require source evidence.</text>\n</g>\n</svg>\n"
ENTITIES = [["Line","<path d=\"M-65 35 L65 -35\"/><circle cx=\"-65\" cy=\"35\" r=\"5\" fill=\"#0d9488\"/><circle cx=\"65\" cy=\"-35\" r=\"5\" fill=\"#0d9488\"/>"],["Circle","<circle r=\"48\"/><path d=\"M0 0 H48\" stroke-dasharray=\"6 5\" stroke-width=\"2\"/><circle r=\"4\" fill=\"#0d9488\"/>"],["Arc","<path d=\"M-45 0 A45 45 0 1 1 27 36\"/><path d=\"M-45 0 H0 L27 36\" stroke-dasharray=\"6 5\" stroke-width=\"2\"/><circle cx=\"-45\" r=\"5\" fill=\"#0d9488\"/><circle cx=\"27\" cy=\"36\" r=\"5\" fill=\"#0d9488\"/><circle r=\"4\" fill=\"#0d9488\"/>"]]
CONSTRAINTS = [["Coincident","<path d=\"M-52 35 L0 -20 L52 35\"/><circle cy=\"-20\" r=\"7\" fill=\"#0d9488\"/>"],["Parallel","<path d=\"M-52 0 L52 -35 M-52 35 L52 0\"/><path d=\"M-6 -21 L4 -10 M-6 14 L4 25\" stroke-width=\"3\"/>"],["Perpendicular","<path d=\"M-40 -40 V35 H55 M-40 12 H-17 V35\"/>"],["Tangent","<circle cy=\"-12\" r=\"36\"/><path d=\"M-58 24 H58\"/><circle cy=\"24\" r=\"5\" fill=\"#0d9488\"/>"],["Equal","<path d=\"M-52 -20 H52 M-52 25 H52 M-5 -29 L5 -11 M-5 16 L5 34\"/>"],["Horizontal","<path d=\"M-56 0 H56\"/><path d=\"M-28 24 H28\" stroke-dasharray=\"6 4\" stroke-width=\"2\"/>"],["Vertical","<path d=\"M-8 -44 V44\"/><path d=\"M18 -25 V25\" stroke-dasharray=\"6 4\" stroke-width=\"2\"/>"],["Distance","<path d=\"M-45 -33 V35 M45 -33 V35 M-45 8 H45 M-45 8 L-31 -2 M-45 8 L-31 18 M45 8 L31 -2 M45 8 L31 18\"/>"]]


def cell(item, x, y):
    label, body = item
    return f'<g transform="translate({x} {y})"><g fill="none" stroke="#0d9488" stroke-width="4" stroke-linecap="round" stroke-linejoin="round">{body}</g><text y="77" text-anchor="middle" font-size="20" font-weight="550">{label}</text></g>\n'


def vocabulary():
    return (START + "".join(cell(a, 160 + i*320, 165) for i,a in enumerate(ENTITIES))
            + MID + "".join(cell(a, 120 + (i%4)*240, 390 + (i//4)*155) for i,a in enumerate(CONSTRAINTS))
            + TAIL)


def example():
    fixture = json.loads((ROOT / "tests/fixtures/workbench-profile.json").read_text())
    result = validate(fixture)
    if result.status != "verified":
        raise ValueError("documentation fixture failed independent verification")
    return (render_svg(fixture)
            .replace('viewBox="-100 -100 200 200"', 'viewBox="-55 -37 110 74" width="660" height="444"')
            .replace('stroke="black" stroke-width="0.2">\n',
                     'stroke="#0d9488" stroke-width="0.35">\n<rect x="-55" y="-37" width="110" height="74" rx="2" fill="#f7f9fa" stroke="none"/>\n'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for name, content in (("geometry-vocabulary.svg", vocabulary()), ("geometry-example.svg", example())):
        target = ROOT / "docs/assets" / name
        if args.check:
            if not target.is_file() or target.read_bytes() != content.encode():
                raise SystemExit(f"Documentation image is stale: {target}")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content.encode())
    print("Geometry documentation images are reproducible.")


if __name__ == "__main__":
    main()
