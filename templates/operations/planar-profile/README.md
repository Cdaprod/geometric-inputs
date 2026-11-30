# Optional planar-profile operation template

Use this directory directly or copy the generator into an input workspace as an editable source file. Replace the example construction with your own geometry. The rectangle and hole are demonstration values, not measurements of any of the five input workspaces.

```sh
python -m venv .venv
.venv/bin/python -m pip install -r templates/operations/planar-profile/requirements.txt
.venv/bin/python templates/operations/planar-profile/generate.py --out /tmp/profile-001 --width 30 --height 20 --hole-diameter 6
```

On Windows use `.venv\Scripts\python.exe`. The generator exports a DXF profile in mm, a planar STEP face and a vector SVG. It reads DXF and STEP back to validate basic geometry. It does not create a native constrained sketch or a solid; STEP and DXF do not preserve the Python construction history. Edit Python or use your preferred CAD application and preserve the result under a new filename in the workspace output directory. Record actual input relationships when the provenance tooling is implemented. No dependency here is required by the core CLI.
