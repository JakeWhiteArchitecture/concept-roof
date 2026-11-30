# Concept Roof

A layered roof tool for [Lapin](https://github.com/Ciuntuc-BIM-Studio/lapin-pro), the open-source BIM modeller, written
as a Python script extension.

You sketch a roof with Lapin's own roof tool, run Concept Roof, and a wizard with live section diagrams lets you set
the build-up and the edge details. The tool then builds the roof as its own object, with one solid per layer.

The full specification: <https://claude.ai/artifact/Sr4vUudJJNXCdTkWQhiPiB>

## Status: stage 1 of 3

Stage 1 builds **a gable roof on a rectangle**.

| In stage 1 | Not yet |
|---|---|
| The build-up from a Lapin roof type, any number of layers | Editing the layers in the wizard and saving them back to the type |
| How far each layer runs past the overhang, at the eaves and at the gables | A different detail on each edge |
| Each layer cut plumb or square to the slope at the eaves | The wall plate and the rafter notch (stage 2) |
| A flat soffit: the pointed foot of the rafter zone cut off level | A slimmer build-up in the overhang (stage 3) |
| Layers under the rafter zone stopped at the wall's inner face | Mono-pitch and hipped roofs (stage 3) |
| Click an edge to switch it between pitched (an eave) and gable | "Back to sketch", to reshape the outline (stage 3) |
| The walls under the roof found and attached; gable walls follow the slope | Choosing the walls in the wizard (stage 2) |
| Reopen a Concept Roof to change it; it is rebuilt in place | |

![The wizard's Eaves step](docs/wizard-eaves.png)

![A Concept Roof in Lapin](docs/stage1-3d.png)

## Using it

1. In Lapin, switch on **Preferences → Developer extras** to get the Script panel.
2. Draw a roof on a rectangle with Lapin's **Roof** tool. This is the sketch: only its outline, pitch and overhangs matter.
3. Select the sketch. (With nothing selected, the tool takes the only roof in the model.)
4. Paste `concept_roof.py` into the Script panel and press **Run**.
5. Work through the wizard and press **Apply**. The roof is built, the walls are attached and the sketch is removed,
   all as one undo step.
6. To change the roof later, select it and run the tool again.

Things to know:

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

The geometry, without Lapin (18 tests):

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

All three pass on a development build of Lapin on Linux (lapin-pro commit `4a46f41`, 30 November 2026).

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
