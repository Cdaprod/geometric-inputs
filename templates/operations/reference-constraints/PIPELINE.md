# Continuous geometric reconciliation

## Human interface

Drop reference files directly into inputs/NAME/ and append instructions or corrections to input.md. Markdown is an instruction journal, not executable commands. No required syntax. Example:

    ## 2026-11-30 — correction
    Keep the original mounting profile.
    Change only the cable opening.
    Treat the side photograph as additional evidence, not a replacement.

## Revision and acceptance

New or removed references, changed notes, or changed implementation/settings produce a new source snapshot. Unchanged image controls are reusable when available. Outputs are excluded from source identity unless explicitly selected by a gate. New evidence does not supersede earlier evidence automatically. A candidate never updates the accepted baseline automatically. Previous accepted outputs remain available. Reconcile reports differences from the accepted source snapshot.

A passing extraction only verifies technical execution. A later geometry acceptance must be separate and based on explicit dimensions, topology, invariants, functional interfaces, and human review. Correcting the design should append a correction to input.md; correcting an algorithm should update the operation and add a failing-before/passing-after fixture. Never modify a golden baseline merely to make a failing test green.

## Planned AI boundary (not implemented)

Use an orchestrator and interchangeable multimodal providers, not a custom-trained model in CI by default. The interpreter receives the full source snapshot, changes, prior accepted output and explicit correction text. Produce a schema-validated proposal with observations, evidence references, uncertain dimensions, requested operations and preserved invariants. A separate reviewer checks the proposal. A deterministic executor only runs allowlisted operations, never arbitrary model-generated shell/Python. Unknown scale or contradictory evidence blocks metric CAD. Independent evaluation compares stable requirements, not raw pixels across different views.

Proposed future publication: a scoped bot opens candidate PRs, with source revision and budget checks, bounded retries, no write access to source files or workflows, no secrets exposed to untrusted PRs, and human approval before acceptance. Output-only commits must not invoke paid inference. Model/provider/prompt/schema versions enter the revision identity. Pin model snapshots where available, record inference artifacts and explicit corrections. No fabrication execution.
