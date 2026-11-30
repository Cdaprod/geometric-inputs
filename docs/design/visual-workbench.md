# Visual workbench

One shared interface lives at inputs/index.html. No app is generated per input namespace.

## Local usage

From repository root:

    python -m pip install -r templates/operations/geometry-ir/requirements.txt
    python -m tooling.workbench

Open http://127.0.0.1:8765/inputs/index.html. The loopback-only server discovers actual workspaces and their output IR revisions dynamically. It is not a network service or GitHub Pages deployment. Opening index.html directly (file mode) supports import, editing and download of an IR draft, but browsers cannot automatically discover or write sibling directories reliably; repository-bound saving needs the local server.

The editor supports drawing and editing lines, circles and arcs, numeric coordinates, endpoint/center dragging, constraint addition/removal, a raw IR inspector for unresolved quantities and advanced edits, reference thumbnails, and downloading generated artifacts. Solver preview is dashed; the editable draft remains distinct. The solver remains authoritative for verification; no browser approximation can approve a design. Unitless concepts are permitted as unresolved drafts. The coordinates of generated default shapes are illustrative until explicitly measured. Existing CAD/mesh files can be downloaded but are not directly edited by this planar IR editor.

## Authority and persistence

- The current source proposal is inputs/NAME/geometry.ir.json.
- A human edit creates inputs/NAME/workbench-edit-<sha256>.json. The record contains the parent IR identity, changed and removed IDs, the user's rationale and the draft before the new evidence hash was assigned.
- Changed items are bound to that new evidence; unchanged items retain their original source hashes. The source proposal context is recomputed using the new record.
- Old output/revisions/ files are immutable. input.md is unchanged; notes remain an independent appendable journal. accepted.json is never touched by the workbench.
- Save checks source context, source proposal hash and selected parent hash against current disk state. Historical proposals with stale evidence can be viewed/exported but must be reinterpreted before saving; no automatic rebase.
- Save writes the two source files locally; use git diff and commit both as one Git commit. The two filesystem writes are not a crash-atomic transaction; if interrupted between them, remove or inspect the orphan evidence record before retrying. Do not edit concurrently with external programs; the in-process lock does not lock other applications.
- A verified or explicitly unresolved candidate may be saved; unsolved or structurally invalid candidates cannot. CI will block an unresolved metric realization. No automatic acceptance, Git credentials, network inference or print execution.

The loopback HTTP interface checks Host and Origin, requires a JSON write request with a custom header, serves only named assets and inventoried files, and never executes source files. Do not expose it through a proxy or bind it publicly. For cross-device use, design a separate authenticated service rather than changing the bind address.

## Documentation previews

Run python -m tooling.render_docs to regenerate the two committed SVGs. CI checks byte equality and validates the synthetic IR fixture. The fixture is illustrative and is not one of the five user projects.

Verified reconciliation revisions also contain `geometry.preview.svg` with a fitted viewBox. The revision's manifest hashes it. The workbench shows independently checked saved solver geometry as a dashed overlay and can copy solver coordinates into the editable draft; this is a new proposal, not acceptance. Preview bytes are deterministic for identical solved coordinates, not promised across numerical backend versions.

## Start without references

Expand Create workspace, enter an uppercase ASCII namespace and initial design notes, and create it. The service creates only input.md and opens an empty unitless sketch. Add entities if desired; saving a sketch creates source proposal and edit evidence. The journal's append action preserves existing bytes and checks source context before writing. An appended entry invalidates existing geometry context; stale geometry remains viewable and exportable, not silently rebased. Filesystem creation remains equally supported. Offline file mode also offers a blank sketch but cannot create repository directories.

An actual screenshot of the running workbench can be regenerated using `python -m pip install playwright`, `python -m playwright install chromium`, and `python -m tooling.capture_workbench`. The script uses a temporary synthetic workspace; it never changes user inputs. Screenshot pixels depend on browser/font versions, unlike the reproducible SVG diagrams.
