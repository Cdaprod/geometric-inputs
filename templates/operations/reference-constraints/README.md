# Reference reconciliation

Run from the repository root with Python 3.12:

    python -m pip install -r templates/operations/reference-constraints/requirements.txt
    python -m tooling.reconcile
    python -m unittest discover -s tests -v

Each source image is normalized, edge-filtered and assigned a deterministic palette. The cache key incorporates source bytes, processing code, settings and library versions. Images are never edited in place. A workspace revision includes every inventoried source (including input.md), the pipeline fingerprint and any explicitly declared gate inputs.

The optional output/accepted.json contains {"revision": "<full SHA-256>"} and refers to a committed revision manifest with its controls. This accepts the reference-processing baseline only, not geometry or manufacturing suitability. Review the actual outputs before creating the pointer. Preserve old revisions.

CI generates candidate artifacts for download, never writes to main or calls an LLM. To persist a candidate, run locally or download the candidate artifact, inspect it and commit the selected output files. Uncommitted CI artifacts are not a durable cross-run cache.

Unsupported HEIC/RAW images block the candidate until exported to a supported format. An optional constraints-gates.json at workspace root is an array of objects with reference, generated and max_chamfer. Use only for explicitly aligned comparable images; no default gate on unrelated views or hand drawings. Gates verify image-space similarity, not physical correctness.

No image is interpreted as metric geometry. No training, CAD reconstruction, auto-approval, slicing or printing.
