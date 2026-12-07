# Concept Roof

A layered roof tool for [Lapin](https://github.com/Ciuntuc-BIM-Studio/lapin-pro), the open-source BIM modeller, written
as a Python script extension.

You sketch a roof with Lapin's own roof tool, run Concept Roof, and a wizard with live section diagrams lets you set
the build-up and the edge details. The tool then builds the roof as its own object, with one solid per layer.

The full specification: <https://claude.ai/artifact/Sr4vUudJJNXCdTkWQhiPiB>

![Concept Roof on an L-shaped house: the walls, the roof built with its valley and wall plates, a 1:20 section into the eaves](docs/demo-l-house.gif)

*An L-shaped house in Lapin: the cavity walls, the Concept Roof (a 45° valley, wall plates, the walls cut to fit), and a
1:20 section into the eaves: the overhang and soffit, the ventilated void, the insulation, the wall plate and the
internal lining mitred into the plaster.* [Download the video (MP4, 44 s)](docs/demo-l-house.mp4)

**Twelve roofs, one after another** [(MP4, 3 min 25 s)](docs/shapes.mp4): a gable, hips, a half hip and a gablet, walls
at 70°, an L and a staggered L, a cross, an octagon, a round end, a round plan, a rounded inside corner and a T with
a short leg, then a 1:20 section into the eaves.

## Status: stage 2 of 3

Stage 1 built **a gable roof on a rectangle**; stage 2 adds the wall plates and fits the walls to the roof, and
**roofs on L, T, U and other plans, with valleys and hips**.

| Done | Not yet |
|---|---|
| The build-up from a Lapin roof type; layers added, removed, renamed and reordered in the wizard | Saving the edited layers back to the roof type |
| How far each layer runs past the overhang, at the eaves and at the gables | A different detail on each edge |
| Any plan (L, T, U, Z...): the slopes cut along Lapin's own ridges, hips and valleys, one pitch everywhere | Different pitches on one roof |
| Each end of the building a gable, a hip, a half hip or a gablet, set in the wizard; a gablet's small gable tile-hung, with a verge like the gables' | A gablet's infill as a full build-up (it is one panel of the tiling material) |
| Each edge's overhang set by dragging the roof's dashed outline on the plan | |
| Each layer cut plumb or square to the slope at the eaves (the tiles square by default) | A slimmer build-up in the overhang (stage 3) |
| A flat soffit: the pointed foot of the rafter zone cut off level | Mono-pitch roofs, and a hipped roof on a plain rectangle (stage 3) |
| A wall plate under each structural eaves wall (as Lapin's Structural tick says), on a chosen skin and as wide as it unless set otherwise, stopped at the gable walls and mitred where two eaves meet | "Back to sketch", to reshape the outline (stage 3) |
| The rafter notch: a third of the rafter zone, a depth or a seat length | A different pitch for a half hip's or a gablet's hip slope |
| The walls cropped to the roof skin by skin, the plate's skin under the plate | Gutters |
| Half-round ridge and hip tiles, dry ridge or mortar bedded (a solid bed, or along the edges), hip irons if wanted, a terracotta finial on a cone's apex | Other ridge profiles (angled, segmental), dry-fix hip rolls and ridge vents |
| Reopen a Concept Roof to change it; it is rebuilt in place | |
| A roof read from the walls alone, no sketch: hipped all round, a plan with inside corners too (a wing ending in a half round among them), a cone over a curved wall (its chords by Lapin's own rule, meeting on creases) | Ends other than hips on a curved plan's round end |
| One wall plate along a curved wall, following its chords | |

**It needs [Solid Operations](https://github.com/JakeWhiteArchitecture/solid-operations)** (see `requirements.txt`),
which crops the walls: each wall is raised past the ridge and everything above the roof and its wall plates is
subtracted, so every skin follows the slope across the wall's thickness.

![The corner with the roof hidden: every skin cut along the slope, the plate on the blockwork](docs/stage2-corner-roof-hidden.png)

### Valleys and hips

On any plan other than a gable rectangle, Concept Roof takes the ridges, hips and valleys of the roof you drew from
Lapin's own roof and cuts the roof into slopes along them. With one pitch everywhere, two layers of the same depth
meet exactly over the line between their slopes, so each layer of each slope is the same eaves section as on a
rectangle, cut by upright planes on the valleys, hips, ridges and gables; between walls at a right angle every valley
and hip runs at 45° on plan. Each layer comes out as one solid over the whole roof, and the wall plates meet in a
mitre under every valley and hip.

![An L: a valley in the inside corner, gables at the wing ends; the roof hidden on the right](docs/l-plan.png)

![A T: two valleys, hipped ends](docs/t-plan.png)

### Roofs read from walls

With no sketch, select the walls round the building, straight or curved, and the roof is read from them, hipped all
round (the wizard can then turn its straight ends into gables, half hips or gablets). Over a curved wall the roof is a
cone: Lapin's own chords round the curve, the slopes over them meeting on creases at the curve's centre, and one wall
plate runs along the whole curved wall following its chords. Plans with inside corners work too, a wing ending in a
half round among them; where a cone's creases meet at the top of the roof, a terracotta finial stands on the apex.

![A round plan read from its walls: a cone with a finial on its apex; the roof hidden on the right, the wall plate following the curved wall](docs/walls-round-plan.png)

![An L whose wing ends in a half round, read from its walls: the ridge runs into the finial over the half round's centre; the roof hidden on the right](docs/walls-round-end-l.png)

### The ends: gable, hip, half hip or gablet

Each end of the building (an edge with an eave either side, square to them, where a ridge stops) can be a **gable**,
a **hip**, a **half hip** (a gable up to a height, a hip slope above it) or a **gablet** (a hip up to a height, a
small gable above it), on the wizard's Roof step; the height is measured over the eaves and starts at two thirds of
the way to the ridge. The hips where an L's wings meet are not ends and stay as they are. A half hip's gable wall is
cut to the hip slope over it; a gablet's eave carries a wall plate like any other.

![An L with a half hip at one end (left) and a gablet at the other (right); the roof hidden below](docs/half-hip-gablet.png)

A gablet's small gable is a 100 mm tile-hung panel standing on the hip slope's top edge, and its two side slopes run
out over it in a verge like a gable's, the same projection and the same build-up: barge, soffit and all. At its foot
the verge comes down onto the hip slope, each layer cut along the top of the hip's tiles; the verge's tiles are one
with the hip's there, so no seam is drawn where they meet.

![The gablet: a tile-hung infill under a verge that matches the gables](docs/gablet-verge.png)

![The foot of a gablet's verge: its soffit and barge come down onto the hip's tiles](docs/gablet-foot.png)

![Through the gablet's verge: the infill on the hip's top edge, the verge's air running into the void over the insulation](docs/gablet-verge-section.png)

### At the gable walls

Over a gable wall the rafter zone's insulation runs on across the wall head to the wall's own cavity insulation, so
there is no cold bridge there, and the 50 mm ventilated void runs on over it. The lowest internal finish (the
plasterboard) mitres into the wall's plaster, as at the eaves, and the layers above it run on over the plaster to its
back. The air in the rafter zone is one: the eaves overhang, the gable's barge and the void over the insulation are a
single solid, with only the insulation's outline drawn inside it.

![Section through a gable: the insulation over the wall head meets the cavity insulation; the plasterboard mitres into the plaster](docs/gable-wall-head.png)

### Ridge and hip tiles

Half-round tiles (250 mm wide, 15 mm thick, of the top layer's material) run along every ridge and hip in one piece,
resting on the tiles either side. A **dry ridge** sits on a 50 x 38 mm timber ridge batten held over the apex; a
**mortar bedded** ridge sits on solid mortar filling the tile down to the tiles either side (or, set on the Build-up
step, on a bed under each edge, 75 mm in from the edge); cut by a section, the mortar shows a sand stipple. A ridge runs out to the verges
(over a gablet, out to its verge too), and its open end is closed there: a dry ridge's like a closed-end ridge tile,
an end the tile's thickness proud of the verge, over its own curve and hanging down over the verge to the foot of the
tiles, straight across, one piece with the tile; a bedded one's with mortar. Where runs meet (a hipped end, an L's corner, a T) the tiles are **mitred three ways**: every tile's axis passes
through one point over the meeting, so each pair meets edge to edge on the plane between them and no saddle is
needed. The hips rest on the tiles and the ridge is lifted to meet them (about 30 mm at 40°, on a dry ridge's
brackets or a deeper bed). A mortar bedded ridge can instead be laid **over the hips**: the hips are mitred
into each other on the ridge's line, the ridge's last tile, 600 mm long, is tipped up (10° by default, which clears the hip tiles on usual pitches; set lower, their tops are cut down to fit) and runs on
half its width past their meeting to cover the mitre, the mortar under it is thickened to follow, and the hips run on up under it to the ridge's line,
their tops cut down to fit under it, as they are on site. Steeper than about 40° a half-round tile cannot rest on its edges, so it
sits up on the apex with its crown 10 mm clear. A hip runs on to its foot and is cut off flush with the tiles' own eaves
either side (square to the slope, as the tiles are by default); a half hip's hips stop the same way at the raised eave.
A dry hip's end is closed the same way, the tile's thickness proud of those faces, over the tile's own curve and down
over the tiles' depth, one piece with the tile. A mortar bedded hip's point, where the two faces meet, is rounded off at 60% of the tile's radius. Under its foot the tiles give way to mortar: across to where the tile's underside comes
down on the tiles, from the eaves to 150 mm up under the tile, through the tiles' whole depth, one solid with the bed under the
tile, the tiles cut back around it. A galvanised hip iron at each foot can be switched on (it is left out at concept stage). Each tile's half circle is
made of flat strips; where a three-way mitre's crease crosses it, the crease takes a corner of the curve and the strips
are spread evenly either side, none narrower than 10 mm, so Lapin (which keeps points to 0.1 mm) draws no stray fold
along a hip.

Where a cone's creases meet at the top of the roof (a round plan, or a wing ending in a half round), a terracotta
**finial** stands on the apex: a hollow bonnet (15 mm walls, open underneath where it sits on the tiles) with a
rolled bead at its foot, a collar, a solid stem with four fleur scrolls (each a strap bowed a little out from the stem,
running up into a close-wound volute under the block), and a spire, about 650 mm tall over all. It is turned as one
solid (with manifold3d), cut to the slopes under it and around the ridge tiles that run in under its bonnet, its points
welded to 0.1 mm as Lapin keeps them with no sliver of a triangle left. A ridge running in under its bonnet is left
open-ended there (no end cap or end fill, which the bonnet would hide). It is a part of the ridge covering in the Ridge tile material. It can be switched off on the Ridge step. A rounded corner whose hip
runs on up from its apex gets none.

![The finial on a wing's half round, the ridge running in under its bonnet; through it at 1:5, the bonnet hollow over the ridge tile's open end](docs/ridge-finial.png)

The ridge and hip tiles are in a material of their own, Ridge tile (made in the roof's colour, with no tiling hatch in
elevation), and an element of their own (an IFC roof covering, ROOFING), with the batten or mortar (and any hip
irons) as its parts: they can be scheduled and hidden on their own, and they cut no walls. Turn them off, or change the
fixing, on the Build-up step.

| A dry hip's foot | A mortar bedded hip's foot |
|---|---|
| ![A dry hip's foot: cut off flush with the tiles' eaves, its closed end standing the tile's thickness proud](docs/ridge-hip-foot.png) | ![A mortar bedded hip's foot: cut off flush with the tiles' eaves, its point rounded, solid mortar under it in place of the tiles](docs/ridge-hip-foot-bedded.png) |

| A hipped end | An L's corner |
|---|---|
| ![A hipped end mitred three ways: the ridge and both hips meet in a point](docs/ridge-hipped-end.png) | ![An L's corner mitred three ways: both ridges and the hip meet in a point](docs/ridge-l-corner.png) |

| A ridge's end at a verge | A mortar bedded ridge laid over the hips |
|---|---|
| ![A dry ridge's end at a gable's verge: closed over the tile's curve and hanging down over the verge, the tile's thickness proud of it](docs/ridge-verge-end.png) | ![The last ridge tile, 600 mm long, tipped up 10° over the two mitred hips, their tops cut down under it](docs/ridge-over-the-hips.png) |

### Overhangs on the plan

Each Concept Roof draws its edge on its storey's plan as a dashed orange outline (layer *CONCEPT ROOF OVERHANGS*),
each side at that edge's overhang. Drag a side, or a corner, with Lapin's grips, and the roof is built again with
that edge's overhang, as its own undo step (*concept_roof_follow regenerated*): Concept Roof saves itself into the
project as `concept_roof_follow.py` and has Lapin run it again whenever an outline changes. The wizard's Roof step
says which edges have overhangs of their own and can put them back.

![The L's plan: the dashed overhang outline, one side dragged out to 600 mm](docs/plan-overhangs.png)

- An outline keeps one corner for each corner of the roof; one with corners added or taken away is drawn again as it
  was. A side moved at a slant takes the mean of its two ends.
- Lapin runs the project script only where it is trusted on that computer: Concept Roof trusts it as it saves it;
  on another computer Lapin asks once.

On a plan other than a rectangle, which edges are gables comes from the roof you drew (apart from the ends above).

![The wizard's Eaves step](docs/wizard-eaves.png)

![A Concept Roof in Lapin](docs/stage1-3d.png)

## Using it

1. In Lapin, switch on **Preferences → Developer extras** to get the Script panel.
2. Draw a roof with Lapin's **Roof** tool, on a rectangle or any other plan, and set which edges are gables. This is the
   sketch: only its outline, edges, pitch and overhangs matter.
3. Select the sketch. (With nothing selected, the tool takes the only roof in the model.) Or skip the sketch and
   select the walls round the building, straight or curved: the roof is read from them, hipped all round, and the
   wizard can turn its ends into gables, half hips or gablets.
4. Paste `concept_roof.py` into the Script panel and press **Run**.
5. Work through the wizard and press **Apply**. The roof is built, the walls are attached and the sketch is removed,
   all as one undo step.
6. To change the roof later, select it and run the tool again.

Things to know:

- **Any wall type works.** A wall with no layer build-up (an imported one) is taken whole, as one layer. A wall plate
  goes only on walls Lapin takes as structural: its own **Structural** tick, else its type's, else Lapin's rule (a wall
  is structural unless it is a partition). The plate is as wide as the layer it sits on, unless **Match the width of
  the layer it sits on** is unticked on the Wall plate step.
- **The wall type the tests use** is in [`types/cavity-wall-318.json`](types/cavity-wall-318.json): brick 103, cavity
  insulation 100, blockwork 100 (the core) and plaster 15, outside to inside, with its materials. Import it in the wall
  types dialog with **Import…**.
- **Lapin lays a wall's first layer on the right of the direction it was drawn in.** Walls drawn anticlockwise round
  the building have the brick outside; drawn clockwise they have it inside, and the plate (on the core) and the
  overhangs (from the outer face) follow. The wizard says when walls under the roof are the wrong way round and offers
  to flip them (Lapin's **Flip**, under a wall's layers in Properties, does the same).
- **Install Solid Operations first** into the Python Lapin uses:
  `pip install --user git+https://github.com/JakeWhiteArchitecture/solid-operations@main`.
- **Lapin draws the cutters' outlines in 3D** while **Drafts in 3D** is on (View settings); turn it off to hide them.

- **Overhangs are measured from the outer face of the wall** under each edge, or from the drawn outline where no wall
  was found. Lapin's own roof measures from the outline.
- **The roof cannot be edited by hand** in Lapin. Change it by running the tool again.
- **Lapin waits while the wizard is open.**
- The wizard needs a Python with tkinter. Without it, the tool falls back to a short dialog of Lapin's own, with no
  diagrams.

## The wizard

| Roof | Build-up |
|---|---|
| ![Roof step](docs/wizard-roof.png) | ![Build-up step](docs/wizard-build-up.png) |

| Gable | Review |
|---|---|
| ![Gable step](docs/wizard-gable.png) | ![Review step](docs/wizard-review.png) |

There is a light theme too (the **Paper** button):

![The Eaves step in the Paper theme](docs/wizard-eaves-paper.png)

## Tests

```bash
pip install lapinbim
```

The geometry, without Lapin:

```bash
python -m unittest discover -s tests
```

Against a running Lapin (each starts a **new project**, so save your work first). The first builds a roof from a
sketch, reopens it and rebuilds it; the second drives the wizard through every step and presses Apply:

```bash
python tests/lapin_check.py
```

```bash
python tests/wizard_check.py screenshots
```

`--l` runs the wizard on an L-shaped plan instead.

All three pass on a development build of Lapin on Linux (lapin-pro commit `4a46f41`, 1 December 2026).

Example roofs to look at, each in a new project with 3D views named Overview and Corner:

```bash
python tests/examples.py turned-steep
```

`turned-steep` is a Concept Roof on a rectangle turned 25° on plan (45°, 400 mm eaves, flat soffit, tiles cut
square); `shallow-tight` one turned the other way (20°, tight 150 / 50 mm overhangs, the notch set by a 75 mm seat);
`skewed-walls` walls meeting at 70° and 110° under Lapin's own gable roof, cropped by Solid Operations; `l-plan` an L
with a valley and gables at the wing ends; `t-plan` a T with two valleys and hipped ends. Each builds and crops its
walls in one to two seconds.

**Not yet tried:** the wizard on Windows or macOS, in the desktop app, from a button in **My tools**, or installed
from the Lapin Extensions catalogue.

## What the first probes found

Before anything was built, eight short tests ("probes", in `probes/`) checked that a script can do what the spec
assumes. All eight pass:

| # | Question | What it means for the design |
|---|---|---|
| 1 | Can a script run inside Lapin open its own tkinter window? | The wizard is possible. Lapin refuses edits while it is open. |
| 2 | Can a script read the sketch roof's outline, pitch, edges, ridges and hips? | The tool needs no roof solver of its own. |
| 3 | Can a script read a roof type's layers and save changes back? | The build-up can come from a Lapin roof type. |
| 4 | Can a script find the wall under an eave and read its skins? | Each skin comes with its thickness and a flag for the structural one. |
| 5 | Is a roof built as one element with a part per layer accepted? | A section cuts and hatches each layer by its material. |
| 6 | Do walls attach to the script-built roof? | Eaves walls stop under it; gable walls rise to it. |
| 7 | Can one wall skin be stopped short at its top? | The skin under a wall plate can end lower than the others. |
| 8 | Can the roof be rebuilt as the same element, with its settings kept? | Rebuilding in place keeps the walls attached, and they follow. |

Lessons that shaped the code:

- **Rebuild in place** with `set_body`. Deleting the roof and making it again drops the wall attachments.
- **Settings live in a text parameter** (`ConceptRoof` / `Settings`). The values given to a script-built element at
  birth cannot be changed afterwards.
- **Every face must look outward.** Lapin reads a solid's underside from the way its faces turn; with them inside out,
  walls rose through the rafter zone.
- **Layers name their materials**, and a part needs its own `color` to show it in 3D.
- **A wall meets the roof at its own line.** Outside that line Lapin trims the wall along the roof's underside; inside
  it, the wall top stays level, which leaves a thin wedge under the slope. Stage 2 deals with the skins one by one.

```bash
python probes/run_probes.py
```

## Licence

MIT, © 2026 Jake White Architecture: see [LICENSE](LICENSE).
