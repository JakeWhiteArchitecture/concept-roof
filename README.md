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

## Status: stage 2 of 3

Stage 1 built **a gable roof on a rectangle**; stage 2 adds the wall plates and fits the walls to the roof, and
**roofs on L, T, U and other plans, with valleys and hips**.

| Done | Not yet |
|---|---|
| The build-up from a Lapin roof type; layers added, removed, renamed and reordered in the wizard | Saving the edited layers back to the roof type |
| How far each layer runs past the overhang, at the eaves and at the gables | A different detail on each edge |
| Any plan (L, T, U, Z...): the slopes cut along Lapin's own ridges, hips and valleys, one pitch everywhere | Different pitches on one roof |
| Each layer cut plumb or square to the slope at the eaves | A slimmer build-up in the overhang (stage 3) |
| A flat soffit: the pointed foot of the rafter zone cut off level | Mono-pitch roofs, and a hipped roof on a plain rectangle (stage 3) |
| A wall plate under each eave, on a chosen skin, stopped at the gable walls and mitred where two eaves meet | "Back to sketch", to reshape the outline (stage 3) |
| The rafter notch: a third of the rafter zone, a depth or a seat length | Half-hips and gablets (stage 3) |
| The walls cropped to the roof skin by skin, the plate's skin under the plate | Gutters |
| Reopen a Concept Roof to change it; it is rebuilt in place | |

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

To make an edge a gable on such a plan, set it on the roof you drew and run the tool again: the wizard's plan shows
the slopes but does not switch edges there.

![The wizard's Eaves step](docs/wizard-eaves.png)

![A Concept Roof in Lapin](docs/stage1-3d.png)

## Using it

1. In Lapin, switch on **Preferences → Developer extras** to get the Script panel.
2. Draw a roof with Lapin's **Roof** tool, on a rectangle or any other plan, and set which edges are gables. This is the
   sketch: only its outline, edges, pitch and overhangs matter.
3. Select the sketch. (With nothing selected, the tool takes the only roof in the model.)
4. Paste `concept_roof.py` into the Script panel and press **Run**.
5. Work through the wizard and press **Apply**. The roof is built, the walls are attached and the sketch is removed,
   all as one undo step.
6. To change the roof later, select it and run the tool again.

Things to know:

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
