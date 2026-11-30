# Geometry IR v1

Install dependencies from this directory's requirements.txt. Validate an explicit proposal with python -m tooling.geometry_ir PATH. The JSON Schema is tooling/geometry_ir.schema.json. See docs/design/geometry-ir.md for the contract and limitations. The current local numerical backend is NumPy, not SolveSpace.

An optional inputs/NAME/geometry.ir.json is a proposal; normal image-only workspaces remain valid. Compute context_sha256 with tooling.geometry_ir.context_hash(discover(root)[i]["inputs"]). Each entity, constraint and unresolved item cites the SHA-256 of actual source bytes (an image or note, not the proposal). Reconciliation detects stale context, stores the proposed IR and verification result under output/revisions/<rev>/, and does not write accepted.json. A verified underconstrained result is still a candidate and not approved for manufacturing. No provider calls are performed.
