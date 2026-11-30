# DXF interoperability

Primary reference: [Autodesk AutoCAD 2012 DXF Reference](https://images.autodesk.com/adsk/files/autocad_2012_pdf_dxf-reference_enu.pdf), chapters HEADER, TABLES, BLOCKS and ENTITIES (LINE, ARC, CIRCLE, LWPOLYLINE, POLYLINE, ELLIPSE, SPLINE, DIMENSION). Implementation: [ezdxf LWPolyline documentation](https://ezdxf.readthedocs.io/en/stable/dxfentities/lwpolyline.html).

DXF is a native source, not a raster trace. Its group codes and object coordinate system are interpreted by ezdxf. Preserve original source and metadata; do not imply that a reduced IR preserves every DXF feature.

| Native entity | Current mapping |
|---|---|
| LINE | World XY endpoints |
| CIRCLE, ARC | Exact center/radius/endpoints; negative Z OCS orientation reversed for CCW IR |
| LWPOLYLINE, 2D POLYLINE | Virtual analytic line and arc segments; bulge = tan(sweep/4); widths unsupported |
| ELLIPSE, SPLINE | Sampled display only, block complete IR |
| DIMENSION, TEXT, other annotations | Inventory only; no driving constraints inferred |
| INSERT, HATCH, REGION, MESH, 3DSOLID | Native source retained; no reduced IR |
| Layers / blocks | Inventory, no block expansion or layer editing |

Only model space and world XY (z=0) are reduced. Unknown scale is unitless. Explicit closed polylines and circles are detected, not certified as valid machining boundaries. Layer visibility is recorded but the curve preview does not reproduce drawing styling. Dimensions are annotation metadata, not verified constraints. No paper space, xrefs, feature history or automatic solid construction. Entity limits, parser timeout and audit checks are not a sandbox. Geometry IR v1 has a 32-entity limit. New journal or source evidence changes the context key, leaving historical inspections untouched.

Future extensions: connected-profile topology and self-intersection checks; exact ellipse and spline IR with independent verification; reusable block expansion with unit and transform semantics; dimensioned SVG/DXF and layer/construction controls. Do not claim these are implemented until conformance tests pass.

## Profile development increment

Uniform positive planar INSERT transforms (including nested references) expand into supported analytic curves; nonuniform, mirrored, array, xref and skipped transforms block complete drafts. Layer inheritance for layer 0 is recorded per expanded entity, with IR IDs. Ellipse/spline native parameters are serialized separately from sampled previews. For bounded analytic geometry the endpoint graph distinguishes closed/open/branched components, and pairwise curve intersections detect overlap and non-endpoint contact. The analysis is tolerance-based, does not determine nesting or create a face, and is not fabrication acceptance. `dimensioned.svg` reports measured overall XY extents, not driving constraints. Workbench exposes layer metadata, profile results and this measured preview. Exact editable ellipse/spline IR, driving constraints, active layer filtering and dimensioned DXF remain separate work.

## Exact direct curves

Ellipse (center, major-axis vector, ratio and parametric interval) and bounded open clamped rational B-spline (degree, knots, poles and positive weights) are now directly editable IR entities. They are held unchanged during constraint solving; DOF counts exclude them, and constraints referencing them are rejected. The SVG uses sampled display; DXF and STEP are constructed using native ellipse/B-spline definitions and reimported with sampled parameter-correspondence checks. That check is not a mathematical proof of spline equivalence. Fit-only, periodic or unsupported splines remain native sources with preview only. Extent drawings and topology checks remain limited to lines/arcs/circles. Older v1 readers do not understand these additive entity types.
