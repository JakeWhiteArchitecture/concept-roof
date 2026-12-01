"""A model for photographs: four cavity walls and a Concept Roof with wall plates, plus saved 3D views of a corner.

It starts a NEW project:   python tests/photo_model.py [eaves overhang mm] [gable overhang mm] [pitch]
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.append(str(pathlib.Path(__file__).resolve().parents[2] / "solid-operations"))  # a copy beside this one, if not installed
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import lapinbim as lapin  # noqa: E402

import concept_roof as cr  # noqa: E402
import lapin_check  # noqa: E402

VIEWS = {  # name: camera. Azimuth 0 looks from the west, pi/2 from the south, pi from the east.
    "South": {"azimuth": 1.5708, "pitch": -0.4, "distance": 16.0, "target": [4.0, 3.0, 2.5]},
    "Gable end": {"azimuth": 2.45, "pitch": -0.32, "distance": 13.0, "target": [6.0, 2.6, 2.9]},
    "Corner": {"azimuth": 2.30, "pitch": -0.42, "distance": 3.4, "target": [7.75, 0.25, 2.85]},
    "Corner from above": {"azimuth": 2.05, "pitch": -0.95, "distance": 2.6, "target": [7.75, 0.2, 2.95]},
    "Corner from inside": {"azimuth": -0.75, "pitch": -0.45, "distance": 3.0, "target": [7.7, 0.3, 2.9]},
}


def main(argv: list[str]) -> int:
    eaves, gable, pitch = (float(a) for a in (argv + ["300", "200", "35"][len(argv):])[:3])
    ctx = lapin_check.setup()
    st = cr.sketch_settings(ctx["sketch"])
    st.update(eaves_overhang=eaves / 1000, gable_overhang=gable / 1000, pitch=pitch)
    roof = cr.build(st)
    for name, camera in VIEWS.items():
        lapin.view.create(kind="3d", name=name, camera=dict(camera, ortho=False))
    lapin.view.create(kind="section", name="Across the ridge", start=[4.0, -2.0], end=[4.0, 8.0])
    print(f"built {roof}: eaves {eaves:g}, gable {gable:g}, pitch {pitch:g}; {len(cr.so.cutters())} cutters")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
