# Geometry IR: decision record (v1)
Status: accepted design for implementation; planar only.

## Alternatives
1. Flat typed entities and constraints. Small, readable diffs, stable local IDs, direct validation and numerical adapter. Unknowns are explicit records, never numeric defaults. Failure: ambiguous reference semantics unless typed ports are enforced. Versioned schema and explicit migrations.
2. General typed constraint graph. Strong for assemblies, feature relationships and graph rewriting; unknowns as variable nodes. Failure: graph isomorphism cost, verbose edits, harder reviews and merge conflicts on shared nodes. Schema evolves via node/edge versions. Defer general graph until assemblies actually require it.
3. Replayable operation log. Excellent for construction provenance and replay; unknown parameters can suspend operations. Failure: replay depends on backend versions, reordering concurrent operations changes meaning, and a valid operation history can yield invalid geometry. Version each operation. Keep this as separate provenance, not the interchange contract.

## Decision
Flat typed sketch plus explicit references, forming a small constraint graph; immutable candidate plus separate construction provenance. Each entity and constraint has confidence and SHA-256 evidence (reference bytes or input.md bytes). Evidence is traceability, not proof of measurement. Units are mm or unitless; unknown scale is not mm. Initial coordinates are hypotheses, not measurements. Explicit unresolved records block solving/promotion to dimensioned CAD. No invented values. v1 only; migration rejects unknown versions.

Use line endpoints, circle center/radius, arc center/start/end (CCW, non-full, implicit equal radius). Constraint references are entity ID plus typed port where needed. Coincident/distance operate on two points; parallel/perpendicular on lines; horizontal/vertical on one line; equal on same-family lengths/radii; tangent on line/circle or line/arc supporting curves, or two circular curves with explicit external/internal mode. Tangency is supporting-curve tangency, not proof of contact on trimmed segments. Document and reject unsupported combinations. Distance is positive and metric only in mm. All constraints are hard regardless of confidence. No automatic relaxation.

## Solving and verification
Separate structural validation, numerical solve, and independent residual verification. A feasible solution is not a unique or intended solution. DOF is a local numerical Jacobian rank estimate (including rigid motion), not global uniqueness; singular or near-degenerate sketches can be ambiguous. Redundancy is local rank dependence, not proof of logical implication. An unsuccessful solver attempt is not proof of inconsistency. Solver output must satisfy independent NumPy verification. Use a backend only after demonstrating it is installable and its semantics are mapped; a portable bounded numerical backend may be used with disclosed limitations. No executable model-generated code.
Axis constraints are frame-dependent; only transform axis-free constraints under arbitrary rotation. Scale dimensional values with coordinates. Translation leaves intrinsic constraints unchanged. Never compare DOF across singular configurations.

## Identity and rendering
Canonical identity includes geometry, units, constraints, evidence, confidence and unresolved items; excludes only entity/constraint identifiers and array order. Preserve point roles, arc orientation, values, coordinate frame and duplicate multiplicity. Canonicalize by entity payload and enumerate ambiguous identical-payload labels with a strict work limit; reject over-limit graphs rather than claim a false invariant. This is not geometric congruence, nor tolerance-based equivalence. SVG is deterministic from validated input (not solver-dependent), fixed decimal formatting, sorted primitives, no timestamps or arbitrary embedded markup. It is a preview, not a manufacturing drawing.

## Reconciliation
Explicit submitted geometry IR is optional; no new user workflow requirement. Source snapshot includes its bytes; derived candidate under output/revisions/<rev>/geometry.ir.json plus validation record and canonical hash. Bind evidence hashes to actual snapshot sources (not the proposal itself). Invalid, unresolved or stale proposals never become accepted geometry. Existing reference acceptance remains separate; no automatic promotion. A later provider can publish proposals through the same interface. Changes in notes or images must not silently imply old interpretation is still current: bind proposal to exact evidence snapshot. No edits to inputs in this implementation.

## Hostile review and boundaries
- Noisy image-derived values may satisfy math yet misunderstand the object: source provenance, confidence, unresolved and explicit human review; no fabrication.
- 3D/assemblies not modeled: reject unknown schema/types, use future version.
- Large or highly symmetric sketches: bounded entities/constraints, parser bytes/depth and canonicalization work; reject rather than hang.
- Solver drift: record backend and version, independent residual checks, fixture tests, no promise of bit-identical solved floats across platforms.
- Merge conflicts: stable user IDs in source, immutable output revisions; do not merge competing candidate outputs automatically.
- Degeneracy and multiple branches: reject zero-length and full arcs; local rank only; support-curve tangency cannot validate trimmed contact.
- Evidence changes: stale proposals are blocked, not silently interpreted as current.
