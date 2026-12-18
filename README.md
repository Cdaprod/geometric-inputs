<!-- cdaprod:branding:start -->
<p align="center">
  <img src="https://raw.githubusercontent.com/Cdaprod/Cdaprod/main/assets/branding/logo.svg#gh-light-mode-only" alt="Cdaprod/" width="80%">
  <img src="https://raw.githubusercontent.com/Cdaprod/Cdaprod/main/assets/branding/logo-dark.svg#gh-dark-mode-only" alt="Cdaprod/" width="80%">
</p>
<!-- cdaprod:branding:end -->

# Geometric Inputs

A filesystem-first workspace for evolving creative geometric ideas. No CAD application, manifest, CLI, or project template is needed to begin.

## Visual geometry workbench

The local drawing room follows three steps: **Sketch** for editable geometry, **Freehand** for raw drawing evidence, and **Review & save** for your rationale and proposal verification. Scroll to zoom around the pointer, Shift-drag to pan, or use the canvas buttons to fit the view and toggle the visual grid. **Focus view** expands the canvas. These view controls never change geometry coordinates or imply measured scale. On smaller screens the library and inspector appear beneath the canvas.


![Actual Chromium screenshot of the geometry workbench with a synthetic sketch](docs/assets/workbench-preview.jpg)

*Captured from the running index page using a synthetic demonstration workspace; no user input was modified.*

The shared [inputs/index.html](inputs/index.html) is an optional local sketch editor. **Images are not required.** For discovery, creating workspaces, editing and saving, start the local service from the repository root:

```sh
python -m pip install -r templates/operations/geometry-ir/requirements.txt
python -m tooling.workbench
```

Visit [the local workbench](http://127.0.0.1:8765/inputs/index.html) on the same computer.

### Finger drawing (works without the server)

Open **Freehand input** in index.html. Choose the uppercase workspace, draw with your finger or mouse, and add a sketch note. Undo removes the last stroke. **Capture CAD draft** samples the separate analytic canvas into a visual reference; it does not replace the exact IR. **Export source ZIP** contains workspace-relative `.ink.json` (original strokes) and SVG; for a new namespace optionally include initial input.md. Extract into the repository and commit, without overwriting an existing journal. **Save source** writes the immutable source pair directly when the loopback service is running. Existing generated output and acceptance are untouched.

CI interprets committed ink using conservative polyline simplification and closed-circle recognition, writes a unitless candidate JSON and SVG under the revision's sketches directory, then publishes generated candidates and the catalog. When the interpretation fits Geometry IR v1 (up to 32 entities), it also generates `geometry.draft.json`, selectable in the workbench's geometry source menu. All dimensions remain unresolved until explicitly supplied. This is not semantic image understanding, metric CAD, or automatic design approval.

### Work visually — no images required

1. Expand **Create workspace**, enter an uppercase name (e.g. CABLEGUIDE), and describe the idea. The page creates only `inputs/CABLEGUIDE/input.md` and opens an empty unitless sketch.
2. Add lines, circles or arcs. Select an entity, drag its control points or edit numeric coordinates, and add constraints as needed. Keep scale unknown unless you know the dimensions.
3. Enter a design rationale and select **Verify candidate**. The checked solver result appears as a dashed overlay; **Use solved geometry** copies it into the editable draft.
4. Select **Save proposal** to write `geometry.ir.json` and a content-addressed `workbench-edit-*.json` evidence record. The service never overwrites historical output or accepts a candidate.
5. Use **Input journal → Append to input.md** for additional natural-language requirements. Changes invalidate prior source context; stale proposals are viewable but cannot be silently rebased.
6. Review and commit the changed files normally. See [the workbench contract](docs/design/visual-workbench.md).

If you open index.html directly without the service, you can create or import a portable sketch and download draft JSON; repository discovery, directory creation, validation and write-back require the local service. This is not a hosted remote editor.

### Work without the visual interface

Use Finder, GitHub, a terminal, Freeform or any CAD tool. For example, from the repository root:

```sh
mkdir -p inputs/CABLEGUIDE
printf '# Cable guide\n\nExplore a removable cable support.\n' > inputs/CABLEGUIDE/input.md
git add inputs/CABLEGUIDE
git commit -m "Establish cable guide input"
```

Only run the example for a new workspace; do not overwrite an existing journal. Add references directly whenever available. Append corrections to input.md, or submit a source-bound IR as described in the [Geometry IR operation guide](templates/operations/geometry-ir/README.md).

To process locally rather than rely on CI:

```sh
python -m pip install -r templates/operations/reference-constraints/requirements.txt
python -m pip install -r templates/operations/geometry-ir/requirements.txt
python -m tooling.inputs validate
python -m tooling.reconcile
```

Reconciliation writes candidate outputs when applicable; unresolved metric geometry blocks promotion. Review and commit selected generated files explicitly. Text-only input is valid but does not automatically become geometry until an interpreter or a human supplies a proposal.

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

## Static repository catalog

Every input push is scanned into a versioned inventory. The read-only CI job generates `inputs/catalog.json` (structured inventory, notes, references, output paths and bounded IR drafts) and its classic-script companion `inputs/catalog.js`. A separate main-only publisher reconciles and commits generated candidate files under output/constraints and output/revisions, plus these two catalog files, when their content changes. Blocked candidates may be published for inspection; no acceptance pointer is written. Catalog identity hashes workspace content, not the Git commit itself, so publication is idempotent. No force pushes or source modifications.

The index uses the local service when available; otherwise it consumes the committed catalog and enables an offline sketch immediately. Static IR is an editable, unverified draft, not accepted geometry. Static mode cannot write into the repository or solve constraints. Existing committed files can be browsed or downloaded. After a new catalog commit, pull/sync the repository to refresh local previews.

Regenerate locally with `python -m tooling.catalog`. Use `--check` to check byte equality. The catalog contains only information already present in repository files; notes and small JSON drafts are copied into it so local file viewers do not need fetch access. Do not commit private data to this public repository.

## Discovery and CI

Python 3.11+; no third-party packages needed for discovery.

```sh
python -m tooling.inputs list
python -m tooling.inputs inventory
python -m tooling.inputs validate
python -m unittest discover -s tests -p test_inputs.py -v
```

CI discovers input workspaces dynamically, checks the namespace, and produces a read-only SHA-256 inventory as a CI artifact. An inventory is not a provenance graph: future operations will explicitly record derivation relationships. Read-only CI does not write to the repository; the separate main-only publisher writes generated candidates and catalogs only. Neither runs arbitrary user inputs or fabricates parts.

## Templates

`templates/operations/` contains optional independent operation examples. The existing planar-profile example is retained; it is not a reference-image interpreter. Future operations should take selected input files and parameters, generate editable artifacts into the same input workspace's `output/`, and record input/output identities and operation metadata. No central CAD backend is required.

## Manufacturing boundary

Neptune Observatory is a downstream fabrication destination, not the creative origin. No direct delivery, slicing, or printing is configured here. The drill sleeve workspace is precision-tooling exploration, not an approved FDM rotating adapter.

## Continuous reference reconciliation

Append requests or corrections to `input.md` and add images directly to `inputs/NAME/`. A changed source snapshot creates a new candidate; unchanged control maps can be reused. The previous accepted reference baseline is never replaced automatically. See [reference operation](templates/operations/reference-constraints/README.md) and [pipeline design](templates/operations/reference-constraints/PIPELINE.md). CI publishes candidate files for review; the main-only publisher also persists generated candidates without accepting them. Image interpretation and CAD remain separate future operations.

## Geometry IR

The optional [Geometry IR v1](docs/design/geometry-ir.md) is a typed planar proposal and verification contract. See [operation instructions](templates/operations/geometry-ir/README.md). Input images and notes do not require an IR; no model inference or CAD export runs automatically. Stale and unresolved geometry proposals block the candidate without overwriting earlier output. Verified geometry revisions include a fitted `geometry.preview.svg` alongside the IR and validation record.

## Verified metric CAD realization

Verified, resolved millimeter IR can be exported as analytic planar DXF and STEP edge geometry (not a face, solid or printable mesh). The main publisher runs the CAD realization after reconciliation. Both formats are independently reimported and compared to the solved analytic curves, and immutable export manifests record the revision, dependency versions and hashes. Unknown-scale ink drafts never enter this operation. To run locally, install the planar-profile operation dependencies as well, then run `python -m tooling.reconcile --allow-blocked > /tmp/reconciliation.json` followed by `python -m tooling.cad_realize --report /tmp/reconciliation.json`. Existing exports are verified and reused rather than rewritten; STEP/DXF header bytes can vary across independent initial exports.

`python -m tooling.context_pack NAME` produces a provider-neutral context document with source identities, journal text, reference paths and candidate/acceptance pointers. It is not an inference request; no LLM provider or secret is configured.

## STEP as a first-class input

Copy a .step or .stp file into inputs/NAME/ and commit it. Notes and images are optional. The STEP ingestion stage imports the original B-rep in millimeters, checks kernel validity, extracts topology and bounding dimensions, and generates a four-view wireframe SVG plus metadata and a hash manifest under output/step/<inspection-key>/. The catalog exposes active source files and matching inspections to the index, under CAD source files; a replaced source retains old inspection history without showing it as the active preview. STEP-only workspaces report native_cad_input until the separate STEP inspection stage runs. The main publisher persists generated inspections automatically; read-only CI rejects blocked imports, while the publication report records blocked files without preventing other STEP sources from being inspected. Run locally with python -m tooling.step_ingest after installing the existing planar-profile dependencies. Existing inspections are reused by source bytes and importer versions; journal changes do not invalidate the source inspection. Files over 25 MB, unbounded or overly complex geometry and timed-out kernel imports are blocked. The source remains byte-for-byte unchanged. No assembly hierarchy, parametric history, solid modification, mesh or fabrication is inferred.

## DXF as a bidirectional input

Commit a .dxf directly under inputs/NAME/. The DXF importer uses ezdxf and writes a source/context-bound inspection, model-space SVG preview and (when supported) editable Geometry IR to output/dxf/<key>/. The catalog and local workbench expose the inspection and draft. Explicit INSUNITS values are converted to mm; unspecified or unsupported units remain unitless. Lines, circles, arcs and 2D zero-width polylines are imported analytically, including signed bulges. Supported ellipses and open clamped rational splines are directly editable; unsupported variants are preview-only. Layers, block definitions, dimension annotation metadata and explicit closed entities are inventoried; unsupported geometry blocks complete editable IR rather than silently disappearing. Select a DXF import in Geometry source, edit, verify and save a proposal; the existing metric realization exports verified DXF and STEP. No original drawing is overwritten. See [format references and supported mapping](docs/references/dxf.md).

Local: install the existing planar-profile and geometry-ir operation requirements, then run python -m tooling.dxf_ingest and python -m tooling.catalog. CI runs ingestion and the main publisher commits generated artifacts. Static mode can open and export draft JSON, not write source proposals. No automatic inference of dimensions or design acceptance.

DXF inspection also expands bounded uniform planar block references, records layer-to-IR mappings and native curve parameters, checks analytic profile connectivity/intersections, and generates a measured-extents SVG for complete supported drafts. These diagnostics are not manufacturing approval.

Exact ellipse and open clamped rational spline definitions can now be directly edited in IR (advanced JSON for spline parameters), visualized with sampled curves and exported as native DXF/STEP. The constraint solver does not move these direct curves; its DOF excludes them. Unsupported spline variants remain native sources. See the DXF reference contract for scope.

In an imported DXF draft, the Inspector's DXF layers and dimensions panel supports view-only layer visibility, explicit exclusion of hidden construction layers from a new proposal, and confirmation of matched measured distance annotations as driving constraints. Metric analytic profiles receive separate `dimensioned.svg` and `dimensioned.dxf` measured-extents drawings. Direct curves have editable ellipse fields and spline JSON parameters; the current constraint solver intentionally excludes them.

## Explicit solid feature operations

The optional `inputs/NAME/feature.json` describes a deliberate extrusion of a verified metric proposal. Example:

```json
{"schema_version":1,"type":"extrude","height_mm":5,"outer":["edge1","edge2","edge3","edge4"],"holes":[["hole"]]}
```

Use actual IR entity IDs. All non-construction curves must be assigned exactly once; construction curves are excluded explicitly via IR metadata. Adding the feature request changes the source context: reload or explicitly update the proposal against that evidence before verification. No height is guessed from a sketch. The operation checks analytic closure/intersections, wire and face validity, hole containment, area and volume, then round-trips the face and solid STEP. It publishes immutable candidates beneath the revision's features directory; no slicing, printing or automatic acceptance. Only planar line/circle/arc profiles with one outer boundary and nonnested holes are supported. Run locally via `python -m tooling.features --report /tmp/reconciliation.json` after reconciliation and installing CAD dependencies.

Advanced IR supports sourced radius and line-angle constraints, bounded ellipse/spline endpoint constraints, persistent layer names and explicit construction flags. DXF layers round-trip through realization. Fit-only spline interpolation is an unresolved candidate, not exact original geometry; bounded closed splines normalize to a clamped representation. See [DXF interoperability](docs/references/dxf.md) for the precise scope.
