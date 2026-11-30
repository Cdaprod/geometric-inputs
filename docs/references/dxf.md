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
