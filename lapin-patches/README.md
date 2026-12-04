# Lapin patches

Changes to Lapin (Ciuntuc-BIM-Studio/lapin-pro) that Concept Roof's drawings rely on, kept here until they can be
contributed. They are not in Lapin yet; without them the ridge and hip tiles draw as black bands in elevations and
sections, the tiling hatch runs over a roof's eaves and verges, and at LOD 100 a roof draws as a stack of layers
rather than one mass. Patches 0004 and 0005 are for speed, not drawings: without 0004 each cut rebuilds every wall cut before it, and
without 0005 (with Solid Operations 0.5 and manifold3d) the walls are cut with many strips instead of one body
each. Without 0006 a cone (a roof over a curved wall) draws with no tiling hatch in elevations. Tracked in the Lapin
issues register as L-15, L-16, L-17, L-19 and L-20.

| Patch | What it does | Register |
|---|---|---|
| 0001 | A curve given as triangles (a body from `element.createBody`) draws without a line on every flat: coplanar triangles are joined into flats before the chord seams are found (`HiddenLines.ChordSeams`). | L-15 |
| 0002 | A roof's thin edges take no surface hatch: a flat of an IfcRoof narrower than 250 mm is an edge (`SurfaceHatches.EdgeFaces`), so the tiling is hatched on the slopes only. | L-16 |
| 0003 | At LOD 100 a script's body of several parts (a roof's layers and tiles from `element.createBody`) is one mass: fused (`ISolidBooleans.Union`) and drawn in its bulkiest part's material, cut or seen; hairline gaps under 2 mm in its cut are not holes (`Generator.Hairline`). | L-17 |
| 0004 | A Studio solid (a cutter) reads the shapes on its own view only, and lists the other solids' profiles only when some shape lies inside its own: a new cutter no longer rebuilds every wall cut before it (`ViewAnnotations`, `IModelView.AnnotationsOn`, `Sketches.HoleOutlines`). The skewed plan's roof went from about 280–330 s to 176 s, the cross-gabled from 51 s to 18 s. | L-19 |
| 0005 | A closed body a script gives can cut elements (`studio.cutWithBody`): a void Studio body solid with a cut relation to each, as an extrusion made to cut. A body given as `{positions, indices}` that its indices close is kept exactly, not welded to the 0.1 mm grid (which pinched a curved wall's cutter open). Solid Operations 0.5 cuts each wall under the roof with one body made with manifold3d. The matrix: all 84 cases pass, 82 under 5 s (the skewed plan 0.9 s, from 176 s; the circle 8.3 s), and the six held up by Lapin's cut order (L-02) pass too. | L-20 |
| 0006 | A cone laid in flats takes its roof's surface hatch: neighbouring faces of an IfcRoof folding less than 8° are one surface for 0002's edge test (`SurfaceHatches.SmoothFold`), so a cone's thin flats are not taken for edges. The faces it hatches are found faster (`ViewFaces.Over`, `ViewFaces.Visible`): a face wholly behind another's plane, or with that face wholly in front of its own, is not swept against it, and a face of one convex loop sees the faces in front cut to its outline. A half-cone apse's south elevation: 192 s to 3 s. | — |

Made against Lapin `main` at 4a46f41. Each comes with tests (`SmoothFacetDrawingTests`, `RoofEdgeHatchTests`,
`DetailLevelTests`); the full engine suite passed with them (6,407 tests, then 6,412 with the reference snapshot updated
for patch 0002, then 6,414 with patch 0003, then 6,415 with patch 0004 and its test in `StudioEditorTests`, then 6,417 with patch 0005 and its two tests). With patch 0006 and its three new cases in `RoofEdgeHatchTests`: 6,420 passed
(the reference snapshot updated: one facade's hatch in fewer pieces, the same length) before the convex-outline cut was added;
after it, the 993 drawing tests (views, hidden lines, hatches, sections, elevations, material graphics) passed, not yet the full suite.

To apply them to a Lapin checkout:

```bash
git checkout -b fix/chord-seams-on-triangles main
git am /path/to/concept-roof/lapin-patches/*.patch
```
