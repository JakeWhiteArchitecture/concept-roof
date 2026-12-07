"""Example roofs for photographs. Each starts a NEW project:   python tests/examples.py <name>

  turned-steep     a Concept Roof on a rectangle turned 25° on plan: 45°, 400 eaves, flat soffit, tiles cut square
  shallow-tight    a Concept Roof turned -15°: 20°, tight 150 / 50 overhangs, the notch set by a 75 mm seat
  skewed-walls     walls that meet at 70° and 110°, under Lapin's own gable roof, cropped by Solid Operations
  l-plan           a Concept Roof on an L: 40°, gables at both wing ends, a 45° valley in the inside corner
  t-plan           a Concept Roof on a T: 35°, two valleys meeting at the ridge, hipped ends
  l-ends           the L with a half hip at one wing's end and a gablet at the other (a view and a section of its verge)

Each saves 3D views named Overview and Corner.
"""

import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.append(str(pathlib.Path(__file__).resolve().parents[2] / "solid-operations"))

import lapinbim as lapin  # noqa: E402

import concept_roof as cr  # noqa: E402
import lapin_check  # noqa: E402

LAYERS = lapin_check.LAYERS


def turned(w: float, d: float, angle: float, at=(0.0, 0.0)) -> list[tuple[float, float]]:
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    return [(at[0] + x * c - y * s, at[1] + x * s + y * c) for x, y in ((0, 0), (w, 0), (w, d), (0, d))]


def skewed(w: float, d: float, corner: float) -> list[tuple[float, float]]:
    """A parallelogram: eaves along x, gables leaning so the corners are `corner` and 180 - `corner` degrees."""
    k = d / math.tan(math.radians(corner))
    return [(0, 0), (w, 0), (w + k, d), (k, d)]


def walls_and_sketch(corners, pitch, overhang, gable_overhang, kinds=("eave", "gable", "eave", "gable")):
    """A new project with cavity walls round the outline and a layered roof sketch over them, its edges of the kinds given."""
    lapin.call("project.new", {})
    storey = lapin.model.storey()
    for name, color in (("Brick", "#b5654a"), ("Cavity insulation", "#e9d98a"), ("Blockwork", "#9a9a9a"), ("Plaster", "#e8e2d6"),
                        ("Softwood", "#c8a46a"), ("Plasterboard", "#dcd8cf"), ("Internal lining", "#cfc6b4")):
        if not any(n["name"] == name for n in cr.snapshot()["nodes"] if n["type"] == "IfcMaterial"):
            lapin.material.create(name=name, color=color)
    wall_type = cr.plain(lapin.architecture.create_wall_type(name="Cavity wall 318", layers=[
        {"material": "Brick", "thickness": 0.103, "core": False}, {"material": "Cavity insulation", "thickness": 0.100, "core": False},
        {"material": "Blockwork", "thickness": 0.100, "core": True}, {"material": "Plaster", "thickness": 0.015, "core": False}]))["id"]
    with lapin.batch("Walls") as b:
        for (x1, y1), (x2, y2) in zip(corners, corners[1:] + corners[:1]):
            lapin.architecture.add_wall(storey_id=storey.id, x1=x1, y1=y1, x2=x2, y2=y2, height=2.7)
    walls = [r.id for r in b.results]
    lapin.architecture.set_wall_type(ids=walls, type_id=wall_type)
    sketch = lapin.architecture.add_roof(storey_id=storey.id, points=[list(c) for c in corners]).id
    lapin.architecture.update_roof(id=sketch, attrs={"shape": "gable", "pitch": pitch, "overhang": overhang, "gableOverhang": gable_overhang,
                                                     "structure": "none", "layers": LAYERS},
                                   edges=[{"kind": k} for k in kinds])
    return storey.id, walls, sketch


def views(corners, pitch, span, corner_index=1, look=None):
    """Overview and Corner views, looking at a corner from outside it."""
    cx, cy = sum(p[0] for p in corners) / len(corners), sum(p[1] for p in corners) / len(corners)
    px, py = corners[corner_index]
    ox, oy = (px - cx, py - cy) if look is None else look
    size = math.hypot(ox, oy)
    ox, oy = ox / size, oy / size
    az = math.atan2(-oy, -ox)
    ridge = 3.0 + span / 2 * math.tan(math.radians(pitch))
    cameras = {
        "Overview": {"azimuth": az, "pitch": -0.42, "distance": 19.0, "target": [cx, cy, (3.0 + ridge) / 2], "ortho": False},
        "Corner": {"azimuth": az, "pitch": -0.35, "distance": 4.5, "target": [px - 0.15 * ox, py - 0.15 * oy, 2.9], "ortho": False},
    }
    for name, camera in cameras.items():
        lapin.view.create(kind="3d", name=name, camera=camera)


def concept(corners, pitch, overhang, gable_overhang, tweak, kinds=("eave", "gable", "eave", "gable"), corner_index=1, span=None, look=None):
    _, _, sketch = walls_and_sketch(corners, pitch, overhang, gable_overhang, kinds)
    st = cr.sketch_settings(sketch)
    tweak(st)
    roof = cr.build(st)
    views(corners, pitch, span or cr.frame_of(st)["span"], corner_index=corner_index, look=look)
    return roof, st


def main(name: str) -> int:
    if name == "turned-steep":
        def tweak(st):
            st["eaves"]["soffit"] = "flat"
            st["eaves"]["cut"][-1] = "square"
        roof, st = concept(turned(9, 6, 25), 45, 0.4, 0.15, tweak)
    elif name == "shallow-tight":
        def tweak(st):
            st["plate"].update(notch="seat", notch_value=0.075)
        roof, st = concept(turned(10, 5, -15, at=(2, 3)), 20, 0.15, 0.05, tweak)
    elif name == "skewed-walls":
        corners = skewed(9, 6, 70)
        storey, walls, sketch = walls_and_sketch(corners, 35, 0.3, 0.2)
        # Lapin's automatic downpipe runs down the face of the wall and into it by a centimetre; as part of the roof
        # it would take a slot out of the wall from the ground up. The gutters stay.
        lapin.architecture.update_roof(id=sketch, attrs={"downpipes": "none"})
        span = 6.0
        top = 3.0 + span / 2 * math.tan(math.radians(35)) + 0.6
        for wall in walls:  # as Concept Roof does: let go of the roof, raise past the ridge, subtract all above
            lapin.architecture.detach_from_roof(ids=[wall], mode="none")
            lapin.element.update(id=wall, attrs={"height": round(top, 4)})
        made = cr.so.above(walls, [sketch])
        views(corners, 35, span)
        print(f"skewed walls under Lapin's roof, cropped with {made} cutters")
        return 0
    elif name == "l-plan":
        # The inside corner faces south-west, towards the camera Lapin's 3D views look from.
        corners = [(0, 6), (6, 6), (6, 0), (12, 0), (12, 12), (0, 12)]
        roof, st = concept(corners, 40, 0.3, 0.2, lambda st: None, kinds=("eave", "eave", "gable", "eave", "eave", "gable"),
                           corner_index=1, span=6, look=(-1, -1))
        # Sections: A across the east wing, looking north; B along the valley, from outside the inside corner up to
        # where the ridges meet; C square to the valley, where it runs over the rooms.
        for title, start, end in (("Section A, across the wing", (13.0, 3.0), (5.0, 3.0)),
                                 ("Section B, along the valley", (4.6, 4.6), (9.6, 9.6)),
                                 ("Section C, across the valley", (10.0, 6.0), (6.0, 10.0)),
                                 # D square through the east wing's gable wall, halfway up the slope: the verge
                                 ("Section D, through the gable", (10.5, 1.5), (10.5, -1.0))):
            lapin.view.create(kind="section", name=title, start=list(start), end=list(end), depth=0.4, scale=20)
    elif name == "l-ends":
        corners = [(0, 6), (6, 6), (6, 0), (12, 0), (12, 12), (0, 12)]
        roof, st = concept(corners, 40, 0.3, 0.2, lambda st: st.__setitem__("ends", {"e2": {"form": "half"}, "e5": {"form": "gablet"}}),
                           kinds=("eave", "eave", "gable", "eave", "eave", "gable"), corner_index=1, span=6, look=(-1, -1))
        # The gablet at the west end: a close view of its verge, and a section through it along the side slope
        top = 3.0 + 3.0 * math.tan(math.radians(40))
        lapin.view.create(kind="3d", name="Gablet side", camera={"azimuth": math.atan2(1.0, 0.6), "pitch": -0.15, "distance": 5.0,
                                                                 "target": [0.6, 9.0, top - 0.3], "ortho": False})
        lapin.view.create(kind="section", name="Section F, through the gablet verge", start=[-1.2, 8.4], end=[3.4, 8.4], depth=0.3, scale=20)
    elif name == "t-plan":
        corners = [(0, 6), (4, 6), (4, 0), (10, 0), (10, 6), (14, 6), (14, 12), (0, 12)]
        roof, st = concept(corners, 35, 0.35, 0.2, lambda st: None, kinds=["eave", "eave", "gable"] + ["eave"] * 5,
                           corner_index=1, span=6, look=(-1, -1))
    else:
        print(__doc__)
        return 1
    print(f"{name}: built {roof}; {len(cr.so.cutters())} cutters; warnings: {cr.warnings(st)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
