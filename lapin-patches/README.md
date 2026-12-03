# Lapin patches

Changes to Lapin (Ciuntuc-BIM-Studio/lapin-pro) that Concept Roof's drawings rely on, kept here until they can be
contributed. They are not in Lapin yet; without them the ridge and hip tiles draw as black bands in elevations and
sections, the tiling hatch runs over a roof's eaves and verges, and at LOD 100 a roof draws as a stack of layers
rather than one mass. Tracked in the Lapin issues register as L-15, L-16 and L-17.

| Patch | What it does | Register |
|---|---|---|
| 0001 | A curve given as triangles (a body from `element.createBody`) draws without a line on every flat: coplanar triangles are joined into flats before the chord seams are found (`HiddenLines.ChordSeams`). | L-15 |
| 0002 | A roof's thin edges take no surface hatch: a flat of an IfcRoof narrower than 250 mm is an edge (`SurfaceHatches.EdgeFaces`), so the tiling is hatched on the slopes only. | L-16 |
| 0003 | At LOD 100 a script's body of several parts (a roof's layers and tiles from `element.createBody`) is one mass: fused (`ISolidBooleans.Union`) and drawn in its bulkiest part's material, cut or seen; hairline gaps under 2 mm in its cut are not holes (`Generator.Hairline`). | L-17 |

Made against Lapin `main` at 4a46f41. Each comes with tests (`SmoothFacetDrawingTests`, `RoofEdgeHatchTests`,
`DetailLevelTests`); the full engine suite passed with them (6,407 tests, then 6,412 with the reference snapshot updated
for patch 0002, then 6,414 with patch 0003).

To apply them to a Lapin checkout:

```bash
git checkout -b fix/chord-seams-on-triangles main
git am /path/to/concept-roof/lapin-patches/*.patch
```
