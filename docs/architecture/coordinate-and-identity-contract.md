# Coordinate and Identity Contract

Status: accepted for GLB schema version 1.0.

## Scope

This contract defines how STRUCTURA AI joins IFC world geometry, glTF rendering coordinates, and
stable element identity. It applies to GLB artifacts produced by `GLBExportEngine`.

## Coordinates and units

IfcOpenShell tessellation is configured to normalize coordinates to SI metres. GLB input must use
the world coordinate space; local-coordinate `GeometryAnalysis` objects are rejected.

Let `p` be an IFC world point and `o` the centre of the aggregate world AABB. The exported point is

```text
q = R (p - o)

R = [[1,  0, 0],
     [0,  0, 1],
     [0, -1, 0]]
```

This maps IFC `(x, y, z)` to glTF `(x, z, -y)`. `R` is orthogonal and `det(R) = +1`, so it changes
the up axis without reflecting the mesh or reversing triangle winding. Reconstruction is
`p = Rᵀq + o`.

Positions and normals are encoded as little-endian float32 values. The origin and transform are
stored as JSON numbers under the scene root's `extras.structura.ifcOriginMetres` and
`extras.structura.ifcToGltfMatrix`. Recentering reduces position quantization, but it does not
perform a map-projection or geodetic CRS transformation. Export rejects non-finite coordinates and
triangles that become zero-area after conversion; it never writes the zero normal vectors forbidden
by glTF. Extremely large model spans require a future tiled or local-origin representation.

## Identity and hierarchy

- Every supported represented IFC product maps to exactly one element node.
- Element ordering is deterministic by `(GlobalId, STEP entity ID)`.
- Duplicate `GlobalId` values are rejected because they make the mapping ambiguous.
- `extras.structura.ifcGuidToNode` maps every exported `GlobalId` to its node index.
- Each element node repeats its `GlobalId`, STEP ID, IFC class, name, predefined type, and storey.
- Storey grouping nodes retain the `IfcBuildingStorey` `GlobalId` and name.
- Products without an assigned storey are retained under an explicit unassigned group.

STEP IDs are useful within one IFC file but are not durable across revisions. Downstream project
persistence must key an element by project/model revision plus IFC `GlobalId`, and must retain
artifact provenance rather than treating a node index as a cross-artifact identifier.

## Geometry and materials

Each element becomes one glTF mesh. Triangle corners are expanded so each face receives a stable,
face-aligned unit normal. Faces are partitioned into primitives by their IfcOpenShell surface style.
Diffuse RGB and transparency become glTF base color and alpha; metallic is `0` and roughness is
`1`. If a face has no usable source style, a clearly marked `fallback_unstyled` renderer material
is used and the element retains a `materialIssue` diagnostic.

The exporter does not repair geometry. It does not currently export textures, procedural surface
styles, full specular parameters, instancing, mesh compression, or levels of detail.

## Validation

The exporter enforces aligned buffer views, typed accessors, material index bounds, unique element
identity, a `.glb` destination, and world-coordinate input. Before atomic persistence it runs the
pygltflib validator and parses the emitted bytes back into a glTF 2.0 document. Tests independently
inspect the GLB envelope, accessors, normals, coordinate reconstruction, metadata joins, and
deterministic bytes. CI exports the pinned buildingSMART model and requires zero errors and zero
warnings from the official Khronos glTF Validator.
