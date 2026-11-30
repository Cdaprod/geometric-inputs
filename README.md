# Geometric Inputs

A filesystem-first workspace for evolving creative geometric ideas. No CAD application, manifest, CLI, or project template is needed to begin.

## Visual geometry workbench

Open [inputs/index.html](inputs/index.html) for the shared workbench. For discovery and repository-bound editing, start the local service from the repository root:

```sh
python -m pip install -r templates/operations/geometry-ir/requirements.txt
python -m tooling.workbench
```

Visit http://127.0.0.1:8765/inputs/index.html. Direct file mode supports importing and exporting draft JSON. See [the workbench contract](docs/design/visual-workbench.md) for evidence, save semantics and limitations.

![Generated reference diagram of supported geometry entities and constraints](docs/assets/geometry-vocabulary.svg)

### Verified geometry preview

![Synthetic rectangular plate with two equal-radius holes generated from a verified Geometry IR fixture](docs/assets/geometry-example.svg)

This preview is generated from the [synthetic IR fixture](tests/fixtures/workbench-profile.json), not from a user reference. The diagrams are regenerated with `python -m tooling.render_docs` and checked in CI.

## Start an input workspace

Create `inputs/ANYUPPERCASENAME/` and place your reference photographs, drawings, measurements, notes or existing CAD files directly in it. Commit them normally. Names match `^[A-Z]+$` (ASCII letters only, any nonzero length). A single image is enough. Git does not track empty folders, so add at least one file to publish a new input workspace.

```text
inputs/CABLEGUIDE/
  reference.jpg
  notes.md
  output/             # appears only after an operation generates something
    concept-001.svg
    profile-001.dxf
    body-001.step
```

The examples above are illustrative, not generated artifacts. All five initial input workspaces contain only their original design notes. Everything outside `output/` is an input; output files can also be used as inputs to future operations. Keep prior versions; use new filenames for new derivations. Commit outputs when useful; they are not ignored. No automatic geometry is generated from an image merely because it is committed.

## Discovery and CI

Python 3.11+; no third-party packages needed for discovery.

```sh
python -m tooling.inputs list
python -m tooling.inputs inventory
python -m tooling.inputs validate
python -m unittest discover -s tests -v
```

CI discovers input workspaces dynamically, checks the namespace, and produces a read-only SHA-256 inventory as a CI artifact. An inventory is not a provenance graph: future operations will explicitly record derivation relationships. CI does not write to the repository, run arbitrary user inputs, or fabricate parts.

## Templates

`templates/operations/` contains optional independent operation examples. The existing planar-profile example is retained; it is not a reference-image interpreter. Future operations should take selected input files and parameters, generate editable artifacts into the same input workspace's `output/`, and record input/output identities and operation metadata. No central CAD backend is required.

## Manufacturing boundary

Neptune Observatory is a downstream fabrication destination, not the creative origin. No direct delivery, slicing, or printing is configured here. The drill sleeve workspace is precision-tooling exploration, not an approved FDM rotating adapter.

## Continuous reference reconciliation

Append requests or corrections to `input.md` and add images directly to `inputs/NAME/`. A changed source snapshot creates a new candidate; unchanged control maps can be reused. The previous accepted reference baseline is never replaced automatically. See [reference operation](templates/operations/reference-constraints/README.md) and [pipeline design](templates/operations/reference-constraints/PIPELINE.md). CI publishes candidate files for review, not automatic repository commits. Image interpretation and CAD remain separate future operations.

## Geometry IR

The optional [Geometry IR v1](docs/design/geometry-ir.md) is a typed planar proposal and verification contract. See [operation instructions](templates/operations/geometry-ir/README.md). Input images and notes do not require an IR; no model inference or CAD export runs automatically. Stale and unresolved geometry proposals block the candidate without overwriting earlier output. Verified geometry revisions include a fitted `geometry.preview.svg` alongside the IR and validation record.
