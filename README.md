# Concept Roof

A layered roof tool for [Lapin](https://github.com/Ciuntuc-BIM-Studio/lapin-pro), the open-source BIM modeller, written
as a Python script extension.

You sketch a roof with Lapin's own roof tool, click Concept Roof, and a wizard with live section diagrams lets you set
the build-up and the edge details: how far each layer projects, how each is cut, the flat soffit, the wall plate on a
chosen wall skin, the rafter notch, and a slimmer build-up in the overhang. The tool then builds the roof as its own
object.

The full specification: <https://claude.ai/artifact/Sr4vUudJJNXCdTkWQhiPiB>

**Status: nothing is built yet.** This repository holds the first tests ("probes"), which check that Lapin can do what
the spec assumes from a script.

## The probes

All eight pass (30 November 2026, against a development build of Lapin from lapin-pro commit `4a46f41` on Linux).

| # | Question | Result | What it means for the design |
|---|---|---|---|
| 1 | Can a script run inside Lapin open its own tkinter window? | Pass | The wizard with diagrams is possible. Lapin refuses edits while the window is open, as planned. |
| 2 | Can a script read the sketch roof's outline, pitch, eave and gable edges, and its ridges and hips? | Pass | The tool can take the roof's shape from Lapin's roof, so it needs no roof solver of its own. |
| 3 | Can a script read a roof type's layers and save changes back? | Pass | The build-up can come from a Lapin roof type, and the wizard can edit it. |
| 4 | Can a script find the wall under an eave and read its skins? | Pass | Each wall's layers come back with thickness and a flag for the structural skin. |
| 5 | Is a roof built as one element with a part per layer accepted? | Pass | Lapin cuts each layer separately in a section and hatches it by its material. |
| 6 | Do walls attach to the script-built roof, with gable walls following the slope? | Pass | Eaves walls stop under the roof; gable walls rise to it. |
| 7 | Can one wall skin be stopped short at its top? | Pass | The skin under the wall plate can end lower than the others. |
| 8 | Can settings be stored on the roof, and the roof rebuilt as the same element? | Pass | Rebuilding in place keeps the walls attached, and they follow the new shape. |

![The probe model in 3D](docs/probe-3d.png)

![A section through the probe roof and walls](docs/probe-section.png)

![The probe window](docs/probe-window.png)

### What the probes taught us

- **Rebuild in place.** `set_body` gives the same element a new shape; the attached walls refit by themselves.
  Deleting the roof and making it again keeps its id but drops the wall attachments, so the tool should not do that.
- **Settings go in a text parameter.** Values given to a script-built element at birth cannot be changed afterwards
  (`element.update` is refused). A text parameter in a `ConceptRoof` property set can be changed and survives a rebuild.
- **Layers name their materials.** Wall-type and roof layers take a material's name, not its id.
- **Colour in 3D is per part.** A part needs its own `color` to show its material's colour in 3D; the section hatch
  comes from the material.

### What is still untested

- The window on Windows and macOS, and in the desktop app (the probes ran against a development build in a browser).
- The tool's button in **My tools**, and installing the script from the Lapin Extensions catalogue.
- Hipped roofs: the hips are read correctly, but no layered hip has been built yet.

## Running the probes

You need Lapin open (they start a **new project**, so save your work first) and Python 3.11 or newer with `lapinbim`:

```bash
pip install lapinbim
```

```bash
python probes/run_probes.py
```

To try the window by hand, paste `probes/tk_window.py` into Lapin's Script panel
(**Preferences → Developer extras**) and press Run.

Two optional settings for probe 1 on Linux: `CONCEPT_ROOF_PYTHON` names a Python that has tkinter when Lapin's first
choice has none, and `DISPLAY` is passed on to the window.
