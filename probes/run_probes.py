"""Concept Roof: the first tests ("probes") against a running Lapin.

Each probe checks one thing the spec assumes Lapin can do from a Python script.
Run it with Lapin open (it starts a NEW project, so save your work first):

    python probes/run_probes.py            # every probe
    python probes/run_probes.py 3 5        # only probes 3 and 5

It prints PASS or FAIL for each probe with a line or two of evidence.
Units are Lapin's own: metres and degrees.
"""

from __future__ import annotations

import json
import math
import os
import pathlib
import shutil
import subprocess
import sys
import threading
import time
import traceback

import lapinbim as lapin

PITCH = 35.0
W, D = 8.0, 6.0  # the test building: 8 m along x (the eaves), 6 m along y (the gables)
CORNERS = [(0.0, 0.0), (W, 0.0), (W, D), (0.0, D)]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def plain(value):
    """A lapinbim value (its own dict/list types) as ordinary Python data."""
    return json.loads(json.dumps(value, default=lambda o: getattr(o, "__dict__", str(o))))


def nodes(ifc_class: str) -> list[dict]:
    """Every entity of a class, read straight from the model snapshot (types and layer sets are not elements)."""
    return [n for n in plain(lapin.snapshot())["nodes"] if n["type"] == ifc_class]


def relations() -> list[dict]:
    return plain(lapin.snapshot())["relations"]


def material_id(name: str, color: str = "#b8b8b8") -> str:
    """The project's material of that name, made when there is none."""
    for n in nodes("IfcMaterial"):
        if n["name"] == name:
            return n["id"]
    made = lapin.material.create(name=name, color=color)
    return plain(made).get("id") or next(n["id"] for n in nodes("IfcMaterial") if n["name"] == name)


def setup() -> dict:
    """A new project with four cavity walls and a gable roof sketch over them."""
    lapin.call("project.new", {})
    storey = lapin.model.storey()
    layers = [
        {"material": "Brick", "thickness": 0.103, "core": False},
        {"material": "Cavity insulation", "thickness": 0.100, "core": False},
        {"material": "Blockwork", "thickness": 0.100, "core": True},
        {"material": "Plaster", "thickness": 0.015, "core": False},
    ]
    for name, color in (("Brick", "#b5654a"), ("Cavity insulation", "#e9d98a"), ("Blockwork", "#9a9a9a"), ("Plaster", "#e8e2d6")):
        material_id(name, color)  # a wall type names its layers' materials; make them first so they get these colours
    wall_type = plain(lapin.architecture.create_wall_type(name="Cavity wall 318", layers=layers))["id"]
    with lapin.batch("Test walls") as b:
        for (x1, y1), (x2, y2) in zip(CORNERS, CORNERS[1:] + CORNERS[:1]):
            lapin.architecture.add_wall(storey_id=storey.id, x1=x1, y1=y1, x2=x2, y2=y2, height=2.7)
    walls = [r.id for r in b.results]
    lapin.architecture.set_wall_type(ids=walls, type_id=wall_type)
    roof = lapin.architecture.add_roof(storey_id=storey.id, points=[list(c) for c in CORNERS]).id
    # Edges 0 and 2 run along x: the eaves. Edges 1 and 3 are the gables.
    lapin.architecture.update_roof(
        id=roof,
        attrs={"shape": "gable", "pitch": PITCH, "overhang": 0.3, "gableOverhang": 0.2},
        edges=[{"kind": "eave"}, {"kind": "gable"}, {"kind": "eave"}, {"kind": "gable"}],
    )
    return {"storey": storey.id, "walls": walls, "wall_type": wall_type, "roof": roof}


def prism(base: list[tuple[float, float, float]], lift: float) -> dict:
    """A closed solid: `base` (a polygon, anticlockwise seen from above) and the same polygon `lift` metres higher."""
    n = len(base)
    top = [(x, y, z + lift) for x, y, z in base]
    positions = [c for p in base + top for c in p]
    indices: list[int] = []
    for i in range(1, n - 1):  # the underside faces down, the top faces up
        indices += [0, i + 1, i]
        indices += [n, n + i, n + i + 1]
    for i in range(n):  # the sides
        j = (i + 1) % n
        indices += [i, j, n + j, i, n + j, n + i]
    return {"positions": positions, "indices": indices}


def gable_layers(under_z: float) -> list[dict]:
    """A two-layer gable roof over the test building as parts: a rafter zone and a tiling zone on each slope."""
    tan = math.tan(math.radians(PITCH))
    cos = math.cos(math.radians(PITCH))
    ridge = D / 2
    parts = []
    lift = 0.0
    for name, material, thickness in (("Rafter zone", "Softwood", 0.150), ("Tiling zone", "Clay tile", 0.070)):
        plumb = thickness / cos
        for side, (y0, y1) in (("south", (0.0, ridge)), ("north", (D, ridge))):
            z0, z1 = under_z + lift, under_z + lift + ridge * tan
            quad = [(0.0, y0, z0), (W, y0, z0), (W, y1, z1), (0.0, y1, z1)]
            if y0 > y1:  # keep it anticlockwise seen from above
                quad = [quad[1], quad[0], quad[3], quad[2]]
            color = "#b0563d" if material == "Clay tile" else "#c8a46a"  # the colour the part shows in 3D
            parts.append({"name": f"{name} ({side})", "material": material, "color": color, **prism(quad, plumb)})
        lift += plumb
    return parts


# ---------------------------------------------------------------------------
# The probes. Each returns a short line of evidence, or raises.
# ---------------------------------------------------------------------------

def probe_1_tk_window(ctx: dict) -> str:
    """A tkinter window opens from a script run inside Lapin, and Lapin waits while it is open."""
    code = pathlib.Path(__file__).with_name("tk_window.py").read_text(encoding="utf-8")
    head = "AUTOCLOSE_MS = 4000\n"
    if os.environ.get("DISPLAY"):  # Linux: Lapin's own Python may not know which screen to open the window on
        head += f"import os; os.environ.setdefault('DISPLAY', {os.environ['DISPLAY']!r})\n"
    events: list[dict] = []
    done = threading.Event()

    def on(event) -> None:
        e = plain(event)
        events.append(e)
        if e.get("type") == "done":
            done.set()

    off = lapin.on("script.output", on)
    params = {"code": head + code, "name": "Concept Roof window test"}
    if os.environ.get("CONCEPT_ROOF_PYTHON"):  # a Python that has tkinter, when Lapin's first choice has none
        params["python"] = os.environ["CONCEPT_ROOF_PYTHON"]
    lapin.call("script.run", params)
    time.sleep(2.0)
    try:
        lapin.architecture.add_wall(x1=20, y1=20, x2=22, y2=20, height=2.7)
        locked = "no: an edit went through while the window was open"
    except lapin.LapinError as e:
        locked = f"yes ({str(e)[:60]})"
    shot = os.environ.get("CONCEPT_ROOF_SHOT")
    if shot and shutil.which("import"):
        subprocess.run(["import", "-window", "root", shot], check=False)
    done.wait(30)
    off()
    end = next((e for e in events if e.get("type") == "done"), {})
    text = "".join(e.get("text", "") for e in events if e.get("type") == "out").strip().replace("\n", " | ")
    assert end.get("ok"), end or events[-3:]
    assert "apply pressed: True" in text, text
    return f"{text}; Lapin locked while open: {locked}"


def probe_2_read_sketch(ctx: dict) -> str:
    """A script can read the sketch roof's outline, edges and pitch, and its ridges, hips and valleys."""
    roof = lapin.model[ctx["roof"]]
    attrs = plain(roof.attrs)
    preview = plain(lapin.query("architecture.roofPreview", {"id": ctx["roof"]}))
    kinds = preview["kinds"]
    lines = [line["kind"] for line in preview["lines"]]
    assert attrs["contour"] == [list(c) for c in CORNERS], attrs["contour"]
    assert attrs["pitch"] == PITCH
    assert kinds == ["eave", "gable", "eave", "gable"], kinds
    assert "ridge" in lines, lines
    return f"outline {len(attrs['contour'])} corners, pitch {attrs['pitch']}, edges {kinds}, lines {sorted(set(lines))}"


def probe_3_roof_type_layers(ctx: dict) -> str:
    """A script can read a roof type's layers, and save changed layers back to the type."""
    first = [
        {"name": "Tiling zone", "material": "Clay tile", "thickness": 0.070, "role": "finish"},
        {"name": "Rafter zone", "material": "Softwood", "thickness": 0.150, "role": "structure"},
    ]
    lapin.architecture.update_roof(id=ctx["roof"], attrs={"structure": "none", "layers": first})
    type_id = plain(lapin.architecture.create_roof_type(roof_id=ctx["roof"], name="Tiles on rafters"))["id"]
    ctx["roof_type"] = type_id

    def layers_of_type() -> list[dict]:
        node = next(n for n in nodes("IfcRoofType") if n["id"] == type_id)
        return node["props"]["buildUp"]["layers"]

    read = layers_of_type()
    assert [layer["thickness"] for layer in read] == [0.070, 0.150], read
    second = first + [{"name": "Lining", "material": "Plasterboard", "thickness": 0.060, "role": "finish"}]
    lapin.architecture.update_roof(id=ctx["roof"], attrs={"layers": second})
    lapin.architecture.update_roof_type(id=type_id, roof_id=ctx["roof"])
    again = layers_of_type()
    assert len(again) == 3, again
    return f"type read back with {len(read)} layers; after saving a change it has {len(again)}: " + ", ".join(
        f"{layer.get('name', '?')} {round(layer['thickness'] * 1000)}" for layer in again)


def probe_4_wall_skins(ctx: dict) -> str:
    """A script can find the wall under an eave and read its skins."""
    contour = plain(lapin.model[ctx["roof"]].attrs)["contour"]
    kinds = plain(lapin.query("architecture.roofPreview", {"id": ctx["roof"]}))["kinds"]
    rels = relations()
    sets = {n["id"]: n for n in nodes("IfcMaterialLayerSet")}
    usages = {n["id"]: n for n in nodes("IfcMaterialLayerSetUsage")}
    names = {n["id"]: n["name"] for n in nodes("IfcMaterial")}
    found = []
    for i, kind in enumerate(kinds):
        if kind != "eave":
            continue
        a, b = contour[i], contour[(i + 1) % len(contour)]
        for wall_id in ctx["walls"]:
            w = plain(lapin.model[wall_id].attrs)
            ends = sorted([tuple(w["start"]), tuple(w["end"])])
            if ends != sorted([tuple(a), tuple(b)]):
                continue
            usage = next(r["relating"] for r in rels if r["class"] == "IfcRelAssociatesMaterial" and wall_id in r["related"])
            layers = sets[usages[usage]["props"]["forLayerSet"]]["props"]["layers"]
            skins = [(names[layer["material"]], round(layer["thickness"] * 1000), bool(layer.get("core"))) for layer in layers]
            found.append((i, skins))
    assert len(found) == 2, found
    core = [s[0] for s in found[0][1] if s[2]]
    assert core == ["Blockwork"], core
    return f"eave edges {[f[0] for f in found]} each matched a wall; skins {[(s[0], s[1]) for s in found[0][1]]}; structural skin {core[0]}"


def probe_5_body_with_parts(ctx: dict) -> str:
    """A roof built as one element with a part per layer is accepted, closed, and keeps a material per part."""
    made = plain(lapin.create_body(
        "IfcRoof", {"parts": gable_layers(under_z=2.7)}, storey=ctx["storey"], name="Concept Roof (probe)",
        global_id=lapin.global_id("probe-roof", "concept-roof"), owner="script:concept-roof",
        attrs={"conceptRoof": json.dumps({"pitch": PITCH, "version": 1})},
    ))
    ctx["body"] = made["id"]
    assert made["closed"], made
    section = plain(lapin.view.create(kind="section", name="Probe section", start=[W / 2, -2.0], end=[W / 2, D + 2.0]))
    ctx["section"] = section.get("id")
    drawing = json.dumps(plain(lapin.query("view.drawing", {"id": ctx["section"]})))
    seen = [m for m in ("Clay tile", "Softwood") if m in drawing or material_id(m) in drawing]
    return (f"element {made['id'][:8]}… closed={made['closed']}, {made['triangles']} triangles, notes={made.get('notes')}; "
            f"section drawing is {len(drawing)} characters and names materials {seen}")


def probe_6_attach_walls(ctx: dict) -> str:
    """Walls attach to the new roof, and gable walls follow its slope."""
    lapin.architecture.update_roof(id=ctx["roof"], attrs={"pitch": PITCH})  # keep the sketch for now
    lapin.element.delete(ids=[ctx["roof"]])  # the sketch goes, so the walls answer to the new roof only
    lapin.element.attach_to(ids=ctx["walls"], end="top", targets=[ctx["body"]])
    rows = plain(lapin.element.attachments(ids=ctx["walls"]))["elements"]
    out = []
    for row in rows:
        top = next(e for e in row["ends"] if e.get("end", "top") == "top")
        out.append((row["name"], top["result"], top.get("problems")))
    return "; ".join(f"{name}: {json.dumps(result)[:120]} problems={problems}" for name, result, problems in out)


def probe_7_skin_stops_short(ctx: dict) -> str:
    """A wall skin can be stopped short at its top, under the plate."""
    wall = ctx["walls"][0]
    before = plain(lapin.quantities(wall))
    lapin.architecture.set_layer_extent(id=wall, layer=2, edge="top", offset=-0.075)
    after = plain(lapin.quantities(wall))
    extents = plain(lapin.model[wall].attrs).get("layerExtents")
    return f"layerExtents now {json.dumps(extents)}; quantities changed: {before != after}"


def probe_8_settings_and_rebuild(ctx: dict) -> str:
    """Settings stored on the roof can be read back, and the roof rebuilt as the same element."""
    body = ctx["body"]
    at_birth = plain(lapin.model[body].attrs).get("externalAttrs", {}).get("conceptRoof")  # a script's own values
    assert at_birth and json.loads(at_birth)["pitch"] == PITCH, at_birth

    def wall_tops() -> list[float]:
        rows = plain(lapin.element.attachments(ids=ctx["walls"]))["elements"]
        return [round(row["ends"][0]["result"]["built"], 3) for row in rows]

    before = wall_tops()
    lapin.set_body(body, {"parts": gable_layers(under_z=3.2)})  # the same element, half a metre higher
    after = wall_tops()
    assert lapin.model[body].id == body
    assert all(abs(b + 0.5 - a) < 0.002 for b, a in zip(before, after)), (before, after)

    # The values given at birth cannot be changed later, so the settings live in a text parameter instead.
    new = {"pitch": 40, "version": 2}
    lapin.element.set_param(id=body, name="Settings", pset="ConceptRoof", kind="text", value=json.dumps(new))
    lapin.set_body(body, {"parts": gable_layers(under_z=2.7)})
    params = plain(lapin.model[body].attrs).get("params", [])
    stored = next(p["value"] for p in params if p["name"] == "Settings" and p.get("pset") == "ConceptRoof")
    assert json.loads(stored) == new, stored
    return (f"rebuilt in place with set_body: same id, and the attached walls followed ({before} -> {after}); "
            f"settings kept in a text parameter and read back after another rebuild: {stored}")


PROBES = {
    1: probe_1_tk_window,
    2: probe_2_read_sketch,
    3: probe_3_roof_type_layers,
    4: probe_4_wall_skins,
    5: probe_5_body_with_parts,
    6: probe_6_attach_walls,
    7: probe_7_skin_stops_short,
    8: probe_8_settings_and_rebuild,
}


def main(argv: list[str]) -> int:
    wanted = [int(a) for a in argv] or sorted(PROBES)
    print("Lapin:", lapin.info().product.name)
    ctx = setup()
    failed = 0
    for number in sorted(PROBES):
        if number not in wanted and not any(w > number for w in wanted):
            continue  # later probes build on earlier ones, so run everything up to the last one asked for
        probe = PROBES[number]
        try:
            evidence = probe(ctx)
            print(f"PASS {number}  {probe.__doc__}\n        {evidence}")
        except Exception as e:  # noqa: BLE001 - a probe reports whatever went wrong
            failed += 1
            print(f"FAIL {number}  {probe.__doc__}\n        {type(e).__name__}: {str(e)[:400]}")
            if "-v" in sys.argv:
                traceback.print_exc()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main([a for a in sys.argv[1:] if a.isdigit()]))
