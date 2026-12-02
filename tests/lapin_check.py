"""Concept Roof against a running Lapin: builds a roof from a sketch, reopens it and rebuilds it.

It starts a NEW project, so save your work first:   python tests/lapin_check.py
"""

import json
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.append(str(pathlib.Path(__file__).resolve().parents[2] / "solid-operations"))  # a copy beside this one, if not installed

import lapinbim as lapin  # noqa: E402

import concept_roof as cr  # noqa: E402

W, D = 8.0, 6.0
CORNERS = [(0.0, 0.0), (W, 0.0), (W, D), (0.0, D)]
LAYERS = [  # bottom first
    {"name": "Plasterboard", "material": "Plasterboard", "thickness": 0.015, "role": "finish"},
    {"name": "Lining", "material": "Internal lining", "thickness": 0.060, "role": "finish"},
    {"name": "Rafter zone", "material": "Rafter zone", "thickness": 0.150, "role": "structure"},
    {"name": "Tiling zone", "material": "Clay tile", "thickness": 0.070, "role": "finish"},
]


L_CORNERS = [(0, 0), (12, 0), (12, 6), (6, 6), (6, 12), (0, 12)]
L_KINDS = ["eave", "gable", "eave", "eave", "gable", "eave"]


def setup(corners=None, kinds=None) -> dict:
    """A new project: cavity walls, and a roof sketch of a roof type with four layers over them (a gable roof on a
    rectangle unless other corners and edge kinds are given)."""
    corners = corners or CORNERS
    kinds = kinds or ["eave", "gable", "eave", "gable"]
    lapin.call("project.new", {})
    storey = lapin.model.storey()
    for name, color in (("Brick", "#b5654a"), ("Cavity insulation", "#e9d98a"), ("Blockwork", "#9a9a9a"), ("Plaster", "#e8e2d6"),
                        ("Softwood", "#c8a46a"), ("Softwood battens", "#b9a37c"), ("Plasterboard", "#dcd8cf"),
                        ("Internal lining", "#cfc6b4")):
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
    lapin.architecture.update_roof(id=sketch, attrs={"shape": "gable", "pitch": 35.0, "overhang": 0.3, "gableOverhang": 0.2,
                                                     "structure": "none", "layers": LAYERS},
                                   edges=[{"kind": k} for k in kinds])
    roof_type = cr.plain(lapin.architecture.create_roof_type(roof_id=sketch, name="Tiles on rafters, lined"))["id"]
    return {"storey": storey.id, "walls": walls, "sketch": sketch, "roof_type": roof_type}


def top_at(wall: str, x: float, y: float) -> float:
    """How high a wall's top is over a point on plan."""
    best = None
    for t in cr.so.triangles_of([wall]):
        f = cr.so._flat(t)
        if f and cr.so._inside(f[0], f[2], x, y):
            a, b, c = f[1]
            z = a + b * x + c * y
            best = z if best is None else max(best, z)
    return best


def poking_through(walls: list[str]) -> list[tuple]:
    """Corners of the walls standing above the roof's top surface (a sliver a cut left, seen as a line through the roof)."""
    nodes = cr.snapshot()["nodes"]
    over = cr.so.triangles_of([n["id"] for n in nodes if n["type"] in ("IfcRoof", "IfcMember")])
    flats = [f for f in (cr.so._flat(t) for t in over) if f]
    out = []
    for wall in walls:
        for t in cr.so.triangles_of([wall]):
            for x, y, z in t:
                zs = [f[1][0] + f[1][1] * x + f[1][2] * y for f in flats if cr.so._inside(f[0], f[2], x, y)]
                if zs and z > max(zs) + 0.002:
                    out.append((wall, round(x, 3), round(y, 3), round(z, 3)))
    return out


def volume(element: str) -> float:
    sets = cr.plain(lapin.quantities(element))
    return next(q["value"] for s in sets for q in s["quantities"] if q["name"] == "NetVolume")


def wall_tops(walls: list[str]) -> list[float]:
    """Each wall's highest point: at its inner face for an eaves wall, at the ridge for a gable wall."""
    return [round(cr.so.box_of(w)[1][2], 3) for w in walls]


def skin_top(wall: str, y: float) -> float:
    """The highest point of a wall along one of its faces (y across it): where its skin meets the roof."""
    return max(p[2] for t in cr.so.triangles_of([wall]) for p in t if abs(p[1] - y) < 1e-4)


def bbox(element: str) -> list[list[float]]:
    return cr.so.box_of(element)


def main() -> int:
    ctx = setup()
    st = cr.sketch_settings(ctx["sketch"])
    assert st["roof_type"] == ctx["roof_type"], st["roof_type"]
    assert [layer["name"] for layer in st["layers"]] == [layer["name"] for layer in LAYERS]
    assert st["rafter"] == 2 and st["base_z"] == 3.0 and st["kinds"] == ["eave", "gable", "eave", "gable"]
    assert sorted(st["walls"]) == ["eave_a", "eave_b", "gable_a", "gable_b"], sorted(st["walls"])
    eave = st["walls"]["eave_a"]
    print("wall under eave A:", [(s["name"], s["h0"], s["h1"]) for s in eave["skins"]], "outer", eave["outer"], "inner", eave["inner"])
    assert abs(eave["outer"] + 0.253) < 1e-6 and abs(eave["inner"] - 0.065) < 1e-6, eave

    st["eaves"]["cut"][-1] = "square"      # the tiles cut square, everything under them plumb
    st["eaves"]["soffit"] = "flat"
    roof = cr.build(st, follow=False)
    nodes = {n["id"]: n for n in cr.snapshot()["nodes"]}
    assert ctx["sketch"] not in nodes, "the sketch should be gone"
    expected = sum(cr.layer_volume(st, i) for i in range(len(st["layers"])))  # the insulation is a share of the rafter zone's
    print(f"built {roof}: volume {volume(roof):.4f} m³, expected {expected:.4f} m³")
    assert abs(volume(roof) - expected) < 0.002 * expected  # Lapin keeps a body's corners to a tenth of a millimetre or so

    plate = cr.plate_of(st, "eave_a")
    plates = st["made"]
    assert sorted(plates) == ["eave_a", "eave_b"] and all(nodes[i]["type"] == "IfcMember" for i in plates.values()), plates
    ridge = st.get("ridge_made")
    assert ridge and nodes[ridge]["type"] == "IfcCovering", "the ridge tiles should be a roof covering of their own"
    want = sum(cr.signed_volume(p["faces"]) for p in cr.ridge_parts(st))
    print(f"ridge tiles: volume {volume(ridge):.4f} m³, expected {want:.4f} m³")
    assert abs(volume(ridge) - want) < 0.01 * want, "Lapin should take the ridge tiles as closed solids"
    box = bbox(plates["eave_a"])
    print(f"wall plate: on {plate['skin']}, notch {plate['notch'] * 1000:.0f} mm, seat {plate['seat'] * 1000:.0f} mm, box {box}")
    assert abs(box[0][0] - 0.065) < 1e-3 and abs(box[1][0] - (W - 0.065)) < 1e-3, "the plate should stop at the gable walls' inner faces"
    assert abs(box[0][1] + 0.05) < 1e-3 and abs(box[1][1] - 0.05) < 1e-3, "the plate should sit on the blockwork"
    assert abs(box[1][2] - (3.0 + plate["top"])) < 1e-3 and abs(box[0][2] - (3.0 + plate["bottom"])) < 1e-3
    tan = math.tan(math.radians(35))
    tops = wall_tops(ctx["walls"])
    print("walls rise to", tops)
    (h_face, z_face), (h_back, z_back) = cr.eave_end(st, 0, st["walls"]["eave_a"])
    # the eaves walls' blockwork rises to the top of the lining, where it stops over the back of their plaster
    lining_top = cr.eave_end(st, 1, st["walls"]["eave_a"])[1][1]
    assert tops[0] == tops[2] and abs(tops[0] - (3.0 + lining_top)) < 0.002, (tops, 3.0 + lining_top)
    for y in (0.052, 0.0575, 0.063):  # mid-wall, the plaster stops on the mitre of the internal finish
        mitre = 3.0 + z_face + (z_back - z_face) * (h_face - y) / (h_face - h_back)
        assert abs(top_at(ctx["walls"][0], W / 2, y) - mitre) < 0.001, (y, top_at(ctx["walls"][0], W / 2, y), mitre)
    print(f"the plaster meets the internal finish in a mitre, from {3.0 + z_face:.4f} at the wall's face to {3.0 + z_back:.4f} at its back")
    assert tops[1] == tops[3] and abs(tops[1] - (3.0 + D / 2 * tan)) < 0.002, tops      # the gable walls reach the ridge
    assert not poking_through(ctx["walls"]), poking_through(ctx["walls"])[:4]
    print("nothing of the walls pokes through the roof")
    brick = skin_top(ctx["walls"][0], -0.253)
    print(f"the eaves wall's brick is cut along the slope: its outer face tops out at {brick:.4f} (the roof's underside there: {3.0 - 0.253 * tan:.4f})")
    assert abs(brick - (3.0 - 0.253 * tan)) < 0.002

    again, same = cr.starting_point()      # nothing is selected: the only roof in the model is the Concept Roof
    assert same == roof and again["eaves"]["soffit"] == "flat" and again["eaves"]["cut"][-1] == "square"
    again["pitch"] = 45.0
    assert cr.build(again, same, follow=False) == roof
    assert again["made"] == plates, "the plates should be rebuilt in place"
    after = wall_tops(ctx["walls"])
    rise = D / 2 * (math.tan(math.radians(45)) - math.tan(math.radians(35)))
    print(f"rebuilt at 45°: walls now rise to {after}; the gable walls went up {after[1] - tops[1]:.3f} m (expected {rise:.3f})")
    assert abs((after[1] - tops[1]) - rise) < 0.01
    lining_top = cr.eave_end(again, 1, again["walls"]["eave_a"])[1][1]
    assert abs(after[0] - (3.0 + lining_top)) < 0.002, (after, 3.0 + lining_top)
    assert len({c["owner"] for c in cr.so.cutters()}) == 1, cr.so.cutters()   # the cuts were made again, not added to
    stored = cr.stored_settings(cr.plain(lapin.model[roof].attrs))
    assert stored["pitch"] == 45.0 and "sketch" not in stored and stored["made"] == plates

    off, same = cr.starting_point()
    off["plate"]["on"] = False
    cr.build(off, same, follow=False)
    left = {n["id"] for n in cr.snapshot()["nodes"]}
    assert not (set(plates.values()) & left) and off["made"] == {}, "switching the plate off should remove the plates"
    owners = {c["owner"] for c in cr.so.cutters()}
    assert len(owners) == 1 and "|" + roof + "|" in next(iter(owners)), owners   # with no plates, the roof alone cuts
    print("plates off: removed; eaves walls now rise to", wall_tops(ctx["walls"])[0])
    off["plate"]["on"] = True
    off["pitch"] = 35.0
    cr.build(off, same, follow=False)
    assert len(off["made"]) == 2
    block = skin_top(ctx["walls"][0], -0.05)
    print(f"the blockwork under the plate tops out at {block:.4f} (the plate's bottom: {3.0 + cr.plate_of(off, 'eave_a')['bottom']:.4f})")
    assert abs(block - (3.0 + cr.plate_of(off, "eave_a")["bottom"])) < 0.002
    lapin.view.create(kind="section", name="Across the ridge", start=[W / 2, -2.0], end=[W / 2, D + 2.0])
    lapin.view.create(kind="section", name="Along the ridge", start=[-2.0, 1.0], end=[W + 2.0, 1.0])
    print("OK: built from a sketch with wall plates, reopened, rebuilt in place, plates off and on again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
