# Reference viewer artifacts

`building-architecture.glb` and `building-architecture.mesh.json` are reproducible derivatives of
`tests/fixtures/external/Building-Architecture.ifc`.

The source IFC is the buildingSMART Sample-Test-Files **Building-Architecture** model, retrieved
from the official buildingSMART repository and pinned in this project with its SHA-256 digest and
CC BY 4.0 attribution in `tests/fixtures/external/README.md`. No synthetic production data is used
by the viewer.

Regenerate both artifacts from the repository root:

```bash
structura glb export tests/fixtures/external/Building-Architecture.ifc \
  --output frontend/public/models/building-architecture.glb
structura mesh analyze tests/fixtures/external/Building-Architecture.ifc \
  --output frontend/public/models/building-architecture.mesh.json
```

The artifacts are intentionally small enough to provide a deterministic offline first-run and
end-to-end WebGL test. API-backed revisions are loaded through the viewer's same-origin proxy.
