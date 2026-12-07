"""What the Lapin tests share: a project with walls of a given kind and a roof drawn over them, and the checks run on what
Concept Roof builds (Lapin's verdict on the walls' cuts, walls poking through the roof, the roof's volume)."""

import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import lapinbim as lapin  # noqa: E402

import concept_roof as cr  # noqa: E402

# Wall build-ups, outside first: (material, thickness, core). "default" leaves Lapin's own wall type (render, brick, plaster).
WALLS = {
    "cavity": [("Brick", 0.103, False), ("Cavity insulation", 0.100, False), ("Blockwork", 0.100, True), ("Plaster", 0.015, False)],
    "timber": [("Timber cladding", 0.020, False), ("Battens", 0.025, False), ("Sheathing", 0.012, False),
               ("Timber frame", 0.140, True), ("Plasterboard", 0.015, False)],
    "solid": [("Concrete block", 0.200, True)],
    "default": None,
}
COLORS = {"Brick": "#b5654a", "Cavity insulation": "#e9d98a", "Blockwork": "#9a9a9a", "Plaster": "#e8e2d6", "Plasterboard": "#dcd8cf",
          "Internal lining": "#cfc6b4", "Timber cladding": "#a4825a", "Battens": "#b9a37c", "Sheathing": "#c9b48a",
          "Timber frame": "#c8a46a", "Concrete block": "#a0a0a0", "Plywood": "#d2b48c", "Softwood": "#c8a46a"}

# Roof build-ups, bottom first. "default" draws the roof with Lapin's own structure (rafters and a covering).
LAYERS = {
    "four": [{"name": "Plasterboard", "material": "Plasterboard", "thickness": 0.015, "role": "finish"},
             {"name": "Lining", "material": "Internal lining", "thickness": 0.060, "role": "finish"},
             {"name": "Rafter zone", "material": "Rafter zone", "thickness": 0.150, "role": "structure"},
             {"name": "Tiling zone", "material": "Clay tile", "thickness": 0.070, "role": "finish"}],
    "plywood": [{"name": "Plywood", "material": "Plywood", "thickness": 0.018, "role": "finish"},
                {"name": "Rafter zone", "material": "Rafter zone", "thickness": 0.150, "role": "structure"},
                {"name": "Tiling zone", "material": "Clay tile", "thickness": 0.070, "role": "finish"}],
    "thin": [{"name": "Rafter zone", "material": "Rafter zone", "thickness": 0.100, "role": "structure"},
             {"name": "Tiling zone", "material": "Clay tile", "thickness": 0.050, "role": "finish"}],
    "default": None,
}


def project(corners, kinds, pitch: float, eaves: float, gable: float, walls: str = "cavity", layers: str = "four",
            not_structural=(), height: float = 2.7) -> dict:
    """A new project: walls of the kind asked round the outline (those at the edges `not_structural` with Lapin's
    Structural tick cleared) and a roof sketch over them. Returns {storey, walls, sketch}."""
    lapin.call("project.new", {})
    storey = lapin.model.storey()
    have = {n["name"] for n in cr.snapshot()["nodes"] if n["type"] == "IfcMaterial"}
    for name, color in COLORS.items():
        if name not in have:
            lapin.material.create(name=name, color=color)
    with lapin.batch("Walls") as b:
        for (x1, y1), (x2, y2) in zip(corners, corners[1:] + corners[:1]):
            lapin.architecture.add_wall(storey_id=storey.id, x1=x1, y1=y1, x2=x2, y2=y2, height=height)
    ids = [r.id for r in b.results]
    if WALLS[walls]:
        wall_type = cr.plain(lapin.architecture.create_wall_type(name=f"Test {walls}", layers=[
            {"material": m, "thickness": t, "core": core} for m, t, core in WALLS[walls]]))["id"]
        lapin.architecture.set_wall_type(ids=ids, type_id=wall_type)
    if not_structural:
        lapin.execute("element.setStructural", {"ids": [ids[k] for k in not_structural], "value": False})
    sketch = lapin.architecture.add_roof(storey_id=storey.id, points=[list(c) for c in corners]).id
    attrs = {"shape": "gable", "pitch": pitch, "overhang": eaves, "gableOverhang": gable}
    if LAYERS[layers]:
        attrs.update(structure="none", layers=LAYERS[layers])
    lapin.architecture.update_roof(id=sketch, attrs=attrs, edges=[{"kind": k} for k in kinds])
    return {"storey": storey.id, "walls": ids, "sketch": sketch}


def wall_project(lines, walls: str = "cavity", height: float = 2.7) -> dict:
    """A new project with walls along `lines` ((a, b, rise): a curved wall's rise off its chord, to the left of a → b
    when positive, as Lapin keeps it) and no roof sketch. Returns {storey, walls}."""
    lapin.call("project.new", {})
    storey = lapin.model.storey()
    have = {n["name"] for n in cr.snapshot()["nodes"] if n["type"] == "IfcMaterial"}
    for name, color in COLORS.items():
        if name not in have:
            lapin.material.create(name=name, color=color)
    with lapin.batch("Walls") as b:
        for (x1, y1), (x2, y2), rise in lines:
            lapin.architecture.add_wall(storey_id=storey.id, x1=x1, y1=y1, x2=x2, y2=y2, height=height, arc=rise)
    ids = [r.id for r in b.results]
    if WALLS[walls]:
        wall_type = cr.plain(lapin.architecture.create_wall_type(name=f"Test {walls}", layers=[
            {"material": m, "thickness": t, "core": core} for m, t, core in WALLS[walls]]))["id"]
        lapin.architecture.set_wall_type(ids=ids, type_id=wall_type)
    return {"storey": storey.id, "walls": ids}


def problems(ids: list[str] | None = None) -> dict[str, list]:
    """Elements Lapin reports a problem with (a boolean that failed, a body it could not make), by id."""
    render = cr.plain(lapin.snapshot()).get("render") or []
    return {r["nodeId"]: (r.get("problems") or r.get("diagnostics")) for r in render
            if (r.get("problems") or r.get("diagnostics")) and (ids is None or r.get("nodeId") in ids)}


def poking_through(walls: list[str], low: float = 0.5) -> tuple[int, int]:
    """Corners of the walls standing above the roof and its plates (more than 2 mm), and corners with no roof over them
    at all, high up (over `low` m above the walls' lowest point): (through, uncovered)."""
    nodes = cr.snapshot()["nodes"]
    over = cr.so.triangles_of([n["id"] for n in nodes if n["type"] in ("IfcRoof", "IfcMember")])
    flats = [f for f in (cr.so._flat(t) for t in over) if f]

    def top(x, y):
        zs = [f[1][0] + f[1][1] * x + f[1][2] * y for f in flats if cr.so._inside(f[0], f[2], x, y)]
        return max(zs) if zs else None
    through, uncovered = set(), set()
    tris = {w: cr.so.triangles_of([w]) for w in walls}
    floor = min((p[2] for ts in tris.values() for t in ts for p in t), default=0.0)
    for w, ts in tris.items():
        for t in ts:
            for x, y, z in t:
                if z < floor + low:
                    continue
                r = top(x, y)
                key = (round(x, 3), round(y, 3), round(z, 3))
                if r is None:
                    uncovered.add(key)
                elif z > r + 0.002:
                    through.add(key)
    return len(through), len(uncovered)


def roof_volume(element: str) -> float | None:
    """Lapin's own measure of a body's volume (NetVolume); None when it does not give one (a body it does not take as closed)."""
    try:
        sets = cr.plain(lapin.quantities(element))
        return next((q["value"] for s in sets for q in s["quantities"] if q["name"] == "NetVolume"), None)
    except Exception:  # noqa: BLE001
        return None


def stop_scripts() -> None:
    """A script left running (a wizard that failed) holds the model: stop it."""
    # LAPIN-WORKAROUND L-08: a script whose Python dies leaves Lapin's model held until script.stop.
    try:
        lapin.call("script.stop", {})
    except Exception:  # noqa: BLE001
        pass
