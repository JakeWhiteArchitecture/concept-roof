# Lapin patches

Changes to Lapin (Ciuntuc-BIM-Studio/lapin-pro) that Concept Roof's drawings rely on, kept here until they can be
contributed. They are not in Lapin yet; without them the ridge and hip tiles draw as black bands in elevations and
sections, and the tiling hatch runs over a roof's eaves and verges. Tracked in the Lapin issues register as L-15 and L-16.

| Patch | What it does | Register |
|---|---|---|
| 0001 | A curve given as triangles (a body from `element.createBody`) draws without a line on every flat: coplanar triangles are joined into flats before the chord seams are found (`HiddenLines.ChordSeams`). | L-15 |
| 0002 | A roof's thin edges take no surface hatch: a flat of an IfcRoof narrower than 250 mm is an edge (`SurfaceHatches.EdgeFaces`), so the tiling is hatched on the slopes only. | L-16 |

Made against Lapin `main` at 4a46f41. Both come with tests (`SmoothFacetDrawingTests`, `RoofEdgeHatchTests`); the full
engine suite passed with them (6,407 tests, then 6,412 with the reference snapshot updated for patch 0002).

To apply them to a Lapin checkout:

```bash
git checkout -b fix/chord-seams-on-triangles main
git am /path/to/concept-roof/lapin-patches/*.patch
```
