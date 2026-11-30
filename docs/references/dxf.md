# DXF interoperability

Primary reference: [Autodesk AutoCAD 2012 DXF Reference](https://images.autodesk.com/adsk/files/autocad_2012_pdf_dxf-reference_enu.pdf), chapters HEADER, TABLES, BLOCKS and ENTITIES (LINE, ARC, CIRCLE, LWPOLYLINE, POLYLINE, ELLIPSE, SPLINE, DIMENSION). Implementation: [ezdxf LWPolyline documentation](https://ezdxf.readthedocs.io/en/stable/dxfentities/lwpolyline.html).

DXF is a native source, not a raster trace. Its group codes and object coordinate system are interpreted by ezdxf. Preserve original source and metadata; do not imply that a reduced IR preserves every DXF feature.

| Native entity | Current mapping |
|---|---|
| LINE | World XY endpoints |
| CIRCLE, ARC | Exact center/radius/endpoints; negative Z OCS orientation reversed for CCW IR |
| LWPOLYLINE, 2D POLYLINE | Virtual analytic line and arc segments; bulge = tan(sweep/4); widths unsupported |
| ELLIPSE, SPLINE | Direct editable definitions for supported variants; sampled display |
| DIMENSION, TEXT, other annotations | Inventory; user-confirmed aligned distances may become driving constraints |
| INSERT | Bounded uniform positive planar expansion |
| HATCH, REGION, MESH, 3DSOLID | Native source retained; no reduced IR |
| Layers / blocks | Inventory, layer visibility/exclusion controls, bounded block expansion |

Only model space and world XY (z=0) are reduced. Unknown scale is unitless. Explicit closed polylines and circles are detected, not certified as valid machining boundaries. Layer visibility is recorded and the workbench can filter imported layers; the curve preview does not reproduce drawing styling. Dimensions start as annotation metadata, not verified constraints. No paper space, xrefs, feature history or automatic solid construction. Entity limits, parser timeout and audit checks are not a sandbox. Geometry IR v1 has a 32-entity limit. New journal or source evidence changes the context key, leaving historical inspections untouched.

Future extensions: general constraint solving on ellipses/splines, periodic/fit-only spline import, arbitrary block transforms, topology on direct curves, angular/radial/projected dimensions, and persistent layer semantics in the neutral IR.

## Profile development increment

Uniform positive planar INSERT transforms (including nested references) expand into supported analytic curves; nonuniform, mirrored, array, xref and skipped transforms block complete drafts. Layer inheritance for layer 0 is recorded per expanded entity, with IR IDs. Ellipse/spline native parameters are serialized separately from sampled previews. For bounded analytic geometry the endpoint graph distinguishes closed/open/branched components, and pairwise curve intersections detect overlap and non-endpoint contact. The analysis is tolerance-based, does not determine nesting or create a face, and is not fabrication acceptance. `dimensioned.svg` reports measured overall XY extents, not driving constraints. Workbench exposes layer metadata, profile results and this measured preview. See the following increments for direct curves and drawing controls.

## Exact direct curves

Ellipse (center, major-axis vector, ratio and parametric interval) and bounded open clamped rational B-spline (degree, knots, poles and positive weights) are now directly editable IR entities. They are held unchanged during constraint solving; DOF counts exclude them, and constraints referencing them are rejected. The SVG uses sampled display; DXF and STEP are constructed using native ellipse/B-spline definitions and reimported with sampled parameter-correspondence checks. That check is not a mathematical proof of spline equivalence. Fit-only, periodic or unsupported splines remain native sources with preview only. Extent drawings and topology checks remain limited to lines/arcs/circles. Older v1 readers do not understand these additive entity types.

## Drawing controls

The imported layer map is a view-only filter. Explicitly excluding hidden layers removes their entities and dependent constraints from the new proposal; it never rewrites the original DXF. Layer classification is not persisted as an IR attribute. Supported dimension annotations with explicit scale and matching endpoints are offered as measured distances; the user must choose endpoint identities and confirm intent. Text overrides, projected lengths that differ from true point distance, angular/radial dimensions and unmatched references are not promoted. The confirmation enters the human edit journal and creates a sourced distance constraint. Metric line/arc/circle profiles generate separate native dimensioned DXF and SVG with measured overall extents, including after CAD realization. Direct curve extents are deferred pending exact extrema analysis.

### Extended constraints and layer metadata

IR entities may carry `layer` and `construction` fields. Layer names survive native DXF realization; construction designation is IR metadata, not an instruction to delete or skip geometry. Radius (mm) and unsigned directed-line angle (degrees, strictly between 0 and 180) are sourced driving constraints. Ellipse and clamped spline endpoints participate in coincidence/distance solving: active ellipse centers and major-axis vectors and active spline control points may move; ratio, interval, knots and weights are fixed. Inactive direct curves remain fixed. This is a bounded local solver, not general curve tangency or arbitrary curvature constraint solving. Existing v1 readers may reject additive fields and constraints.

Planar nonuniform and reflected block references are passed through ezdxf's native virtual entity transformation; supported curves remain analytic, and skipped or nonrepresentable transforms block the draft. Nested shear, xrefs, arrays and nonplanar geometry are not promised. See the [INSERT transform reference](https://ezdxf.readthedocs.io/en/stable/blocks/insert.html).

Fit-only spline input can be reconstructed using ezdxf's CAD interpolation algorithm, but it is explicitly an unresolved candidate at confidence 0.5 until a human confirms it. Wrapped-pole closed splines are normalized to an equivalent clamped interval via the kernel and checked at 129 parameters; native periodic flags remain in inspection metadata, not in the neutral export. This does not guarantee general periodic spline support or exact fit-only reconstruction across CAD engines.
