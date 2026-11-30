"""Concept Roof against a running Lapin: builds a roof from a sketch, reopens it and rebuilds it.

It starts a NEW project, so save your work first:   python tests/lapin_check.py
"""

import json
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import lapinbim as lapin  # noqa: E402

import concept_roof as cr  # noqa: E402

W, D = 8.0, 6.0
CORNERS = [(0.0, 0.0), (W, 0.0), (W, D), (0.0, D)]
LAYERS = [  # bottom first
    {"name": "Lining", "material": "Plasterboard", "thickness": 0.060, "role": "finish"},
    {"name": "Rafter zone", "material": "Softwood", "thickness": 0.150, "role": "structure"},
    {"name": "Tiling zone", "material": "Clay tile", "thickness": 0.070, "role": "finish"},
]


def setup() -> dict:
    """A new project: four cavity walls, and a gable roof sketch of a roof type with four layers."""
    lapin.call("project.new", {})
    storey = lapin.model.storey()
    for name, color in (("Brick", "#b5654a"), ("Cavity insulation", "#e9d98a"), ("Blockwork", "#9a9a9a"), ("Plaster", "#e8e2d6"),
                        ("Softwood", "#c8a46a"), ("Softwood battens", "#b9a37c"), ("Plasterboard", "#dcd8cf")):
        if not any(n["name"] == name for n in cr.snapshot()["nodes"] if n["type"] == "IfcMaterial"):
            lapin.material.create(name=name, color=color)
    wall_type = cr.plain(lapin.architecture.create_wall_type(name="Cavity wall 318", layers=[
        {"material": "Brick", "thickness": 0.103, "core": False}, {"material": "Cavity insulation", "thickness": 0.100, "core": False},
        {"material": "Blockwork", "thickness": 0.100, "core": True}, {"material": "Plaster", "thickness": 0.015, "core": False}]))["id"]
    with lapin.batch("Walls") as b:
        for (x1, y1), (x2, y2) in zip(CORNERS, CORNERS[1:] + CORNERS[:1]):
            lapin.architecture.add_wall(storey_id=storey.id, x1=x1, y1=y1, x2=x2, y2=y2, height=2.7)
    walls = [r.id for r in b.results]
    lapin.architecture.set_wall_type(ids=walls, type_id=wall_type)
    sketch = lapin.architecture.add_roof(storey_id=storey.id, points=[list(c) for c in CORNERS]).id
    lapin.architecture.update_roof(id=sketch, attrs={"shape": "gable", "pitch": 35.0, "overhang": 0.3, "gableOverhang": 0.2,
                                                     "structure": "none", "layers": LAYERS},
                                   edges=[{"kind": "eave"}, {"kind": "gable"}, {"kind": "eave"}, {"kind": "gable"}])
    roof_type = cr.plain(lapin.architecture.create_roof_type(roof_id=sketch, name="Tiles on rafters, lined"))["id"]
    return {"storey": storey.id, "walls": walls, "sketch": sketch, "roof_type": roof_type}


def volume(element: str) -> float:
    sets = cr.plain(lapin.quantities(element))
    return next(q["value"] for s in sets for q in s["quantities"] if q["name"] == "NetVolume")


def wall_tops(walls: list[str]) -> list[float]:
    """Each wall's top at the middle of its length: under the plate for an eaves wall, at the ridge for a gable wall."""
    rows = cr.plain(lapin.element.attachments(ids=walls))["elements"]
    tops = []
    for row in rows:
        result = row["ends"][0]["result"]
        profile = result["profile"]
        middle = (profile[0][0] + profile[-1][0]) / 2
        tops.append(round(min(profile, key=lambda point: abs(point[0] - middle))[1] if len(profile) > 2 else result["built"], 3))
    return tops


def bbox(element: str) -> list[list[float]]:
    return cr.plain(lapin.measure(f"element.{element}.bbox"))


def main() -> int:
    ctx = setup()
    st = cr.sketch_settings(ctx["sketch"])
    assert st["roof_type"] == ctx["roof_type"], st["roof_type"]
    assert [layer["name"] for layer in st["layers"]] == [layer["name"] for layer in LAYERS]
    assert st["rafter"] == 1 and st["base_z"] == 3.0 and st["kinds"] == ["eave", "gable", "eave", "gable"]
    assert sorted(st["walls"]) == ["eave_a", "eave_b", "gable_a", "gable_b"], sorted(st["walls"])
    eave = st["walls"]["eave_a"]
    print("wall under eave A:", [(s["name"], s["h0"], s["h1"]) for s in eave["skins"]], "outer", eave["outer"], "inner", eave["inner"])
    assert abs(eave["outer"] + 0.253) < 1e-6 and abs(eave["inner"] - 0.065) < 1e-6, eave

    st["eaves"]["cut"][2] = "square"       # the tiles cut square, everything under them plumb
    st["eaves"]["soffit"] = "flat"
    roof = cr.build(st)
    nodes = {n["id"]: n for n in cr.snapshot()["nodes"]}
    assert ctx["sketch"] not in nodes, "the sketch should be gone"
    expected = sum(cr.layer_volume(st, i) for i in range(len(st["layers"])))
    print(f"built {roof}: volume {volume(roof):.4f} m³, expected {expected:.4f} m³")
    assert abs(volume(roof) - expected) < 0.002 * expected  # Lapin keeps a body's corners to a tenth of a millimetre or so

    plate = cr.plate_of(st, "eave_a")
    plates = st["made"]
    assert sorted(plates) == ["eave_a", "eave_b"] and all(nodes[i]["type"] == "IfcMember" for i in plates.values()), plates
    box = bbox(plates["eave_a"])
    print(f"wall plate: on {plate['skin']}, notch {plate['notch'] * 1000:.0f} mm, seat {plate['seat'] * 1000:.0f} mm, box {box}")
    assert abs(box[0][0] - 0.065) < 1e-3 and abs(box[1][0] - (W - 0.065)) < 1e-3, "the plate should stop at the gable walls' inner faces"
    assert abs(box[0][1] + 0.05) < 1e-3 and abs(box[1][1] - 0.05) < 1e-3, "the plate should sit on the blockwork"
    assert abs(box[1][2] - (3.0 + plate["top"])) < 1e-3 and abs(box[0][2] - (3.0 + plate["bottom"])) < 1e-3
    tops = wall_tops(ctx["walls"])
    print("walls rise to", tops)
    assert tops[0] == tops[2] and abs(tops[0] - (3.0 + plate["bottom"])) < 0.002, tops      # the eaves walls stop under their plate
    assert tops[1] == tops[3] and abs(tops[1] - (3.0 + D / 2 * math.tan(math.radians(35)))) < 0.002, tops   # the gable walls reach the roof

    again, same = cr.starting_point()      # nothing is selected: the only roof in the model is the Concept Roof
    assert same == roof and again["eaves"]["soffit"] == "flat" and again["eaves"]["cut"][2] == "square"
    again["pitch"] = 45.0
    assert cr.build(again, same) == roof
    assert again["made"] == plates, "the plates should be rebuilt in place"
    after = wall_tops(ctx["walls"])
    rise = D / 2 * (math.tan(math.radians(45)) - math.tan(math.radians(35)))
    print(f"rebuilt at 45°: walls now rise to {after}; the gable walls went up {after[1] - tops[1]:.3f} m (expected {rise:.3f})")
    assert abs((after[1] - tops[1]) - rise) < 0.01
    assert abs(after[0] - (3.0 + cr.plate_of(again, "eave_a")["bottom"])) < 0.002
    stored = cr.stored_settings(cr.plain(lapin.model[roof].attrs))
    assert stored["pitch"] == 45.0 and "sketch" not in stored and stored["made"] == plates

    off, same = cr.starting_point()
    off["plate"]["on"] = False
    cr.build(off, same)
    left = {n["id"] for n in cr.snapshot()["nodes"]}
    assert not (set(plates.values()) & left) and off["made"] == {}, "switching the plate off should remove the plates"
    assert wall_tops(ctx["walls"])[0] == 3.0, wall_tops(ctx["walls"])   # with no plate the eaves walls stop under the rafter zone
    print("plates off: removed; eaves walls now rise to", wall_tops(ctx["walls"])[0])
    off["plate"]["on"] = True
    off["pitch"] = 35.0
    cr.build(off, same)
    assert len(off["made"]) == 2
    extents = cr.plain(lapin.model[ctx["walls"][0]].attrs).get("layerExtents")
    print("the eaves wall's skins stop at:", [(e["layer"], e["offset"]) for e in extents])
    tan, plate = math.tan(math.radians(35)), cr.plate_of(off, "eave_a")
    assert abs(extents[0]["offset"] - (-0.253 * tan - plate["bottom"])) < 1e-3, extents   # the brick stops under the slope at its outer face
    lapin.view.create(kind="section", name="Across the ridge", start=[W / 2, -2.0], end=[W / 2, D + 2.0])
    lapin.view.create(kind="section", name="Along the ridge", start=[-2.0, 1.0], end=[W + 2.0, 1.0])
    print("OK: built from a sketch with wall plates, reopened, rebuilt in place, plates off and on again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
