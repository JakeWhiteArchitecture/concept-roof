# lapin: name="Concept Roof", version="0.1.0", requires="scripting"
# lapin: tool="Concept Roof", icon="layers", run="concept_roof_tool", tooltip="A layered roof with its own eaves and gable details"
# SPDX-License-Identifier: MIT
"""Concept Roof: a layered roof for Lapin with its own eaves and gable details.

A gable roof on a rectangle, or a roof on any plan with valleys and hips (one pitch everywhere).

How to use it: draw a roof with Lapin's Roof tool (the "sketch"), select it (and, if you like, the walls under it),
then run this tool. A wizard opens. Apply builds the layered roof, attaches the walls and removes the sketch.
Or select the walls round the building alone (straight or curved; a plan with inside corners too) and run the tool:
the roof is read from the walls, hipped all round, a cone over a curved wall.
Select a Concept Roof and run the tool again to change it.

The file has five parts, in this order:
  1. Settings      what a Concept Roof remembers about itself
  2. Geometry      the shape of every layer (plain Python: no Lapin, no window)
  3. Lapin         reading the sketch, the roof types and the walls; building the roof
  4. Diagrams      the plan, the build-up and the two sections
  5. Wizard        the window

Units inside the file are Lapin's own: metres and degrees. The window shows millimetres.
"""

import copy
import hashlib
import json
import linecache
import math
import pathlib

import lapinbim as lapin

try:  # Solid Operations crops the walls to the roof: https://github.com/JakeWhiteArchitecture/solid-operations
    import solid_operations as so
except ImportError:
    so = None

VERSION = 1
OWNER = "script:concept-roof"
PSET = "ConceptRoof"

DEFAULT_LAYERS = [  # bottom first, as Lapin lists a roof's layers
    {"name": "Rafter zone", "material": "Rafter zone", "thickness": 0.150, "role": "structure"},
    {"name": "Tiling zone", "material": "Clay tile", "thickness": 0.070, "role": "finish"},
]
DEFAULT_PLATE = {  # the wall plate under each eave, and the notch that seats the rafter zone on it
    "on": True, "skin": None, "width": 0.100, "depth": 0.050, "material": "Softwood",
    "match": True,  # the plate as wide as the wall's layer it sits on (else "width")
    "notch": "third", "notch_value": 0.050,  # "third" of the rafter zone's depth, or a "depth" or a "seat" length in notch_value
}
# Materials Concept Roof brings with it, made in the project when it has none of that name. A rafter zone is mostly the
# space between the rafters: it is drawn like an air space (no hatch, no fill) in sections and elevations, so the wall
# plate, of solid timber, stands out of it where it sits in the notch.
OWN_MATERIALS = {
    "Rafter zone": {"color": "#e8dfcf", "graphics": {"section": {"hatch": None, "fill": None}, "elevation": {"hatch": None, "fill": None}}},
    # The wall plate, cut across: a timber hatch, fine enough to show in a 50 mm plate at 1:20.
    "Softwood": {"color": "#c8a46a", "graphics": {"section": {"hatch": "WOOD", "hatchScale": 0.3}}},
    # Lapin's batt symbol, drawn along the layer whichever way a section cuts it (a plain pattern is lined up with the
    # roof and can miss a sloping band altogether).
    # Lapin's batt symbol. Its bands join no other: where two slopes' bands meet at a ridge or valley Lapin would try to
    # run one batt round the corner, and draws them nearly blank.
    "Mineral wool insulation": {"color": "#e9d98a", "graphics": {"section": {"hatch": "BATT"}, "joins": False}},
    # under the ridge and hip tiles: a mortar bed, or a dry ridge's batten (Softwood, above); the hip iron at a hip's foot
    # A bedded ridge's mortar, cut across: a sand stipple, fine enough to show in the bed under a ridge tile at 1:20
    "Mortar": {"color": "#c9c3b6", "graphics": {"section": {"hatch": "SAND", "hatchScale": 0.3}}},
    "Galvanised steel": {"color": "#8d9399", "graphics": {}},
    # The ridge and hip tiles: no hatch in elevation (the roof's tiling pattern would run across the half-round tiles),
    # made in the colour of the roof's top layer
    "Ridge tile": {"color": "#b0563d", "graphics": {"elevation": {"hatch": None, "fill": None}}},
    # The tiles, terracotta. Lapin makes a material a roof's layers name in its fallback grey (it has no colour for
    # "tile"), so a project's second roof came out grey: made here first, and that grey put right (regrey).
    "Clay tile": {"color": "#b0563d", "graphics": {}, "regrey": True},
}
LAPIN_GREY = "#c9ced6"  # the colour Lapin gives a material it has no colour for
RIDGE_MATERIAL = "Ridge tile"
DEFAULT_RIDGE = {  # half-round tiles along every ridge and hip, on the top layer
    "on": True, "fixing": "dry",  # "dry": on a ridge batten; "mortar": bedded
    "bed": "solid",  # a bedded ridge's mortar: "solid" under the whole tile, or "edges": a bed along each edge
    "width": 0.250, "thickness": 0.015, "iron": False,  # a hip iron at the foot of each hip (off: left out at concept stage)
    "material": "Ridge tile",  # the tiles' (and their end caps') material
    "apex": "mitre", "tilt": 10.0,  # where hips meet a ridge (mortar bedded): "mitre" three ways, or "over": the ridge's
                                    # last tile tipped up "tilt" degrees over the hips' mitre (about 10 clears them)
    "finial": True,  # a terracotta finial on each cone's apex at the top of the roof (finial_parts)
}
RIDGE_APEX = {"mitre": "Three-way mitre", "over": "Ridge over the hips"}
RIDGE_BEDS = {"solid": "Solid", "edges": "Along the edges"}
RIDGE_TILE = 0.600  # the length of the ridge's last tile, tipped up over the hips' mitre
RIDGE_FIXINGS = {"dry": "Dry ridge", "mortar": "Mortar bedded"}
RIDGE_BATTEN = (0.050, 0.038, 0.010)  # a dry ridge's batten: wide, deep, and how far its bracket holds it over the apex
MORTAR_BED = 0.075  # how far in from each edge of a ridge tile its mortar bed runs
MORTAR_GAP = 0.010  # the least mortar between a bedded ridge tile and the apex
DEFAULT_FILL = {  # insulation between the rafters: from the rafter zone's underside up to a ventilated void under its top
    "on": True, "name": "Insulation", "material": "Mineral wool insulation", "void": 0.050,
}
ROLE_COLORS = {"structure": "#c8a46a", "insulation": "#e9d98a", "sheathing": "#b9a37c", "membrane": "#6f7a86", "finish": "#b0563d"}


class ConceptRoofError(Exception):
    """Something the user can put right; its message is shown as it is."""


# ---------------------------------------------------------------------------
# 1. Settings
# ---------------------------------------------------------------------------

def new_settings(outline, kinds, base_z, storey, pitch=35.0, eaves_overhang=0.3, gable_overhang=0.2, layers=None) -> dict:
    """The settings of a new Concept Roof, with a sensible first answer for everything."""
    layers = [dict(layer) for layer in (layers or DEFAULT_LAYERS)]
    st = {
        "version": VERSION,
        "outline": [[float(x), float(y)] for x, y in outline],
        "kinds": list(kinds),
        "base_z": float(base_z),
        "storey": storey,
        "pitch": float(pitch),
        "eaves_overhang": float(eaves_overhang),
        "gable_overhang": float(gable_overhang),
        "roof_type": None,
        "layers": layers,
        "rafter": 0,
        "eaves": {"proj": [], "cut": [], "soffit": "slope", "soffit_face": 0.09},
        "gable": {"proj": []},
        "plate": dict(DEFAULT_PLATE),
        "fill": dict(DEFAULT_FILL),
        "ridge": dict(DEFAULT_RIDGE),
        "made": {},   # the wall plates this roof made, by eave, so a rebuild changes them in place
        "walls": {},  # "eave_a", "eave_b", "gable_a", "gable_b": the wall under each edge, when one was found
        "theme": "graphite",
    }
    fit_layers(st)
    return st


def upgrade(st: dict) -> dict:
    """Settings saved by an earlier version, brought up to date: a roof made before wall plates has none."""
    st.setdefault("plate", dict(DEFAULT_PLATE, on=False))
    st.setdefault("ridge", dict(DEFAULT_RIDGE))
    st.setdefault("fill", dict(DEFAULT_FILL, on=False))  # a roof made before had no insulation in its rafter zone
    if st.get("slopes") and not st.get("base"):  # a roof on any plan made before its ends could change
        st["base"] = {"kinds": list(st["kinds"]), "lines": [dict(x) for x in st.get("lines") or []]}
    st.setdefault("made", {})
    return st


def fit_layers(st: dict) -> None:
    """Make the per-layer answers match the layers: called whenever the build-up changes."""
    layers = st["layers"]
    n = len(layers)
    structure = [i for i, layer in enumerate(layers) if layer.get("role") == "structure"]
    if not 0 <= st.get("rafter", -1) < n or (structure and st["rafter"] not in structure):
        st["rafter"] = structure[0] if structure else max(range(n), key=lambda i: layers[i]["thickness"])
    top = n - 1
    old = st["eaves"], st["gable"]
    same = len(old[0]["proj"]) == n
    st["eaves"]["proj"] = old[0]["proj"] if same else [0.05 if i == top and i > st["rafter"] else 0.0 for i in range(n)]
    # the tiles (the top layer, over the rafter zone) cut square to the slope at the eaves, as tiles end; the rest plumb
    st["eaves"]["cut"] = old[0]["cut"] if len(old[0]["cut"]) == n else ["square" if i == top and i > st["rafter"] else "plumb" for i in range(n)]
    st["gable"]["proj"] = old[1]["proj"] if len(old[1]["proj"]) == n else [0.05 if i == top and i > st["rafter"] else 0.0 for i in range(n)]


def per_layer(st: dict) -> list[list]:
    """The lists that hold one answer per layer; they move with the layers."""
    return [st["eaves"]["proj"], st["eaves"]["cut"], st["gable"]["proj"]]


def add_layer(st: dict) -> None:
    """A new layer on top of the build-up."""
    st["layers"].append({"name": "New layer", "material": "", "thickness": 0.025, "role": ""})
    for answers, first in zip(per_layer(st), (0.0, "plumb", 0.0)):
        answers.append(first)
    st["roof_type"] = None


def remove_layer(st: dict, i: int) -> None:
    if len(st["layers"]) < 2 or i == st["rafter"]:
        return  # a roof keeps its rafter zone
    for answers in [st["layers"]] + per_layer(st):
        del answers[i]
    if i < st["rafter"]:
        st["rafter"] -= 1
    st["roof_type"] = None


def move_layer(st: dict, i: int, up: bool) -> None:
    """Swap a layer with the one above or below it; the rafter zone stays the rafter zone."""
    j = i + 1 if up else i - 1
    if not 0 <= j < len(st["layers"]):
        return
    for answers in [st["layers"]] + per_layer(st):
        answers[i], answers[j] = answers[j], answers[i]
    st["rafter"] = j if st["rafter"] == i else i if st["rafter"] == j else st["rafter"]
    st["roof_type"] = None


def check(st: dict) -> list[str]:
    """What is wrong with the settings, in plain words; an empty list when the roof can be built."""
    problems = []
    if st.get("base") and (st.get("ends") or st.get("slopes")):
        try:
            apply_ends(st)  # the slopes again for the ends as they are set now
        except ConceptRoofError as e:  # slopes that would leave part of the plan uncovered
            return [str(e)]
    if not 5 <= st["pitch"] <= 75:
        problems.append("The pitch must be between 5° and 75°.")
    if not 0 <= st["eaves_overhang"] <= 2 or not 0 <= st["gable_overhang"] <= 2:
        problems.append("An overhang must be between 0 and 2000 mm.")
    for layer in st["layers"]:
        if not 0.001 <= layer["thickness"] <= 1:
            problems.append(f"{layer['name']}: its thickness must be between 1 and 1000 mm.")
    if any(abs(p) > 1 for p in st["eaves"]["proj"] + st["gable"]["proj"]):
        problems.append("A layer can run at most 1000 mm past or short of the overhang.")
    ridge = st.get("ridge") or {}
    if ridge.get("on") and ridge.get("fixing") == "mortar" and ridge.get("apex") == "over" \
            and not 0 <= float(ridge.get("tilt", DEFAULT_RIDGE["tilt"])) <= 20:
        problems.append("The ridge's last tile can be tipped up between 0° and 20°.")
    plate = st["plate"]
    if plate["on"]:
        if not plate.get("match", True) and not 0.02 <= plate["width"] <= 0.4:
            problems.append("The wall plate's width must be between 20 and 400 mm.")
        if not 0.02 <= plate["depth"] <= 0.4:
            problems.append("The wall plate's depth must be between 20 and 400 mm.")
        depth = st["layers"][st["rafter"]]["thickness"]
        if not 0.005 <= notch_depth(st) <= 0.9 * depth:
            problems.append(f"The notch must be between 5 mm and nine tenths of the rafter zone ({round(0.9 * depth * 1000)} mm) deep.")
    fill = st.get("fill") or {}
    if fill.get("on"):
        depth = st["layers"][st["rafter"]]["thickness"]
        if not 0 <= fill["void"] <= depth - 0.01:
            problems.append(f"The ventilated void over the insulation must be between 0 and {round((depth - 0.01) * 1000)} mm (the rafter zone less 10 mm).")
    if problems:
        return problems
    try:
        if is_plan(st):
            for i, layer in enumerate(st["layers"]):
                if open_edges(plan_layer_faces(st, i)):
                    problems.append(f"{layer['name']}: its solid does not close on this plan.")
        else:
            frame = frame_of(st)
            for i in range(len(st["layers"])):
                layer_faces(st, i, frame)
        if fill.get("on"):  # the insulation and the rafter zone round it are solids of their own: each must close too
            for shell in plan_fill_shells(st):
                if open_edges(shell):
                    problems.append(f"{fill.get('name') or 'Insulation'}: its solid does not close on this plan.")
                    break
            for shell in rafter_shells(st):
                if open_edges(shell):
                    problems.append(f"{st['layers'][st['rafter']]['name']}: its solid round the insulation does not close on this plan.")
                    break
    except ConceptRoofError as e:
        problems.append(str(e))
    return problems


def warnings(st: dict) -> list[str]:
    """Things worth a second look that do not stop the roof being built."""
    notes = []
    plate = st["plate"]
    if plate["on"]:
        made = [plate_of(st, key) for key in plate_keys(st)]
        if not any(made):
            notes.append("No wall was found under an eave, so no wall plate is made.")
        for p in made:
            if p and p["seat"] > p["h1"] - p["h0"] + 0.0005:
                notes.append(f"The notch's seat ({round(p['seat'] * 1000)} mm) is longer than the wall plate is wide ({round((p['h1'] - p['h0']) * 1000)} mm).")
                break
    if st["eaves"]["soffit"] == "flat" and st["eaves"]["cut"][st["rafter"]] == "square":
        notes.append("A flat soffit needs the rafter zone cut plumb; with a square cut the soffit follows the slope.")
    return notes


# ---------------------------------------------------------------------------
# 2. Geometry (plain Python)
# ---------------------------------------------------------------------------

def plate_keys(st: dict) -> list[str]:
    """The keys of the eaves that can carry a wall plate: "eave_a" and "eave_b" on a rectangle, "e3" for outline edge 3;
    a curved wall's chords carry one plate, keyed by the first of them (plate_runs)."""
    if st.get("slopes"):
        return [f"e{run[0]}" for run in plate_runs(st)]
    return ["eave_a", "eave_b"]


def plate_runs(st: dict) -> list[list[int]]:
    """The eave edges of a plan, each run carrying one wall plate: a straight eave alone, a curved wall's chords together
    (in order round the plan), so the plate under a curved wall is one member following it."""
    kinds, curves = st["kinds"], st.get("curves") or []
    walls = st.get("walls") or {}
    # Asked for thousands of times in a build (every layer of every slope looks for its plate): kept, while the plan's
    # edges, curves and walls are as they were (compared in full, so a change made in place is seen).
    seen = _PLATE_RUNS.get(id(st))
    if seen and seen[0] == kinds and seen[1] == curves and seen[2] == walls:
        return [list(run) for run in seen[3]]
    n = len(kinds)

    def curve(k):  # the curve edge k lies on and the wall under it, or None for a straight edge
        c = curves[k] if k < len(curves) else None
        if not c or kinds[k] != "eave":
            return None
        return (round(c["centre"][0], 6), round(c["centre"][1], 6), round(c["radius"], 6), (walls.get(f"e{k}") or {}).get("id"))
    on = [curve(k) for k in range(n)]
    runs: list[list[int]] = []
    eaves = [k for k in range(n) if kinds[k] == "eave"]
    if eaves:
        # start where a run begins: an eave whose edge before is on another curve (or none), else the whole loop is one curve
        start = next((k for k in eaves if on[k] is None or on[(k - 1) % n] != on[k]), eaves[0])
        for step in range(n):
            k = (start + step) % n
            if kinds[k] != "eave":
                continue
            if runs and on[k] is not None and runs[-1][-1] == (k - 1) % n and on[runs[-1][-1]] == on[k]:
                runs[-1].append(k)
            else:
                runs.append([k])
    if len(_PLATE_RUNS) > 32:
        _PLATE_RUNS.clear()
    _PLATE_RUNS[id(st)] = (copy.deepcopy(kinds), copy.deepcopy(curves), copy.deepcopy(walls), [list(run) for run in runs])
    return runs


_PLATE_RUNS: dict = {}  # plate_runs' answers: id(st) -> (kinds, curves, walls, runs)


def edge_key(st: dict, kind: str) -> str | None:
    """The edge the wizard's diagrams show for an eave or a gable: one with a wall under it if there is one."""
    if not st.get("slopes"):
        return "eave_a" if kind == "eave" else "gable_a"
    edges = [k for k, kd in enumerate(st["kinds"]) if kd == kind]
    walls = st.get("walls") or {}
    pick = next((k for k in edges if f"e{k}" in walls), edges[0] if edges else None)
    return None if pick is None else f"e{pick}"


def frame_of(st: dict) -> dict:
    """The roof's own axes: u runs along eave A, v from eave A across to eave B. Stage 1: a rectangle, two eaves, two gables."""
    outline, kinds = st["outline"], st["kinds"]
    if len(outline) != 4:
        raise ConceptRoofError("Stage 1 builds a roof on a rectangle: this outline has %d corners." % len(outline))
    eaves = [i for i, kind in enumerate(kinds) if kind == "eave"]
    if len(eaves) != 2 or eaves[1] - eaves[0] != 2:
        raise ConceptRoofError("Stage 1 builds a gable roof: two opposite edges pitched (eaves) and the other two gables.")
    e = eaves[0]
    p = [outline[(e + i) % 4] for i in range(4)]
    ux, uy = p[1][0] - p[0][0], p[1][1] - p[0][1]
    vx, vy = p[3][0] - p[0][0], p[3][1] - p[0][1]
    length, span = math.hypot(ux, uy), math.hypot(vx, vy)
    if length < 0.5 or span < 0.5:
        raise ConceptRoofError("The roof's outline is too small.")
    u, v = (ux / length, uy / length), (vx / span, vy / span)
    square = abs(u[0] * v[0] + u[1] * v[1]) < 0.01
    closes = math.hypot(p[2][0] - (p[1][0] + vx), p[2][1] - (p[1][1] + vy)) < 0.02
    if not (square and closes):
        raise ConceptRoofError("Stage 1 builds a roof on a rectangle: this outline is not one.")
    return {"origin": tuple(p[0]), "u": u, "v": v, "length": length, "span": span, "first_eave": e}


def stack(st: dict) -> list[tuple[float, float]]:
    """Each layer's underside above the rafter zone's underside, and its thickness, both measured plumb (metres)."""
    cos = math.cos(math.radians(st["pitch"]))
    plumb = [layer["thickness"] / cos for layer in st["layers"]]
    r, n = st["rafter"], len(plumb)
    under = [0.0] * n
    for i in range(r + 1, n):
        under[i] = under[i - 1] + plumb[i - 1]
    for i in range(r - 1, -1, -1):
        under[i] = under[i + 1] - plumb[i]
    return list(zip(under, plumb))


def overhang_of(st: dict, key: str | None, kind: str) -> float:
    """An edge's overhang: its own (st["overhangs"], set on the plan) or the roof's for its kind."""
    own = (st.get("overhangs") or {}).get(key) if key else None
    if own is not None:
        return float(own)
    return st["eaves_overhang"] if kind == "eave" else st["gable_overhang"]


def eave_end(st: dict, i: int, wall: dict | None = None, key: str | None = None) -> list[tuple[float, float]]:
    """A layer's end at an eave, bottom point first, as (h, z): h is measured in from the roof's outline, z up from the base level.

    The overhang is measured from the outer face of the wall under the eave (from the outline when there is no wall).
    """
    rad = math.radians(st["pitch"])
    tan, sin, cos = math.tan(rad), math.sin(rad), math.cos(rad)
    under, plumb = stack(st)[i]
    thickness = st["layers"][i]["thickness"]
    proj = st["eaves"]["proj"][i]

    def z_under(h: float) -> float:
        return h * tan + under

    if i < st["rafter"]:  # a layer under the rafter zone stops at the wall
        h = (wall["inner"] if wall else 0.0) - proj
        finish = inner_finish(wall)
        if finish and i == 0:  # the lowest mitres with the wall's own finish: from the wall's face up to the back of it
            back = h - finish
            return [(h, z_under(h)), (back, z_under(back) + plumb)]
        h -= finish  # the others run on over the wall's finish to the back of it, so nothing is left open over the mitre
        return [(h, z_under(h)), (h, z_under(h) + plumb)]
    h = (wall["outer"] if wall else 0.0) - (overhang_of(st, key, "eave") + proj)
    if st["eaves"]["cut"][i] == "square":
        return [(h, z_under(h)), (h - thickness * sin, z_under(h) + thickness * cos)]
    top = (h, z_under(h) + plumb)
    if i == st["rafter"] and st["eaves"]["soffit"] == "flat":  # the pointed foot cut off level
        face = min(max(st["eaves"]["soffit_face"], 0.01), plumb - 0.005)
        z_soffit = top[1] - face
        return [((z_soffit - under) / tan, z_soffit), (h, z_soffit), top]
    return [(h, z_under(h)), top]


def inner_finish(wall: dict | None) -> float:
    """How thick the wall's innermost skin is (its plaster, which the roof's internal finish mitres with); 0 without one."""
    if not wall or not wall.get("skins"):
        return 0.0
    skin = max(wall["skins"], key=lambda s: s["h1"])
    return max(0.0, skin["h1"] - skin["h0"])


def plate_skin(wall: dict, name: str | None) -> dict:
    """The skin of a wall that the plate sits on: the innermost one of that name, else the structural skin, else the thickest."""
    skins = wall["skins"]
    pick = [s for s in skins if s["name"] == name] or [s for s in skins if s.get("core")]
    if pick:
        return max(pick, key=lambda s: s["h1"])
    return max(skins, key=lambda s: s["h1"] - s["h0"])


def notch_depth(st: dict) -> float:
    """How deep the notch is cut into the rafter zone, measured square to the slope (metres)."""
    plate = st["plate"]
    if plate["notch"] == "depth":
        return plate["notch_value"]
    if plate["notch"] == "seat":  # a seat length, measured level along the top of the plate
        return plate["notch_value"] * math.sin(math.radians(st["pitch"]))
    # The usual notch: a third of the rafter zone, but at a low pitch no deeper than seats it on the plate's own width
    # (the narrowest plate's, where each matches its wall's layer).
    walls = st.get("walls") or {}
    widths = [plate_width(st, walls.get(k)) for k in plate_keys(st) if walls.get(k)] or [plate_width(st, None)]
    return min(st["layers"][st["rafter"]]["thickness"] / 3, min(widths) * math.sin(math.radians(st["pitch"])))


def plate_of(st: dict, key: str) -> dict | None:
    """The wall plate under an eave ("eave_a" or "eave_b") and the notch over it; None when that eave has none.

    h0 and h1 are the plate's outer and inner faces, measured in from the roof's outline; top and bottom are its levels
    above the base. The notch's heel stands on the plate's outer face and its seat lies on the plate's top, so the roof
    stays where it is and the plate's level follows the notch.
    """
    plate = st["plate"]
    wall = (st.get("walls") or {}).get(key)
    if not plate["on"] or not wall or not wall.get("skins"):
        return None
    if wall.get("structural") is False:
        return None  # a wall Lapin does not take as load-bearing (a partition, or its Structural tick cleared) carries none
    if key.startswith("e") and key[1:].isdigit() and st["kinds"][int(key[1:])] != "eave":
        return None  # a gable carries no plate
    rad = math.radians(st["pitch"])
    skin = plate_skin(wall, plate.get("skin"))
    width = plate_width(st, wall)
    h0 = (skin["h0"] + skin["h1"]) / 2 - width / 2
    depth = notch_depth(st)
    seat = depth / math.sin(rad)
    top = (h0 + seat) * math.tan(rad)
    return {"h0": h0, "h1": h0 + width, "top": top, "bottom": top - plate["depth"], "seat": seat, "notch": depth, "skin": skin["name"]}


def plate_width(st: dict, wall: dict | None) -> float:
    """How wide a wall's plate is: the width of the layer it sits on when the plate matches it (the default), else the
    width set."""
    plate = st["plate"]
    if plate.get("match", True) and wall and wall.get("skins"):
        skin = plate_skin(wall, plate.get("skin"))
        return round(skin["h1"] - skin["h0"], 6)
    return plate["width"]


def notch_points(st: dict, key: str) -> list[tuple[float, float]]:
    """The notch over an eave's plate as (h, z), from the ridge side: where the seat starts, the corner, the foot of the heel."""
    p = plate_of(st, key)
    if not p:
        return []
    return [(p["h0"] + p["seat"], p["top"]), (p["h0"], p["top"]), (p["h0"], p["h0"] * math.tan(math.radians(st["pitch"])))]


def layer_section(st: dict, i: int, frame: dict | None = None, notch: str = "cut") -> list[tuple[float, float]]:
    """A layer cut across the ridge: one outline over both slopes, as (v, z).

    For the rafter zone, `notch` says how the notches over the wall plates are drawn: "cut" as they are, or "line" with
    the notch left out but its two points on the underside kept (the same roof where no plate runs under it).
    """
    frame = frame or frame_of(st)
    span = frame["span"]
    tan = math.tan(math.radians(st["pitch"]))
    under, plumb = stack(st)[i]
    walls = st.get("walls", {})
    name = st["layers"][i]["name"]
    a = eave_end(st, i, walls.get("eave_a"))
    b = eave_end(st, i, walls.get("eave_b"))
    under_a, under_b = [], []  # each slope's underside between the ridge and the eave, the ridge end first
    if i == st["rafter"]:
        for key, end, points in (("eave_a", a, under_a), ("eave_b", b, under_b)):
            cut = notch_points(st, key)
            if cut:
                if cut[2][0] <= end[0][0] + 0.005:
                    raise ConceptRoofError("The foot of the rafter zone runs back as far as the wall plate: use a smaller notch, "
                                           "a sloping soffit or a deeper plumb face.")
                points += cut if notch == "cut" else [cut[0], cut[2]]
    if max(h for h, _ in a + b + under_a + under_b) >= span / 2 - 0.01:
        raise ConceptRoofError(f"{name}: it does not fit between the eaves.")
    ridge_under = span / 2 * tan + under

    def mirrored(points):
        return [(span - h, z) for h, z in reversed(points)]

    return a + [(span / 2, ridge_under + plumb)] + mirrored(b) + mirrored(under_b) + [(span / 2, ridge_under)] + under_a


def notch_triangles(st: dict, frame: dict) -> list[tuple]:
    """Each notch as a triangle of the rafter zone's section, its corners in the order the section passes them."""
    span = frame["span"]
    out = []
    a, b = notch_points(st, "eave_a"), notch_points(st, "eave_b")
    if b:
        out.append(tuple((span - h, z) for h, z in reversed(b)))
    if a:
        out.append(tuple(a))
    return out


def layer_run(st: dict, i: int, frame: dict | None = None) -> tuple[float, float]:
    """Where a layer starts and ends along the ridge (u): past the gable walls' outer faces, or stopped at their inner ones."""
    frame = frame or frame_of(st)
    proj = st["gable"]["proj"][i]
    walls = st.get("walls", {})
    a, b = walls.get("gable_a"), walls.get("gable_b")
    if i < st["rafter"]:  # the lowest is mitred with the plaster (gable_mitres), the ones over it run to its back
        fa, fb = (inner_finish(a), inner_finish(b)) if i > 0 else (0.0, 0.0)
        return (a["inner"] if a else 0.0) - proj - fa, frame["length"] - (b["inner"] if b else 0.0) + proj + fb
    out = st["gable_overhang"] + proj
    return (a["outer"] if a else 0.0) - out, frame["length"] - (b["outer"] if b else 0.0) + out


def plate_run(st: dict, frame: dict | None = None) -> tuple[float, float]:
    """Where the wall plates start and end along the ridge: cut short at the inner faces of the gable walls."""
    frame = frame or frame_of(st)
    walls = st.get("walls", {})
    a, b = walls.get("gable_a"), walls.get("gable_b")
    return (a["inner"] if a else 0.0), frame["length"] - (b["inner"] if b else 0.0)


def placer(st: dict, frame: dict):
    """Turns the roof's own (u, v, z) into a point of the model."""
    (ox, oy), (ux, uy), (vx, vy) = frame["origin"], frame["u"], frame["v"]

    def place(u: float, v: float, z: float) -> list[float]:
        return [round(ox + u * ux + v * vx, 6), round(oy + u * uy + v * vy, 6), round(st["base_z"] + z, 6)]

    return place


def sides(section: list[tuple[float, float]], u0: float, u1: float, place) -> list[dict]:
    """The faces a section sweeps out between two stations along the ridge, without the ends."""
    near = [place(u0, v, z) for v, z in section]
    far = [place(u1, v, z) for v, z in section]
    n = len(section)
    return [{"outer": [near[k], near[(k + 1) % n], far[(k + 1) % n], far[k]]} for k in range(n)]


def prism(section: list[tuple[float, float]], u0: float, u1: float, place) -> list[dict]:
    """A section pushed along the ridge: a closed solid."""
    return [{"outer": [place(u0, v, z) for v, z in section][::-1]}, {"outer": [place(u1, v, z) for v, z in section]}] + sides(section, u0, u1, place)


def outward(faces: list[dict]) -> list[dict]:
    """Every face must look outward: Lapin reads a solid's underside from the way its faces turn."""
    return faces if signed_volume(faces) >= 0 else [{"outer": face["outer"][::-1]} for face in faces]


def layer_faces(st: dict, i: int, frame: dict | None = None) -> list[dict]:
    """A layer as a closed solid, as flat faces in the model's own coordinates.

    The rafter zone is notched only where a wall plate runs under it, so it is three lengths in one solid: plain over
    each gable wall and its overhang, notched between them.
    """
    frame = frame or frame_of(st)
    u0, u1 = layer_run(st, i, frame)
    if u1 - u0 < 0.05:
        raise ConceptRoofError(f"{st['layers'][i]['name']}: it does not fit between the gables.")
    place = placer(st, frame)
    triangles = notch_triangles(st, frame) if i == st["rafter"] else []
    ua, ub = plate_run(st, frame)
    ua, ub = max(ua, u0), min(ub, u1)
    if not triangles or ub - ua < 0.05:
        return outward(prism(layer_section(st, i, frame, notch="line"), u0, u1, place))
    line, cut = layer_section(st, i, frame, notch="line"), layer_section(st, i, frame, notch="cut")
    lengths = [r for r in ((line, u0, ua), (cut, ua, ub), (line, ub, u1)) if r[2] - r[1] > 1e-4]
    faces = [{"outer": [place(lengths[0][1], v, z) for v, z in lengths[0][0]][::-1]},
             {"outer": [place(lengths[-1][2], v, z) for v, z in lengths[-1][0]]}]
    for section, start, end in lengths:
        faces += sides(section, start, end, place)
    for first, corner, last in triangles:  # the two ends of each notch
        if ua - u0 > 1e-4:
            faces.append({"outer": [place(ua, *first), place(ua, *last), place(ua, *corner)]})
        if u1 - ub > 1e-4:
            faces.append({"outer": [place(ub, *corner), place(ub, *last), place(ub, *first)]})
    return outward(faces)


def plate_faces(st: dict, key: str, frame: dict | None = None) -> list[dict] | None:
    """A wall plate as a closed solid; None when that eave has none."""
    frame = frame or frame_of(st)
    p = plate_of(st, key)
    ua, ub = plate_run(st, frame)
    if not p or ub - ua < 0.05:
        return None
    v0, v1 = (p["h0"], p["h1"]) if key == "eave_a" else (frame["span"] - p["h1"], frame["span"] - p["h0"])
    section = [(v0, p["bottom"]), (v1, p["bottom"]), (v1, p["top"]), (v0, p["top"])]
    return outward(prism(section, ua, ub, placer(st, frame)))


def signed_volume(faces: list[dict]) -> float:
    """A solid's volume from its faces: positive when they all look outward, negative when they all look inward."""
    total = 0.0
    for face in faces:
        p = face["outer"]
        for k in range(1, len(p) - 1):
            a, b, c = p[0], p[k], p[k + 1]
            total += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6
    return total


def polygon_area(points: list[tuple[float, float]]) -> float:
    return abs(sum(points[k][0] * points[(k + 1) % len(points)][1] - points[(k + 1) % len(points)][0] * points[k][1]
                   for k in range(len(points)))) / 2


def layer_volume(st: dict, i: int) -> float:
    """What the layer's solid should measure (m³): its section's area times its run, less the notches over the plates."""
    frame = frame_of(st)
    u0, u1 = layer_run(st, i, frame)
    volume = polygon_area(layer_section(st, i, frame, notch="line")) * (u1 - u0)
    if i == st["rafter"]:
        ua, ub = plate_run(st, frame)
        volume -= sum(polygon_area(list(t)) for t in notch_triangles(st, frame)) * max(0.0, min(ub, u1) - max(ua, u0))
    return volume


# ---------------------------------------------------------------------------
# 2b. Geometry on any plan: valleys and hips
# ---------------------------------------------------------------------------
#
# A roof on an L, T or any other plan is cut into slopes along its ridges, hips and valleys, which Lapin's own roof
# works out from the sketch. Each slope rises from one eave line. With one pitch everywhere, two layers of the same
# depth meet exactly over the line between their slopes (so a valley or a hip between walls at a right angle runs at
# 45° on plan). Each layer of a slope is therefore its eaves section, as for a rectangle, swept along the eave and cut
# off by upright planes on those lines and at the gables. The faces two slopes share on a ridge, hip or valley cancel
# out, so each layer is one solid over the whole roof.

NEAR = 1e-9


def is_plan(st: dict) -> bool:
    """Is this roof on a plan of any shape, its slopes worked out by Lapin, rather than a gable roof on a rectangle?"""
    return bool(st.get("slopes"))


def signed_area(poly) -> float:
    n = len(poly)
    return sum(poly[k][0] * poly[(k + 1) % n][1] - poly[(k + 1) % n][0] * poly[k][1] for k in range(n)) / 2


def anticlockwise(poly) -> list:
    return list(poly) if signed_area(poly) >= 0 else list(poly)[::-1]


def edge_frame(st: dict, k: int) -> tuple:
    """Outline edge k's own axes: its start, the unit direction along it, and the unit direction into the roof."""
    outline = st["outline"]
    a, b = outline[k], outline[(k + 1) % len(outline)]
    dx, dy = b[0] - a[0], b[1] - a[1]
    size = math.hypot(dx, dy)
    d = (dx / size, dy / size)
    m = (-d[1], d[0]) if signed_area(outline) >= 0 else (d[1], -d[0])
    return (float(a[0]), float(a[1])), d, m


def h_of(frame: tuple, p) -> float:
    """How far a point on plan lies in from the edge of `frame`."""
    (ox, oy), _, (mx, my) = frame
    return (p[0] - ox) * mx + (p[1] - oy) * my


def cut_point(a, b, da: float, db: float) -> tuple[float, float]:
    """Where the segment a-b crosses the line its two ends lie da and db from (on either side)."""
    f = da / (da - db)
    return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)


def _ring(points: list) -> list:
    out = []
    for p in points:
        if not out or abs(p[0] - out[-1][0]) > 1e-12 or abs(p[1] - out[-1][1]) > 1e-12:
            out.append(p)
    while len(out) > 1 and abs(out[0][0] - out[-1][0]) <= 1e-12 and abs(out[0][1] - out[-1][1]) <= 1e-12:
        out.pop()
    return out


def clip_half(polys: list, side, along: tuple[float, float]) -> list:
    """Anticlockwise polygons cut to where side(p) >= 0, `along` running down the cut with the kept part on its left.

    A polygon the cut splits in two comes back as two.
    """
    out = []
    for poly in polys:
        d = [side(p) for p in poly]
        if min(d) >= -NEAR:
            out.append(list(poly))
            continue
        if max(d) <= NEAR:
            continue
        count = len(poly)
        start = next(k for k in range(count) if d[k] < -NEAR)
        chains, cur = [], None
        for j in range(count):
            k, k2 = (start + j) % count, (start + j + 1) % count
            a, b, da, db = poly[k], poly[k2], d[k], d[k2]
            ina, inb = da >= -NEAR, db >= -NEAR
            if not ina and inb:
                cur = ([cut_point(a, b, da, db)] if db > NEAR else []) + [b]
            elif ina and inb:
                cur.append(b)
            elif ina and not inb:
                if da > NEAR:
                    cur.append(cut_point(a, b, da, db))
                chains.append(cur)
                cur = None
        starts = [(ch[0][0] * along[0] + ch[0][1] * along[1], i) for i, ch in enumerate(chains)]
        used = [False] * len(chains)
        for first in range(len(chains)):
            if used[first]:
                continue
            ring, i = [], first
            while not used[i]:
                used[i] = True
                ring += chains[i]
                s = chains[i][-1][0] * along[0] + chains[i][-1][1] * along[1]
                onward = [c for c in starts if c[0] >= s - 1e-9]  # the next place the polygon comes back over the cut
                if not onward:
                    break
                i = min(onward)[1]
            ring = _ring(ring)
            if len(ring) >= 3 and abs(signed_area(ring)) > 1e-12:
                out.append(ring)
    return out


def strip(polys: list, frame: tuple, h0: float, h1: float) -> list:
    """The parts of polygons between h0 and h1 in from the edge of `frame`."""
    _, (dx, dy), _ = frame
    polys = clip_half(polys, lambda p: h_of(frame, p) - h0, (dx, dy))
    return clip_half(polys, lambda p: h1 - h_of(frame, p), (-dx, -dy))


def spans_at(polys: list, frame: tuple, h: float) -> list:
    """Where polygons cross the line h in from the edge of `frame`: a list of (start, end) on plan."""
    _, (dx, dy), _ = frame
    out = []
    for poly in clip_half(polys, lambda p: h - h_of(frame, p), (-dx, -dy)):
        for k in range(len(poly)):
            a, b = poly[k], poly[(k + 1) % len(poly)]
            if abs(h_of(frame, a) - h) < 1e-7 and abs(h_of(frame, b) - h) < 1e-7 and math.dist(a, b) > 1e-9:
                out.append((a, b))
    return out


def _sh(points: list, c: float, above: bool) -> list:
    """A section (h, z) cut to h >= c (above) or h <= c."""
    out = []
    n = len(points)
    for k in range(n):
        p, q = points[k], points[(k + 1) % n]
        inp = p[0] >= c - 1e-12 if above else p[0] <= c + 1e-12
        inq = q[0] >= c - 1e-12 if above else q[0] <= c + 1e-12
        if inp:
            out.append(p)
        if inp != inq:
            out.append((c, p[1] + (q[1] - p[1]) * (c - p[0]) / (q[0] - p[0])))
    return _ring(out)


def section_between(section: list, lo: float, hi: float) -> list:
    return _sh(_sh(section, lo, True), hi, False)


def section_at(section: list, h: float) -> tuple[float, float] | None:
    """How high a section reaches at h: its lowest and highest z there."""
    zs = []
    n = len(section)
    for k in range(n):
        (h0, z0), (h1, z1) = section[k], section[(k + 1) % n]
        if abs(h0 - h) < 1e-12:
            zs.append(z0)
        if min(h0, h1) < h < max(h0, h1):
            zs.append(z0 + (z1 - z0) * (h - h0) / (h1 - h0))
    return (min(zs), max(zs)) if len(zs) >= 2 and max(zs) - min(zs) > 1e-9 else None


def facing(points: list, want: tuple) -> dict | None:
    """A face turned to look along `want`; None if it has no area."""
    pts = []
    for p in points:
        if not pts or p != pts[-1]:
            pts.append(p)
    while len(pts) > 1 and pts[0] == pts[-1]:
        pts.pop()
    if len(pts) < 3:
        return None
    nx = ny = nz = 0.0
    for k in range(len(pts)):
        (x0, y0, z0), (x1, y1, z1) = pts[k], pts[(k + 1) % len(pts)]
        nx += (y0 - y1) * (z0 + z1)
        ny += (z0 - z1) * (x0 + x1)
        nz += (x0 - x1) * (y0 + y1)
    if math.sqrt(nx * nx + ny * ny + nz * nz) < 1e-12:
        return None
    return {"outer": pts if nx * want[0] + ny * want[1] + nz * want[2] >= 0 else pts[::-1]}


def sweep(section: list, regions: list, frame: tuple, z0: float, skip=None) -> list[dict]:
    """A section (h, z) swept over regions on plan: the solid {(p, z): p in a region, (h(p), z) in the section}, as faces.

    `skip(a, b)` leaves out the upright face over a region's edge from a to b.
    """
    section = anticlockwise(section)
    regions = [anticlockwise(r) for r in regions]
    _, _, (mx, my) = frame
    faces = []

    def at(p, z):
        return (round(p[0], 6), round(p[1], 6), round(z0 + z, 6))

    n = len(section)
    for k in range(n):  # the faces each edge of the section sweeps out
        (ha, za), (hb, zb) = section[k], section[(k + 1) % n]
        want = ((zb - za) * mx, (zb - za) * my, -(hb - ha))
        if abs(hb - ha) < 1e-12:
            for p, q in spans_at(regions, frame, ha):
                faces.append(facing([at(p, za), at(q, za), at(q, zb), at(p, zb)], want))
            continue

        def z_at(p, ha=ha, za=za, hb=hb, zb=zb):
            h = h_of(frame, p)
            if abs(h - ha) < 1e-9:
                return za
            if abs(h - hb) < 1e-9:
                return zb
            return za + (zb - za) * (h - ha) / (hb - ha)
        for poly in strip(regions, frame, min(ha, hb), max(ha, hb)):
            faces.append(facing([at(p, z_at(p)) for p in poly], want))
    for region in regions:  # the upright faces over the regions' edges
        for k in range(len(region)):
            a, b = region[k], region[(k + 1) % len(region)]
            if skip and skip(a, b):
                continue
            want = (b[1] - a[1], -(b[0] - a[0]), 0.0)
            ha, hb = h_of(frame, a), h_of(frame, b)
            if abs(hb - ha) < 1e-9:
                reach = section_at(section, ha)
                if reach:
                    faces.append(facing([at(a, reach[0]), at(b, reach[0]), at(b, reach[1]), at(a, reach[1])], want))
                continue
            part = section_between(section, min(ha, hb), max(ha, hb))
            if len(part) >= 3:
                faces.append(facing([at(cut_point(a, b, ha - h, hb - h), z) for h, z in part], want))
    return [f for f in faces if f]


def weld(faces: list[dict], tol: float = 2e-5) -> list[dict]:
    """Corners closer than `tol` made one, so faces worked out from two slopes meet exactly."""
    cells: dict = {}
    out = []
    for face in faces:
        pts = []
        for p in face["outer"]:
            key = tuple(round(c / tol) for c in p)
            same = None
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        for q in cells.get((key[0] + dx, key[1] + dy, key[2] + dz), ()):
                            if max(abs(q[0] - p[0]), abs(q[1] - p[1]), abs(q[2] - p[2])) <= tol:
                                same = q
                                break
                        if same:
                            break
                    if same:
                        break
                if same:
                    break
            if not same:
                cells.setdefault(key, []).append(p)
                same = p
            if not pts or pts[-1] != same:
                pts.append(same)
        while len(pts) > 1 and pts[0] == pts[-1]:
            pts.pop()
        if len(pts) >= 3:
            out.append({"outer": pts})
    return out


def cancel(faces: list[dict]) -> list[dict]:
    """Faces that come in pairs, the same corners looking opposite ways, taken out: the inside of one solid."""
    groups: dict = {}
    for i, face in enumerate(faces):
        groups.setdefault(frozenset(face["outer"]), []).append(i)
    drop = set()
    for ids in groups.values():
        if len(ids) == 2 and len(faces[ids[0]]["outer"]) == len(faces[ids[1]]["outer"]):
            drop.update(ids)
    return [f for i, f in enumerate(faces) if i not in drop]


def open_edges(faces: list[dict]) -> int:
    """How many edges are not met by another face running the other way: 0 for a closed solid."""
    count: dict = {}
    for face in faces:
        p = face["outer"]
        for k in range(len(p)):
            e = (p[k], p[(k + 1) % len(p)])
            count[e] = count.get(e, 0) + 1
    return sum(1 for (a, b), c in count.items() if count.get((b, a), 0) != c)


def _meet(p1, d1, p2, d2) -> tuple[float, float] | None:
    det = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(det) < 1e-12 * math.hypot(*d1) * math.hypot(*d2):
        return None
    t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / det
    return (p1[0] + t * d1[0], p1[1] + t * d1[1])


def gable_reach(st: dict, i: int, wall: dict | None, key: str | None = None) -> float:
    """Where a layer ends at a gable, measured in from the gable's outline: the overhang past the wall's outer face,
    or, for a layer under the rafter zone, stopped at the wall's inner face."""
    proj = st["gable"]["proj"][i]
    if i < st["rafter"]:  # the lowest is mitred with the plaster (gable_mitres), the ones over it run to its back
        return (wall["inner"] if wall else 0.0) - proj - (inner_finish(wall) if i > 0 and "skins" in (wall or {}) else 0.0)
    return (wall["outer"] if wall else 0.0) - (overhang_of(st, key, "gable") + proj)


GABLET_INFILL = 0.100  # how thick the panel closing a gablet's small gable is


def gablet_shift(st: dict, i: int, fill: bool) -> float:
    """How far past a gablet's face (outward, metres) layer i of the slopes beside it runs: as at a gable, the rafter
    zone and what is over it run past by the gable overhang and their own gable projection; what is under it, and the
    insulation, stop at the infill panel's inner face."""
    if fill:
        return -GABLET_INFILL
    return -gable_reach(st, i, {"outer": 0.0, "inner": GABLET_INFILL})


def slope_regions(st: dict, slope: dict, i: int, h_out: float, reach=None, fill: bool = False) -> list[list]:
    """A slope's plan for layer i: its eave pushed out to h_out (the section ends the layer there), its gables at the
    layer's own gable reach (or at reach(wall)), its ridges, hips and valleys where they are; a gablet's face moved to
    the layer's verge (fill: the insulation's)."""
    walls = st.get("walls") or {}
    out = []
    for loop in slope["loops"]:
        lines = []
        verge = {}  # the gablet edges this slope runs past: index -> (the face line, its end's frame)
        for e in loop:
            if e["kind"] == "line" and e.get("line") == "gablet" and e.get("end") is not None and slope["eave"] != e["end"]:
                a, b = e["a"], e["b"]
                _, _, mk = edge_frame(st, e["end"])
                shift = min(gablet_shift(st, i, fill), 0.0)  # a verge past the face is a piece of its own (gablet_verges)
                lines.append(((a[0] - mk[0] * shift, a[1] - mk[1] * shift), (b[0] - a[0], b[1] - a[1]), True))
                verge[len(lines) - 1] = (shift, (tuple(a), (b[0] - a[0], b[1] - a[1])), e["end"])
                continue
            if e["kind"] in ("eave", "verge", "raised"):
                o, d, m = edge_frame(st, e["edge"])
                key = f"e{e['edge']}"
                wall = walls.get(key)
                h = h_out if e["kind"] == "eave" else (reach(wall) if reach else gable_reach(st, i, wall, key))
                lines.append(((o[0] + m[0] * h, o[1] + m[1] * h), d, True))
            else:
                a, b = e["a"], e["b"]
                lines.append(((a[0], a[1]), (b[0] - a[0], b[1] - a[1]), False))
        poly = []
        for k in range(len(loop)):
            (p1, d1, moves1), (p2, d2, moves2) = lines[k - 1], lines[k]
            here = verge.get(k) if loop[k - 1].get("line") == "hip" else None
            back = verge.get((k - 1) % len(loop)) if loop[k].get("line") == "hip" else None
            # From a hip onto a gablet's face (or back): the hip's top on the face is always a corner, so the hip's
            # upright face matches the hip slope's beside it.
            if here:
                poly += _face_turn(st, (p1, d1), here)
                continue
            if back:
                poly += _face_turn(st, (p2, d2), back)[::-1]
                continue
            if not moves1 and not moves2:
                poly.append((loop[k]["a"][0], loop[k]["a"][1]))
            else:
                corner = _meet(p1, d1, p2, d2)
                if corner:
                    poly.append(corner)
        poly = _ring(poly)
        if len(poly) >= 3 and abs(signed_area(poly)) > 1e-9:
            out.append(anticlockwise(poly))
    return out


def _face_turn(st: dict, hip: tuple, verge: tuple) -> list:
    """From a hip onto a gablet's face moved back into the roof: the hip's top on the face, then on along the hip."""
    shift, (face_point, face_dir), end = verge
    _, _, mk = edge_frame(st, end)
    top = _meet(hip[0], hip[1], face_point, face_dir)
    moved = _meet(hip[0], hip[1], (face_point[0] - mk[0] * shift, face_point[1] - mk[1] * shift), face_dir)
    return [pt for pt in (top, moved) if pt]


# LAPIN-WORKAROUND L-04: Lapin's closed check refuses a layer thinning to a knife edge; drop the margin when it takes one.
VERGE_MARGIN = 0.001  # under the top layer, a gablet verge's foot stands this far (upright) over the hip slope's top,
# hidden under the tiles: no edge of no thickness, which Lapin cannot close. The top layer's comes down to nothing on the
# hip's tiles and is joined to them (plan_layer_shells).


def _slab(poly: list, lo, hi, z0: float) -> list[dict]:
    """The solid over a plan polygon between two sloping planes, lo(p) and hi(p) (z over z0), as faces."""
    poly = anticlockwise(poly)

    def at(p, z):
        return (round(p[0], 6), round(p[1], 6), round(z0 + z, 6))
    faces = [facing([at(p, lo(p)) for p in poly], (0.0, 0.0, -1.0)), facing([at(p, hi(p)) for p in poly], (0.0, 0.0, 1.0))]
    for k in range(len(poly)):
        a, b = poly[k], poly[(k + 1) % len(poly)]
        faces.append(facing([at(a, lo(a)), at(b, lo(b)), at(b, hi(b)), at(a, hi(a))], (b[1] - a[1], -(b[0] - a[0]), 0.0)))
    return [f for f in faces if f]


def gablet_verges(st: dict, slope: dict, i: int) -> list[tuple[list[dict], tuple, tuple]]:
    """Where a slope runs past a gablet's face in a verge, layer i of that verge as a closed solid, with the face's line
    (a point on it, its direction): out to the verge's line, up to the slope's ridge, and down to the hip slope under
    it, its foot cut along the top of the hip slope's build-up, so the verge sits on the hip's tiles."""
    shift = gablet_shift(st, i, False)
    if shift <= 0 or slope.get("raised") is not None:
        return []
    tan = math.tan(math.radians(st["pitch"]))
    under, plumb = stack(st)[i]
    top = sum(stack(st)[-1])
    sf = edge_frame(st, slope["eave"])

    def lo(p):
        return h_of(sf, p) * tan + under

    def hi(p):
        return h_of(sf, p) * tan + under + plumb
    out = []
    for loop in slope["loops"]:
        n = len(loop)
        for k, e in enumerate(loop):
            if not (e["kind"] == "line" and e.get("line") == "gablet" and e.get("end") is not None and e["end"] != slope["eave"]):
                continue
            prev, nxt = loop[k - 1], loop[(k + 1) % n]
            if prev.get("line") == "hip":
                t, x, hip, other = e["a"], e["b"], prev, nxt
            elif nxt.get("line") == "hip":
                t, x, hip, other = e["b"], e["a"], nxt, prev
            else:
                continue
            ef = edge_frame(st, e["end"])
            mk = ef[2]

            def roof(p, ef=ef):  # the top of the hip slope's build-up
                return h_of(ef, p) * tan + top
            fd = (x[0] - t[0], x[1] - t[1])
            hd = (hip["b"][0] - hip["a"][0], hip["b"][1] - hip["a"][1])
            od = (other["b"][0] - other["a"][0], other["b"][1] - other["a"][1])
            t_out = (t[0] - mk[0] * shift, t[1] - mk[1] * shift)
            x_out = (x[0] - mk[0] * shift, x[1] - mk[1] * shift)
            foot, crest = _meet(t, hd, t_out, fd), _meet(x, od, x_out, fd)
            if foot is None or crest is None:
                continue
            margin = 0.0 if i == len(st["layers"]) - 1 else VERGE_MARGIN
            plan = _clip([tuple(t), tuple(x), crest, foot], lambda px, py: hi((px, py)) - roof((px, py)) - margin)
            faces = []
            for part, floor in ((_clip(plan, lambda px, py: lo((px, py)) - roof((px, py))), lo),     # clear of the hip
                                (_clip(plan, lambda px, py: roof((px, py)) - lo((px, py))), roof)):  # its foot, on it
                if len(part) >= 3 and abs(signed_area(part)) > 1e-10:
                    faces += _slab(part, floor, hi, st["base_z"])
            if faces:
                out.append((cancel(weld(faces)), tuple(t), fd))
    return out


def _clip_near(points: list, side, tol: float = 1e-7) -> list:
    """A polygon cut to where side(*p) >= 0, points within tol of the line counted as on it."""
    out = []
    n = len(points)
    for k in range(n):
        p, q = points[k], points[(k + 1) % n]
        dp, dq = side(*p), side(*q)
        if dp >= -tol:
            out.append(p)
        if (dp > tol and dq < -tol) or (dp < -tol and dq > tol):
            f = dp / (dp - dq)
            out.append((p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f))
    return _ring(out)


def merge_on_face(base: list[dict], extra: list[dict], point: tuple, direction: tuple, join: bool = True) -> list[dict]:
    """Two solids that meet on an upright plane (through `point`, along `direction`), as one (merge_on_plane)."""
    size = math.hypot(*direction)
    u = (direction[0] / size, direction[1] / size, 0.0)
    return merge_on_plane(base, extra, (point[0], point[1], 0.0), u, (0.0, 0.0, 1.0), join)


def merge_on_plane(base: list[dict], extra: list[dict] | None, origin: tuple, e1: tuple, e2: tuple, join: bool = True) -> list[dict]:
    """Two solids that meet on a plane (through `origin`, spanned by the unit vectors e1 and e2 square to each other), as
    one: the faces each has on the plane are cut into the cells all their edges make there, the cells both have are taken
    out, the edges of the other faces that run along the plane get the corners the cells put on them, and faces left side
    by side in one plane are joined. extra None: one solid's faces, its cells in pairs taken out wherever they are."""
    nrm = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])

    def dot(a, b):
        return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]

    def on(p):
        return abs(dot((p[0] - origin[0], p[1] - origin[1], p[2] - origin[2]), nrm)) < 1e-6

    def flat(p):
        q = (p[0] - origin[0], p[1] - origin[1], p[2] - origin[2])
        return (dot(q, e1), dot(q, e2))

    def lift(q):
        return tuple(round(origin[c] + e1[c] * q[0] + e2[c] * q[1], 6) for c in range(3))
    single = extra is None
    extra = extra or []
    near = [p for f in base + extra if all(on(p) for p in f["outer"]) for p in f["outer"]]
    if near:  # measured from the middle of what lies on the plane: a line's offset then says how near it is
        mid = tuple(sum(p[c] for p in near) / len(near) for c in range(3))
        off = sum((mid[c] - origin[c]) * nrm[c] for c in range(3))
        origin = tuple(mid[c] - nrm[c] * off for c in range(3))
    fb = [f for f in base if all(on(p) for p in f["outer"])]
    fe = [f for f in extra if all(on(p) for p in f["outer"])]
    if not single and (not fe or not fb):
        return base + extra
    if single and len(fb) < 2:
        return base
    lines = []
    for f in fb + fe:
        pts = [flat(p) for p in f["outer"]]
        for k in range(len(pts)):
            (t0, z0), (t1, z1) = pts[k], pts[(k + 1) % len(pts)]
            a, b = z1 - z0, -(t1 - t0)
            size = math.hypot(a, b)
            if size < 1e-9:
                continue
            a, b = a / size, b / size
            if a < -1e-9 or (abs(a) <= 1e-9 and b < 0):
                a, b = -a, -b
            c = -(a * t0 + b * z0)
            # one line however its faces rounded it: an edge whose two ends lie on a line already there is on it (two
            # lines a hair apart would cut a sliver between them, and cross somewhere along it)
            if not any(abs(a2 * t0 + b2 * z0 + c2) < 2e-5 and abs(a2 * t1 + b2 * z1 + c2) < 2e-5 for a2, b2, c2 in lines):
                lines.append((a, b, c))

    def cells(face):
        polys = [[flat(p) for p in face["outer"]]]
        for a, b, c in lines:
            polys = [q for poly in polys for sign in (1.0, -1.0)
                     for q in [_clip_near(poly, lambda t, z, a=a, b=b, c=c, sign=sign: sign * (a * t + b * z + c), 2e-5)]
                     if len(q) >= 3 and abs(signed_area(q)) > 1e-9]
        return [[lift(q) for q in poly] for poly in polys]
    pool: dict = {}

    def snap(p):
        key = (round(p[0], 4), round(p[1], 4), round(p[2], 4))
        for q in pool.get(key, ()):
            if max(abs(q[0] - p[0]), abs(q[1] - p[1]), abs(q[2] - p[2])) < 5e-6:
                return q
        pool.setdefault(key, []).append(p)
        for dk in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
            pool.setdefault((key[0] + dk[0] * 1e-4, key[1] + dk[1] * 1e-4, key[2] + dk[2] * 1e-4), []).append(p)
        return p
    cb = [[snap(p) for p in c] for f in fb for c in cells(f)]
    ce = [[snap(p) for p in c] for f in fe for c in cells(f)]
    keys = {}
    for k, c in enumerate(cb):
        keys.setdefault(frozenset(c), []).append(k)
    gone_b, kept_e = set(), []
    if single:  # a cell twice over (two faces of the one solid, back to back): both taken out
        for group in keys.values():
            for a, b in zip(group[0::2], group[1::2]):
                gone_b.update((a, b))
    for c in ce:
        match = [k for k in keys.get(frozenset(c), []) if k not in gone_b]
        if match:
            gone_b.add(match[0])
        else:
            kept_e.append(c)
    on_face = [{"outer": c} for k, c in enumerate(cb) if k not in gone_b] + [{"outer": c} for c in kept_e]
    corners = {p for f in on_face for p in f["outer"]} | {p for c in cb for p in c}

    def with_corners(face):
        pts = face["outer"]
        out = []
        for k in range(len(pts)):
            a, b = pts[k], pts[(k + 1) % len(pts)]
            out.append(a)
            if not (on(a) and on(b)):
                continue
            ab = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
            length2 = ab[0] ** 2 + ab[1] ** 2 + ab[2] ** 2
            if length2 < 1e-12:
                continue
            between = []
            for q in corners:
                s_ = ((q[0] - a[0]) * ab[0] + (q[1] - a[1]) * ab[1] + (q[2] - a[2]) * ab[2]) / length2
                if not 1e-6 < s_ < 1 - 1e-6:
                    continue
                off = (a[0] + ab[0] * s_ - q[0], a[1] + ab[1] * s_ - q[1], a[2] + ab[2] * s_ - q[2])
                if off[0] ** 2 + off[1] ** 2 + off[2] ** 2 < 4e-12:
                    between.append((s_, q))
            out += [q for _, q in sorted(between)]
        return {"outer": out}
    def snapped(face):
        return {"outer": [snap(p) if on(p) else p for p in face["outer"]]}
    rest_b = [with_corners(snapped(f)) for f in base if not all(on(p) for p in f["outer"])]
    rest_e = [with_corners(snapped(f)) for f in extra if not all(on(p) for p in f["outer"])]
    if single:  # the faces along the plane, which the cells taken out may have left side by side
        which = {k for k, f in enumerate(rest_b) if sum(1 for p in f["outer"] if on(p)) >= 2}
    else:
        which = set(range(len(rest_b), len(rest_b) + len(rest_e)))
    if not join:  # (Lapin does not always close a solid with faces joined so; where no seam shows, they are left be)
        return [f for f in rest_b + rest_e + on_face if _area3(f["outer"]) > 1e-10]
    return _join_flat(rest_b + rest_e + on_face, which)


def _plane_of(points: list) -> tuple | None:
    nx = ny = nz = 0.0
    for k in range(len(points)):
        (x0, y0, z0), (x1, y1, z1) = points[k], points[(k + 1) % len(points)]
        nx += (y0 - y1) * (z0 + z1)
        ny += (z0 - z1) * (x0 + x1)
        nz += (x0 - x1) * (y0 + y1)
    size = math.sqrt(nx * nx + ny * ny + nz * nz)
    if size < 1e-12:
        return None
    n = (nx / size, ny / size, nz / size)
    return n, sum(n[c] * points[0][c] for c in range(3))


def _join_flat(faces: list[dict], which: set) -> list[dict]:
    """Faces that lie in one plane side by side, sharing edges, as one face where one of them is among `which`: two
    faces where one would do draw a seam across a surface that has none."""
    faces = [dict(f) for f in faces]
    alive = set(range(len(faces)))
    which = set(which)

    def refine(ring: list, points: list) -> list:  # the other's corners that lie on this ring's edges, put on them
        out = []
        for k in range(len(ring)):
            p, q = ring[k], ring[(k + 1) % len(ring)]
            out.append(p)
            d = (q[0] - p[0], q[1] - p[1], q[2] - p[2])
            length2 = d[0] ** 2 + d[1] ** 2 + d[2] ** 2
            if length2 < 1e-14:
                continue
            between = []
            for c in points:
                t = ((c[0] - p[0]) * d[0] + (c[1] - p[1]) * d[1] + (c[2] - p[2]) * d[2]) / length2
                if 1e-9 < t < 1 - 1e-9:
                    off = sum((p[j] + d[j] * t - c[j]) ** 2 for j in range(3))
                    if off < 4e-12 and c not in ring:
                        between.append((t, c))
            out += [c for _, c in sorted(between)]
        return out

    def splice(a: list, b: list) -> list | None:
        a, b = refine(a, b), refine(b, a)
        ea = [(a[k], a[(k + 1) % len(a)]) for k in range(len(a))]
        eb = [(b[k], b[(k + 1) % len(b)]) for k in range(len(b))]
        shared = set(ea) & {(q, p) for p, q in eb}
        if not shared:
            return None
        left = [e for e in ea if e not in shared] + [e for e in eb if (e[1], e[0]) not in shared]
        nxt = {}
        for p, q in left:
            if p in nxt:
                return None
            nxt[p] = q
        start = left[0][0]
        ring, p = [start], nxt[start]
        while p != start and len(ring) <= len(left):
            ring.append(p)
            p = nxt.get(p)
            if p is None:
                return None
        if len(ring) != len(left):
            return None
        while True:  # no slit: an edge run out and straight back along itself
            k = next((k for k in range(len(ring)) if len(ring) > 3 and ring[k - 1] == ring[(k + 1) % len(ring)]), None)
            if k is None:
                break
            ring = [q for j, q in enumerate(ring) if j not in (k, (k + 1) % len(ring))]
        return ring if len(ring) >= 3 else None
    changed = True
    while changed:
        changed = False
        owner = {}
        for k in alive:
            pts = faces[k]["outer"]
            for j in range(len(pts)):
                owner[(pts[j], pts[(j + 1) % len(pts)])] = k
        for k in sorted(which & alive):
            pts = faces[k]["outer"]
            plane = _plane_of(pts)
            if plane is None:
                continue
            for j in range(len(pts)):
                other = owner.get((pts[(j + 1) % len(pts)], pts[j]))
                if other is None or other == k or other not in alive:
                    continue
                theirs = _plane_of(faces[other]["outer"])
                if theirs is None or sum(plane[0][c] * theirs[0][c] for c in range(3)) < 1 - 1e-6:
                    continue
                big, small = (pts, faces[other]["outer"]) if len(pts) >= len(faces[other]["outer"]) else (faces[other]["outer"], pts)
                flat = _plane_of(big)
                if any(abs(sum(flat[0][c] * q[c] for c in range(3)) - flat[1]) > 3e-6 for q in small):
                    continue  # in one plane: the corners are kept to a micrometre
                ring = splice(pts, faces[other]["outer"])
                if ring is None:
                    continue
                faces[k] = {"outer": ring}
                alive.discard(other)
                changed = True
                break
            if changed:
                break
    return [faces[k] for k in sorted(alive) if _area3(faces[k]["outer"]) > 1e-10]


def _area3(points: list) -> float:
    """A flat polygon's area in space."""
    nx = ny = nz = 0.0
    for k in range(len(points)):
        (x0, y0, z0), (x1, y1, z1) = points[k], points[(k + 1) % len(points)]
        nx += (y0 - y1) * (z0 + z1)
        ny += (z0 - z1) * (x0 + x1)
        nz += (x0 - x1) * (y0 + y1)
    return math.sqrt(nx * nx + ny * ny + nz * nz) / 2


def slope_section(st: dict, i: int, key: str, h_far: float, notch: str = "cut", raised: bool = False) -> list[tuple[float, float]]:
    """A layer of one slope cut across its eave, as (h, z): from its end at the eave to h_far, past the slope's top.

    raised: a half hip's hip slope, which has no eave detail of its own: a plain band from well outside its edge (its
    plan stops it there, cut upright)."""
    tan = math.tan(math.radians(st["pitch"]))
    under, plumb = stack(st)[i]
    if raised:
        h0 = -3.0
        return [(h0, h0 * tan + under), (h_far, h_far * tan + under), (h_far, h_far * tan + under + plumb), (h0, h0 * tan + under + plumb)]
    end = eave_end(st, i, (st.get("walls") or {}).get(key), key)
    bottom = []
    if i == st["rafter"]:
        cut = notch_points(st, key)
        if cut:
            if cut[2][0] <= end[0][0] + 0.005:
                raise ConceptRoofError("The foot of the rafter zone runs back as far as the wall plate: use a smaller notch, "
                                       "a sloping soffit or a deeper plumb face.")
            bottom = cut if notch == "cut" else [cut[0], cut[2]]
    if max(h for h, _ in end + bottom) >= h_far - 0.06:
        raise ConceptRoofError(f"{st['layers'][i]['name']}: it does not fit between the eaves.")
    return end + [(h_far, h_far * tan + under + plumb), (h_far, h_far * tan + under)] + bottom


def eave_edges(st: dict) -> list[int]:
    return [k for k, kind in enumerate(st["kinds"]) if kind == "eave"]


def plate_ends(st: dict, k: int) -> list[tuple]:
    """The two lines a wall plate under eave k ends on, as (point, direction, stops): at a corner with another eave the
    corner's bisector (a mitre, on the hip or valley above), at a gable the gable wall's inner face (a stop)."""
    outline, kinds = st["outline"], st["kinds"]
    n = len(outline)
    walls = st.get("walls") or {}
    _, d, m = edge_frame(st, k)
    ends = []
    for corner, other in ((k, (k - 1) % n), ((k + 1) % n, (k + 1) % n)):
        if kinds[other] == "eave":
            _, _, m2 = edge_frame(st, other)
            p = outline[corner]
            ends.append(((float(p[0]), float(p[1])), (m[0] + m2[0], m[1] + m2[1]), False))
        else:
            o2, d2, m2 = edge_frame(st, other)
            wall = walls.get(f"e{other}")
            h = wall["inner"] if wall else 0.0
            ends.append(((o2[0] + m2[0] * h, o2[1] + m2[1] * h), d2, True))
    return ends


def plate_region(st: dict, k: int, p: dict) -> list | None:
    frame = edge_frame(st, k)
    o, d, m = frame
    (s0, sd, _), (s1, ed, _) = plate_ends(st, k)
    outer = ((o[0] + m[0] * (p["h0"] - 0.3), o[1] + m[1] * (p["h0"] - 0.3)), d)
    inner = ((o[0] + m[0] * (p["h1"] + 0.3), o[1] + m[1] * (p["h1"] + 0.3)), d)
    corners = [_meet(*outer, s1, ed), _meet(*inner, s1, ed), _meet(*inner, s0, sd), _meet(*outer, s0, sd)]
    if None in corners:
        return None
    poly = anticlockwise(corners)
    w = [(c[0] - o[0]) * d[0] + (c[1] - o[1]) * d[1] for c in corners]
    if min(w[0], w[1]) - max(w[2], w[3]) < 0.05:  # the ends cross: too short an eave for a plate
        return None
    return poly


def plan_plate_faces(st: dict, k: int) -> list[dict] | None:
    """The wall plate under eave k as a closed solid; None when that eave has none. Under a curved wall's chords, one
    plate following them all, made for the first of them (none for the others)."""
    p = plate_of(st, f"e{k}")
    if not p:
        return None
    run = next((r for r in plate_runs(st) if k in r), [k])
    if len(run) > 1:
        return _curved_plate_faces(st, run, p) if k == run[0] else None
    region = plate_region(st, k, p)
    if not region:
        return None
    section = [(p["h0"], p["bottom"]), (p["h1"], p["bottom"]), (p["h1"], p["top"]), (p["h0"], p["top"])]
    return weld(sweep(section, [region], edge_frame(st, k), st["base_z"]))


def _curved_plate_faces(st: dict, run: list[int], p: dict) -> list[dict] | None:
    """One wall plate under a run of a curve's chords: its outer and inner faces h0 and h1 in from each chord, meeting on
    the bisectors of the chords' corners (as the wall's own curve is laid), its ends as plate_ends gives the run's first
    and last chords' (a mitre with another eave, a stop at a gable wall), upright from its bottom to its top."""
    sides = []
    for h in (p["h0"], p["h1"]):
        lines = []
        for k in run:
            o, d, m = edge_frame(st, k)
            lines.append(((o[0] + m[0] * h, o[1] + m[1] * h), d))
        (s0, sd, _), (s1, ed, _) = plate_ends(st, run[0])[0], plate_ends(st, run[-1])[1]
        pts = [_meet(*lines[0], s0, sd)] + [_meet(*lines[j], *lines[j + 1]) for j in range(len(lines) - 1)] \
            + [_meet(*lines[-1], s1, ed)]
        if None in pts:
            return None
        sides.append(pts)
    poly = sides[0] + sides[1][::-1]
    if abs(signed_area(poly)) < 1e-6:
        return None
    poly = anticlockwise(poly)
    z0, z1 = st["base_z"] + p["bottom"], st["base_z"] + p["top"]
    faces = [{"outer": [(x, y, z0) for x, y in poly[::-1]]}, {"outer": [(x, y, z1) for x, y in poly]}]
    for i in range(len(poly)):
        (ax, ay), (bx, by) = poly[i], poly[(i + 1) % len(poly)]
        faces.append({"outer": [(ax, ay, z0), (bx, by, z0), (bx, by, z1), (ax, ay, z1)]})
    return weld(faces)


def fill_stop(wall: dict | None) -> float:
    """Where the insulation between the rafters stops at an eave or a gable, in from the outline: at the outer face of
    the wall's own insulation (so the two meet over the head of the wall), else at the wall's inner face; the overhang
    or barge beyond is left open."""
    if not wall:
        return 0.0
    insulating = [skin for skin in wall["skins"] if "insulation" in skin["name"].lower()]
    return min(skin["h0"] for skin in insulating) if insulating else wall["inner"]


def _clip(points: list, side) -> list:
    """A section (h, z) cut to where side(h, z) >= 0, side being straight (a line)."""
    out = []
    n = len(points)
    for k in range(n):
        p, q = points[k], points[(k + 1) % n]
        dp, dq = side(*p), side(*q)
        if dp >= -1e-12:
            out.append(p)
        if (dp >= -1e-12) != (dq >= -1e-12):
            f = dp / (dp - dq)
            out.append((p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f))
    return _ring(out)


def fill_cut(st: dict, key: str, points: list) -> list:
    """A piece of the rafter zone's section cut to the insulation in it: under the ventilated void, inside the stop."""
    r = st["rafter"]
    rad = math.radians(st["pitch"])
    under, _ = stack(st)[r]
    top = under + (st["layers"][r]["thickness"] - st["fill"]["void"]) / math.cos(rad)  # the insulation's top, plumb over the underside
    tan = math.tan(rad)
    stop = fill_stop((st.get("walls") or {}).get(key))
    points = _clip(points, lambda h, z: h * tan + top - z)
    return _sh(points, stop, True) if len(points) >= 3 else []


def fill_section(st: dict, key: str, h_far: float, notch: str = "cut") -> list:
    """The insulation between the rafters cut across one eave, as (h, z)."""
    return fill_cut(st, key, slope_section(st, st["rafter"], key, h_far, notch))


def slope_layer_faces(st: dict, slope: dict, i: int, fill: bool = False) -> list[dict]:
    """One slope's share of layer i, as faces, with its verges past any gablet's face joined on. The rafter zone is
    notched only where a wall plate runs under it.

    fill: the insulation in the rafter zone instead, which stops at the gable walls' inner faces.
    """
    faces = _slope_layer_faces(st, slope, i, fill)
    if not fill:
        for verge, point, direction in gablet_verges(st, slope, i):  # only the top layer's faces show: joined
            faces = merge_on_face(faces, verge, point, direction, join=i == len(st["layers"]) - 1)
    return faces


def _slope_layer_faces(st: dict, slope: dict, i: int, fill: bool = False) -> list[dict]:
    k = slope["eave"]
    key = f"e{k}"
    up = slope.get("raised")
    frame = edge_frame(st, k)
    end = eave_end(st, i, (st.get("walls") or {}).get(key), key)
    h_out = min(h for h, _ in end) - 0.05
    regions = slope_regions(st, slope, i, h_out, reach=fill_stop if fill else None, fill=fill)
    if regions and i == len(st["layers"]) - 1 and not fill:
        regions = _hip_foot_notch(st, slope, regions)
    if not regions:
        return []
    h_far = max(h_of(frame, p) for r in regions for p in r) + 0.1
    z0 = st["base_z"] + (up or 0.0)

    def section(notch: str) -> list:
        whole = slope_section(st, i, key, h_far, notch=notch, raised=up is not None)
        return fill_cut(st, key, whole) if fill else whole

    plate = plate_of(st, key) if i == st["rafter"] and up is None else None
    if not plate:
        part = section("line")
        return sweep(part, regions, frame, z0) if len(part) >= 3 else []
    bands = []  # where the notch stops: the plates' ends at the gable walls, each kept towards its plate
    for e in (e for loop in slope["loops"] for e in loop if e["kind"] == "eave"):
        a, b = st["outline"][e["edge"]], st["outline"][(e["edge"] + 1) % len(st["outline"])]
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        for point, direction, stops in plate_ends(st, e["edge"]):
            if stops:
                nrm = (-direction[1], direction[0])
                c = -(nrm[0] * point[0] + nrm[1] * point[1])
                if nrm[0] * mid[0] + nrm[1] * mid[1] + c < 0:
                    nrm, c = (-nrm[0], -nrm[1]), -c
                bands.append((nrm, c))
    cut_regions, line_regions, rest = list(regions), [], list(regions)
    for nrm, c in bands:
        cut_regions = clip_half(cut_regions, lambda p, nrm=nrm, c=c: nrm[0] * p[0] + nrm[1] * p[1] + c, (nrm[1], -nrm[0]))
        line_regions += clip_half(rest, lambda p, nrm=nrm, c=c: -(nrm[0] * p[0] + nrm[1] * p[1] + c), (-nrm[1], nrm[0]))
        rest = clip_half(rest, lambda p, nrm=nrm, c=c: nrm[0] * p[0] + nrm[1] * p[1] + c, (nrm[1], -nrm[0]))

    def inside(p) -> bool:  # in the slope's plan (even-odd over its regions)
        hits = 0
        for r in regions:
            for k in range(len(r)):
                (x1, y1), (x2, y2) = r[k], r[k - 1]
                if (y1 > p[1]) != (y2 > p[1]) and p[0] < x1 + (p[1] - y1) * (x2 - x1) / (y2 - y1):
                    hits += 1
        return hits % 2 == 1

    def on_band(a, b) -> bool:
        """An edge where the notched and the plain lengths meet inside the slope: no face there. Where the band line is
        the slope's own end (the insulation stopping just where the plate does, at a gable wall's inner face), the face
        is the solid's end, and stays."""
        for nrm, c in bands:
            if abs(nrm[0] * a[0] + nrm[1] * a[1] + c) < 1e-7 and abs(nrm[0] * b[0] + nrm[1] * b[1] + c) < 1e-7:
                mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                return inside((mid[0] + nrm[0] * 1e-5, mid[1] + nrm[1] * 1e-5)) and inside((mid[0] - nrm[0] * 1e-5, mid[1] - nrm[1] * 1e-5))
        return False

    cut, line = section("cut"), section("line")
    if len(cut) < 3 or len(line) < 3:
        return []
    faces = sweep(cut, cut_regions, frame, z0, skip=on_band) + sweep(line, line_regions, frame, z0, skip=on_band)
    triangle = notch_points(st, key)  # the notch's own end, where the plate stops
    if fill:
        triangle = fill_cut(st, key, triangle)
    for region in line_regions:
        region = anticlockwise(region)
        for j in range(len(region)):
            a, b = region[j], region[(j + 1) % len(region)]
            if not on_band(a, b):
                continue
            ha, hb = h_of(frame, a), h_of(frame, b)
            if abs(hb - ha) < 1e-9:
                continue
            part = section_between(triangle, min(ha, hb), max(ha, hb)) if len(triangle) >= 3 else []
            if len(part) >= 3:
                want = (b[1] - a[1], -(b[0] - a[0]), 0.0)
                faces.append(facing([(round(q[0], 6), round(q[1], 6), round(z0 + z, 6)) for q, z in
                                     ((cut_point(a, b, ha - h, hb - h), z) for h, z in part)], want))
    return [f for f in faces if f]


def plan_layer_shells(st: dict, i: int) -> list[list[dict]]:
    """Layer i over the whole roof as closed solids: every slope rising from an eave in one, the faces they share taken
    out; a half hip's raised hip slope a solid of its own beside it (the plates' notches break the slopes' faces along
    its hips where its own run whole, so the two would not close as one)."""
    faces, shells = [], []
    for slope in st["slopes"]:
        if slope.get("raised") is not None:
            for loop in slope["loops"]:
                shell = weld(slope_layer_faces(st, dict(slope, loops=[loop]), i))
                if shell:
                    shells.append(shell)
        else:
            faces += slope_layer_faces(st, slope, i)
    if i == len(st["layers"]) - 1:  # the top: each gablet verge's tiles lie on the hip slope's, one with them
        for origin, e1, e2 in gablet_hip_planes(st):
            faces = merge_on_plane(weld(faces), None, origin, e1, e2)
    whole = cancel(weld(faces))
    # Where the eaves either side of a hip or valley overhang by different amounts, one slope runs on down the line past
    # the other's end, so the faces the two have on it differ and do not cancel as wholes: cut them to their common part.
    done = set()
    for slope in st["slopes"]:
        if slope.get("raised") is not None:
            continue
        for e in (e for loop in slope["loops"] for e in loop):
            if e["kind"] == "line" and e.get("line") in ("hip", "valley"):
                key = frozenset((tuple(round(c, 4) for c in e["a"]), tuple(round(c, 4) for c in e["b"])))
                if key not in done and math.dist(e["a"], e["b"]) > 1e-6:
                    done.add(key)
                    whole = merge_on_face(whole, None, e["a"], (e["b"][0] - e["a"][0], e["b"][1] - e["a"][1]), join=False)
    return ([whole] if whole else []) + shells


HIP_FOOT_BED = 0.150  # under a bedded hip's foot the tiles are mortar, this far up under the hip tile (along it) past
#                       where it reaches the eaves
HIP_FOOT_ROUND = 0.6  # a bedded hip's foot, where its two eaves faces meet, rounded to this much of the tile's radius


def _hip_foot_notch(st: dict, slope: dict, regions: list) -> list:
    """The top layer's plan regions on a slope with a notch at the foot of each bedded hip on it, which the hip's mortar
    fills (_foot_bed): to this side of the hip out to where the tile's underside comes down on the tiles, from past
    the eaves up to its line square across the hip on plan."""
    if slope.get("raised") is not None or "outline" not in st:
        return regions
    for foot, bed in _ridge_layout(st)["feet"].items():
        up, d, (x_l, x_r), vp = bed["up"], bed["d"], bed["x"], bed["v"]
        out = []
        for region in regions:
            k = min(range(len(region)), key=lambda j: math.dist(region[j], foot))
            v = region[k]
            if math.dist(v, foot) > 0.3 or abs((v[0] - foot[0]) * up[1] - (v[1] - foot[1]) * up[0]) > 1e-6:
                out.append(region)  # no corner of this region on the hip at its foot
                continue
            prev, nxt = region[k - 1], region[(k + 1) % len(region)]
            e_prev = _unit((prev[0] - v[0], prev[1] - v[1]))
            hip_first = abs(e_prev[0] * up[0] + e_prev[1] * up[1]) > 0.999  # the edge before runs up the hip
            b = nxt if hip_first else prev  # the far end of the edge out along the eaves
            ev = (b[0] - v[0], b[1] - v[1])
            along = ev[0] * up[0] + ev[1] * up[1]
            lat = _unit((ev[0] - up[0] * along, ev[1] - up[1] * along))  # across, to this side
            x = x_r if lat[0] * vp[0] + lat[1] * vp[1] > 0 else -x_l
            off = ev[0] * lat[0] + ev[1] * lat[1]
            if off <= x:
                out.append(region)
                continue
            e = (v[0] + ev[0] * x / off, v[1] + ev[1] * x / off)  # on the eaves edge, out to the tile's underside
            h = (foot[0] + up[0] * d, foot[1] + up[1] * d)  # on the hip
            c = (h[0] + lat[0] * x, h[1] + lat[1] * x)
            out.append(region[:k] + ([h, c, e] if hip_first else [e, c, h]) + region[k + 1:])
        regions = out
    return regions


def gablet_hip_planes(st: dict) -> list[tuple]:
    """The top of each gablet's hip slope, as a plane (a point on it, two unit vectors along it, square to each other)."""
    tan = math.tan(math.radians(st["pitch"]))
    top = sum(stack(st)[-1])
    ends = sorted({e["end"] for slope in st["slopes"] for loop in slope["loops"] for e in loop
                   if e.get("line") == "gablet" and e.get("end") is not None})
    out = []
    for k in ends:
        (ox, oy), d, m = edge_frame(st, k)
        size = math.sqrt(1 + tan * tan)
        out.append(((ox, oy, st["base_z"] + top), (d[0], d[1], 0.0), (m[0] / size, m[1] / size, tan / size)))
    return out


def plan_layer_faces(st: dict, i: int) -> list[dict]:
    """Every face of layer i, all its solids together."""
    return [face for shell in plan_layer_shells(st, i) for face in shell]


def plan_fill_shells(st: dict) -> list[list[dict]]:
    """The insulation in the rafter zone, a closed solid for each slope (none when it is switched off). Each meets the
    next at a ridge, hip or valley, so a section cuts each into a straight band, which Lapin's insulation symbol can
    follow; one solid bent over a ridge it leaves blank."""
    if not (st.get("fill") or {}).get("on"):
        return []
    plan = as_plan(st)
    shells = []
    for slope in plan["slopes"]:
        for loop in slope["loops"]:  # and a piece of a slope that only touches another at a point, alone
            shells.append(weld(slope_layer_faces(plan, dict(slope, loops=[loop]), plan["rafter"], fill=True)))
    return [shell for shell in shells if shell]


def rafter_shells(st: dict) -> list[list[dict]]:
    """The rafter zone around the insulation in it, as closed solids that do not overlap it: over the insulation's
    plan, the void over it and the open overhang outside its stop; past the gable walls' inner faces, the whole depth.
    With the insulation, they make up the rafter zone exactly."""
    plan = as_plan(st)
    shells = []
    for slope in plan["slopes"]:
        for loop in slope["loops"]:
            shells += _rafter_pieces(plan, dict(slope, loops=[loop]))
    return [shell for shell in shells if shell]


def _rafter_pieces(st: dict, slope: dict) -> list[list[dict]]:
    i, k = st["rafter"], slope["eave"]
    key = f"e{k}"
    up = slope.get("raised")
    walls = st.get("walls") or {}
    frame = edge_frame(st, k)
    end = eave_end(st, i, walls.get(key), key)
    regions = slope_regions(st, slope, i, min(h for h, _ in end) - 0.05)
    if not regions:
        return []
    h_far = max(h_of(frame, p) for r in regions for p in r) + 0.1
    z0 = st["base_z"] + (up or 0.0)
    inside, strips = list(regions), []  # inside the gable walls' inner faces (where the insulation is), and beyond them
    for e in (e for loop in slope["loops"] for e in loop if e["kind"] in ("verge", "raised")
              or (e.get("line") == "gablet" and e.get("end") is not None and e["end"] != k)):
        if e["kind"] == "line":  # a gablet's face: the insulation stops at the infill's inner face
            gf = edge_frame(st, e["end"])
            reach = h_of(gf, e["a"]) + GABLET_INFILL
        else:
            gf = edge_frame(st, e["edge"])
            wall = walls.get(f"e{e['edge']}")
            reach = fill_stop(wall) if e["kind"] == "verge" else (wall["inner"] if wall else 0.0)
        _, _, (mx, my) = gf
        along = (my, -mx)  # down the line with its inside on the left
        strips += clip_half(inside, lambda p, gf=gf, reach=reach: reach - h_of(gf, p), (-along[0], -along[1]))
        inside = clip_half(inside, lambda p, gf=gf, reach=reach: h_of(gf, p) - reach, along)
    plate = plate_of(st, key) if up is None else None
    whole = slope_section(st, i, key, h_far, "cut" if plate else "line", raised=up is not None)
    rad = math.radians(st["pitch"])
    under, _ = stack(st)[i]
    top = under + (st["layers"][i]["thickness"] - st["fill"]["void"]) / math.cos(rad)
    tan = math.tan(rad)
    stop = fill_stop(walls.get(key))
    outside = _sh(whole, stop, False)                                          # the overhang, the whole depth
    void = _clip(_sh(whole, stop, True), lambda h, z: z - (h * tan + top))     # over the insulation
    air = join_sections(outside, void, stop)  # one airspace: the overhang and the void over the insulation, unbroken
    if air is None:  # they do not meet in one edge: two solids, as they are
        shells = [weld(sweep(part, inside, frame, z0)) for part in (outside, void) if len(part) >= 3 and inside]
        if strips:
            shells.append(weld(sweep(slope_section(st, i, key, h_far, "line", raised=up is not None), strips, frame, z0)))
        return shells
    faces = sweep(air, inside, frame, z0) if inside else []
    if strips:  # past the gable walls the whole depth is air: the same airspace, and what fills the insulation's place
        line = slope_section(st, i, key, h_far, "line", raised=up is not None)
        filler = _clip(_sh(line, stop, True), lambda h, z: (h * tan + top) - z)
        faces += sweep(air, strips, frame, z0)
        if len(filler) >= 3:
            faces += sweep(filler, strips, frame, z0)
    for verge, point, direction in gablet_verges(st, slope, i):  # a gablet's verge: the whole depth air, the same airspace
        # LAPIN-WORKAROUND L-04: merged flat faces here, Lapin's closed check refuses the airspace; join=True once it does not.
        faces = merge_on_face(faces, verge, point, direction, join=False)  # under the tiles: no seam to see
    shell = cancel(weld(faces))
    return [shell] if shell else []


def gable_mitres(st: dict) -> list[list[dict]]:
    """Where the lowest internal finish meets a gable wall's plaster, a wedge of it over the plaster, so the two meet in
    a mitre (as at the eaves): from the wall's inner face at the finish's underside to the back of the plaster at its
    top, along the gable. A closed solid for each gable of each slope."""
    if st["rafter"] == 0:
        return []
    plan = as_plan(st)
    walls = plan.get("walls") or {}
    tan = math.tan(math.radians(plan["pitch"]))
    under, plumb = stack(plan)[0]
    out = []
    for slope in plan["slopes"]:
        if slope.get("raised") is not None:
            continue
        ef = edge_frame(plan, slope["eave"])
        key_e = f"e{slope['eave']}"
        h_start = eave_end(plan, 0, walls.get(key_e), key_e)[0][0]  # where the finish starts at the eave, its underside
        regions = slope_regions(plan, slope, 0, h_start - 0.05)
        for e in (e for loop in slope["loops"] for e in loop if e["kind"] == "verge"):
            wall = walls.get(f"e{e['edge']}")
            finish = inner_finish(wall)
            if not finish:
                continue
            gf = edge_frame(plan, e["edge"])
            line = gable_reach(plan, 0, wall, f"e{e['edge']}")
            ends = [p for r in regions for p in r if abs(h_of(gf, p) - line) < 1e-6]
            if len(ends) < 2:
                continue
            p0, p1 = min(ends, key=lambda p: h_of(ef, p)), max(ends, key=lambda p: h_of(ef, p))
            h0, h1 = h_of(ef, p0), h_of(ef, p1)
            if h1 - h_start < 0.05:
                continue
            t = (h_start - h0) / (h1 - h0) if h1 - h0 > 1e-9 and h_start > h0 else 0.0
            p0 = (p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t)
            _, _, mg = gf

            def at(p, top: bool, back: bool):
                q = (p[0] - mg[0] * finish, p[1] - mg[1] * finish) if back else p
                return (round(q[0], 6), round(q[1], 6), round(plan["base_z"] + h_of(ef, q) * tan + under + (plumb if top else 0.0), 6))
            a0, b0, c0 = at(p0, False, False), at(p0, True, False), at(p0, True, True)
            a1, b1, c1 = at(p1, False, False), at(p1, True, False), at(p1, True, True)
            faces = [{"outer": [a0, b0, c0]}, {"outer": [a1, c1, b1]},
                     {"outer": [a0, a1, b1, b0]}, {"outer": [b0, b1, c1, c0]}, {"outer": [c0, c1, a1, a0]}]
            out.append(outward(faces))
    return out


def plan_gablet_infills(st: dict) -> list[list[dict]]:
    """The panel closing each gablet's small gable, as closed solids: GABLET_INFILL thick behind its face, from the top
    of the hip slope under it up to the underside of the rafter zone of the slopes over it."""
    if not is_plan(st):
        return []
    rad = math.radians(st["pitch"])
    tan = math.tan(rad)
    under_r = stack(st)[st["rafter"]][0]
    top = sum(stack(st)[-1])
    by_end: dict = {}
    for slope in st["slopes"]:
        for loop in slope["loops"]:
            for e in loop:
                if e.get("line") != "gablet" or e.get("end") is None or e["end"] == slope["eave"]:
                    continue
                k = e["end"]
                _, _, mk = edge_frame(st, k)
                a, b = e["a"], e["b"]
                t = GABLET_INFILL
                quad = [tuple(a), tuple(b), (b[0] + mk[0] * t, b[1] + mk[1] * t), (a[0] + mk[0] * t, a[1] + mk[1] * t)]
                frame = edge_frame(st, slope["eave"])
                z_b = h_of(edge_frame(st, k), a) * tan + top
                h0 = (z_b - under_r) / tan
                h_far = max(h_of(frame, q) for q in quad) + 0.1
                if h_far - 0.1 <= h0 + 1e-6:
                    continue
                section = [(h0, z_b), (h_far, z_b), (h_far, h_far * tan + under_r)]
                by_end.setdefault(k, []).extend(sweep(section, [quad], frame, st["base_z"]))
    shells = []
    for faces in by_end.values():
        shell = cancel(weld(faces))
        if shell and not open_edges(shell):
            shells.append(shell)
    return shells


def join_sections(a: list, b: list, h: float) -> list | None:
    """Two sections (h, z) that meet along the upright line at h, as one: the shorter's edge on that line is a part of
    the longer's, which is split to match; the two are then spliced there. None where they do not meet so."""
    a, b = anticlockwise(a), anticlockwise(b)
    if len(a) < 3 or len(b) < 3:
        return None

    def on_line(ring):
        return [k for k in range(len(ring)) if abs(ring[k][0] - h) < 1e-9 and abs(ring[(k + 1) % len(ring)][0] - h) < 1e-9
                and abs(ring[k][1] - ring[(k + 1) % len(ring)][1]) > 1e-9]

    def split(ring, z):
        for k in on_line(ring):
            z0, z1 = ring[k][1], ring[(k + 1) % len(ring)][1]
            if min(z0, z1) + 1e-9 < z < max(z0, z1) - 1e-9:
                return ring[:k + 1] + [(h, z)] + ring[k + 1:]
        return ring
    for z in sorted({p[1] for p in a + b if abs(p[0] - h) < 1e-9}):
        a, b = split(a, z), split(b, z)
    shared = [(k, j) for k in on_line(a) for j in on_line(b)
              if abs(a[k][1] - b[(j + 1) % len(b)][1]) < 1e-9 and abs(a[(k + 1) % len(a)][1] - b[j][1]) < 1e-9]
    if len(shared) != 1:
        return None
    k, j = shared[0]
    a_rot = a[k + 1:] + a[:k + 1]          # from the shared edge's end round to its start
    b_rot = b[j + 1:] + b[:j + 1]          # the same for b, which runs the shared edge the other way
    ring = _ring(a_rot + b_rot[1:-1])
    return ring if len(ring) >= 3 and abs(signed_area(ring) - signed_area(a) - signed_area(b)) < 1e-9 else None


def plan_fill_faces(st: dict) -> list[dict]:
    """Every face of the insulation in the rafter zone, all its solids together."""
    return [face for shell in plan_fill_shells(st) for face in shell]


def as_plan(st: dict) -> dict:
    """The roof as a roof on any plan: a gable rectangle's settings with its two slopes and its walls keyed by edge."""
    if is_plan(st):
        return st
    frame = frame_of(st)
    e = frame["first_eave"]
    outline, kinds = st["outline"], st["kinds"]
    lines = []
    for k in range(4):
        o, d, m = edge_frame(st, k)
        h = -(st["eaves_overhang"] if kinds[k] == "eave" else st["gable_overhang"]) - 1.0
        lines.append(((o[0] + m[0] * h, o[1] + m[1] * h), d))
    eaves = [_meet(*lines[k - 1], *lines[k]) for k in range(4)]
    ga, gb = (e + 3) % 4, (e + 1) % 4  # the gables: through the middle of each, across the roof
    mid_a = [(eaves[ga][j] + eaves[(ga + 1) % 4][j]) / 2 for j in (0, 1)]
    mid_b = [(eaves[gb][j] + eaves[(gb + 1) % 4][j]) / 2 for j in (0, 1)]
    plan = dict(st)
    plan["slopes"] = slopes_from_lines(outline, kinds, eaves, [{"kind": "ridge", "a": mid_a, "b": mid_b}])
    keys = {"eave_a": e, "gable_b": (e + 1) % 4, "eave_b": (e + 2) % 4, "gable_a": (e + 3) % 4}
    plan["walls"] = {f"e{keys[key]}": wall for key, wall in (st.get("walls") or {}).items()}
    return plan


def plan_ridge_height(st: dict) -> float:
    """How high the rafter zone's underside rises over the eaves' outline (m)."""
    tan = math.tan(math.radians(st["pitch"]))
    top = 0.0
    for slope in st["slopes"]:
        frame = edge_frame(st, slope["eave"])
        up = slope.get("raised") or 0.0
        for e in (e for loop in slope["loops"] for e in loop if e["kind"] == "line"):
            top = max(top, up + h_of(frame, e["a"]) * tan, up + h_of(frame, e["b"]) * tan)
    return top


PREVIEW_ROUNDING = 1e-4  # Lapin's roof preview gives its points to a tenth of a millimetre: a line's end can lie up to
# half that from the outline's corner worked out exactly (where the roof's slopes are found again, apply_ends)


def slopes_from_lines(outline: list, kinds: list[str], eaves: list, lines: list[dict], runs: dict | None = None,
                      raised: dict | None = None, smooth: list | None = None) -> list[dict]:
    """Lapin's roof, as its preview gives it (the eaves' outline and the ridges, hips and valleys), cut into slopes.

    Each slope: the outline edge it rises from ("eave") and its boundary loops, anticlockwise, each edge an eave or a
    gable ("verge") of the outline, or a ridge, hip or valley ("line") between two fixed points.

    runs: {k: [(point, kind), ...]}, outline edge k in stretches of their own kinds from each point on (a half hip's
    gable: verge, "raised", verge); raised: {k: z}, how high a raised eave on edge k is (a half hip's hip slope, which
    rises from the top of its gable). smooth: which corners of the outline are smooth (on curved walls: _mark_creases).
    """
    n = len(eaves)
    pts: list = []

    def vid(p) -> int:  # within PREVIEW_ROUNDING, one point: the outline's corner (taken first) or the first line end
        for j, q in enumerate(pts):
            if abs(q[0] - p[0]) < PREVIEW_ROUNDING and abs(q[1] - p[1]) < PREVIEW_ROUNDING:
                return j
        pts.append((float(p[0]), float(p[1])))
        return len(pts) - 1

    segments = []  # (a, b, data)
    for k in range(n):
        base = "eave" if kinds[k] == "eave" else "verge"
        if runs and k in runs:
            stops = [(eaves[k], base)] + list(runs[k]) + [(eaves[(k + 1) % n], None)]
            for (pa, kind), (pb, _) in zip(stops, stops[1:]):
                segments.append((vid(pa), vid(pb), (kind, k)))
        else:
            segments.append((vid(eaves[k]), vid(eaves[(k + 1) % n]), (base, k)))
    taken = set()
    for line in lines:  # every line inside the outline, whatever Lapin calls it (what it is, the slopes say: _line_kinds)
        a, b = vid(line["a"]), vid(line["b"])
        if a == b or frozenset((a, b)) in taken or _on_outline(eaves, pts[a], pts[b]):
            continue
        taken.add(frozenset((a, b)))
        kind = line.get("kind") if line.get("kind") in ("ridge", "hip", "valley", "gablet") else "hip"
        segments.append((a, b, ("line", kind, line.get("end"))))
    split = []  # every segment broken where another's end lies on it
    for a, b, data in segments:
        pa, pb = pts[a], pts[b]
        dx, dy = pb[0] - pa[0], pb[1] - pa[1]
        size2 = dx * dx + dy * dy
        on = []
        for j, q in enumerate(pts):
            if j in (a, b):
                continue
            t = ((q[0] - pa[0]) * dx + (q[1] - pa[1]) * dy) / size2
            if 1e-6 < t < 1 - 1e-6 and abs((q[0] - pa[0]) * dy - (q[1] - pa[1]) * dx) / math.sqrt(size2) < PREVIEW_ROUNDING:
                on.append((t, j))
        chain = [a] + [j for _, j in sorted(on)] + [b]
        split += [(chain[s], chain[s + 1], data) for s in range(len(chain) - 1)]
    out_edges: dict = {}
    for a, b, data in split:
        out_edges.setdefault(a, []).append((b, data))
        out_edges.setdefault(b, []).append((a, data))
    loose = [pts[v] for v, around in out_edges.items() if len(around) < 2]
    if loose:  # a line that stops short of the others or of the outline: the slopes either side would be one
        x, y = loose[0]
        raise ConceptRoofError(f"Lapin's ridges, hips and valleys do not meet: a line ends at ({x:.3f}, {y:.3f}) "
                               "with nothing there. Redraw the roof sketch.")
    for v in out_edges:
        out_edges[v].sort(key=lambda e: math.atan2(pts[e[0]][1] - pts[v][1], pts[e[0]][0] - pts[v][0]))
    seen = set()
    slopes: dict = {}
    covered = 0.0  # the plan area of the slopes found
    for a, b, _ in split:
        for u, v in ((a, b), (b, a)):
            if (u, v) in seen:
                continue
            loop, cu, cv = [], u, v
            while (cu, cv) not in seen:
                seen.add((cu, cv))
                data = next(d for w, d in out_edges[cu] if w == cv)
                loop.append((cu, cv, data))
                around = out_edges[cv]
                idx = next(j for j, (w, _) in enumerate(around) if w == cu)
                cu, cv = cv, around[(idx - 1) % len(around)][0]
            if signed_area([pts[x] for x, _, _ in loop]) <= 1e-9:
                continue  # the outside
            for piece in _pieces(loop):
                edges = []
                for x, y, data in piece:
                    if data[0] == "line":
                        edges.append({"kind": "line", "line": data[1], "a": list(pts[x]), "b": list(pts[y])})
                        if len(data) > 2 and data[2] is not None:
                            edges[-1]["end"] = data[2]
                    elif not edges or edges[-1].get("edge") != data[1] or edges[-1]["kind"] != data[0]:
                        edges.append({"kind": data[0], "edge": data[1]})
                eave = next((e["edge"] for e in edges if e["kind"] == "eave"), None)
                for e in edges:  # one slope rises from one line of eaves: two edges not in line need a line between
                    if e["kind"] == "eave" and e["edge"] != eave and not _in_line(outline, eave, e["edge"]):
                        o = outline[(eave + 1) % len(outline)] if (eave + 1) % len(outline) == e["edge"] else outline[eave]
                        raise ConceptRoofError(f"Lapin's roof gives no hip or valley from the corner at ({o[0]:.3f}, "
                                               f"{o[1]:.3f}): the slopes of two edges would be one. Redraw the roof sketch.")
                if eave is None:  # a half hip's hip slope: it rises from its raised eave
                    up = next((e["edge"] for e in edges if e["kind"] == "raised"), None)
                    if up is not None:
                        slopes.setdefault(("raised", up), []).append(edges)
                        covered += signed_area([pts[x] for x, _, _ in piece])
                    continue
                slopes.setdefault(eave, []).append(edges)
                covered += signed_area([pts[x] for x, _, _ in piece])
    whole = abs(signed_area([tuple(p) for p in eaves]))
    if whole and covered < whole * (1 - 1e-4):
        raise ConceptRoofError(f"Lapin's ridges, hips and valleys leave {(whole - covered):.2f} m² of the roof's plan "
                               "with no slope: its lines do not meet the eaves' outline. Redraw the roof sketch.")
    # A slope with two eave edges in a line (the main roof of a T, either side of the wing) is one slope.
    merged = []
    for eave, loops in slopes.items():
        if isinstance(eave, tuple):
            merged.append({"eave": eave[1], "raised": float((raised or {}).get(eave[1], 0.0)), "loops": loops})
            continue
        c, d = outline[eave], outline[(eave + 1) % len(outline)]
        for other in merged:
            if other.get("raised") is not None:
                continue
            a, b = outline[other["eave"]], outline[(other["eave"] + 1) % len(outline)]
            dx, dy = b[0] - a[0], b[1] - a[1]
            size = math.hypot(dx, dy)
            in_line = all(abs((q[0] - a[0]) * dy - (q[1] - a[1]) * dx) / size < 1e-4 for q in (c, d))
            if in_line and (d[0] - c[0]) * dx + (d[1] - c[1]) * dy > 0:
                other["loops"] += loops
                break
        else:
            merged.append({"eave": eave, "loops": loops})
    # LAPIN-WORKAROUND L-05, L-18: Lapin's preview misnames some lines; each is named from its slopes (_line_kinds). Keep
    # this even once Lapin is fixed: a roof whose slopes all rise from their own eaves at one pitch is named so exactly.
    return _exact_junctions(outline, _mark_creases(outline, _line_kinds(outline, merged), smooth))


def _on_outline(eaves: list, p, q) -> bool:
    """Whether the line from p to q runs along an edge of the eaves' outline (a gable's verge, as Lapin lists it)."""
    n = len(eaves)
    for k in range(n):
        a, b = eaves[k], eaves[(k + 1) % n]
        dx, dy = b[0] - a[0], b[1] - a[1]
        size = math.hypot(dx, dy)
        if size > 1e-9 and all(abs((r[0] - a[0]) * dy - (r[1] - a[1]) * dx) / size < PREVIEW_ROUNDING and
                               -PREVIEW_ROUNDING < ((r[0] - a[0]) * dx + (r[1] - a[1]) * dy) / size < size + PREVIEW_ROUNDING
                               for r in (p, q)):
            return True
    return False


def _line_kinds(outline: list, slopes: list[dict]) -> list[dict]:
    """Each line between two slopes named from the slopes themselves, not from Lapin's preview (which can call a hip a
    verge where many meet, or a thin wing's ridge a mansard's break): every slope rises at the one pitch from its own
    edge of the outline, so where two meet the roof either falls away on both sides (level: a ridge; sloping: a hip) or
    folds in (a valley). A gablet's lines, and those beside a raised slope, keep their kinds."""
    sign = 1.0 if signed_area(outline) >= 0 else -1.0

    def inward(k):  # the unit normal into the roof of outline edge k: how fast a slope rising from it climbs, each way
        a, b = outline[k], outline[(k + 1) % len(outline)]
        size = math.hypot(b[0] - a[0], b[1] - a[1])
        return (-sign * (b[1] - a[1]) / size, sign * (b[0] - a[0]) / size)
    sides: dict = {}  # each line: the slopes on its left (going a to b) and on its right
    for slope in slopes:
        for loop in slope["loops"]:
            for e in loop:
                if e["kind"] == "line":
                    key = frozenset((tuple(e["a"]), tuple(e["b"])))
                    sides.setdefault(key, []).append((slope, e))
    for pair in sides.values():
        if len(pair) != 2 or any(sl.get("raised") is not None or e.get("line") == "gablet" for sl, e in pair):
            continue
        (left, e), (right, _) = pair
        na, nb = inward(left["eave"]), inward(right["eave"])
        a, b = e["a"], e["b"]
        d = (b[0] - a[0], b[1] - a[1])
        size = math.hypot(*d)
        r = (d[1] / size, -d[0] / size)  # across the line, into the right-hand slope
        falls = (na[0] - nb[0]) * r[0] + (na[1] - nb[1]) * r[1] > 0  # the left slope's plane runs on over the other
        level = abs(na[0] * d[0] + na[1] * d[1]) < 1e-3 * size
        kind = ("ridge" if level else "hip") if falls else "valley"
        for _, edge in pair:
            edge["line"] = kind
    return slopes


def roof_lines(outline: list, kinds: list[str], eaves: list, lines: list[dict]) -> list[dict]:
    """Lapin's preview lines inside the outline, each once, named from the slopes either side (_line_kinds)."""
    slopes = slopes_from_lines(outline, kinds, eaves, lines)
    pieces = [e for slope in slopes for loop in slope["loops"] for e in loop if e["kind"] == "line"]
    out, seen = [], set()
    for line in lines:
        a, b = line["a"], line["b"]
        key = frozenset((tuple(round(c, 4) for c in a), tuple(round(c, 4) for c in b)))
        if math.dist(a, b) < PREVIEW_ROUNDING or key in seen or _on_outline(eaves, a, b):
            continue
        seen.add(key)
        d = (b[0] - a[0], b[1] - a[1])
        size2 = d[0] ** 2 + d[1] ** 2

        def on(p):  # how far along the line p lies, or None off it
            t = ((p[0] - a[0]) * d[0] + (p[1] - a[1]) * d[1]) / size2
            off = abs((p[0] - a[0]) * d[1] - (p[1] - a[1]) * d[0]) / math.sqrt(size2)
            return t if off < 10 * PREVIEW_ROUNDING and -1e-3 < t < 1 + 1e-3 else None
        kind = next((e["line"] for e in pieces if on(e["a"]) is not None and on(e["b"]) is not None), line["kind"])
        out.append({"kind": kind, "a": list(a), "b": list(b)})
    return out


def _in_line(outline: list, j: int, k: int) -> bool:
    """Whether outline edges j and k lie on one line, facing the same way."""
    n = len(outline)
    a, b = outline[j], outline[(j + 1) % n]
    c, d = outline[k], outline[(k + 1) % n]
    dx, dy = b[0] - a[0], b[1] - a[1]
    size = math.hypot(dx, dy)
    return all(abs((q[0] - a[0]) * dy - (q[1] - a[1]) * dx) / size < 1e-4 for q in (c, d)) and \
        (d[0] - c[0]) * dx + (d[1] - c[1]) * dy > 0


def _exact_junctions(outline: list, slopes: list[dict]) -> list[dict]:
    """Each point where three or more slopes meet (the end of a hip, valley or ridge at another), moved to where their
    planes truly meet: as far in from each slope's own edge of the outline (they share one pitch, and each rises from its
    edge). Lapin's preview gives the point to a tenth of a millimetre, and each slope would put it at a height of its own
    there, a few hundredths of a millimetre apart: the slopes' faces at it would not meet, and the layers not close. A
    point on a raised slope (a half hip's) or a gablet's face is left as it is."""
    sign = 1.0 if signed_area(outline) >= 0 else -1.0

    def inward(k):  # the unit normal into the roof of outline edge k, and its offset: n · p - off is how far in p lies
        a, b = outline[k], outline[(k + 1) % len(outline)]
        size = math.hypot(b[0] - a[0], b[1] - a[1])
        n = (-sign * (b[1] - a[1]) / size, sign * (b[0] - a[0]) / size)
        return n, n[0] * a[0] + n[1] * a[1]
    meeting, fixed = {}, set()
    for slope in slopes:
        for loop in slope["loops"]:
            for e in loop:
                if e["kind"] != "line":
                    continue
                for p in (tuple(e["a"]), tuple(e["b"])):
                    if slope.get("raised") is not None or e.get("line") == "gablet":
                        fixed.add(p)
                    else:
                        meeting.setdefault(p, set()).add(slope["eave"])
    moved = {}
    for p, eaves in meeting.items():
        if p in fixed or len(eaves) < 3:
            continue
        (n0, o0), *rest = [inward(k) for k in sorted(eaves)]
        rows = [(n[0] - n0[0], n[1] - n0[1], off - o0) for n, off in rest]  # equally far in: (n - n0) · q = off - o0
        a11 = sum(r[0] * r[0] for r in rows)
        a12 = sum(r[0] * r[1] for r in rows)
        a22 = sum(r[1] * r[1] for r in rows)
        b1 = sum(r[0] * r[2] for r in rows)
        b2 = sum(r[1] * r[2] for r in rows)
        det = a11 * a22 - a12 * a12
        if abs(det) < 1e-9:
            continue
        q = ((a22 * b1 - a12 * b2) / det, (a11 * b2 - a12 * b1) / det)
        if math.dist(q, p) < 10 * PREVIEW_ROUNDING:  # Lapin's rounding, not another point
            moved[p] = q
    for slope in slopes:
        for loop in slope["loops"]:
            for e in loop:
                for end in ("a", "b"):
                    if e["kind"] == "line" and tuple(e[end]) in moved:
                        e[end] = list(moved[tuple(e[end])])
    return slopes


def _mark_creases(outline: list, slopes: list[dict], smooth: list | None) -> list[dict]:
    """The lines between the slopes of a curve's chords, and where a curve runs on into a straight edge along its
    tangent, named creases: the roof turns there by a few degrees, smoothly, so they take no hip tiles and no hip.
    smooth[k]: whether the outline's corner k (where edge k starts) is such a corner."""
    if not smooth or not any(smooth):
        return slopes
    n = len(outline)
    sides: dict = {}
    for slope in slopes:
        if slope.get("raised") is not None:
            continue
        for loop in slope["loops"]:
            for e in loop:
                if e["kind"] == "line":
                    sides.setdefault(frozenset((tuple(e["a"]), tuple(e["b"]))), []).append((slope, e))
    for pair in sides.values():
        if len(pair) != 2:
            continue
        (s1, e), (s2, _) = pair
        i, j = s1["eave"], s2["eave"]
        corner = j if (i + 1) % n == j else i if (j + 1) % n == i else None
        if corner is not None and smooth[corner]:
            for _, edge in pair:
                edge["line"] = "crease"
    return slopes


# ---------------------------------------------------------------------------
# 2b'. Curved walls: a roof on a plan with curves
# ---------------------------------------------------------------------------
#
# A curved wall is an arc (Lapin keeps its rise off the chord: its centre and radius follow exactly). The roof lays it
# in chords by Lapin's own rule (no chord more than a millimetre off the arc, none turning more than 15°), each chord
# touching the arc rather than cutting inside it: every chord's slope then lies the same distance from the arc's centre,
# so the slopes of a curve all meet at one point over the centre, exactly, as the facets of a cone. A straight wall
# running on from the curve along its tangent is one more such slope. The lines between them are creases, not hips.

CHORD_TOLERANCE, CHORD_MAX_STEP, CHORD_MIN_STEP = 0.001, math.pi / 12, math.pi / 360  # Lapin.Geometry.Chords


def chord_count(radius: float, sweep: float) -> int:
    """How many chords Lapin lays an arc of this radius and sweep (radians) in."""
    step = CHORD_MAX_STEP if not radius > 2 * CHORD_TOLERANCE else \
        min(max(2 * math.acos(1 - CHORD_TOLERANCE / radius), CHORD_MIN_STEP), CHORD_MAX_STEP)
    return max(1, math.ceil(abs(sweep) / step - 1e-9))


def arc_of(a, b, rise: float) -> dict:
    """An arc from a to b rising `rise` off its chord at the middle, to the left of a → b when positive (Lapin's own
    PathCurve): its centre, radius, the angle of a about the centre, its sweep and its sense (+1 anticlockwise)."""
    c = math.dist(a, b)
    r = (c * c / 4 + rise * rise) / (2 * abs(rise))
    d = ((b[0] - a[0]) / c, (b[1] - a[1]) / c)
    off = rise - math.copysign(r, rise)
    centre = ((a[0] + b[0]) / 2 - d[1] * off, (a[1] + b[1]) / 2 + d[0] * off)
    return {"centre": centre, "radius": r, "start": math.atan2(a[1] - centre[1], a[0] - centre[0]),
            "sweep": 4 * math.atan(2 * abs(rise) / c), "sense": -1 if rise > 0 else 1}


def curved_outline(segments: list[dict]) -> tuple[list, list, list]:
    """A loop of wall lines ({a, b, rise}, in order round the plan) as the roof's outline, anticlockwise, each curve in
    chords that touch it. Returns the corners, each edge's curve (None, or {centre, radius}) and whether each corner is
    smooth (a curve's own, or where it runs on into a straight edge along its tangent)."""
    area = sum(s["a"][0] * s["b"][1] - s["b"][0] * s["a"][1] for s in segments)
    if area < 0:
        segments = [{"a": s["b"], "b": s["a"], "rise": -(s.get("rise") or 0.0)} for s in reversed(segments)]
    pts, curve, smooth = [], [], []
    for s in segments:
        rise = s.get("rise") or 0.0
        pts.append(tuple(s["a"]))
        smooth.append(False)
        if abs(rise) < 1e-6:
            curve.append(None)
            continue
        arc = arc_of(s["a"], s["b"], rise)
        n = chord_count(arc["radius"], arc["sweep"])
        delta = arc["sweep"] / n
        far = arc["radius"] / math.cos(delta / 2)  # a corner between two chords that touch the arc
        tag = {"centre": list(arc["centre"]), "radius": arc["radius"]}
        curve.append(tag)
        for k in range(1, n + 1):
            ang = arc["start"] + arc["sense"] * (k - 0.5) * delta
            pts.append((arc["centre"][0] + far * math.cos(ang), arc["centre"][1] + far * math.sin(ang)))
            curve.append(tag)
            smooth.append(True)
    # A corner on the line through its neighbours goes: a curve's end running on into a straight wall along its tangent
    # (that straight edge and the chord beyond it then meet at a smooth corner), or two curves meeting on one tangent.
    k = 0
    while k < len(pts) and len(pts) > 3:
        p, q, r = pts[k - 1], pts[k], pts[(k + 1) % len(pts)]
        cross = (q[0] - p[0]) * (r[1] - q[1]) - (q[1] - p[1]) * (r[0] - q[0])
        dot = (q[0] - p[0]) * (r[0] - q[0]) + (q[1] - p[1]) * (r[1] - q[1])
        if dot > 0 and abs(cross) < 1e-9 * max(math.dist(p, q) * math.dist(q, r), 1e-12) * 1e3:
            before, after = curve[k - 1], curve[k]
            if before is None and after is not None:  # straight, then a curve's first half chord
                smooth[(k + 1) % len(pts)] = True
            elif before is not None and after is None:  # a curve's last half chord, then straight
                smooth[k - 1] = True
                curve[k - 1] = None
            del pts[k], curve[k], smooth[k]
            k = max(k - 1, 0)
            continue
        k += 1
    return [[float(x), float(y)] for x, y in pts], curve, smooth


def offset_outline(outline: list, dists: list[float]) -> list:
    """An anticlockwise outline with each edge moved out by its own distance, its corners where the moved edges meet."""
    n = len(outline)
    lines = []
    for k in range(n):
        a, b = outline[k], outline[(k + 1) % n]
        size = math.dist(a, b)
        d = ((b[0] - a[0]) / size, (b[1] - a[1]) / size)
        lines.append(((a[0] + d[1] * dists[k], a[1] - d[0] * dists[k]), d))
    pts = []
    for k in range(n):
        (p1, d1), (p2, d2) = lines[k - 1], lines[k]
        den = d1[0] * d2[1] - d1[1] * d2[0]
        if abs(den) < 1e-12:
            pts.append([p2[0], p2[1]])
            continue
        t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / den
        pts.append([p1[0] + d1[0] * t, p1[1] + d1[1] * t])
    return pts


def _keep_side(poly: list, a: float, b: float, c: float) -> list:
    """The part of a convex polygon where a·x + b·y + c >= 0."""
    out = []
    for i in range(len(poly)):
        p, q = poly[i], poly[(i + 1) % len(poly)]
        fp, fq = a * p[0] + b * p[1] + c, a * q[0] + b * q[1] + c
        if fp >= 0:
            out.append(p)
        if (fp >= 0) != (fq >= 0):
            t = fp / (fp - fq)
            out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
    return out


def is_convex(poly: list) -> bool:
    """Whether an anticlockwise outline turns left (or runs straight) at every corner."""
    n = len(poly)
    return all((poly[k][0] - poly[k - 1][0]) * (poly[(k + 1) % n][1] - poly[k][1])
               - (poly[k][1] - poly[k - 1][1]) * (poly[(k + 1) % n][0] - poly[k][0]) >= -1e-9 for k in range(n))


def envelope_lines(eaves: list, kinds: list[str]) -> list[dict]:
    """The ridges and hips of a roof on a convex plan, every eave at one pitch: there the roof is the lowest of the eaves'
    planes everywhere (a gable's edge has none), so each eave's slope is where its plane is the lowest, the part of the
    plan nearer its eave than any other. Returns the lines between slopes, each once."""
    n = len(eaves)
    inward = []  # each edge's distance in from it, as a·x + b·y + c
    for k in range(n):
        a, b = eaves[k], eaves[(k + 1) % n]
        size = math.dist(a, b)
        m = (-(b[1] - a[1]) / size, (b[0] - a[0]) / size)
        inward.append((m[0], m[1], -(m[0] * a[0] + m[1] * a[1])))
    edges = [k for k in range(n) if kinds[k] == "eave"]
    regions = []
    for i in edges:
        poly = [tuple(p) for p in eaves]
        ai, bi, ci = inward[i]
        for j in sorted(edges, key=lambda j: min(abs(j - i), n - abs(j - i))):  # the nearest edges cut most: first
            if j != i:
                aj, bj, cj = inward[j]
                poly = _keep_side(poly, aj - ai, bj - bi, cj - ci)
                if len(poly) < 3:
                    break
        if len(poly) >= 3 and abs(signed_area(poly)) > 1e-10:
            regions.append(poly)

    def on_eaves(p, q) -> bool:
        for k in range(n):
            a, b = eaves[k], eaves[(k + 1) % n]
            size = math.dist(a, b)
            if all(abs((r[0] - a[0]) * (b[1] - a[1]) - (r[1] - a[1]) * (b[0] - a[0])) / size < 1e-7 for r in (p, q)):
                return True
        return False
    lines, seen = [], set()
    for poly in regions:
        for i in range(len(poly)):
            p, q = poly[i], poly[(i + 1) % len(poly)]
            key = frozenset((tuple(round(c, 6) for c in p), tuple(round(c, 6) for c in q)))
            if math.dist(p, q) < 1e-7 or key in seen or on_eaves(p, q):
                continue
            seen.add(key)
            lines.append({"kind": "hip", "a": [p[0], p[1]], "b": [q[0], q[1]]})
    return lines


def _pieces(loop: list) -> list[list]:
    """A boundary loop that passes a point twice (two parts of a slope touching at a point) as separate loops."""
    out, path = [], []
    for edge in loop:
        path.append(edge)
        for j, e in enumerate(path):
            if e[0] == edge[1]:
                out.append(path[j:])
                path = path[:j]
                break
    return [p for p in out if len(p) >= 3]


# ---------------------------------------------------------------------------
# 2c. The ends of a building: gable, hip, half hip or gablet
# ---------------------------------------------------------------------------
#
# An end is an edge of the outline with an eave either side meeting it at right angles, where a ridge stops: at a
# gable, or where the two hips from its corners meet. (The hips at the corners of an L are not ends.) Each end can be:
#   gable    the ridge runs out to the gable
#   hip      the end slopes up from an eave, its hips meeting the ridge
#   half     a half hip: a gable up to a height, a hip slope above it (its eave raised to that height)
#   gablet   a hip up to a height, a small gable above it
# With one pitch everywhere the hips run at 45° on plan, so the whole end follows from the edge and the height.

END_FORMS = {"gable": "Gable", "hip": "Hip", "half": "Half hip", "gablet": "Gablet"}


def topology_outline(st: dict, kinds: list[str]) -> list:
    """The roof's edge as Lapin's own roof draws it (the outline pushed out by the roof's eaves and gable overhangs):
    the points the slopes' boundaries are found from. Their own overhangs move the edges later, layer by layer."""
    n = len(st["outline"])
    lines = []
    for k in range(n):
        o, d, m = edge_frame(st, k)
        h = -(st["eaves_overhang"] if kinds[k] == "eave" else st["gable_overhang"])
        lines.append(((o[0] + m[0] * h, o[1] + m[1] * h), d))
    return [_meet(*lines[k - 1], *lines[k]) for k in range(n)]


def _near(p, q, tol: float = 1e-4) -> bool:
    return abs(p[0] - q[0]) < tol and abs(p[1] - q[1]) < tol


def find_ends(st: dict) -> dict:
    """The roof's ends, from its first slopes (st["base"]): {key: {"edge", "form", "ridge": (line, end), "hips"}}."""
    base = st.get("base") or {}
    kinds, lines = base.get("kinds") or st["kinds"], base.get("lines") or []
    outline = st["outline"]
    n = len(outline)
    poly = topology_outline(st, kinds)
    ends = {}
    for k in range(n):
        if kinds[(k - 1) % n] != "eave" or kinds[(k + 1) % n] != "eave":
            continue
        _, d, m = edge_frame(st, k)
        _, d_prev, _ = edge_frame(st, (k - 1) % n)
        _, d_next, _ = edge_frame(st, (k + 1) % n)
        if not (_near(d_next, m, 1e-3) and _near(d_prev, (-m[0], -m[1]), 1e-3)):
            continue  # not square at both corners, turning in
        o1, o2 = outline[k], outline[(k + 1) % n]
        w = math.dist(o1, o2)
        ridge_end = ((o1[0] + o2[0]) / 2 + m[0] * w / 2, (o1[1] + o2[1]) / 2 + m[1] * w / 2)
        c1, c2 = poly[k], poly[(k + 1) % n]
        found = None
        if kinds[k] != "eave":  # a gable: a ridge stops on it
            for j, line in enumerate(lines):
                if line["kind"] != "ridge":
                    continue
                for end in ("a", "b"):
                    q = line[end]
                    other = line["b" if end == "a" else "a"]
                    on = abs(h_of(edge_frame(st, k), q) - h_of(edge_frame(st, k), c1)) < 1e-4
                    along = abs((other[0] - q[0]) * d[0] + (other[1] - q[1]) * d[1]) < 1e-4 * max(1.0, math.dist(q, other))
                    t = (q[0] - c1[0]) * d[0] + (q[1] - c1[1]) * d[1]  # within this gable, not another on its line (a U's)
                    within = -1e-4 < t < math.dist(c1, c2) + 1e-4
                    if on and along and within:
                        found = {"ridge": (j, end), "hips": []}
        else:  # a hip: two hips from its corners meet where a ridge stops
            hips = [j for j, line in enumerate(lines) if line["kind"] == "hip"
                    and any(_near(line[e1], c) and _near(line[e2], ridge_end) for c in (c1, c2) for e1, e2 in (("a", "b"), ("b", "a")))]
            ridge = next(((j, end) for j, line in enumerate(lines) if line["kind"] == "ridge" for end in ("a", "b")
                          if _near(line[end], ridge_end)), None)
            if len(hips) == 2 and ridge:
                found = {"ridge": ridge, "hips": hips}
        if found:
            ends[f"e{k}"] = dict(found, edge=k, form="gable" if kinds[k] != "eave" else "hip", width=w)
    return ends


def roof_ends(st: dict) -> dict:
    """The roof's ends, also for a gable roof on a rectangle (found on a copy made a roof on any plan)."""
    if is_plan(st):
        return find_ends(st) if st.get("base") else {}
    plan = copy.deepcopy(st)
    to_plan(plan)
    return find_ends(plan)


def end_height_default(st: dict, width: float) -> float:
    """Where a half hip's gable or a gablet's hip stops, above the eaves: two thirds of the way up to the ridge."""
    return round(width / 2 * math.tan(math.radians(st["pitch"])) * 2 / 3, 3)


def apply_ends(st: dict) -> None:
    """The slopes again from the roof's first slopes (st["base"]) and the form chosen for each end (st["ends"])."""
    base = st["base"]
    outline, n = st["outline"], len(st["outline"])
    found = find_ends(st)
    chosen = st.get("ends") or {}
    kinds = list(base["kinds"])
    for key, end in found.items():
        form = (chosen.get(key) or {}).get("form", end["form"])
        kinds[end["edge"]] = "eave" if form in ("hip", "gablet") else "gable"
    poly = topology_outline(st, kinds)
    lines = [dict(line) for line in base["lines"] if line["kind"] in ("ridge", "hip", "valley", "crease")]
    drop, runs, raised, extra = set(), {}, {}, []
    tan = math.tan(math.radians(st["pitch"]))
    for key, end in found.items():
        k = end["edge"]
        own = chosen.get(key) or {}
        form = own.get("form", end["form"])
        o1, o2 = outline[k], outline[(k + 1) % n]
        _, d, m = edge_frame(st, k)
        a = end["width"] / 2
        mid = ((o1[0] + o2[0]) / 2, (o1[1] + o2[1]) / 2)
        ridge_end = (mid[0] + m[0] * a, mid[1] + m[1] * a)
        c1, c2 = poly[k], poly[(k + 1) % n]
        drop.update(end["hips"])
        j, which = end["ridge"]
        height = float(own.get("height") or end_height_default(st, end["width"]))
        if form == "gable":
            h = h_of(edge_frame(st, k), c1)
            new_end = (mid[0] + m[0] * h, mid[1] + m[1] * h)
        elif form == "hip":
            new_end = ridge_end
            extra += [{"kind": "hip", "a": list(c1), "b": list(ridge_end)}, {"kind": "hip", "a": list(c2), "b": list(ridge_end)}]
        elif form == "half":
            depth = min(max(height / tan, 0.05), a - 0.05)
            top = (ridge_end[0] - m[0] * depth, ridge_end[1] - m[1] * depth)
            feet = [_meet(top, (o[0] - ridge_end[0], o[1] - ridge_end[1]), c1, (c2[0] - c1[0], c2[1] - c1[1])) for o in (o1, o2)]
            runs[k] = [(feet[0], "raised"), (feet[1], "verge")]
            raised[k] = depth * tan
            new_end = top
            extra += [{"kind": "hip", "a": list(feet[0]), "b": list(top)}, {"kind": "hip", "a": list(feet[1]), "b": list(top)}]
        else:  # gablet
            depth = min(max(height / tan, 0.05), a - 0.05)
            t1 = (o1[0] + (ridge_end[0] - o1[0]) * depth / a, o1[1] + (ridge_end[1] - o1[1]) * depth / a)
            t2 = (o2[0] + (ridge_end[0] - o2[0]) * depth / a, o2[1] + (ridge_end[1] - o2[1]) * depth / a)
            new_end = (mid[0] + m[0] * depth, mid[1] + m[1] * depth)
            extra += [{"kind": "hip", "a": list(c1), "b": list(t1)}, {"kind": "hip", "a": list(c2), "b": list(t2)},
                      {"kind": "gablet", "end": k, "a": list(t1), "b": list(new_end)},
                      {"kind": "gablet", "end": k, "a": list(new_end), "b": list(t2)}]
        lines[j][which] = list(new_end)
    lines = [line for j, line in enumerate(lines) if j not in drop] + extra
    st["kinds"] = kinds
    st["lines"] = lines
    st["slopes"] = slopes_from_lines(outline, kinds, poly, lines, runs, raised, st.get("smooth"))


def to_plan(st: dict) -> None:
    """A gable roof on a rectangle made a roof on any plan (its walls and plates keyed by edge), so its ends and its
    edges' overhangs can be set one by one."""
    if is_plan(st):
        return
    frame = frame_of(st)
    e = frame["first_eave"]
    kinds = list(st["kinds"])
    poly = topology_outline(st, kinds)
    ga, gb = (e + 3) % 4, (e + 1) % 4
    mid_a = [(poly[ga][j] + poly[(ga + 1) % 4][j]) / 2 for j in (0, 1)]
    mid_b = [(poly[gb][j] + poly[(gb + 1) % 4][j]) / 2 for j in (0, 1)]
    keys = {"eave_a": e, "gable_b": (e + 1) % 4, "eave_b": (e + 2) % 4, "gable_a": (e + 3) % 4}
    st["walls"] = {f"e{keys[key]}": wall for key, wall in (st.get("walls") or {}).items()}
    st["made"] = {f"e{keys[key]}": made for key, made in (st.get("made") or {}).items() if key in keys}
    st["base"] = {"kinds": kinds, "lines": [{"kind": "ridge", "a": mid_a, "b": mid_b}]}
    apply_ends(st)


# ---------------------------------------------------------------------------
# 3. Lapin: reading the model, building the roof
# ---------------------------------------------------------------------------

def plain(value):
    """A lapinbim value as ordinary Python lists and dicts."""
    return json.loads(json.dumps(value, default=lambda o: getattr(o, "__dict__", str(o))))


def snapshot() -> dict:
    return plain(lapin.snapshot())


def is_concept_roof(attrs: dict) -> bool:
    return attrs.get("owner") == OWNER


def stored_settings(attrs: dict) -> dict | None:
    for p in attrs.get("params") or []:
        if p.get("name") == "Settings" and p.get("pset") == PSET:
            return json.loads(p["value"])
    return None


def roof_types(snap: dict) -> list[dict]:
    """The project's roof types that carry layers: [{id, name, layers}]."""
    out = []
    for node in snap["nodes"]:
        if node["type"] == "IfcRoofType":
            layers = ((node.get("props") or {}).get("buildUp") or {}).get("layers") or []
            if layers:
                out.append({"id": node["id"], "name": node["name"], "layers": clean_layers(layers)})
    return out


def clean_layers(layers: list[dict]) -> list[dict]:
    return [{"name": layer.get("name") or layer.get("material") or f"Layer {k + 1}", "material": layer.get("material") or "",
             "thickness": float(layer["thickness"]), "role": layer.get("role") or ""} for k, layer in enumerate(layers)]


def material_colors(snap: dict) -> dict[str, str]:
    return {n["name"]: (n.get("props") or {}).get("color") or "" for n in snap["nodes"] if n["type"] == "IfcMaterial"}


def layer_color(layer: dict, colors: dict[str, str]) -> str:
    return colors.get(layer.get("material", "")) or ROLE_COLORS.get(layer.get("role", "")) or "#b8b8b8"


def wall_skins(wall_id: str, snap: dict) -> dict | None:
    """A wall's line and its skins across it. Each skin lies between two distances to the left of the wall's line."""
    attrs = plain(lapin.model[wall_id].attrs)
    if "start" not in attrs or "end" not in attrs:
        return None
    usage_id = next((r["relating"] for r in snap["relations"] if r["class"] == "IfcRelAssociatesMaterial" and wall_id in r["related"]), None)
    nodes = {n["id"]: n for n in snap["nodes"]}
    usage = nodes.get(usage_id)
    skins = []
    if usage and usage["type"] == "IfcMaterialLayerSetUsage":
        skins = layer_skins(usage["props"], nodes[usage["props"]["forLayerSet"]]["props"]["layers"], nodes)
    else:  # a wall with no layers (one material, or none: an imported wall): the whole of it, as one layer, from its shape
        across = whole_wall(wall_id, attrs)
        if not across:
            return None
        material = (usage or {}).get("name") if usage and usage["type"] == "IfcMaterial" else None
        skins = [{"name": material or "Wall", "from": across[0], "to": across[1], "core": True, "color": "#b8b8b8"}]
    return {"id": wall_id, "start": attrs["start"], "end": attrs["end"], "arc": float(attrs.get("arc") or 0.0), "skins": skins,
            "structural": wall_structural(wall_id)}


def layer_skins(usage: dict, layers: list[dict], nodes: dict) -> list[dict]:
    """A layered wall's skins, first layer to last, each between two distances to the left of the wall's line. The
    layers run from the reference line's offset towards the left (POSITIVE), or towards the right for a wall flipped
    in Lapin (NEGATIVE: the same layers mirrored, its first layer then on its left face)."""
    sense = -1.0 if usage.get("directionSense") == "NEGATIVE" else 1.0
    at = float(usage.get("offsetFromReferenceLine") or 0.0)
    skins = []
    for layer in layers:
        name = nodes.get(layer["material"], {}).get("name") or str(layer["material"])
        color = (nodes.get(layer["material"], {}).get("props") or {}).get("color") or "#b8b8b8"
        end = at + sense * layer["thickness"]
        skins.append({"name": name, "from": min(at, end), "to": max(at, end), "core": bool(layer.get("core")), "color": color})
        at = end
    return skins


def whole_wall(wall_id: str, attrs: dict) -> tuple[float, float] | None:
    """How far a wall reaches either side of its line (to its left, as its layers are listed), from its shape."""
    (ax, ay), (bx, by) = attrs["start"], attrs["end"]
    size = math.hypot(bx - ax, by - ay)
    if size < 1e-6:
        return None
    left = (-(by - ay) / size, (bx - ax) / size)
    try:
        offs = [(p[0] - ax) * left[0] + (p[1] - ay) * left[1] for t in so.triangles_of([wall_id]) for p in t]
    except Exception:  # noqa: BLE001 (not drawn, or no Solid Operations)
        return None
    return (min(offs), max(offs)) if offs and max(offs) - min(offs) > 0.01 else None


def wall_structural(wall_id: str) -> bool:
    """Whether Lapin takes a wall as load-bearing, as its Properties show it: its own Structural tick, else its type's,
    else Lapin's rule (a wall bears load unless it is a partition). True when this Lapin cannot say."""
    try:
        rows = plain(lapin.query("element.structural", {"ids": [wall_id]}))
        return bool(rows[0].get("effective", True)) if rows else True
    except Exception:  # noqa: BLE001 (a Lapin before the Structural tick)
        return True


def walls_under(st: dict, wall_ids: list[str], snap: dict) -> dict:
    """The wall under each edge of the roof, with its skins measured in from the roof's outline (h, metres)."""
    if is_plan(st):
        walls = [w for w in (wall_skins(w, snap) for w in wall_ids) if w]
        found = {}
        outline = st["outline"]
        for k in range(len(outline)):
            start, along, inward = edge_frame(st, k)
            size = math.dist(outline[k], outline[(k + 1) % len(outline)])
            entry = wall_along(walls, start, along, size, inward)
            if entry:
                found[f"e{k}"] = entry
        return found
    frame = frame_of(st)
    (ox, oy), (ux, uy), (vx, vy), length, span = frame["origin"], frame["u"], frame["v"], frame["length"], frame["span"]
    edges = {  # the edge's start, the direction along it, how long it is, and the direction into the roof
        "eave_a": ((ox, oy), (ux, uy), length, (vx, vy)),
        "eave_b": ((ox + span * vx, oy + span * vy), (ux, uy), length, (-vx, -vy)),
        "gable_a": ((ox, oy), (vx, vy), span, (ux, uy)),
        "gable_b": ((ox + length * ux, oy + length * uy), (vx, vy), span, (-ux, -uy)),
    }
    walls = [w for w in (wall_skins(w, snap) for w in wall_ids) if w]
    return {key: entry for key, (start, along, size, inward) in edges.items() if (entry := wall_along(walls, start, along, size, inward))}


def wall_along(walls: list[dict], start, along, size: float, inward) -> dict | None:
    """The wall under one edge of the roof (parallel to it, near it, along at least half of it), its skins measured in
    from the edge; None when there is none."""
    best = None
    for wall in walls:
        (ax, ay), (bx, by) = wall["start"], wall["end"]
        wx, wy = bx - ax, by - ay
        wl = math.hypot(wx, wy)
        if wl < 0.1:
            continue
        if abs(wall.get("arc") or 0.0) > 1e-6:
            found = _curved_wall_along(wall, start, along, size, inward)
            if found is None:
                continue
            h_line, left = found
        else:
            if abs((wx * along[1] - wy * along[0]) / wl) > 0.02:  # not parallel to the edge
                continue
            h_line = (ax - start[0]) * inward[0] + (ay - start[1]) * inward[1]  # the wall's line, in from the edge
            if abs(h_line) > 0.6:
                continue
            t0 = ((ax - start[0]) * along[0] + (ay - start[1]) * along[1])
            t1 = ((bx - start[0]) * along[0] + (by - start[1]) * along[1])
            overlap = min(max(t0, t1), size) - max(min(t0, t1), 0.0)
            if overlap < 0.5 * size:
                continue
            left = (-wy / wl, wx / wl)  # the wall's skins are listed across it towards the left of its line
        sign = left[0] * inward[0] + left[1] * inward[1]
        skins = []
        for skin in wall["skins"]:
            h0, h1 = h_line + sign * skin["from"], h_line + sign * skin["to"]
            skins.append({"name": skin["name"], "h0": round(min(h0, h1), 4), "h1": round(max(h0, h1), 4), "core": skin["core"], "color": skin["color"]})
        entry = {"id": wall["id"], "skins": skins, "line": round(h_line, 4),
                 "outer": min(s["h0"] for s in skins), "inner": max(s["h1"] for s in skins), "structural": wall.get("structural", True)}
        if len(skins) > 1 and skins[0]["h0"] > skins[-1]["h0"]:
            entry["mirrored"] = True  # its first layer (Lapin's exterior face) faces into the building
        if best is None or abs(h_line) < best[0]:
            best = (abs(h_line), entry)
    return best[1] if best else None


def _curved_wall_along(wall: dict, start, along, size: float, inward) -> tuple | None:
    """A curved wall under one edge of the roof (a chord touching its arc, or near it): how far in from the edge its line
    lies at the edge's middle, and the direction to its left there; None when the edge is not along this wall."""
    arc = arc_of(wall["start"], wall["end"], wall["arc"])
    c, r = arc["centre"], arc["radius"]
    mid = (start[0] + along[0] * size / 2, start[1] + along[1] * size / 2)
    reach = math.dist(mid, c)
    if reach < 1e-9 or abs(reach - r) > 0.6 or abs(along[0] * (mid[0] - c[0]) + along[1] * (mid[1] - c[1])) > 0.02 * reach:
        return None  # too far from the arc, or not along it (an edge along the arc runs square to its radius)
    turned = arc["sense"] * (math.atan2(mid[1] - c[1], mid[0] - c[0]) - arc["start"])
    turned -= 2 * math.pi * math.floor(turned / (2 * math.pi))
    if turned > arc["sweep"] + 1e-6 and turned < 2 * math.pi - 1e-6:
        return None  # beside the arc, not over it
    s = (c[0] - start[0]) * inward[0] + (c[1] - start[1]) * inward[1]  # the centre, in from the edge
    h_line = s - r if s > 0 else r + s
    out = ((mid[0] - c[0]) / reach, (mid[1] - c[1]) / reach)
    return h_line, (-arc["sense"] * out[0], -arc["sense"] * out[1])


def plan_from_walls(wall_ids: list[str]) -> list[dict]:
    """The walls' lines as one loop round the plan, in order: each {id, a, b, rise} (a curved wall's rise off its chord,
    as Lapin keeps it: its centre and radius follow exactly). Walls that are not part of the loop are left out."""
    segs = []
    for w in wall_ids:
        attrs = plain(lapin.model[w].attrs)
        if "start" in attrs and "end" in attrs and math.dist(attrs["start"], attrs["end"]) > 1e-6:
            segs.append({"id": w, "a": list(attrs["start"]), "b": list(attrs["end"]), "rise": float(attrs.get("arc") or 0.0)})
    if len(segs) < 2:
        raise ConceptRoofError("Select the walls round the building (at least two, one of them curved, or three).")
    for first in range(len(segs)):  # from each wall in turn, until a loop closes
        rest = segs[:first] + segs[first + 1:]
        loop = [segs[first]]
        while rest:
            end = loop[-1]["b"]
            j = next((i for i, s in enumerate(rest) if min(math.dist(s["a"], end), math.dist(s["b"], end)) < 0.005), None)
            if j is None or math.dist(loop[0]["a"], end) < 0.005:
                break
            s = rest.pop(j)
            if math.dist(s["a"], end) >= 0.005:
                s = {"id": s["id"], "a": s["b"], "b": s["a"], "rise": -s["rise"]}
            loop.append(s)
        if len(loop) >= 2 and math.dist(loop[0]["a"], loop[-1]["b"]) < 0.005:
            return loop
    raise ConceptRoofError("The walls selected do not close round the building: select every wall of its outline.")


def walls_settings(wall_ids: list[str], pitch: float = 35.0, eaves_overhang: float = 0.3, gable_overhang: float = 0.2,
                   layers: list | None = None) -> dict:
    """The settings of a new Concept Roof over the walls selected, read from the walls themselves (a curved wall's arc
    from its own centre and radius), with no roof sketch."""
    snap = snapshot()
    loop = plan_from_walls(wall_ids)
    outline, curves, smooth = curved_outline(loop)
    storey_id = lapin.model[loop[0]["id"]].storey
    storey = next(n for n in snap["nodes"] if n["id"] == storey_id)
    props = storey.get("props") or {}
    base_z = float(props.get("elevation") or 0) + float(props.get("height") or 0)
    n = len(outline)
    st = new_settings(outline, ["eave"] * n, base_z, storey_id, pitch=pitch, eaves_overhang=eaves_overhang,
                      gable_overhang=gable_overhang, layers=layers)
    if any(curves):
        st["curves"], st["smooth"] = curves, smooth
    st["from_walls"] = True  # no roof was drawn: the wizard says so
    plan_slopes(st)
    find_walls(st, [s["id"] for s in loop], snap)
    return st


class _Preview(Exception):
    """Ends the step a preview roof was made in, undoing it."""


def outline_preview(outline: list, st: dict) -> dict:
    """Lapin's roof preview over an outline with no roof of its own (a plan read from its walls): a hip roof over it at
    the settings' pitch and overhangs, every edge an eave, made, read and undone in one step that leaves nothing behind
    (in the Script panel's own step, deleted too). Its eaves' outline and lines, as sketch_settings reads a sketch's."""
    got: dict = {}
    try:
        with lapin.step("Concept Roof preview"):
            made = plain(lapin.architecture.add_roof(points=[[float(x), float(y)] for x, y in outline], storey_id=st["storey"]))
            rid = made["id"] if isinstance(made, dict) else made
            got.update(plain(lapin.query("architecture.roofPreview", {"id": rid, "attrs": {
                "pitch": st["pitch"], "overhang": st["eaves_overhang"], "gableOverhang": st["gable_overhang"]}})) or {})
            lapin.element.delete(ids=[rid])
            raise _Preview
    except _Preview:
        pass
    if got.get("problem"):
        raise ConceptRoofError(f"Lapin's roof gives no slopes for this plan: {got['problem']}")
    return got


# LAPIN-WORKAROUND L-21: Lapin's roof preview leaves out a wing's ridge where the wing ends in a half round as wide as
# itself. Once it does not, plan_slopes can send the outline with its curves' chords as it is: drop _coarse_curves and
# _cone_lines. Every chord of a curve touches the arc, so the slopes of a curve (and of the straight eaves running on
# from it along its tangent) all meet in one point over its centre, whatever polygon touching the arc it is laid in:
# Lapin is given a few such sides for each curve (a half square for a half round), and the lines it draws inside the
# curve's wedge are swapped for the creases from each chord's corner to that point.
CONE_STEP = math.pi / 2  # the widest turn one side of a curve's coarse polygon takes


def _curve_runs(curves: list, n: int) -> list[list[int]]:
    """The outline's edges on one curve, in runs of neighbours in order round the plan (a run may wrap past edge 0)."""
    def key(k):
        c = curves[k] if k < len(curves) else None
        return None if not c else (round(c["centre"][0], 6), round(c["centre"][1], 6), round(c["radius"], 6))
    keys = [key(k) for k in range(n)]
    if all(keys[k] is not None and keys[k] == keys[0] for k in range(n)):
        return [list(range(n))]
    start = next((k for k in range(n) if keys[k] is None or keys[k - 1] != keys[k]), 0)
    runs: list[list[int]] = []
    for step in range(n):
        k = (start + step) % n
        if keys[k] is None:
            continue
        if runs and runs[-1][-1] == (k - 1) % n and keys[runs[-1][-1]] == keys[k]:
            runs[-1].append(k)
        else:
            runs.append([k])
    return runs


def _coarse_curves(outline: list, kinds: list[str], curves: list | None, smooth: list | None) -> tuple[list, list] | None:
    """The outline with each curve a cone can roof whole laid in a few sides touching it, and each such curve's cone:
    {centre, radius, start, sweep, corners}, corners being the outline's corners on it (its chords' ends). A curve
    qualifies when it is an eave, bulges out, turns no more than half round, and runs on at both ends into a straight
    eave along its tangent. None when none does."""
    n = len(outline)
    if not curves or not smooth or signed_area(outline) <= 0:
        return None
    cones = []
    for run in _curve_runs(curves, n):
        first, last = run[0], run[-1]
        before, after = (first - 1) % n, (last + 1) % n
        if len(run) >= n - 1 or curves[before] or (after < len(curves) and curves[after]):
            continue
        if any(kinds[k] != "eave" for k in run + [before, after]) or not (smooth[first] and smooth[after]):
            continue
        c, r = curves[first]["centre"], curves[first]["radius"]
        corners = [(first + i) % n for i in range(len(run) + 1)]
        bulges = all((outline[(k + 1) % n][0] - outline[k][0]) * (c[1] - outline[k][1])
                     - (outline[(k + 1) % n][1] - outline[k][1]) * (c[0] - outline[k][0]) > 0 for k in run)
        far = math.dist(outline[first], c)
        if not bulges or far <= r:
            continue
        delta = 2 * math.acos(min(1.0, r / far))  # each chord's turn: its corners lie r / cos(delta / 2) out
        sweep = len(corners) * delta
        if sweep > math.pi + 1e-6:
            continue
        start = math.atan2(outline[first][1] - c[1], outline[first][0] - c[0]) - delta / 2
        cones.append({"centre": [c[0], c[1]], "radius": r, "start": start, "sweep": sweep, "corners": corners})
    if not cones:
        return None
    by_first = {cone["corners"][0]: cone for cone in cones}
    skip = {k for cone in cones for k in cone["corners"]}
    rough = []
    for k in range(n):
        cone = by_first.get(k)
        if cone:
            m = max(1, math.ceil(cone["sweep"] / CONE_STEP - 1e-9))
            step = cone["sweep"] / m
            far = cone["radius"] / math.cos(step / 2)
            c = cone["centre"]
            rough += [[c[0] + far * math.cos(cone["start"] + (j + 0.5) * step),
                       c[1] + far * math.sin(cone["start"] + (j + 0.5) * step)] for j in range(m)]
        elif k not in skip:
            rough.append(list(outline[k]))
    return rough, cones


def _cone_lines(lines: list[dict], cones: list[dict], eaves: list, overhang: float) -> list[dict] | None:
    """Lapin's lines over the coarse outline, with the lines inside each curve's wedge swapped for the creases from the
    curve's eave corners (on the fine outline's eaves) to the point over its centre. None when Lapin's lines there do
    not all run from that point out to the eaves: the curve's slopes would not meet in it whole."""
    tol = 20 * PREVIEW_ROUNDING
    out = [dict(x) for x in lines]
    for cone in cones:
        c = cone["centre"]
        u0 = (math.cos(cone["start"]), math.sin(cone["start"]))
        u1 = (math.cos(cone["start"] + cone["sweep"]), math.sin(cone["start"] + cone["sweep"]))
        reach = cone["radius"] + overhang - tol

        def sides(p):  # how far p lies inside each of the wedge's two edges
            d = (p[0] - c[0], p[1] - c[1])
            return u0[0] * d[1] - u0[1] * d[0], d[0] * u1[1] - d[1] * u1[0]

        def fits(p):  # an end Lapin may give inside the wedge: the point over the centre, or out at the eaves
            return math.dist(p, c) < tol or math.dist(p, c) >= reach
        kept = []
        for line in out:
            a, b = line["a"], line["b"]
            lo, hi = 0.0, 1.0
            for fa, fb in zip(sides(a), sides(b)):  # the part of a → b with f > 0 on both edges
                if fa <= 1e-6 and fb <= 1e-6:
                    lo, hi = 1.0, 0.0
                    break
                if fa <= 1e-6 or fb <= 1e-6:
                    t = fa / (fa - fb)
                    lo, hi = (max(lo, t), hi) if fa <= 1e-6 else (lo, min(hi, t))
            if hi - lo <= 1e-9:
                kept.append(line)
                continue
            at = lambda t: [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]  # noqa: E731
            if not (fits(at(lo)) and fits(at(hi))):
                return None
            for t0, t1 in ((0.0, lo), (hi, 1.0)):
                if t1 - t0 > 1e-9:
                    kept.append({"kind": line["kind"], "a": at(t0), "b": at(t1)})
        for line in kept:  # the lines meeting the creases there meet them exactly
            for end in ("a", "b"):
                if math.dist(line[end], c) < tol:
                    line[end] = list(c)
        out = kept + [{"kind": "hip", "a": list(eaves[k]), "b": list(c)} for k in cone["corners"]]
    return out


def plan_slopes(st: dict) -> None:
    """The slopes of a roof on a plan read from its walls: worked out here on a convex plan (curved or not), from Lapin's
    roof otherwise."""
    outline, kinds, smooth = st["outline"], st["kinds"], st.get("smooth")
    eaves = offset_outline(outline, [st["eaves_overhang"] if k == "eave" else st["gable_overhang"] for k in kinds])
    if is_convex(outline):
        lines = envelope_lines(eaves, kinds)
    else:  # inside corners: Lapin's own roof over the outline (its curves' chords) gives the ridges, hips and valleys
        lines = None
        coarse = _coarse_curves(outline, kinds, st.get("curves"), smooth)  # LAPIN-WORKAROUND L-21
        if coarse:
            rough, cones = coarse
            fine = offset_outline(outline, [st["eaves_overhang"]] * len(outline))  # as Lapin's preview lays its eaves
            raw = _cone_lines(outline_preview(rough, st).get("lines") or [], cones, fine, st["eaves_overhang"])
            if raw is not None:
                eaves = fine
                lines = roof_lines(outline, kinds, eaves, raw)
        if lines is None:
            preview = outline_preview(outline, st)
            eaves = preview.get("eaves") or eaves
            lines = roof_lines(outline, kinds, eaves, preview.get("lines") or [])
    st["slopes"] = slopes_from_lines(outline, kinds, eaves, lines, smooth=smooth)
    named = {}
    for slope in st["slopes"]:
        for loop in slope["loops"]:
            for e in loop:
                if e["kind"] == "line":
                    named[frozenset((tuple(e["a"]), tuple(e["b"])))] = (e["a"], e["b"], e["line"])
    st["lines"] = [{"kind": kind, "a": list(a), "b": list(b)} for a, b, kind in named.values()]
    st["base"] = {"kinds": list(kinds), "lines": [dict(x) for x in st["lines"]]}
    if not st["slopes"]:
        raise ConceptRoofError("No slopes could be worked out for this plan.")


def sketch_settings(sketch_id: str, wall_ids: list[str] | None = None) -> dict:
    """The settings a Lapin roof (the sketch) gives a new Concept Roof."""
    snap = snapshot()
    roof = lapin.model[sketch_id]
    attrs = plain(roof.attrs)
    preview = plain(lapin.query("architecture.roofPreview", {"id": sketch_id}))
    if len(attrs.get("contour") or []) < 3:
        raise ConceptRoofError("Draw the roof's outline with Lapin's Roof tool first.")
    storey = next(n for n in snap["nodes"] if n["id"] == roof.storey)
    props = storey.get("props") or {}
    base_z = float(props.get("elevation") or 0) + float(props.get("height") or 0) + float(attrs.get("eaveOffset") or 0)
    kinds = list(preview.get("kinds") or [])
    if len(kinds) == 4 and kinds.count("eave") == 4:  # a hip sketch: start from the longer pair as the eaves
        outline = attrs["contour"]
        side = [math.hypot(outline[(k + 1) % 4][0] - outline[k][0], outline[(k + 1) % 4][1] - outline[k][1]) for k in range(4)]
        kinds = ["eave", "gable", "eave", "gable"] if side[0] >= side[1] else ["gable", "eave", "gable", "eave"]
    st = new_settings(attrs["contour"], kinds, base_z, roof.storey, pitch=attrs.get("pitch", 35.0),
                      eaves_overhang=attrs.get("overhang", 0.3), gable_overhang=attrs.get("gableOverhang", 0.2),
                      layers=clean_layers(attrs["layers"]) if attrs.get("layers") else None)
    st["sketch"] = sketch_id
    try:
        frame_of(st)  # a gable roof on a rectangle
    except ConceptRoofError:  # any other plan: cut into slopes along Lapin's ridges, hips and valleys
        st["kinds"] = list(preview.get("kinds") or st["kinds"])  # its own edges' kinds (a hipped trapezoid's eaves all
        # round), which its lines are drawn for: a four-eave sketch is taken as gables and eaves only on a rectangle
        st["lines"] = roof_lines(st["outline"], st["kinds"], preview.get("eaves") or [], preview.get("lines") or [])
        st["slopes"] = slopes_from_lines(st["outline"], st["kinds"], preview.get("eaves") or [], st["lines"])
        st["base"] = {"kinds": list(st["kinds"]), "lines": [dict(x) for x in st["lines"]]}  # as Lapin's roof gave them
        if not st["slopes"]:
            raise ConceptRoofError("Lapin's roof gave no slopes for this outline.")
    type_id = next((r["relating"] for r in snap["relations"] if r["class"] == "IfcRelDefinesByType" and sketch_id in r["related"]), None)
    if type_id and any(t["id"] == type_id for t in roof_types(snap)):
        st["roof_type"] = type_id
        st["layers"] = next(t["layers"] for t in roof_types(snap) if t["id"] == type_id)
        fit_layers(st)
    find_walls(st, wall_ids, snap)
    return st


def find_walls(st: dict, wall_ids: list[str] | None, snap: dict | None = None) -> None:
    """Note the wall under each edge: the ones the user selected, else every wall of the roof's storey."""
    snap = snap or snapshot()
    if not wall_ids:
        contained = next((r["related"] for r in snap["relations"]
                          if r["class"] == "IfcRelContainedInSpatialStructure" and r["relating"] == st["storey"]), [])
        kinds = {n["id"]: n["type"] for n in snap["nodes"]}
        wall_ids = [i for i in contained if kinds.get(i) == "IfcWall"]
    try:
        st["walls"] = walls_under(st, wall_ids, snap)
    except ConceptRoofError:
        st["walls"] = {}


STRAIGHT = 1e-5  # a corner nearer than this (metres) to the line through its neighbours is on that line


# LAPIN-WORKAROUND L-03: once Lapin's triangulation takes a corner a hair inside a straight edge, send faces as they are.
def for_lapin(faces: list[dict]) -> list[dict]:
    """The faces as Lapin closes them: a face that is not plainly convex, or has corners on a straight run of its edge,
    sent as triangles that put no corner on a straight edge. Lapin triangulates a face itself, and a corner a hair inside
    a straight run (where the micrometre rounding puts it at some pitches) turns its face inside out there: its solid
    does not close. A convex face with no such corner goes as it is."""
    out = []
    for face in faces:
        pts = face["outer"]
        if len(pts) <= 3 or (_convex(pts) and not _straight_corners(pts)):
            out.append(face)
        else:
            out += [{"outer": t} for t in _triangles(pts)]
    return out


def _flat2(pts: list) -> tuple[list, float]:
    """The polygon on the plane it lies in, as (u, v), and its orientation there (+1 anticlockwise)."""
    plane = _plane_of(pts)
    n = plane[0] if plane else (0.0, 0.0, 1.0)
    drop = max(range(3), key=lambda c: abs(n[c]))
    keep = [c for c in range(3) if c != drop]
    flat = [(p[keep[0]], p[keep[1]]) for p in pts]
    return flat, (1.0 if signed_area(flat) >= 0 else -1.0)


def _off_line(a, b, c) -> float:
    """How far b lies from the line through a and c (in space)."""
    ac = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    ab = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    cross = (ac[1] * ab[2] - ac[2] * ab[1], ac[2] * ab[0] - ac[0] * ab[2], ac[0] * ab[1] - ac[1] * ab[0])
    size = math.sqrt(ac[0] ** 2 + ac[1] ** 2 + ac[2] ** 2)
    return math.sqrt(cross[0] ** 2 + cross[1] ** 2 + cross[2] ** 2) / size if size > 0 else 0.0


def _straight_corners(pts: list) -> bool:
    return any(_off_line(pts[k - 1], pts[k], pts[(k + 1) % len(pts)]) < STRAIGHT for k in range(len(pts)))


def _convex(pts: list) -> bool:
    flat, sense = _flat2(pts)
    n = len(flat)
    for k in range(n):
        (ax, ay), (bx, by), (cx, cy) = flat[k - 1], flat[k], flat[(k + 1) % n]
        if ((bx - ax) * (cy - by) - (by - ay) * (cx - bx)) * sense <= 0:
            return False
    return True


def _triangles(pts: list) -> list[list[tuple]]:
    """A flat polygon in triangles, none with a corner on a straight run of an edge: the polygon's real corners cut into
    ears, and each ear holding corners on a straight run fanned from a point inside it."""
    n = len(pts)
    flat, sense = _flat2(pts)
    corner = [k for k in range(n) if _off_line(pts[k - 1], pts[k], pts[(k + 1) % n]) >= STRAIGHT]
    if len(corner) < 3:
        return [list(pts)]

    def cross(a, b, c):
        return ((flat[b][0] - flat[a][0]) * (flat[c][1] - flat[a][1]) - (flat[b][1] - flat[a][1]) * (flat[c][0] - flat[a][0])) * sense

    def inside(p, a, b, c):
        return cross(a, b, p) > 0 and cross(b, c, p) > 0 and cross(c, a, p) > 0
    ring, ears = list(corner), []
    guard = 0
    def fat(a, b, c):  # how far from flat an ear is: the sine of its narrowest corner
        sides = [math.dist(flat[x], flat[y]) for x, y in ((a, b), (b, c), (c, a))]
        return cross(a, b, c) / max(max(sides) ** 2, 1e-30)
    while len(ring) > 3 and guard < 10 * n:
        guard += 1
        best = None  # the fattest ear: a flat one (three corners in a line) is no triangle
        for j in range(len(ring)):
            a, b, c = ring[j - 1], ring[j], ring[(j + 1) % len(ring)]
            f = fat(a, b, c)
            if f <= 1e-9 or (best and f <= best[0]):
                continue  # not convex there, flat, or no fatter than the best so far
            if any(inside(q, a, b, c) for q in ring if q not in (a, b, c)):
                continue
            best = (f, j)
        if best is None:
            return [list(pts)]  # could not cut it: leave the face as it was
        j = best[1]
        ears.append((ring[j - 1], ring[j], ring[(j + 1) % len(ring)]))
        ring.pop(j)
    ears.append(tuple(ring))

    def run(i, j):  # the polygon's corners from i to j along its outline, both ends included
        out, k = [i], i
        while k != j:
            k = (k + 1) % n
            out.append(k)
        return out
    edges_of_polygon = {(corner[k], corner[(k + 1) % len(corner)]) for k in range(len(corner))}
    out = []
    for a, b, c in ears:
        loop = []
        for i, j in ((a, b), (b, c), (c, a)):
            loop += run(i, j)[:-1] if (i, j) in edges_of_polygon else [i]
        if len(loop) == 3:
            out.append([pts[k] for k in loop])
            continue
        mid = tuple(round(sum(pts[k][c_] for k in (a, b, c)) / 3, 6) for c_ in range(3))
        out += [[mid, pts[loop[k]], pts[loop[(k + 1) % len(loop)]]] for k in range(len(loop))]
    return out


# -- ridge and hip tiles ------------------------------------------------------------------------------------------------

def _unit(v):
    size = math.sqrt(sum(c * c for c in v))
    return tuple(c / size for c in v) if size > 0 else tuple(v)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _top_plane(st: dict, slope: dict):
    """A slope's top surface (the top layer's top) as (z at a plan point, its upward unit normal)."""
    tan = math.tan(math.radians(st["pitch"]))
    top = sum(stack(st)[-1])
    frame = edge_frame(st, slope["eave"])
    z0 = st["base_z"] + (slope.get("raised") or 0.0)
    m = frame[2]

    def z(p):
        return z0 + h_of(frame, p) * tan + top
    return z, _unit((-tan * m[0], -tan * m[1], 1.0))


def _top_regions(st: dict, slope: dict) -> list:
    """A slope's top surface on plan: out to where the top layer's top ends at the eave, its verges at the top layer's."""
    i = len(st["layers"]) - 1
    key = f"e{slope['eave']}"
    end = eave_end(st, i, (st.get("walls") or {}).get(key), key)
    return slope_regions(st, slope, i, end[-1][0])


def ridge_runs(st: dict) -> list[dict]:
    """Every ridge and hip as a run of tiles: {kind, a, b (plan, the run's two ends), slopes (the two it lies between),
    foot (a hip's end at the eaves, or None)}, a ridge from verge to verge (over a gablet's verge), a hip from the eaves
    to the top."""
    plan = as_plan(st)
    lines: dict = {}
    for slope in plan["slopes"]:
        for loop in slope["loops"]:
            for e in loop:
                if e["kind"] == "line" and e.get("line") in ("ridge", "hip"):
                    key = frozenset((tuple(round(c, 6) for c in e["a"]), tuple(round(c, 6) for c in e["b"])))
                    lines.setdefault(key, {"kind": e["line"], "a": tuple(e["a"]), "b": tuple(e["b"]), "slopes": []})["slopes"].append(slope)
    shift = gablet_shift(plan, len(plan["layers"]) - 1, False)
    meeting: dict = {}  # the lines (of any kind) that end at each point
    for slope in plan["slopes"]:
        for loop in slope["loops"]:
            for e in loop:
                if e["kind"] == "line":
                    key = frozenset((tuple(round(c, 6) for c in e["a"]), tuple(round(c, 6) for c in e["b"])))
                    for p in (e["a"], e["b"]):
                        meeting.setdefault(tuple(round(c, 6) for c in p), set()).add(key)

    def met(p):
        return len(meeting.get(tuple(round(c, 6) for c in p), ())) > 1
    runs = []
    for line in lines.values():
        if len(line["slopes"]) != 2:
            continue
        a, b = line["a"], line["b"]
        d = _unit((b[0] - a[0], b[1] - a[1]))
        span = None
        for slope in line["slopes"]:  # the line's stretch on each slope's top, the two taken together
            ts = []
            for region in _top_regions(plan, slope):
                for k in range(len(region)):
                    p, q = region[k], region[(k + 1) % len(region)]
                    off = [abs((x[0] - a[0]) * d[1] - (x[1] - a[1]) * d[0]) for x in (p, q)]
                    if max(off) < 1e-6 and math.dist(p, q) > 1e-6:
                        ts += [(x[0] - a[0]) * d[0] + (x[1] - a[1]) * d[1] for x in (p, q)]
            if not ts:
                span = None
                break
            span = (min(ts), max(ts)) if span is None else (max(span[0], min(ts)), min(span[1], max(ts)))
        if span:  # not past an end where other lines meet: a line Lapin splits (where a T's stem meets it) is two runs
            span = (max(span[0], 0.0) if met(a) else span[0], min(span[1], math.dist(a, b)) if met(b) else span[1])
        if not span or span[1] - span[0] < 0.05:
            continue
        # over a gablet: the ridge runs on past its face, out to the verge
        def at_gablet(p):
            return any(e.get("line") == "gablet" and (math.dist(e["a"], p) < 1e-6 or math.dist(e["b"], p) < 1e-6)
                       for slope in line["slopes"] for loop in slope["loops"] for e in loop)
        lo, hi = span
        if line["kind"] == "ridge" and shift > 0:
            if at_gablet(a) and abs(lo) < 1e-6:
                lo -= shift
            if at_gablet(b) and abs(hi - math.dist(a, b)) < 1e-6:
                hi += shift
        verge = None  # a hip up to a gablet's corner stops under its verge, cut on the verge's line (plan normal, out of the run)
        if line["kind"] == "hip" and shift > 0:
            for end, p, t_end in ((0, a, lo), (1, b, hi)):
                face = gablet_face_at(plan, line["slopes"], p)
                if face is None or abs(t_end - (0.0 if end == 0 else math.dist(a, b))) > 1e-6:
                    continue
                m = face  # the gablet's inward normal on plan: the verge lies `shift` outward of its face
                dm = d[0] * m[0] + d[1] * m[1]
                if abs(dm) < 1e-9:
                    continue
                t = ((p[0] - a[0]) * m[0] + (p[1] - a[1]) * m[1] - shift) / dm
                # cut square across the hip where its tiles meet the verge: up the hip from where its line meets the
                # verge's, to the nearest point of the verge's pieces standing off the roof within the tiles' width
                meets = _verge_meet(plan, line["slopes"], a, d, plan["ridge"]["width"] / 2)
                # the verge's nearest point to the tiles coming up the hip, past where its line meets the verge's
                meets = [x for x in meets if (x > t - 1e-9 if end == 1 else x < t + 1e-9)]
                if meets:
                    t = min(meets) if end == 1 else max(meets)
                if lo < t < hi:
                    lo, hi = (t, hi) if end == 0 else (lo, t)
                    verge = (end, (m[0], m[1]))
        ends = [(a[0] + d[0] * t, a[1] + d[1] * t) for t in (lo, hi)]
        foot = None
        if line["kind"] == "hip" and all(sl.get("raised") is None for sl in line["slopes"]):
            z, _ = _top_plane(plan, line["slopes"][0])
            foot = 0 if z(ends[0]) < z(ends[1]) else 1
            if met((a, b)[foot]):  # its low end is where other lines meet (a hip Lapin split at a junction): no foot
                foot = None
        runs.append({"kind": line["kind"], "a": ends[0], "b": ends[1], "slopes": line["slopes"], "foot": foot, "verge": verge})
    return _join_split_ridges(plan, runs, lines)


def _join_split_ridges(plan: dict, runs: list[dict], lines: dict) -> list[dict]:
    """One ridge where Lapin splits it for nothing: two ridge runs end to end in a line, where no other ridge or hip
    ends, between slopes that lie in the same planes. Lapin's outline can carry a crease across one slope (where a T's
    short leg meets the main roof, from the leg's ridge up to the main one), which splits the slope in two and the ridge
    over it; the ridge tiles then had a joint there for no reason."""
    def key(p):
        return tuple(round(c, 6) for c in p)
    ends: dict = {}
    for line in lines.values():
        for p in (line["a"], line["b"]):
            ends[key(p)] = ends.get(key(p), 0) + 1

    def same_plane(s, t) -> bool:
        if s is t:
            return True
        (zs, _), (zt, _) = _top_plane(plan, s), _top_plane(plan, t)
        return all(abs(zs(p) - zt(p)) < 1e-6 for p in ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0)))

    def joinable(r, q):
        if r["kind"] != "ridge" or q["kind"] != "ridge" or r.get("verge") or q.get("verge"):
            return None
        for ra, rb in ((r["a"], r["b"]), (r["b"], r["a"])):
            for qa, qb in ((q["a"], q["b"]), (q["b"], q["a"])):
                if math.dist(rb, qa) > 1e-6 or ends.get(key(rb), 0) != 2:
                    continue
                d1, d2 = _unit((rb[0] - ra[0], rb[1] - ra[1])), _unit((qb[0] - qa[0], qb[1] - qa[1]))
                if abs(d1[0] * d2[1] - d1[1] * d2[0]) > 1e-6 or d1[0] * d2[0] + d1[1] * d2[1] < 0:
                    continue
                # each slope of the one in the same plane as a slope of the other
                if all(any(same_plane(s, t) for t in q["slopes"]) for s in r["slopes"]):
                    return ra, qb
        return None

    joined = True
    while joined:
        joined = False
        for i in range(len(runs)):
            for j in range(len(runs)):
                if i != j and (span := joinable(runs[i], runs[j])):
                    runs[i] = dict(runs[i], a=span[0], b=span[1], foot=None)
                    del runs[j]
                    joined = True
                    break
            if joined:
                break
    return runs


VERGE_CLEAR = 0.01  # how far a gablet's verge must stand off the roof to stop a hip's tiles (m)


def _verge_meet(st: dict, slopes: list[dict], a, d, half: float) -> list[float]:
    """Where along a hip (from a, along d on plan) its tiles, `half` wide either side of it, meet a gablet's verge: the
    distances along it of the points of the verges' pieces, every layer's, that stand more than VERGE_CLEAR over the roof's
    top (the lower of the hip's two slopes there: a hip stands out) within that width. A verge lies on the hip slope, its
    foot thin to nothing on the hip and its plumb lower end parallel to the hip within the tiles' width: the tiles run up
    over the foot until their square end meets that lower end, short of overlapping it."""
    planes = [_top_plane(st, s)[0] for s in slopes]
    lat = (-d[1], d[0])
    found = []
    for slope in st["slopes"]:
        for i in range(len(st["layers"])):
            for solid, _, _ in gablet_verges(st, slope, i):
                for f in solid:
                    loop = [((p[0] - a[0]) * d[0] + (p[1] - a[1]) * d[1], (p[0] - a[0]) * lat[0] + (p[1] - a[1]) * lat[1], p[2])
                            for p in f["outer"]]
                    for side in (1, -1):  # the face kept within the band |across| <= half
                        out = []
                        for k in range(len(loop)):
                            p, q = loop[k], loop[(k + 1) % len(loop)]
                            fp, fq = half - side * p[1], half - side * q[1]
                            if fp >= 0:
                                out.append(p)
                            if (fp >= 0) != (fq >= 0):
                                s_ = fp / (fp - fq)
                                out.append(tuple(p[j] + (q[j] - p[j]) * s_ for j in range(3)))
                        loop = out
                        if len(loop) < 3:
                            break
                    for along, across, z in loop if len(loop) >= 3 else []:
                        at = (a[0] + d[0] * along + lat[0] * across, a[1] + d[1] * along + lat[1] * across)
                        if z > min(pl(at) for pl in planes) + VERGE_CLEAR:  # where the verge stands off the roof
                            found.append(along)
    return found


def gablet_face_at(st: dict, slopes: list[dict], p) -> tuple | None:
    """The inward normal on plan of the roof end whose gablet face has a corner at p, on any of `slopes`, or None."""
    for slope in slopes:
        for loop in slope["loops"]:
            for e in loop:
                if e["kind"] == "line" and e.get("line") == "gablet" and e.get("end") is not None \
                        and (math.dist(e["a"], p) < 1e-6 or math.dist(e["b"], p) < 1e-6):
                    _, _, m = edge_frame(st, e["end"])
                    return (m[0], m[1])
    return None


def _end(planes: list, union: bool = False, verge: bool = False) -> dict:
    """A run's end: its planes (normal, offset), each normal pointing out of the run. The run stops at the nearest of
    them (`union`: at the farthest, so it reaches round a corner it must not cross); `verge`: a free end, closed with
    an end fill (a ridge's at a verge, a hip's at its foot)."""
    one = []  # the same plane twice (a hip against two ridges in line, at a T) is one plane
    for n, off in planes:
        if not any(abs(off - o) < 1e-9 and all(abs(x - y) < 1e-9 for x, y in zip(n, m)) for m, o in one):
            one.append((n, off))
    return {"planes": one, "union": union and len(one) > 1, "verge": verge}


def _run_cuts(st: dict, runs: list[dict], width: float) -> list[list[dict]]:
    """Each run's two ends (_end), at a and at b. A ridge's free end is cut square at the verge and closed (left open
    under a finial, at a cone's apex); a hip's foot
    is cut on the line of the eaves, each side to its own slope's; where two runs meet, a mitre; at a hipped end the
    hips are mitred on the ridge's line and stop where it ends; at an L's corner the ridges are mitred and the hip
    stops at their tiles' edges."""
    nodes: dict = {}
    for r, run in enumerate(runs):
        for end, p in ((0, run["a"]), (1, run["b"])):
            nodes.setdefault((round(p[0], 4), round(p[1], 4)), []).append((r, end))

    def toward(r, end):  # the run's plan direction towards that end
        run = runs[r]
        p, q = (run["b"], run["a"]) if end == 0 else (run["a"], run["b"])
        return _unit((q[0] - p[0], q[1] - p[1]))

    def plane(n2, point):
        n = (n2[0], n2[1], 0.0)
        return n, n[0] * point[0] + n[1] * point[1]
    ridge = st.get("ridge") or {}
    under_finial = ({tuple(round(c, 4) for c in a["at"]) for a in cone_apexes(st)}
                    if _m3d is not None and ridge.get("on") and ridge.get("finial", True) else set())
    cuts = [[None, None] for _ in runs]
    for key, ends in nodes.items():
        for r, end in ends:
            run, t = runs[r], toward(r, end)
            point = run["a"] if end == 0 else run["b"]
            if len(ends) == 1:
                eaves = _foot_planes(st, run, end) if run["foot"] == end else []
                # a free ridge end is closed, but not under a finial's bonnet, where it runs in open
                verge = run["kind"] == "ridge" and key not in under_finial
                cuts[r][end] = _end(eaves) if eaves else _end([plane(t, point)], verge=verge)
            elif len(ends) == 2:
                (o, oe), = [x for x in ends if x != (r, end)]
                n = _unit((t[0] - toward(o, oe)[0], t[1] - toward(o, oe)[1]))
                cuts[r][end] = _end([plane(n if math.hypot(*n) > 0.5 else t, point)])
            else:
                ridges = [(o, oe) for o, oe in ends if runs[o]["kind"] == "ridge"]
                if len(ridges) == 1:  # a hipped end: the ridge stops at the node; the hips there too, mitred on its line
                    o, oe = ridges[0]
                    n = toward(o, oe)
                    if (r, end) == (o, oe):
                        cuts[r][end] = _end([plane(n, point)])
                    else:
                        side = (-n[1], n[0]) if t[0] * -n[1] + t[1] * n[0] > 0 else (n[1], -n[0])  # over the ridge's line
                        cuts[r][end] = _end([plane((-n[0], -n[1]), point), plane(side, point)])
                elif len(ridges) == 2 and (r, end) in ridges:  # two ridges at a corner (an L): mitred together
                    (o, oe), = [x for x in ridges if x != (r, end)]
                    n = _unit((t[0] - toward(o, oe)[0], t[1] - toward(o, oe)[1]))
                    cuts[r][end] = _end([plane(n if math.hypot(*n) > 0.5 else t, point)])
                elif len(ridges) == 2:  # the hip at an L's corner: up to the edges of both ridges' tiles
                    planes = []
                    for o, oe in ridges:
                        d = toward(o, oe)
                        nn = (-d[1], d[0]) if -d[1] * t[0] + d[0] * t[1] > 0 else (d[1], -d[0])  # towards the ridge
                        planes.append(((nn[0], nn[1], 0.0), nn[0] * point[0] + nn[1] * point[1] - width / 2))
                    cuts[r][end] = _end(planes, union=True)
                else:  # the rest stop square at the node, under the ridge's tiles
                    cuts[r][end] = _end([plane(t, point)])
    return cuts


def _foot_planes(st: dict, run: dict, end: int, square: bool = False) -> list:
    """The planes a hip's tiles stop on at its foot: plumb over the line of the eaves, each slope's own (the edges of
    the top layer's top that leave the foot other than up the hip), each normal pointing out of the run. `square`:
    instead square to each slope, the face of a top layer cut square at its eaves (through the same edge of its top)."""
    foot = run["a"] if end == 0 else run["b"]
    other = run["b"] if end == 0 else run["a"]
    up = _unit((other[0] - foot[0], other[1] - foot[1]))
    planes, flat = [], []  # the planes, and each one's normal in plan
    for slope in run["slopes"]:
        for region in _top_regions(st, slope):
            for k in range(len(region)):
                if math.dist(region[k], foot) > 1e-6:
                    continue
                for q in (region[k - 1], region[(k + 1) % len(region)]):
                    e = _unit((q[0] - foot[0], q[1] - foot[1]))
                    if abs(e[0] * up[0] + e[1] * up[1]) > 0.999 or math.dist(q, foot) < 1e-6:
                        continue  # along the hip
                    n = (-e[1], e[0]) if -e[1] * up[0] + e[0] * up[1] < 0 else (e[1], -e[0])
                    if any(abs(n[0] * p[0][0] + n[1] * p[0][1] - 1) < 1e-6 for p in planes) or \
                            any(abs(n[0] * h[0] + n[1] * h[1] - 1) < 1e-6 for h in flat):
                        continue
                    flat.append(n)
                    if not square:
                        planes.append(((n[0], n[1], 0.0), n[0] * foot[0] + n[1] * foot[1]))
                        continue
                    z, up3 = _top_plane(st, slope)
                    s3 = _unit(_cross((e[0], e[1], 0.0), up3))  # in the slope, across the line of the eaves
                    s3 = s3 if s3[0] * n[0] + s3[1] * n[1] > 0 else tuple(-c for c in s3)  # out, and so down it
                    planes.append((s3, _dot(s3, (foot[0], foot[1], z(foot)))))
    return planes[:2]


RIDGE_FACETS = 24  # the flat strips a ridge tile's half circle is made of, as near as the creases let them be even
RIDGE_FACET_MIN = 0.010  # no strip of a tile's curve narrower: Lapin keeps points to 0.1 mm, which would bend a
#                          narrower strip past the half degree at which it draws the fold as a line


def _tile_centre(st: dict, m: float) -> float:
    """How high the centre of a ridge tile's half circle stands over the apex line: its edges on the tiles either side,
    unless that would bring its crown down into the apex (a dry ridge's batten is set to it), or held up by the least
    mortar under it."""
    ridge = st["ridge"]
    r_out = ridge["width"] / 2
    r_in = r_out - ridge["thickness"]
    if ridge.get("fixing", "dry") == "dry":
        return max(-r_out * m, MORTAR_GAP - r_in)  # on the tiles, or (steeper than about 40 degrees) its crown clear of the apex on the batten
    return max(-r_out * m, MORTAR_GAP - r_in)


def _end_fill(st: dict, m: float, h0: float | None = None, angles: list | None = None) -> list:
    """The section of what is open under a ridge tile (the mortar at a bedded hip's foot): between its underside (the
    inner half circle, then the foot of its wall) and the tiles either side, which fall m from the apex."""
    ridge = st["ridge"]
    r_out = ridge["width"] / 2
    r_in = r_out - ridge["thickness"]
    h0 = _tile_centre(st, m) if h0 is None else h0
    under = [(r_in * math.cos(t), h0 + r_in * math.sin(t)) for t in reversed(angles or _arc_angles([], r_in))]  # the tile's own
    under = [(-r_out, h0)] + under + [(r_out, h0)]  # left to right

    def gap(p):
        return p[1] + abs(p[0]) * m
    runs, line = [], []  # the underside where it stands clear of the tiles, a run per stretch, cut where it meets them
    for p, q in zip(under, under[1:]):
        if gap(p) > 1e-6:
            line.append(p)
        if (gap(p) > 1e-6) != (gap(q) > 1e-6):
            f = gap(p) / (gap(p) - gap(q))
            line.append((p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f))
            if gap(q) <= 1e-6:
                runs.append(line)
                line = []
    if gap(under[-1]) > 1e-6:
        line.append(under[-1])
    runs.append(line)
    # the stretch over the apex (slivers under a tile's raised edges are left: millimetres)
    runs = [r for r in runs if len(r) >= 2 and r[0][0] <= 0.0 <= r[-1][0]]
    if not runs:
        return []
    line = runs[0]
    tidy = []  # no corner within 0.2 mm of the next (the underside meeting the tiles just by a corner of the arc)
    for i, p in enumerate(line):
        if tidy and math.dist(p, tidy[-1]) < 2e-4:
            if i == len(line) - 1:
                tidy[-1] = p  # keep the end, on the tiles
            continue
        tidy.append(p)
    line = tidy
    if len(line) < 2:
        return []
    low = [(line[-1][0], -abs(line[-1][0]) * m), (0.0, 0.0), (line[0][0], -abs(line[0][0]) * m)]
    ring = line + [p for p in low if all(math.dist(p, x) > 1e-7 for x in (line[0], line[-1]))]
    return ring


def _arc_angles(creases: list, r: float) -> list:
    """The angles (0 to pi) of the corners of a tile's half circle of radius r: a corner on each crease (where an end's
    planes meet across the curve, _arc_creases), the strips between them and the tile's two edges as even and as near
    RIDGE_FACETS to the half circle as they go, so no strip is a sliver. A crease nearer than RIDGE_FACET_MIN to an
    edge or to another crease takes no corner of its own: _run_solid puts it on the nearest corner."""
    step = math.pi / RIDGE_FACETS
    least = 2 * math.asin(min(1.0, RIDGE_FACET_MIN / (2 * r)))
    keep = []
    for t in sorted(creases):
        if least <= t <= math.pi - least and (not keep or t - keep[-1] >= least):
            keep.append(t)
    if keep and math.pi - keep[-1] < least:
        keep.pop()
    out = [0.0]
    for a, b in zip([0.0] + keep, keep + [math.pi]):
        k = max(1, round((b - a) / step))
        out += [a + (b - a) * i / k for i in range(1, k + 1)]
    out[-1] = math.pi
    return out


def _end_coefs(ends: list, origin, u, v, w) -> list | None:
    """Per end, per plane: the distance along u to it from a point (v, w) of the section, as c0 + c1 v + c2 w (None when
    a plane runs along the run)."""
    coef = []
    for e in ends:
        row = []
        for n, off in e["planes"]:
            nu = _dot(n, u)
            if abs(nu) < 1e-9:
                return None
            row.append(((off - _dot(n, origin)) / nu, -_dot(n, v) / nu, -_dot(n, w) / nu))
        coef.append(row)
    return coef


def _arc_creases(r: float, h0: float, ends: list, origin, u, v, w) -> list:
    """The angles (0 to pi) at which a half circle of radius r about (0, h0) crosses a line where an end changes from
    one of its planes to another (a three-way mitre's crease): where _run_solid splits the curve."""
    coef = _end_coefs(ends, origin, u, v, w)
    if coef is None:
        return []
    out = []
    for e, row in enumerate(coef):
        pick = (min if ends[e]["union"] else max) if e == 0 else (max if ends[e]["union"] else min)
        for k in range(len(row)):
            for j in range(k + 1, len(row)):
                a, b, c = (row[k][i] - row[j][i] for i in range(3))  # a + b v + c w = 0 between them
                big = r * math.hypot(b, c)
                rhs = -(a + c * h0)
                if big < 1e-12 or abs(rhs) > big:
                    continue
                for t in (math.atan2(c, b) + s_ * math.acos(rhs / big) for s_ in (1, -1)):
                    t = math.atan2(math.sin(t), math.cos(t))
                    if not 0.0 < t < math.pi:
                        continue
                    x = (r * math.cos(t), h0 + r * math.sin(t))
                    best = pick(cc[0] + cc[1] * x[0] + cc[2] * x[1] for cc in row)
                    if all(abs(row[i][0] + row[i][1] * x[0] + row[i][2] * x[1] - best) < 1e-7 for i in (k, j)):
                        out.append(t)
    return out


def _section_of(st: dict, m: float, h0: float | None = None, arcs: tuple | None = None) -> list[tuple[str, str, list]]:
    """The parts of a run across it, as (name, material key, polygon (v, w)): v across, w up from the apex line, the two
    tile surfaces falling m to each side. A half-round tile, its centre h0 over the apex (_tile_centre unless given),
    its outer and inner half circles at `arcs` (two lists of angles, _arc_angles; even unless given), and under it a
    dry ridge's batten up under its crown, or a mortar bed along each edge."""
    ridge = st["ridge"]
    r_out = ridge["width"] / 2
    r_in = r_out - ridge["thickness"]
    dry = ridge.get("fixing", "dry") == "dry"
    bw, bd, lift = RIDGE_BATTEN
    h0 = _tile_centre(st, m) if h0 is None else h0
    a_out, a_in = arcs or (_arc_angles([], r_out), _arc_angles([], r_in))
    outer = [(r_out * math.cos(t), h0 + r_out * math.sin(t)) for t in a_out]
    inner = [(r_in * math.cos(t), h0 + r_in * math.sin(t)) for t in reversed(a_in)]
    parts = [("Ridge tiles", "tile", outer + inner)]
    if dry:
        head = h0 + r_in  # the batten up under the tile's crown, on its brackets
        parts.append(("Ridge batten", "Softwood", [(-bw / 2, head - bd), (bw / 2, head - bd), (bw / 2, head), (-bw / 2, head)]))
    else:
        parts += [("Ridge mortar", "Mortar", poly) for poly, _ in _mortar_beds(st, m, h0, a_in)]
    return parts


def _mortar_beds(st: dict, m: float, h0: float, angles: list | None = None) -> list[tuple[list, list]]:
    """A bedded ridge's mortar across it: each bed as (polygon (v, w), and for each corner whether it is up against
    the tile rather than down on the tiles). Solid: one bed filling the tile, from its underside (its inner half circle
    at `angles`) down to the tiles either side; along the edges: a bed under each edge."""
    ridge = st["ridge"]
    r_out = ridge["width"] / 2
    r_in = r_out - ridge["thickness"]
    if ridge.get("bed", "solid") == "solid":
        ring = _end_fill(st, m, h0, angles)
        if ring:
            return [(ring, [w + abs(v) * m > 1e-6 for v, w in ring])]  # clear of the tiles: up under the tile
    out = []
    for side in (1, -1):
        vs = [r_out - MORTAR_BED + MORTAR_BED * k / 12 for k in range(13)]
        vs = sorted(set(vs + ([r_in] if r_out - MORTAR_BED < r_in else [])))
        top = [(v, h0 + math.sqrt(max(r_in * r_in - v * v, 0.0)) if v < r_in else h0) for v in vs]
        low = [(v, -v * m) for v in vs]
        keep = [k for k in range(len(vs)) if top[k][1] - low[k][1] > 1e-4]
        if len(keep) < 2:
            continue
        poly = [low[k] for k in keep] + [top[k] for k in reversed(keep)]
        out.append(([(side * v, w) for v, w in poly], [False] * len(keep) + [True] * len(keep)))
    return out


def _clip_half(poly: list, g, corners: list | None = None) -> list[list]:
    """The parts of a simple polygon (v, w) where the affine g(point) >= 0, each a simple polygon: where the line
    g = 0 crosses the polygon more than twice (across both legs of a half-round tile) there is more than one. A cut
    within 0.1 mm of a corner is put at the corner (no sliver faces)."""
    vals = [g(p) for p in poly]
    vals = [v if abs(v) > 1e-12 else 1e-12 for v in vals]  # a corner on the line counts as inside
    if all(v > 0 for v in vals):
        return [list(poly)]
    if all(v < 0 for v in vals):
        return []
    pts, cross = [], []  # the polygon with its crossings put in; which of its points are crossings
    for i, p in enumerate(poly):
        q = poly[(i + 1) % len(poly)]
        if vals[i] > 0:
            pts.append(p)
        if (vals[i] > 0) != (vals[(i + 1) % len(poly)] > 0):
            t = vals[i] / (vals[i] - vals[(i + 1) % len(poly)])
            cross.append(len(pts))
            pts.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
    # along the line, the crossings pair off: between each pair the polygon is inside
    a0, b0 = cross[0], cross[1]
    d = (pts[b0][0] - pts[a0][0], pts[b0][1] - pts[a0][1])
    if abs(d[0]) + abs(d[1]) < 1e-15:
        d = (1.0, 0.0)
    along = sorted(cross, key=lambda c: pts[c][0] * d[0] + pts[c][1] * d[1])
    partner = {}
    for i in range(0, len(along) - 1, 2):
        partner[along[i]], partner[along[i + 1]] = along[i + 1], along[i]
    out, used = [], set()
    n = len(pts)
    for start in cross:
        if start in used or (start + 1) % n in cross:
            continue  # start where the polygon goes in
        piece, i = [], start
        while True:
            used.add(i)
            piece.append(pts[i])
            j = (i + 1) % n
            while j not in cross:
                piece.append(pts[j])
                j = (j + 1) % n
            used.add(j)
            piece.append(pts[j])
            i = partner.get(j, j)
            if i == start or i in used or len(piece) > 4 * n:
                break
        tidy = []
        for x in piece:
            if corners:  # snapped to one of `corners` within 0.1 mm
                near = min(corners, key=lambda c: math.dist(c, x))
                x = near if math.dist(near, x) < 1e-4 else x
            if not tidy or x != tidy[-1]:
                tidy.append(x)
        while len(tidy) > 1 and tidy[0] == tidy[-1]:
            tidy.pop()
        if len(tidy) >= 3:
            out.append(tidy)
    return out


def _run_solid(points: list, origin, u, v, w, ends, snap_to: float = 1e-4) -> list[dict] | None:
    """A section (v, w) carried along u between its two ends (_end: planes, the run on the side away from their
    normals), as a closed solid. Each end stops every point of the section at the nearest of its planes (`union`:
    the farthest), so an end of several planes (a hip mitred on the ridge's line, cut on two eaves, a three-way
    mitre) is a cap of a face per plane: the section split where the planes cross it, the pieces meeting inside it
    where three planes meet."""
    pts = anticlockwise(points)
    coef = _end_coefs(ends, origin, u, v, w)  # per end, per plane: the distance along u to it as c0 + c1 v + c2 w
    if coef is None:
        return None

    def dist(c, x):
        return c[0] + c[1] * x[0] + c[2] * x[1]
    pick = [min if ends[0]["union"] else max, max if ends[1]["union"] else min]
    sign = [-1.0 if ends[0]["union"] else 1.0, 1.0 if ends[1]["union"] else -1.0]  # the chosen plane is the one with the most sign * distance
    pool: list = []

    corners = list(pts)

    def snap(x):  # one point for points within 1e-9 of each other; within snap_to (0.1 mm) of a corner of the section, the nearest
        near = min(corners, key=lambda c: math.dist(c, x))
        if math.dist(near, x) < snap_to:
            x = near
        for y in pool:
            if abs(x[0] - y[0]) < 1e-9 and abs(x[1] - y[1]) < 1e-9:
                return y
        pool.append(x)
        return x
    for x in pts:
        snap(x)  # the section's own corners first: a cut put at a corner takes the corner itself
    def split(e):  # each plane's part of the section, as polygons
        out = []
        for k, ck in enumerate(coef[e]):
            polys = [list(pts)]
            for j, cj in enumerate(coef[e]):
                if j != k:
                    polys = [q for poly in polys for q in
                             _clip_half(poly, lambda x, ck=ck, cj=cj, sg=sign[e]: sg * (dist(ck, x) - dist(cj, x)))]
            out.append(polys)
        return out
    pieces = []  # per end: the parts of the section that stop on each of its planes
    for e in (0, 1):
        parts = split(e)
        while len(coef[e]) > 1:  # a plane deciding under a square millimetre of the section is left out
            areas = [sum(abs(_area2(q)) / 2 for q in polys) for polys in parts]
            k = min(range(len(areas)), key=lambda i: areas[i])
            if areas[k] >= 1e-6:
                break
            coef[e] = coef[e][:k] + coef[e][k + 1:]
            parts = split(e)
        row = []
        for polys in parts:
            for poly in polys:
                poly = [snap(x) for x in poly]
                poly = [x for i, x in enumerate(poly) if x is not poly[i - 1]]
                if len(poly) >= 3 and abs(_area2(poly)) > 1e-12:
                    row.append(poly)
        pieces.append(row)
    def filled(poly):  # a polygon with every pooled point that lies on its edges put in, in order
        out = []
        for i, p in enumerate(poly):
            q = poly[(i + 1) % len(poly)]
            out.append(p)
            dx, dy = q[0] - p[0], q[1] - p[1]
            size = dx * dx + dy * dy
            if not size:
                continue
            on = []
            for x in pool:
                t = ((x[0] - p[0]) * dx + (x[1] - p[1]) * dy) / size
                if 1e-9 < t < 1 - 1e-9 and abs((x[0] - p[0]) * dy - (x[1] - p[1]) * dx) / math.sqrt(size) < 1e-9:
                    on.append((t, x))
            out += [x for _, x in sorted(on, key=lambda tx: tx[0])]
        return [x for i, x in enumerate(out) if x is not out[i - 1]]
    ring = filled([snap(x) for x in pts])  # the section, with every point where an end changes plane along its edge
    pieces = [[filled(piece) for piece in row] for row in pieces]

    def pos(x, e):
        s_ = pick[e](dist(c, x) for c in coef[e])
        q = tuple(origin[c] + v[c] * x[0] + w[c] * x[1] + u[c] * s_ for c in range(3))
        return tuple(round(c, 6) for c in q)
    a = [pos(x, 0) for x in ring]
    b = [pos(x, 1) for x in ring]
    for x in ring:
        if pick[1](dist(c, x) for c in coef[1]) - pick[0](dist(c, x) for c in coef[0]) < 0.01:
            return None
    m = len(ring)
    faces = [{"outer": [pos(x, 0) for x in piece]} for piece in pieces[0]]
    faces += [{"outer": [pos(x, 1) for x in piece][::-1]} for piece in pieces[1]]
    faces += [{"outer": [a[(i + 1) % m], a[i], b[i], b[(i + 1) % m]]} for i in range(m)]
    # Where many runs meet (a circle's hips at its middle), the end's planes put corners micrometres apart: one point
    # each, as Lapin would make them when it keeps points to a tenth of a millimetre, so no face is left with no area.
    return outward(_tidy(weld(faces)))


def _tidy(faces: list[dict]) -> list[dict]:
    """Faces with a corner repeated (points of the section a hair apart, one point once rounded) taken out of them, and
    a face left with fewer than three corners dropped: it encloses nothing, and its edges pair up in its neighbours."""
    out = []
    for f in faces:
        pts = [p for i, p in enumerate(f["outer"]) if p != f["outer"][i - 1]]
        if len(set(pts)) >= 3:
            out.append(dict(f, outer=pts))
    return out


def _area2(poly: list) -> float:
    return sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(poly, poly[1:] + poly[:1]))


def _on_plane(p, plane, tol=2e-6):
    n, off = plane
    return abs(n[0] * p[0] + n[1] * p[1] + n[2] * p[2] - off) < tol


def _run_frame(plan: dict, run: dict) -> dict:
    """A run's frame: its start on the tiles' top (pa), along it (u), across it (v), up out of it (w, between the
    two slopes' normals), and how steeply the tiles fall away to each side across it (m)."""
    (za, na), (zb, nb) = (_top_plane(plan, sl) for sl in run["slopes"])
    a, b = run["a"], run["b"]
    pa = (a[0], a[1], za(a))
    pb = (b[0], b[1], za(b))
    u = _unit(tuple(pb[c] - pa[c] for c in range(3)))
    w = _unit(tuple(na[c] + nb[c] for c in range(3)))
    w = _unit(tuple(w[c] - _dot(w, u) * u[c] for c in range(3)))
    v = _cross(u, w)
    e = _unit(_cross(u, na))  # the first slope's surface, across the run
    ev, ew = _dot(e, v), _dot(e, w)
    return {"pa": pa, "u": u, "v": v, "w": w, "m": abs(ew / ev) if abs(ev) > 1e-9 else 1.0}


def _three_way(plan: dict, runs: list, frames: list, cuts: list) -> list:
    """Ridge tiles mitred where runs meet (at a hipped end, an L's corner, a T), so they meet edge to edge and no
    saddle is needed. Every tile's axis is raised to pass through one point over each meeting (a level ridge's centre
    c over its apex, a hip's c times the cosine of its rise: c set so no run sits lower than it would on its own, the
    ridge's brackets or bed lifted to it); two half-round tiles whose axes meet then meet on the plane that bisects
    them, and each run is cut on that plane against every other run there. Returns each run's centre height h0 and
    changes `cuts` at the meetings."""
    r_out = plan["ridge"]["width"] / 2
    cos = [math.hypot(f["u"][0], f["u"][1]) for f in frames]
    c = max(_tile_centre(plan, f["m"]) / k for f, k in zip(frames, cos))
    h0 = [c * k for k in cos]
    nodes: dict = {}
    for r, run in enumerate(runs):
        for end, p in ((0, run["a"]), (1, run["b"])):
            nodes.setdefault((round(p[0], 4), round(p[1], 4)), []).append((r, end))
    for ends in nodes.values():
        if len(ends) < 2:
            continue
        r0, e0 = ends[0]
        f0 = frames[r0]
        p = runs[r0]["a"] if e0 == 0 else runs[r0]["b"]
        # the meeting on the tiles' top, then c up from it
        z = f0["pa"][2] + f0["u"][2] * (math.dist(p, f0["pa"][:2]) / max(cos[r0], 1e-12))
        point = (p[0], p[1], z + c)
        for r, end in ends:
            t = frames[r]["u"] if end == 1 else tuple(-x for x in frames[r]["u"])  # along the axis, into the meeting
            planes = []
            for o, oe in ends:
                if (o, oe) == (r, end):
                    continue
                to = frames[o]["u"] if oe == 1 else tuple(-x for x in frames[o]["u"])
                n = _unit(tuple(t[i] - to[i] for i in range(3)))
                planes.append((n, _dot(n, point)))
            cuts[r][end] = _end(planes)
    return h0


def _cocked_ends(plan: dict, runs: list, frames: list, cuts: list) -> dict:
    """A bedded ridge "over the hips": at each hipped end the hips are mitred on the ridge's line and stop where it
    ends (as _run_cuts cuts them), and the ridge's last tile is tipped up about a hinge RIDGE_TILE - half its width
    back, running on half its width past the hips' meeting so it covers their mitre, tipped up by the setting's
    angle; the hips' top ends are cut to fit under it (as they are on site). Returns, per ridge run, {end: the
    tipped tile's frame}, and changes `cuts`: the ridge's end to the hinge's joint, the hips' ends under the tile."""
    ridge = plan["ridge"]
    r_out = ridge["width"] / 2
    r_in = r_out - ridge["thickness"]
    nodes: dict = {}
    for r, run in enumerate(runs):
        for end, p in ((0, run["a"]), (1, run["b"])):
            nodes.setdefault((round(p[0], 4), round(p[1], 4)), []).append((r, end))
    out: dict = {}
    for ends in nodes.values():
        ridges = [(r, e) for r, e in ends if runs[r]["kind"] == "ridge"]
        hips = [(r, e) for r, e in ends if runs[r]["kind"] == "hip"]
        if len(ridges) != 1 or len(hips) < 2:
            continue
        r, e = ridges[0]
        run, f = runs[r], frames[r]
        if math.dist(run["a"], run["b"]) < RIDGE_TILE + 0.05:
            continue
        h0 = _tile_centre(plan, f["m"])
        node = run["a"] if e == 0 else run["b"]
        t = f["u"] if e == 1 else tuple(-x for x in f["u"])  # along the ridge (level) into the meeting
        t = _unit((t[0], t[1], 0.0))
        apex = (node[0], node[1], f["pa"][2])
        axis = tuple(apex[i] + f["w"][i] * h0 for i in range(3))
        back = RIDGE_TILE - r_out  # the hinge, back from the meeting
        angle = math.radians(float(ridge.get("tilt", DEFAULT_RIDGE["tilt"])))
        tp = tuple(t[i] * math.cos(angle) + f["w"][i] * math.sin(angle) for i in range(3))
        wp = tuple(-t[i] * math.sin(angle) + f["w"][i] * math.cos(angle) for i in range(3))
        hinge = tuple(axis[i] - t[i] * back for i in range(3))
        # the hips' top ends cut to fit under the tipped tile: under each face of its underside's upper half
        under = []
        # only the faces flatter than the roof: carried on down and out, a steeper one would cut into the hips far
        # from the meeting
        flat = math.radians(max(float(plan["pitch"]) - 2.0, 1.0))
        for k in range(24):
            if abs(math.pi / 2 - math.pi * (k + 0.5) / 24) >= flat:
                continue
            ps = [tuple(hinge[i] + _cross(tp, wp)[i] * r_in * math.cos(math.pi * j / 24) + wp[i] * r_in * math.sin(math.pi * j / 24)
                        for i in range(3)) for j in (k, k + 1)]
            nk = _unit(_cross(tuple(ps[1][i] - ps[0][i] for i in range(3)), tp))
            if _dot(nk, tuple(ps[0][i] - hinge[i] for i in range(3))) < 0:
                nk = tuple(-x for x in nk)  # away from the tile's axis: the hips keep the side under it
            under.append((nk, _dot(nk, ps[0])))
        reach = 0.0  # how far the hips run on under the tipped tile, back from their meeting
        for o, oe in hips:  # each hip only with the faces its far end stands clear under
            fo = frames[o]
            length = math.dist(runs[o]["a"], runs[o]["b"]) / max(math.hypot(fo["u"][0], fo["u"][1]), 1e-9)
            far = fo["pa"] if oe == 1 else tuple(fo["pa"][i] + fo["u"][i] * length for i in range(3))
            ho = _tile_centre(plan, fo["m"])
            marks = [tuple(far[i] + fo["w"][i] * (ho + r_out) for i in range(3))] + [
                tuple(far[i] + fo["v"][i] * side * r_out + fo["w"][i] * ho for i in range(3)) for side in (1, -1)]
            keep = [(n_, off) for n_, off in under if all(_dot(n_, q) < off - 0.01 for q in marks)]
            # no longer stopped square where the hips meet: each runs on up under the tipped tile, to the ridge's line
            # (its mitre with the other hip)
            stay = [(n_, off) for n_, off in cuts[o][oe]["planes"] if _dot(n_, (-t[0], -t[1], 0.0)) < 0.999]
            cuts[o][oe] = _end(stay + keep)
            tile = _run_solid(_section_of(plan, fo["m"])[0][2], fo["pa"], fo["u"], fo["v"], fo["w"], cuts[o])
            for q in {x for face in tile or [] for x in face["outer"]}:
                reach = max(reach, -(t[0] * (q[0] - node[0]) + t[1] * (q[1] - node[1])))
        n = _unit(tuple(t[i] + tp[i] for i in range(3)))  # the joint at the hinge: the plane between the two tiles
        cuts[r][e] = _end([(n, _dot(n, hinge))])
        out.setdefault(r, {})[e] = {"t": t, "tp": tp, "wp": wp, "vp": _cross(tp, wp), "hinge": hinge, "h0": h0,
                                    "apex": apex, "back": back, "angle": angle, "joint": n, "reach": r_out,
                                    "under": min(reach, back - 0.05)}
    return out


def _cocked_parts(plan: dict, f: dict, c: dict, part) -> list[dict]:
    """The tipped-up last tile of a ridge over the hips (_cocked_ends: `c`), and the mortar under it, thickened to
    follow it up from the hinge to where the hips reach under it."""
    out = []
    t, tp, wp, vp, hinge = c["t"], c["tp"], c["wp"], c["vp"], c["hinge"]
    origin = tuple(hinge[i] - wp[i] * c["h0"] for i in range(3))  # the tipped tile's own apex line, at the hinge
    tip = tuple(hinge[i] + tp[i] * RIDGE_TILE for i in range(3))  # the tile's end, square to it, RIDGE_TILE from its hinge
    ends = [_end([(tuple(-x for x in c["joint"]), -_dot(c["joint"], hinge))]), _end([(tp, _dot(tp, tip))])]
    shell = _run_solid(_section_of(plan, f["m"], c["h0"])[0][2], origin, tp, vp, wp, ends)
    if shell:
        out.append(part("Ridge tiles", "tile", shell))
    stop = -c["under"]  # the mortar runs from the hinge to where the hips reach under the tile
    rise = (c["back"] + stop) * math.tan(c["angle"])
    z = f["w"]
    for poly, onto in _mortar_beds(plan, f["m"], c["h0"]):
        def at(x, s_, lift):
            return tuple(round(c["apex"][i] + t[i] * s_ + f["v"][i] * x[0] + z[i] * (x[1] + lift), 6) for i in range(3))
        a = [at(x, -c["back"], 0.0) for x in poly]
        b = [at(x, stop, rise if up else 0.0) for x, up in zip(poly, onto)]
        k = len(poly)
        faces = [{"outer": a}, {"outer": b[::-1]}]
        for i in range(k):
            j = (i + 1) % k
            if onto[i] == onto[j]:
                faces.append({"outer": [a[j], a[i], b[i], b[j]]})
            else:  # where the bed's top meets its foot the side twists: two triangles
                faces += [{"outer": [a[j], a[i], b[i]]}, {"outer": [a[j], b[i], b[j]]}]
        out.append(part("Ridge mortar", "Mortar", outward(faces)))
    return out


def _ridge_layout(plan: dict) -> dict:
    """How the ridge and hip tiles lie: the runs, their ends (cuts), frames, each tile's centre height (centres, None
    for its own), the corners of its curves (arcs: outer, inner), a bedded ridge's tipped ends over its hips (cocked),
    each bedded hip's foot bed (_foot_bed) and each dry hip's foot (caps: the same, for its end cap), keyed by the foot on
    plan. A hip runs on to be cut off flush with the tiles' eaves either side; a bedded hip's rounded where they meet."""
    ridge = plan["ridge"]
    runs = ridge_runs(plan)
    cuts = _run_cuts(plan, runs, ridge["width"])
    frames = [_run_frame(plan, run) for run in runs]
    dry = ridge.get("fixing", "dry") == "dry"
    over = not dry and ridge.get("apex", "mitre") == "over"
    cocked = _cocked_ends(plan, runs, frames, cuts) if over else {}
    centres = _three_way(plan, runs, frames, cuts) if runs and not over else [None] * len(runs)
    r_out = ridge["width"] / 2
    r_in = r_out - ridge["thickness"]
    hcs = [_tile_centre(plan, f["m"]) if h0 is None else h0 for f, h0 in zip(frames, centres)]
    for r, run in enumerate(runs):
        if run["foot"] is None:
            continue
        square = (plan.get("eaves") or {}).get("cut", ["plumb"])[-1] == "square"
        planes = _foot_planes(plan, run, run["foot"], square)
        if len(planes) == 2 and not dry:
            foot = run["a"] if run["foot"] == 0 else run["b"]
            z, _ = _top_plane(plan, run["slopes"][0])
            planes = _rounded(planes, HIP_FOOT_ROUND * r_out, (foot[0], foot[1], z(foot)))
        if planes:
            cuts[r][run["foot"]] = _end(planes)
    arcs = [tuple(_arc_angles(_arc_creases(rr, hc, c, f["pa"], f["u"], f["v"], f["w"]), rr) for rr in (r_out, r_in))
            for c, f, hc in zip(cuts, frames, hcs)]
    feet, caps = {}, {}
    for r, run in enumerate(runs):
        n = len(cuts[r][run["foot"]]["planes"]) if run["foot"] is not None else 0
        if n > 2 or dry and n == 2:
            bed = _foot_bed(plan, run, frames[r], centres[r], arcs[r][1])
            if bed:
                (caps if dry else feet)[run["a"] if run["foot"] == 0 else run["b"]] = bed
    return {"runs": runs, "cuts": cuts, "frames": frames, "centres": centres, "arcs": arcs, "cocked": cocked,
            "feet": feet, "caps": caps}


def _rounded(planes: list, radius: float, near, steps: int = 6) -> list:
    """Two planes meeting in an edge that stands out, with the edge rounded off: planes between them, tangent to a
    cylinder of `radius` inside both, `steps` facets round it. `near`: a point by the edge."""
    (n1, o1), (n2, o2) = planes
    along = _unit(_cross(n1, n2))
    rows, rhs = (n1, n2, along), (o1 - radius, o2 - radius, _dot(along, near))
    det = _dot(rows[0], _cross(rows[1], rows[2]))
    if abs(det) < 1e-9:
        return planes
    crosses = (_cross(rows[1], rows[2]), _cross(rows[2], rows[0]), _cross(rows[0], rows[1]))
    centre = tuple(sum(rhs[k] * crosses[k][i] for k in range(3)) / det for i in range(3))  # on the cylinder's axis
    angle = math.acos(max(-1.0, min(1.0, _dot(n1, n2))))
    if angle < 1e-6:
        return planes
    out = [(n1, o1)]
    for k in range(1, steps):
        t = k / steps
        a_, b_ = math.sin((1 - t) * angle) / math.sin(angle), math.sin(t * angle) / math.sin(angle)
        n = _unit(tuple(a_ * n1[i] + b_ * n2[i] for i in range(3)))
        out.append((n, _dot(n, centre) + radius))
    return out + [(n2, o2)]


def _foot_bed(plan: dict, run: dict, frame: dict, h0: float | None, angles: list) -> dict | None:
    """The mortar at a bedded hip's foot, in place of the tiles under it: across the run (section, (v, w)) from the
    tile's underside down through the top layer, out to where the underside comes down on the tiles (x: v left and
    right); from the foot up to `back`, a plumb plane square across the hip on plan, HIP_FOOT_BED up under the tile
    past where it reaches the eaves (d up the hip on plan from the foot, along `up`)."""
    m = frame["m"]
    ring = _end_fill(plan, m, h0, angles)
    if not ring:
        return None
    right = max(range(len(ring)), key=lambda i: (ring[i][0], -i))
    line = ring[:right + 1]  # the underside, left to right
    x_l, x_r = line[0][0], line[-1][0]
    foot = run["a"] if run["foot"] == 0 else run["b"]
    other = run["b"] if run["foot"] == 0 else run["a"]
    up = _unit((other[0] - foot[0], other[1] - foot[1]))
    reach = 0.0  # up the hip (on plan) to where the bed's edges reach the eaves
    for n, _ in _foot_planes(plan, run, run["foot"]):
        nu = n[0] * up[0] + n[1] * up[1]
        for lat, x in (((-up[1], up[0]), x_r), ((up[1], -up[0]), -x_l)):
            if nu < -1e-9:
                reach = max(reach, max(x_r, -x_l) * (n[0] * lat[0] + n[1] * lat[1]) / -nu)
    u = frame["u"]
    d = reach + HIP_FOOT_BED * math.hypot(u[0], u[1])
    t = plan["layers"][-1]["thickness"] * math.sqrt(1 + m * m)  # the top layer's depth, across the run
    at = (foot[0] + up[0] * d, foot[1] + up[1] * d)
    return {"up": up, "d": d, "x": (x_l, x_r), "v": _unit((frame["v"][0], frame["v"][1])),
            "section": line + [(x_r, -x_r * m - t), (0.0, -t), (x_l, x_l * m - t)],
            "back": ((up[0], up[1], 0.0), up[0] * at[0] + up[1] * at[1])}


def _on_edge_points(poly: list, points) -> list:
    """A polygon (3D) with every one of `points` that lies inside one of its edges put in, in order."""
    out = []
    for i, p in enumerate(poly):
        q = poly[(i + 1) % len(poly)]
        out.append(p)
        d = tuple(q[c] - p[c] for c in range(3))
        size = _dot(d, d)
        if size < 1e-18:
            continue
        lo = [min(p[c], q[c]) - 1e-6 for c in range(3)]
        hi = [max(p[c], q[c]) + 1e-6 for c in range(3)]
        on = []
        for x in points:
            if not all(lo[c] <= x[c] <= hi[c] for c in range(3)) or x == p or x == q:
                continue
            k = _dot(tuple(x[c] - p[c] for c in range(3)), d) / size
            if 1e-9 < k < 1 - 1e-9 and math.dist(x, tuple(p[c] + d[c] * k for c in range(3))) < 1e-6:
                on.append((k, x))
        out += [x for _, x in sorted(on)]
    return out


def _merge_at(a: list, b: list, planes: list) -> list | None:
    """Two closed solids meeting on planes (each (normal, offset)), on each of them b's face inside a's and sharing an
    edge chain with it, as one solid (None if they do not meet so)."""
    def on(f, plane):
        n, off = plane
        return all(abs(_dot(n, p) - off) < 1e-6 for p in f["outer"])
    rest_a, rest_b, bands = list(a), list(b), []
    for plane in planes:
        fa, fb = [f for f in rest_a if on(f, plane)], [f for f in rest_b if on(f, plane)]
        if len(fa) != 1 or len(fb) != 1:
            return None
        rest_a.remove(fa[0])
        rest_b.remove(fb[0])
        ca = _on_edge_points(fa[0]["outer"], set(fb[0]["outer"]))
        cb = _on_edge_points(fb[0]["outer"], set(fa[0]["outer"]))[::-1]  # turned to run as a's does
        shared = set(ca) & set(cb)

        def apart(poly):  # (the shared corner before, the chain of its own, the shared corner after)
            k = len(poly)
            for i in range(k):
                if poly[i] in shared and poly[(i + 1) % k] not in shared:
                    chain, j = [], (i + 1) % k
                    while poly[j] not in shared:
                        chain.append(poly[j])
                        j = (j + 1) % k
                    return poly[i], chain, poly[j]
            return None
        pa_, pb_ = apart(ca), apart(cb)
        if not pa_ or not pb_ or pa_[0] != pb_[0] or pa_[2] != pb_[2]:
            return None
        bands.append({"outer": [pa_[0]] + pa_[1] + [pa_[2]] + pb_[1][::-1]})
    faces = rest_a + rest_b + bands
    points = {p for f in faces for p in f["outer"]}
    return outward([{"outer": _on_edge_points(f["outer"], points)} for f in faces])


def ridge_parts(st: dict, colors: dict | None = None) -> list[dict]:
    """The ridge and hip tiles, with what holds them (a dry ridge's batten, or a mortar bed) and a hip iron at each hip's
    foot: a part for each piece of each run, each a closed solid. A dry ridge's runs are mitred three ways where
    they meet (_three_way). Under a bedded hip's foot the mortar takes the tiles' place (_foot_bed), one solid with
    the bed under the tile when that is solid."""
    ridge = st.get("ridge") or {}
    if not ridge.get("on") or not is_plan(st) and "outline" not in st:
        return []
    colors = colors or {}
    plan = as_plan(st)
    plan.setdefault("ridge", ridge)
    top = st["layers"][-1]
    lay = _ridge_layout(plan)
    runs, cuts, frames, centres, cocked = lay["runs"], lay["cuts"], lay["frames"], lay["centres"], lay["cocked"]
    dry = ridge.get("fixing", "dry") == "dry"
    solid_bed = ridge.get("bed", "solid") == "solid"
    out = []

    def part(name, key, shell):
        material = (ridge.get("material") or RIDGE_MATERIAL) if key == "tile" else key
        p = {"name": name, "color": colors.get(material or "") or (layer_color(top, colors) if key == "tile" else
                                                                   OWN_MATERIALS.get(key, {}).get("color", "#b8b8b8")),
             "faces": shell}
        if material:
            p["material"] = material
        return p
    for r, (run, (cut0, cut1), f, h0, arcs) in enumerate(zip(runs, cuts, frames, centres, lay["arcs"])):
        pa, u, v, w, m = f["pa"], f["u"], f["v"], f["w"], f["m"]
        tipped = cocked.get(r, {})
        # the tile's curves with a corner wherever an end's planes cross them, the strips between as even as they go
        bed = lay["feet"].get(run["a"] if run["foot"] == 0 else run["b"]) if run["foot"] is not None else None
        cap = lay["caps"].get(run["a"] if run["foot"] == 0 else run["b"]) if run["foot"] is not None else None
        beds, tile = [], None
        for name, key, poly in _section_of(plan, m, h0, arcs):
            # under the tile, the batten or mortar runs to a verge's end, behind its cap, or (plumb) to a tipped tile's hinge
            ends = [cut0, cut1]
            for e, c in tipped.items():
                if key != "tile":
                    at = tuple(c["apex"][i] - c["t"][i] * c["back"] for i in range(3))
                    ends[e] = _end([((c["t"][0], c["t"][1], 0.0), c["t"][0] * at[0] + c["t"][1] * at[1])])
            if key != "tile" and bed:  # the bed starts behind the mortar at the foot
                (n, off) = bed["back"]
                ends[run["foot"]] = _end([(tuple(-c for c in n), -off)])
            shell = _run_solid(poly, pa, u, v, w, ends, RIDGE_FACET_MIN if key == "tile" else 1e-4)
            if shell and key != "tile" and bed:
                beds.append(shell)
            elif shell and key == "tile":
                tile = shell  # joined with any end caps below
            elif shell:
                out.append(part(name, key, shell))
        if bed:  # the mortar at the foot, in the tiles' place: with a solid bed, one solid with it
            ends = [cut0, cut1]
            ends[1 - run["foot"]] = _end([bed["back"]])
            block = _run_solid(bed["section"], pa, u, v, w, ends)
            merged = _merge_at(block, beds[0], [bed["back"]]) if block and solid_bed and len(beds) == 1 else None
            for shell in [merged] if merged else beds + [block] if block else beds:
                out.append(part("Ridge mortar", "Mortar", shell))
        # the end caps, the tile's thickness proud of its end, over its own curve and down over the tiles' depth: at a
        # verge (dry or bedded) with a straight foot across, at a dry hip's foot following the tiles' underside; each one
        # piece with the tile
        hc = _tile_centre(plan, m) if h0 is None else h0
        r_out = ridge["width"] / 2
        curve = [(r_out * math.cos(a), hc + r_out * math.sin(a)) for a in arcs[0]]  # right to left
        depth = top["thickness"] * math.sqrt(1 + m * m)  # the top layer's depth, across the run
        ends_capped = []
        for e, c in enumerate((cut0, cut1)):
            if c["verge"]:
                ends_capped.append((e, c["planes"], [(-r_out, -r_out * m - depth), (r_out, -r_out * m - depth)]))
            elif cap and e == run["foot"]:
                ends_capped.append((e, c["planes"], [(-r_out, -r_out * m - depth), (0.0, -depth), (r_out, -r_out * m - depth)]))
        for e, planes, foot in ends_capped:
            section = curve + foot
            section = [p for i, p in enumerate(section) if math.dist(p, section[i - 1]) > 1e-7]
            inner = _end([(tuple(-x for x in n), -off) for n, off in planes], union=True)
            outer = _end([(n, off + ridge["thickness"]) for n, off in planes])
            shell = _run_solid(section, pa, u, v, w, [inner, outer] if e == 1 else [outer, inner])
            merged = _merge_at(shell, tile, planes) if shell and tile else None
            if merged:
                tile = merged
            elif shell:
                out.append(part("Ridge end cap", "tile", shell))
        if tile:
            out.append(part("Ridge tiles", "tile", tile))
        for c in tipped.values():
            out += _cocked_parts(plan, f, c, part)
        if ridge.get("iron") and run["foot"] is not None:
            out += _hip_iron(run, pa, u, v, w, (cut0 if run["foot"] == 0 else cut1)["planes"], colors)
    return out + finial_parts(st, colors)


def _scroll(t: float = 0.006, rise: float = 0.034, r0: float = 0.013, r1: float = 0.007, turn: float = 300.0,
            run: float = 0.200) -> list[tuple[float, float]]:
    """A hip iron's side view, (up the hip, up), as a closed outline t thick: a bar `run` long on the hip, turned up at
    its foot by `rise` and rolled outwards, away from the tile, in a scroll whose radius tightens from r0 to r1."""
    line = [(run, t / 2), (-t / 2, t / 2), (-t / 2, t / 2 + rise)]  # the centre line: along the bar, then up
    cx, cy = -t / 2 - r0, t / 2 + rise
    steps = 24
    for i in range(1, steps + 1):
        f = i / steps
        a = math.radians(turn * f)
        r = r0 + (r1 - r0) * f
        line.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    left, right = [], []
    for i, p in enumerate(line):  # offset each side by half the thickness, mitred at the corners
        d = []
        for q, s_ in ((line[i - 1], 1) if i else (None, 0), (line[i + 1], -1) if i < len(line) - 1 else (None, 0)):
            if q is not None:
                e = _unit((s_ * (p[0] - q[0]), s_ * (p[1] - q[1])))
                d.append((-e[1], e[0]))
        nx, ny = _unit((sum(x for x, _ in d), sum(y for _, y in d)))
        k = (t / 2) / max(0.5, nx * d[0][0] + ny * d[0][1])
        left.append((p[0] + nx * k, p[1] + ny * k))
        right.append((p[0] - nx * k, p[1] - ny * k))
    return left + right[::-1]


def _hip_iron(run: dict, origin, u, v, w, planes: list, colors: dict) -> list[dict]:
    """A hip iron at a hip's foot: a 40 x 6 mm bar on the hip, under the first tile, its end turned up in front of the
    tile's end (`planes`, the foot's) and rolled into a scroll (_scroll), clear of the end however it leans."""
    if any(abs(_dot(n, u)) < 1e-9 for n, _ in planes):
        return []
    sec = _scroll()  # (up the hip, up)
    top = max(h for _, h in sec)
    pick = min if run["foot"] == 1 else max  # on the hip's line, the end stops at the nearest of its planes
    face = [pick((off - _dot(n, tuple(origin[c] + w[c] * h for c in range(3)))) / _dot(n, u) for n, off in planes)
            for h in (0.0, top)]  # the end, low and high
    s_foot = max(face) if run["foot"] == 1 else min(face)  # its upturn in front of the end all the way up
    base = tuple(origin[c] + u[c] * s_foot for c in range(3))
    along = u if run["foot"] == 0 else tuple(-c for c in u)  # up the hip: a run's foot is its start or its end
    a, b = [], []
    for s_, h in sec:
        q = tuple(base[c] + along[c] * s_ + w[c] * h for c in range(3))
        a.append(tuple(round(q[c] - v[c] * 0.020, 6) for c in range(3)))
        b.append(tuple(round(q[c] + v[c] * 0.020, 6) for c in range(3)))
    k = len(sec)
    faces = [{"outer": a}, {"outer": b[::-1]}] + [{"outer": [a[(i + 1) % k], a[i], b[i], b[(i + 1) % k]]} for i in range(k)]
    return [{"name": "Hip iron", "material": "Galvanised steel", "color": colors.get("Galvanised steel") or OWN_MATERIALS["Galvanised steel"]["color"],
             "faces": outward(faces)}]


# ---------------------------------------------------------------------------
# The finial on a cone's apex
# ---------------------------------------------------------------------------
#
# Where a curved wall's cone comes to its point at the top of the roof (a round plan's apex, or a wing's round end with
# its ridge running in), a terracotta finial sits on it: a bonnet over the apex with a bead round its foot, a collar, a
# stem, four scrolls and a spire. It is turned about the apex's plumb line, then cut away under the tiles' top surface
# (so it follows the roof whichever way it falls there) and round the ridge tiles running into it (so it sits over
# their end, as a finial bedded on them does). Made with manifold3d; without it, no finial.

try:
    import manifold3d as _m3d
    import numpy as _np
except ImportError:  # pragma: no cover - the roof is built without finials
    _m3d = None
FINIAL_SEGMENTS = 48  # the flats round a turned finial


def cone_apexes(st: dict) -> list[dict]:
    """The points at the top of the roof where a cone's creases meet: {at (plan), z (the tiles' top there), slopes (those
    meeting there)}. A cone whose apex has a hip running up from it (a rounded corner's) has none."""
    plan = as_plan(st)
    creases, lines = {}, {}
    for slope in plan["slopes"]:
        for loop in slope["loops"]:
            for e in loop:
                if e["kind"] != "line":
                    continue
                for p, q in ((e["a"], e["b"]), (e["b"], e["a"])):
                    key = tuple(round(c, 6) for c in p)
                    lines.setdefault(key, []).append((slope, q))
                    if e.get("line") == "crease":
                        creases[key] = creases.get(key, 0) + 1
    out = []
    for key, count in creases.items():
        if count < 4:  # each crease is counted once from each of its two slopes: two creases at least
            continue
        meeting = lines[key]
        z = max(_top_plane(plan, slope)[0](key) for slope, _ in meeting)
        if any(_top_plane(plan, slope)[0](q) > _top_plane(plan, slope)[0](key) + 1e-6 for slope, q in meeting):
            continue  # a line runs up from it: not the top
        slopes = list({id(slope): slope for slope, _ in meeting}.values())
        out.append({"at": key, "z": z, "slopes": slopes})
    return out


def _finial_profile(r_base: float, h_bonnet: float, depth: float, tan: float) -> list[tuple[float, float]]:
    """A finial's outline to be turned, (out from its axis, up from the apex), anticlockwise: from its axis deep under
    the roof out to its foot, up a rounded bead standing on the cone (tan: the roof's pitch) and the bonnet to a collar,
    a stem tapering a little, and a block the scrolls and the spire stand on."""
    foot = -r_base * tan  # the cone's surface under the bead
    bead = 0.016
    collar = h_bonnet
    stem = collar + 0.028
    cap = stem + 0.100
    roll = [(r_base - bead + bead * math.cos(a), foot + bead + bead * math.sin(a))
            for a in (math.radians(d) for d in (-30, 0, 30, 60, 90))]  # the bead's round, on the cone
    return [(0.0, -depth), (r_base, -depth), (r_base, foot)] + roll[1:] + [
        (0.050, collar), (0.062, collar + 0.004), (0.062, stem - 0.004), (0.052, stem),  # the collar
        (0.040, stem), (0.034, cap),  # the stem
        (0.052, cap), (0.052, cap + 0.050), (0.0, cap + 0.050)]


def _fleur_scroll(rise: float = 0.100, width: float = 0.036):
    """One of a finial's four scrolls, as a manifold3d solid on the +x side of the axis, its foot at z = 0 (on the
    collar): a strap up the stem, bowed a little outwards, running into a volute at the top that leans on the stem
    under the block (`rise` up), its turns wound close so it reads near solid, `width` thick across."""
    ex, ey = 0.048, rise * 0.72  # the volute's eye, out from the axis and up from the collar
    turn, r0, r1 = 500.0, 0.018, 0.004  # how far it winds (degrees) and its radius at the stem and at the eye
    a0 = 150.0  # it starts on the stem, up and in from the eye
    steps = 40
    line, breadth = [], []
    for i in range(steps + 1):
        f = i / steps
        a = math.radians(a0 - turn * f)  # over the top, outwards, down, back in and round again to the eye
        r = r0 + (r1 - r0) * f
        line.append((ex + r * math.cos(a), ey + r * math.sin(a)))
        breadth.append(0.0115 + (0.006 - 0.0115) * f)  # nearly the turns' pitch: they all but touch
    line.insert(0, (0.024, line[0][1]))  # into the stem, so it holds on across its whole width
    breadth.insert(0, breadth[0])
    discs = [_m3d.CrossSection.circle(w / 2, 16).translate(q) for q, w in zip(line, breadth)]
    band = _m3d.CrossSection.circle(0.0045, 16).translate((ex, ey))  # the eye, solid
    for d0, d1 in zip(discs, discs[1:]):
        band = band + _m3d.CrossSection.batch_hull([d0, d1])
    # the strap: its inside buried in the stem, its outside bowed out between the collar and the volute
    top = ey - 0.011
    outside = [(0.044 + 0.007 * math.sin(math.pi * k / 12), top * k / 12) for k in range(13)]
    strap = [(0.024, -0.003), (0.046, -0.003)] + outside[1:] + [(0.038, top + 0.006), (0.024, top + 0.006)]
    band = band + _m3d.CrossSection([strap])
    # (out, up) on the section, extruded across: turned so up is up and the extrusion runs across the strap
    return band.extrude(width).translate((0.0, 0.0, -width / 2)).rotate((90.0, 0.0, 0.0))


def _finial_cavity(r_base: float, h_bonnet: float, depth: float, tan: float, wall: float = 0.015) -> list[tuple[float, float]]:
    """The hollow inside a finial's bonnet, to be turned: from deep under the roof up inside the bonnet, `wall` in from
    its outside, to just under the collar (the stem above is solid)."""
    foot = -r_base * tan
    lo, hi = (r_base - 0.016, foot + 0.032), (0.050, h_bonnet)  # the bonnet's straight run, as in _finial_profile
    dx, dz = hi[0] - lo[0], hi[1] - lo[1]
    n = (-dz / math.hypot(dx, dz) * wall, dx / math.hypot(dx, dz) * wall)  # in and down from its outside
    a, b = (lo[0] + n[0], lo[1] + n[1]), (hi[0] + n[0], hi[1] + n[1])
    return [(0.0, -depth - 0.1), (a[0], -depth - 0.1), a, b, (0.0, b[1])]


def _mend_slivers(pts, tris: list[list[int]], least: float = 1e-10) -> list[list[int]]:
    """A closed triangle mesh with no sliver (a triangle whose corners all but lie in a line, which Lapin takes as a
    face of no area): each is flipped with its neighbour across its longest edge. Its middle corner lies on that edge,
    so the two new triangles cover just what the two old ones did, and the mesh stays closed."""
    tris = [list(t) for t in tris]

    def size(t):
        a, b, c = (pts[i] for i in t)
        return math.hypot(*_cross([b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)]))

    for _ in range(4):
        edges = {}
        for ti, t in enumerate(tris):
            for k in range(3):
                edges[(t[k], t[(k + 1) % 3])] = ti
        flipped = False
        for ti, t in enumerate(tris):
            if size(t) >= least:
                continue
            k = max(range(3), key=lambda k: math.dist(pts[t[k]], pts[t[(k + 1) % 3]]))
            u, v, w = t[k], t[(k + 1) % 3], t[(k + 2) % 3]
            ni = edges.get((v, u))
            if ni is None or ni == ti:
                continue
            n = tris[ni]
            x = next(i for i in n if i not in (u, v))
            if (w, x) in edges or (x, w) in edges:
                continue
            new_t, new_n = [u, x, w], [x, v, w]
            if size(new_t) < least or size(new_n) < least:
                continue
            tris[ti], tris[ni] = new_t, new_n
            for e in ((u, v), (v, w), (w, u), (v, u), (u, x), (x, v)):
                edges.pop(e, None)
            for t2, i2 in ((new_t, ti), (new_n, ni)):
                for j in range(3):
                    edges[(t2[j], t2[(j + 1) % 3])] = i2
            flipped = True
        if not flipped:
            break
    return [t for t in tris if size(t) >= least * 1e-2]  # none left but any with no area at all (not closing any gap)


def _manifold_of(faces: list[dict]):
    """A closed solid's faces as a manifold3d solid, or None when they do not make one."""
    pts, index, tris = [], {}, []
    for face in faces:
        poly = [tuple(p) for p in face["outer"]]
        for t in (_triangles(poly) if len(poly) > 3 else [poly]):
            ids = []
            for p in t:
                key = tuple(round(c, 7) for c in p)
                if key not in index:
                    index[key] = len(pts)
                    pts.append(key)
                ids.append(index[key])
            if len(set(ids)) == 3:
                tris.append(ids)
    if not tris:
        return None
    try:
        solid = _m3d.Manifold(_m3d.Mesh64(vert_properties=_np.array(pts, dtype=_np.float64),
                                          tri_verts=_np.array(tris, dtype=_np.uint64)))
    except Exception:  # noqa: BLE001
        return None
    return None if solid.status() != _m3d.Error.NoError or solid.is_empty() else solid


def _run_envelope(f: dict, hc: float, r_out: float, origin):
    """The space a ridge run's tiles take and all under them down into the roof: its tiles' outer half circle closed
    straight down, along the whole run and a little past its ends, as a manifold3d solid about `origin`."""
    pa, u, v, w = f["pa"], f["u"], f["v"], f["w"]
    r = r_out + 0.002
    section = [(r * math.cos(math.pi * i / 24), hc + r * math.sin(math.pi * i / 24)) for i in range(25)]
    section += [(-r, -1.0), (r, -1.0)]  # anticlockwise across the run
    n = len(section)
    pts = []
    for s_ in (-0.05, f["length"] + 0.05):
        pts += [tuple(pa[c] + v[c] * x + w[c] * y + u[c] * s_ - origin[c] for c in range(3)) for x, y in section]
    tris = [(0, k + 1, k) for k in range(1, n - 1)] + [(n, n + k, n + k + 1) for k in range(1, n - 1)]
    for k in range(n):
        j = (k + 1) % n
        tris += [(k, j, n + j), (k, n + j, n + k)]
    if _dot(_cross(v, w), u) < 0:  # a left-handed frame turns the faces inside out
        tris = [(a, c, b) for a, b, c in tris]
    return _m3d.Manifold(_m3d.Mesh64(vert_properties=_np.array(pts, dtype=_np.float64), tri_verts=_np.array(tris, dtype=_np.uint64)))


def finial_parts(st: dict, colors: dict | None = None) -> list[dict]:
    """A finial on each cone's apex at the top of the roof (cone_apexes), cut round the ridge tiles running into it: a
    part each, in the ridge tiles' material."""
    ridge = st.get("ridge") or {}
    if _m3d is None or not ridge.get("on") or not ridge.get("finial", True) or not is_plan(st):
        return []
    colors = colors or {}
    plan = as_plan(st)
    plan.setdefault("ridge", ridge)
    material = ridge.get("material") or RIDGE_MATERIAL
    color = colors.get(material) or layer_color(st["layers"][-1], colors)
    tan = math.tan(math.radians(st["pitch"]))
    r_base = max(0.160, ridge.get("width", 0.25) / 2 + 0.050)
    # the bonnet stands clear of a ridge tile's top where one runs in
    h_tile = (_tile_centre(plan, tan) + ridge.get("width", 0.25) / 2) if ridge.get("width") else 0.0
    h_bonnet = max(0.130, h_tile + 0.060)
    depth = r_base * tan + h_tile + 0.300
    apexes = cone_apexes(st)
    if not apexes:
        return []
    r_out = ridge.get("width", 0.25) / 2
    lay = _ridge_layout(plan)
    runs = []
    for run, f, h0 in zip(lay["runs"], lay["frames"], lay["centres"]):
        z, _ = _top_plane(plan, run["slopes"][0])
        f = dict(f, length=math.dist(f["pa"], (run["b"][0], run["b"][1], z(run["b"]))))
        runs.append((run, f, _tile_centre(plan, f["m"]) if h0 is None else h0))
    out = []
    for apex in apexes:
        (x0, y0), z0 = apex["at"], apex["z"]
        prof = _finial_profile(r_base, h_bonnet, depth, tan)
        body = _m3d.Manifold.revolve(_m3d.CrossSection([prof]), FINIAL_SEGMENTS)
        cap = max(z for _, z in prof)
        # four fleur scrolls standing on the collar, bowed up the stem into a volute under the block
        scroll = _fleur_scroll(rise=0.100)
        for k in range(4):
            body = body + scroll.rotate((0.0, 0.0, 90.0 * k)).translate((0.0, 0.0, cap - 0.150))
        spire = _m3d.Manifold.cylinder(0.230, 0.046, 0.008, 8).translate((0.0, 0.0, cap))
        body = body + spire
        # hollow, as a terracotta finial is: a wall round the bonnet, open underneath where it sits on the tiles
        body = body - _m3d.Manifold.revolve(_m3d.CrossSection([_finial_cavity(r_base, h_bonnet, depth, tan)]), FINIAL_SEGMENTS)
        # cut to the tiles' top: under every slope meeting at the apex (the roof falls away from it every way)
        under = _m3d.Manifold.cylinder(depth + 1.0, r_base + 0.05, r_base + 0.05, FINIAL_SEGMENTS).translate((0.0, 0.0, -depth - 0.5))
        for slope in apex["slopes"]:
            _, n = _top_plane(plan, slope)
            under = under.trim_by_plane((-n[0], -n[1], -n[2]), 0.0)  # keep n · p <= 0: under the slope's top
        body = body - under
        for run, f, hc in runs:  # round the ridge tiles running in
            if min(math.dist(run["a"], (x0, y0)), math.dist(run["b"], (x0, y0))) < r_base + 0.1:
                body = body - _run_envelope(f, hc, r_out, (x0, y0, z0))
        body = body.simplify(5e-4)
        if body.is_empty():
            continue
        mesh = body.to_mesh64()
        # its points made one within a tenth of a millimetre where it will stand, as Lapin stores them, then mended
        pts, index, tris = [], {}, []
        ix = []
        for q in mesh.vert_properties:
            key = tuple(round(float(q[k]) + o, 4) for k, o in enumerate((x0, y0, z0)))
            if key not in index:
                index[key] = len(pts)
                pts.append(key)
            ix.append(index[key])
        for t in mesh.tri_verts.tolist():
            t = [ix[i] for i in t]
            if len(set(t)) == 3:
                tris.append(t)
        faces = [{"outer": [pts[i] for i in t]} for t in _mend_slivers(pts, tris)]
        out.append({"name": "Finial", "material": material, "color": color, "faces": faces})
    return out


def roof_parts(st: dict, colors: dict[str, str] | None = None) -> list[dict]:
    """The roof as Lapin takes it: one part per layer, each a closed solid of its own material."""
    frame = None if is_plan(st) else frame_of(st)
    colors = colors or {}
    parts = []
    for i, layer in enumerate(st["layers"]):
        shells = plan_layer_shells(st, i) if frame is None else [layer_faces(st, i, frame)]
        part = {"name": layer["name"], "color": layer_color(layer, colors), "faces": shells[0] if shells else []}
        if layer.get("material"):
            part["material"] = layer["material"]
        if i == st["rafter"] and (st.get("fill") or {}).get("on"):
            # The rafter zone in pieces round the insulation, and the insulation, a part for each piece of each slope:
            # no two parts overlap, so a section draws each once, and each is a closed solid of its own.
            fill = st["fill"]
            for shell in rafter_shells(st):
                parts.append(dict(part, faces=shell))
            for shell in plan_fill_shells(st):
                parts.append({"name": fill["name"], "color": colors.get(fill["material"]) or ROLE_COLORS["insulation"],
                              "material": fill["material"], "faces": shell})
            continue
        parts += [dict(part, faces=shell) for shell in shells]
        if i == 0:  # the lowest finish mitred over the gable walls' plaster
            parts += [dict(part, faces=shell) for shell in gable_mitres(st)]
    top = st["layers"][-1]
    for shell in plan_gablet_infills(st):  # tile-hung, as the roof's top layer
        infill = {"name": "Gablet infill", "color": layer_color(top, colors), "faces": shell}
        if top.get("material"):
            infill["material"] = top["material"]
        parts.append(infill)
    return parts


def own_materials(st: dict, snap: dict) -> bool:
    """Make the materials of Concept Roof's own that the roof's layers name, where the project has none of that name;
    one the project has (Lapin makes a material the moment a roof's layers name it) takes their look in sections and
    elevations unless it has a look of its own there. Returns whether anything changed."""
    have = {n["name"]: n["id"] for n in snap["nodes"] if n["type"] == "IfcMaterial"}
    changed = False
    names = [layer.get("material") for layer in st["layers"]] + [(st.get("plate") or {}).get("material")]
    if (st.get("fill") or {}).get("on"):
        names.append(st["fill"]["material"])
    ridge = st.get("ridge") or {}
    if ridge.get("on"):
        names += [ridge.get("material") or RIDGE_MATERIAL, "Softwood" if ridge.get("fixing", "dry") == "dry" else "Mortar"]
        names += ["Galvanised steel"] if ridge.get("iron") else []
    colors = material_colors(snap)
    for name in dict.fromkeys(names):
        spec = OWN_MATERIALS.get(name or "")
        if not spec:
            continue
        if name not in have:
            color = spec["color"]
            if name == RIDGE_MATERIAL:  # the ridge in the roof's own colour
                color = colors.get(st["layers"][-1].get("material") or "") or color
            created = plain(lapin.material.create(name=name, color=color))
            colors[name] = color
            if spec["graphics"]:
                lapin.material.update(id=created["id"] if isinstance(created, dict) else created, **spec["graphics"])
            changed = True
        elif spec.get("regrey") and (colors.get(name) or "").lower() == LAPIN_GREY:
            lapin.material.update(id=have[name], color=spec["color"])
            colors[name] = spec["color"]  # the ridge, made after, in the tiles' colour
            changed = True
        elif spec["graphics"] and not any(kind in plain(lapin.model[have[name]].attrs) for kind in spec["graphics"]):
            lapin.material.update(id=have[name], **spec["graphics"])
            changed = True
    return changed


def build(st: dict, roof_id: str | None = None, follow: bool = True) -> str:
    """Build the roof from its settings, or rebuild `roof_id` in place. Returns the roof's id.

    The roof's edge is drawn on its storey's plan as a dashed outline; with `follow`, Lapin is set to build the roof
    again whenever that outline is edited (a project script, run by a watch on the outlines)."""
    problems = check(st)
    if problems:
        raise ConceptRoofError(" ".join(problems))
    snap = snapshot()
    if own_materials(st, snap):
        snap = snapshot()
    colors = material_colors(snap)
    standing = {n["id"] for n in snap["nodes"]}
    frame = None if is_plan(st) else frame_of(st)
    parts = [dict(part, faces=for_lapin(part["faces"])) for part in roof_parts(st, colors)]
    if roof_id:
        lapin.set_body(roof_id, {"parts": parts})
    else:
        made = plain(lapin.create_body("IfcRoof", {"parts": parts}, storey=st["storey"], name="Concept Roof",
                                       owner=OWNER, attrs={"conceptRoof": str(VERSION)}, type=st.get("roof_type")))
        if not made.get("closed"):
            raise ConceptRoofError("Lapin did not take the roof as a closed solid: " + "; ".join(made.get("notes") or []))
        roof_id = made["id"]

    plates = st.setdefault("made", {})  # each eave's wall plate is an element of its own: a timber member
    keys = plate_keys(st)
    for key in [k for k in plates if k not in keys]:  # plates of eaves this roof no longer has
        if plates[key] in standing:
            lapin.element.delete(ids=[plates[key]])
        del plates[key]
    for key in keys:
        faces = plate_faces(st, key, frame) if frame else plan_plate_faces(st, int(key[1:]))
        old = plates.get(key) if plates.get(key) in standing else None
        if faces:
            material = st["plate"].get("material") or "Softwood"
            body = {"parts": [{"name": "Wall plate", "material": material, "color": colors.get(material) or ROLE_COLORS["structure"], "faces": for_lapin(faces)}]}
            if old:
                lapin.set_body(old, body)
            else:
                plates[key] = plain(lapin.create_body("IfcMember", body, storey=st["storey"], name="Wall plate", owner=OWNER,
                                                      attrs={"conceptRoof": roof_id}))["id"]
        else:
            if old:
                lapin.element.delete(ids=[old])
            plates.pop(key, None)
    build_ridge(st, roof_id, colors, standing)

    try:
        draw_overhangs(st)
    except Exception as e:  # noqa: BLE001 - an edition without drafting: the roof is built all the same
        print(f"Concept Roof: the overhang outline could not be drawn on the plan ({e}).")
    stored = {k: v for k, v in st.items() if k != "sketch"}
    lapin.element.set_param(id=roof_id, name="Settings", pset=PSET, kind="text", value=json.dumps(stored))
    if st.get("sketch"):
        # The sketch goes first: while it stands, its walls already reach its underside, and Lapin would then take
        # them past the new roof's underside (which is at the same height) to the next surface up.
        lapin.element.delete(ids=[st["sketch"]])
    fit_walls(st, roof_id)
    if follow:
        install_follow()
    return roof_id


def build_ridge(st: dict, roof_id: str, colors: dict, standing: set) -> None:
    """The ridge and hip tiles as an element of their own (a roof covering, with what holds them as its parts), made
    or changed in place, or removed when the roof has none. Being over the roof, they cut no walls."""
    old = st.get("ridge_made") if st.get("ridge_made") in standing else None
    parts = [dict(part, faces=for_lapin(part["faces"])) for part in ridge_parts(st, colors)]
    if not parts:
        if old:
            lapin.element.delete(ids=[old])
        st.pop("ridge_made", None)
    elif old:
        lapin.set_body(old, {"parts": parts})
    else:
        st["ridge_made"] = plain(lapin.create_body("IfcCovering", {"parts": parts}, storey=st["storey"], name="Ridge and hip tiles",
                                                   owner=OWNER, predefined_type="ROOFING", attrs={"conceptRoof": roof_id}))["id"]


def fit_walls(st: dict, roof_id: str) -> None:
    """The walls under the roof cropped to it, skin by skin, with Solid Operations' Subtract all above.

    Each wall is let go of any roof, raised past the ridge, and cut away above the roof's lowest surface and its wall
    plates: so every skin follows the slope across the wall's thickness, the skin under a plate stops under it, and
    the gable walls rise to the verge. The cuts are made again at every rebuild.
    """
    walls = sorted({w["id"] for w in (st.get("walls") or {}).values()})
    if not walls:
        return
    if so is None:
        raise ConceptRoofError("Concept Roof needs the Solid Operations library to fit the walls to the roof. Install it with: "
                               "pip install --user git+https://github.com/JakeWhiteArchitecture/solid-operations")
    for cutter in so.cutters():  # this roof's cuts from before
        if roof_id in (cutter["owner"] or ""):
            so.remove_cutters(cutter["owner"])
    snap = snapshot()
    storeys = {n["id"]: float((n.get("props") or {}).get("elevation") or 0) for n in snap["nodes"] if n["type"] == "IfcBuildingStorey"}
    rise = plan_ridge_height(st) if is_plan(st) else frame_of(st)["span"] / 2 * math.tan(math.radians(st["pitch"]))
    ridge = st["base_z"] + rise
    top = ridge + sum(layer["thickness"] for layer in st["layers"]) / math.cos(math.radians(st["pitch"])) + 0.3
    nodes = {n["id"]: n for n in snap["nodes"]}
    bases = {}  # read from the one snapshot: each lapin.model[...] after a change fetches the whole model again
    for wall in walls:
        node = nodes.get(wall)
        if node is None:  # not in the snapshot: asked for on its own
            element = lapin.model[wall]
            storey, offset = element.storey, plain(element.attrs).get("baseOffset")
        else:
            storey, offset = node.get("storeyId"), (node.get("props") or {}).get("baseOffset")
        bases[wall] = storeys.get(storey, 0.0) + float(offset or 0)
    with lapin.batch("Fit the walls"):  # one change: Lapin works each wall out again once
        for wall in walls:
            lapin.architecture.clear_layer_extents(id=wall)
            lapin.architecture.detach_from_roof(ids=[wall], mode="none")
            lapin.element.update(id=wall, attrs={"height": round(top - bases[wall], 4)})
    so.above(walls, [roof_id] + list((st.get("made") or {}).values()))


# ---------------------------------------------------------------------------
# 3b. The overhangs on the plan
# ---------------------------------------------------------------------------
#
# Each Concept Roof draws its edge on its storey's plan: a dashed outline on a layer of its own, each side at that
# edge's overhang. Move a side (or a corner) with Lapin's grips, and the roof is built again with those overhangs:
# a project script of Concept Roof's own, which Lapin runs again whenever one of the outlines changes.

OVERHANG_LAYER = "CONCEPT ROOF OVERHANGS"
FOLLOW_SCRIPT = "concept_roof_follow.py"


def overhang_outline(st: dict) -> list[tuple[float, float]]:
    """The roof's edge on plan, a point for each corner of its outline: corner k starts edge k."""
    plan = as_plan(st)
    n = len(plan["outline"])
    lines = []
    for k in range(n):
        o, d, m = edge_frame(plan, k)
        key = f"e{k}"
        wall = (plan.get("walls") or {}).get(key)
        h = (wall["outer"] if wall else 0.0) - overhang_of(plan, key, plan["kinds"][k])
        lines.append(((o[0] + m[0] * h, o[1] + m[1] * h), d))
    return [tuple(round(c, 6) for c in _meet(*lines[k - 1], *lines[k])) for k in range(n)]


def draw_overhangs(st: dict) -> None:
    """Draw (or move) the roof's dashed outline on its storey's plan."""
    pts = [list(p) for p in overhang_outline(st)]
    try:
        lapin.drafting.set_layer(name=OVERHANG_LAYER, color="#e07a4f", line_type="dashed")
    except Exception:  # noqa: BLE001 - a layer of this name already set up by the user: theirs stays
        pass
    shape = {"type": "polyline", "pts": pts, "closed": True}
    draft = st.get("overhang_draft")
    standing = draft and any(n["id"] == draft for n in snapshot()["nodes"])
    if standing:
        lapin.drafting.update_draft(id=draft, shape=shape)
    else:
        st["overhang_draft"] = plain(lapin.drafting.draw(view_id="plan:" + st["storey"], layer=OVERHANG_LAYER, shape=shape))["ids"][0]
    st["overhang_pts"] = pts


def overhangs_from(st: dict, pts: list) -> bool:
    """Each edge's overhang from the outline as the user left it: how far out its side lies (the mean of its two ends,
    so a corner dragged on its own moves both its sides). Returns whether anything changed."""
    plan = st
    n = len(plan["outline"])
    if len(pts) != n:
        return False
    changed = False
    own = plan.setdefault("overhangs", {})
    for k in range(n):
        frame = edge_frame(plan, k)
        key = f"e{k}"
        wall = (plan.get("walls") or {}).get(key)
        h = (h_of(frame, pts[k]) + h_of(frame, pts[(k + 1) % n])) / 2
        value = round(min(max((wall["outer"] if wall else 0.0) - h, 0.0), 2.0), 4)
        if abs(value - overhang_of(plan, key, plan["kinds"][k])) > 0.0005:
            own[key] = value
            changed = True
    return changed


def own_source() -> str | None:
    """This file's code: from the file, or, run from Lapin's Script panel, from the copy Python keeps of it."""
    try:
        return pathlib.Path(__file__).read_text(encoding="utf-8")  # noqa: F821 - not defined when run from the panel
    except Exception:  # noqa: BLE001
        pass
    for entry in list(linecache.cache.values()):
        lines = entry[2] if len(entry) > 2 else None
        if lines and any(line.startswith("def concept_roof_tool(") for line in lines):
            return "".join(lines)
    return None


def concept_roofs(snap: dict | None = None) -> list[tuple[str, dict]]:
    """Every Concept Roof in the model, with its settings."""
    snap = snap or snapshot()
    out = []
    for node in snap["nodes"]:
        if node["type"] == "IfcRoof":
            attrs = plain(lapin.model[node["id"]].attrs)
            if is_concept_roof(attrs) and (st := stored_settings(attrs)):
                out.append((node["id"], upgrade(st)))
    return out


def install_follow() -> None:
    """Save Concept Roof as a project script and have Lapin run it again when an overhang outline changes."""
    code = own_source()
    if not code:
        print("Concept Roof: editing the overhangs on the plan needs this tool's own code, which could not be read here.")
        return
    full = 'CONCEPT_ROOF_MODE = "follow"\n' + code
    try:
        listed = plain(lapin.query("scripting.list", {})) or []
        listed = listed.get("scripts", listed) if isinstance(listed, dict) else listed
        had = next((x for x in listed if isinstance(x, dict) and x.get("name") == FOLLOW_SCRIPT), None)
        if had is None or had.get("sha256") != hashlib.sha256(full.encode("utf-8")).hexdigest():
            args = {"name": FOLLOW_SCRIPT, "code": full, "description": "Concept Roof: builds a roof again when its overhang outline is edited on the plan."}
            if had:
                args["id"] = had["id"]
            lapin.scripting.save(**args)
        try:
            lapin.call("script.trust", {"sha256": hashlib.sha256(full.encode("utf-8")).hexdigest()})
        except Exception:  # noqa: BLE001 - a guest, or an older Lapin: Lapin asks the user before its first run instead
            pass
        drafts = [st["overhang_draft"] for _, st in concept_roofs() if st.get("overhang_draft")]
        lapin.scripting.watch(name=FOLLOW_SCRIPT, ids=drafts)
    except Exception as e:  # noqa: BLE001
        print(f"Concept Roof: Lapin could not be set to follow the overhang outlines ({e}).")


def follow() -> None:
    """Build again every Concept Roof whose overhang outline was edited on the plan."""
    snap = snapshot()
    standing = {n["id"] for n in snap["nodes"]}
    for roof_id, st in concept_roofs(snap):
        draft = st.get("overhang_draft")
        if not draft or draft not in standing:
            continue
        shape = plain(lapin.model[draft].attrs).get("shape") or {}
        pts = [tuple(p) for p in shape.get("pts") or []]
        drawn = [tuple(p) for p in st.get("overhang_pts") or []]
        if len(pts) == len(drawn) and all(abs(a[0] - b[0]) < 1e-5 and abs(a[1] - b[1]) < 1e-5 for a, b in zip(pts, drawn)):
            continue
        if len(pts) != len(st["outline"]):
            print("Concept Roof: an overhang outline keeps one corner for each corner of the roof; it is drawn again as it was.")
            build(st, roof_id, follow=False)
            continue
        to_plan(st)
        overhangs_from(st, pts)
        build(st, roof_id, follow=False)
        print(f"Concept Roof: {roof_id} built again with its overhangs from the plan.")


def starting_point() -> tuple[dict, str | None]:
    """What the tool was run on: the settings to open the wizard with, and the Concept Roof to rebuild (none for a new one)."""
    snap = snapshot()
    kinds = {n["id"]: n for n in snap["nodes"]}
    selected = [e.id for e in lapin.selection()]
    roofs = [i for i in selected if kinds.get(i, {}).get("type") == "IfcRoof"]
    walls = [i for i in selected if kinds.get(i, {}).get("type") == "IfcWall"]
    if not roofs and len(walls) >= 2:  # walls alone: the roof read from them (a curved wall's arc its own)
        return walls_settings(walls), None
    if not roofs:  # nothing selected: the only roof in the model will do
        roofs = [n["id"] for n in snap["nodes"] if n["type"] == "IfcRoof"]
        if len(roofs) != 1:
            raise ConceptRoofError("Select a roof first (one drawn with Lapin's Roof tool, or a Concept Roof to change), "
                                   "or the walls round the building.")
    roof_id = roofs[0]
    attrs = plain(lapin.model[roof_id].attrs)
    if is_concept_roof(attrs):
        st = stored_settings(attrs)
        if not st:
            raise ConceptRoofError("This Concept Roof has lost its settings and cannot be reopened.")
        upgrade(st)
        if walls:
            find_walls(st, walls, snap)
        return st, roof_id
    if attrs.get("scriptOwned"):
        raise ConceptRoofError("That roof was made by another script.")
    return sketch_settings(roof_id, walls), None


# ---------------------------------------------------------------------------
# 4. Diagrams (drawn on a tkinter canvas)
# ---------------------------------------------------------------------------

THEMES = {
    "graphite": {"bg": "#161513", "panel": "#1c1b19", "raised": "#22201d", "ink": "#e9e4da", "quiet": "#a39b8c", "rule": "#34312c",
                 "strong": "#4a463f", "accent": "#e07a4f", "on_accent": "#1c1b19", "wash": "#3a2c24"},
    "paper": {"bg": "#f6f3ec", "panel": "#fdfbf7", "raised": "#ffffff", "ink": "#1e2a3a", "quiet": "#6b6357", "rule": "#e2dccf",
              "strong": "#d6cebf", "accent": "#b5532d", "on_accent": "#ffffff", "wash": "#f1e3d9"},
}


def blend(color: str, onto: str, share: float) -> str:
    """A colour laid over another at a strength between 0 and 1, so material colours sit quietly on either theme."""
    a = [int(color[k:k + 2], 16) for k in (1, 3, 5)]
    b = [int(onto[k:k + 2], 16) for k in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x * share + y * (1 - share)) for x, y in zip(a, b))


class Fit:
    """Fits a drawing in metres into a canvas in pixels, keeping its proportions; y points up."""

    def __init__(self, canvas, box: tuple[float, float, float, float], margin: int = 34):
        self.canvas = canvas
        w, h = int(canvas["width"]), int(canvas["height"])
        x0, y0, x1, y1 = box
        self.k = min((w - 2 * margin) / max(x1 - x0, 1e-6), (h - 2 * margin) / max(y1 - y0, 1e-6))
        self.ox = (w - self.k * (x1 - x0)) / 2 - self.k * x0
        self.oy = (h + self.k * (y1 - y0)) / 2 + self.k * y0

    def xy(self, x: float, y: float) -> tuple[float, float]:
        return self.ox + self.k * x, self.oy - self.k * y

    def poly(self, points, **kw):
        flat = [c for p in points for c in self.xy(*p)]
        return self.canvas.create_polygon(*flat, **kw)

    def line(self, a, b, **kw):
        return self.canvas.create_line(*self.xy(*a), *self.xy(*b), **kw)

    def text(self, at, text, **kw):
        return self.canvas.create_text(*self.xy(*at), text=text, **kw)

    def dim(self, a, b, label, theme):
        """A dimension line between two points on one level, in the accent colour, with its label over it."""
        (ax, ay), (bx, by) = self.xy(*a), self.xy(*b)
        c = self.canvas
        c.create_line(ax, ay, bx, by, fill=theme["accent"], width=2)
        for x in (ax, bx):
            c.create_line(x, ay - 5, x, ay + 5, fill=theme["accent"], width=2)
        c.create_text((ax + bx) / 2, ay - 11, text=label, fill=theme["ink"], font=("TkDefaultFont", 8))


def draw_plan(canvas, st: dict, theme: dict) -> list[tuple[int, tuple[float, float], tuple[float, float]]]:
    """The roof in plan: an arrow and the pitch on each eave, a G on each gable, the ridges, hips and valleys.
    Returns the edges, for clicks."""
    canvas.delete("all")
    outline = st["outline"]
    n = len(outline)
    xs, ys = [p[0] for p in outline], [p[1] for p in outline]
    pad = 0.18 * max(max(xs) - min(xs), max(ys) - min(ys))
    fit = Fit(canvas, (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad))
    fit.poly(outline, fill=theme["wash"], outline=theme["strong"], width=1)
    if is_plan(st):
        for line in st.get("lines") or []:
            fit.line(line["a"], line["b"], fill=theme["ink"] if line["kind"] == "ridge" else theme["quiet"], width=2 if line["kind"] == "ridge" else 1)
    else:
        try:
            frame = frame_of(st)
            mid = frame["span"] / 2
            (ox, oy), (ux, uy), (vx, vy) = frame["origin"], frame["u"], frame["v"]
            fit.line((ox + mid * vx, oy + mid * vy), (ox + mid * vx + frame["length"] * ux, oy + mid * vy + frame["length"] * uy),
                     fill=theme["ink"], width=2)
        except ConceptRoofError:
            pass
    edges = []
    for k in range(n):
        a, b = outline[k], outline[(k + 1) % n]
        eave = st["kinds"][k] == "eave"
        fit.line(a, b, fill=theme["accent"] if eave else theme["ink"], width=3)
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        _, _, (ix, iy) = edge_frame(st, k)  # into the roof
        px, py = fit.xy(mx, my)
        if eave:
            canvas.create_line(px + ix * 12, py - iy * 12, px + ix * 40, py - iy * 40, fill=theme["accent"], width=2, arrow="last")
            if n <= 4 or k == edge_key_index(st):
                canvas.create_text(px + ix * 54, py - iy * 54, text=f"{st['pitch']:g}°", fill=theme["ink"], font=("TkDefaultFont", 9))
        else:
            canvas.create_text(px + ix * 22, py - iy * 22, text="G", fill=theme["ink"], font=("TkDefaultFont", 11, "bold"))
        form = ((st.get("ends") or {}).get(f"e{k}") or {}).get("form")
        if form in ("half", "gablet"):
            canvas.create_text(px - ix * 16, py + iy * 16, text="½H" if form == "half" else "Gt", fill=theme["accent"], font=("TkDefaultFont", 9, "bold"))
        edges.append((k, fit.xy(*a), fit.xy(*b)))
    try:
        ends = sorted(roof_ends(st).values(), key=lambda e: e["edge"])
    except (ConceptRoofError, ValueError, KeyError, ZeroDivisionError):
        ends = []
    for number, end in enumerate(ends, 1):  # End 1, End 2, … as the Roof step lists them, just outside their edge
        k = end["edge"]
        a, b = outline[k], outline[(k + 1) % n]
        _, _, (ix, iy) = edge_frame(st, k)
        px, py = fit.xy((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        cx, cy = px - ix * 24, py + iy * 24
        canvas.create_oval(cx - 10, cy - 10, cx + 10, cy + 10, fill=theme["panel"], outline=theme["accent"], width=2)
        canvas.create_text(cx, cy, text=str(number), fill=theme["ink"], font=("TkDefaultFont", 9, "bold"))
    return edges


def edge_key_index(st: dict) -> int | None:
    key = edge_key(st, "eave")
    return int(key[1:]) if key and key.startswith("e") and key[1:].isdigit() else None


def edge_kind(st: dict, key: str) -> str:
    """"eave" or "gable", for a key of st["walls"]."""
    if key.startswith("e") and key[1:].isdigit():
        return st["kinds"][int(key[1:])]
    return "eave" if key.startswith("eave") else "gable"


def form_of(st: dict) -> str:
    """The roof's form in a few words, for the Review step."""
    if not is_plan(st):
        return "Gable roof"
    kinds = [line["kind"] for line in st.get("lines") or []]
    parts = [f"{len(st['slopes'])} slopes"] + [f"{kinds.count(k)} {k}{'s' if kinds.count(k) != 1 else ''}" for k in ("valley", "hip") if kinds.count(k)]
    return ", ".join(parts)


def draw_build_up(canvas, st: dict, theme: dict, colors: dict[str, str]) -> None:
    """A slice through the build-up, top layer first, to scale."""
    canvas.delete("all")
    layers = st["layers"]
    total = sum(layer["thickness"] for layer in layers)
    fit = Fit(canvas, (0, 0, max(total * 1.6, 0.4), total), margin=42)
    y = total
    for i in range(len(layers) - 1, -1, -1):
        layer = layers[i]
        t = layer["thickness"]
        rafter = i == st["rafter"]
        fit.poly([(0, y - t), (total * 0.9, y - t), (total * 0.9, y), (0, y)], fill=blend(layer_color(layer, colors), theme["panel"], 0.45),
                 outline=theme["accent"] if rafter else theme["strong"], width=2 if rafter else 1)
        label = f"{layer['name']}  {t * 1000:g}"
        if rafter and st["fill"].get("on"):  # the insulation from the underside up, the ventilated void over it
            depth = t - st["fill"]["void"]
            color = colors.get(st["fill"]["material"]) or ROLE_COLORS["insulation"]
            fit.poly([(0, y - t), (total * 0.9, y - t), (total * 0.9, y - t + depth), (0, y - t + depth)],
                     fill=blend(color, theme["panel"], 0.6), outline=theme["strong"], width=1, stipple="gray50")
            label += f"  (insulation {depth * 1000:g}, void {st['fill']['void'] * 1000:g})"
        fit.text((total * 0.95, y - t / 2), label, fill=theme["ink"], anchor="w", font=("TkDefaultFont", 9))
        y -= t


def draw_eaves(canvas, st: dict, theme: dict, colors: dict[str, str], dims: bool = True, focus: str = "eaves") -> None:
    """The eaves in section: every layer with its own end, the wall plate and its notch, over the wall's own skins.

    `focus` "plate" draws the same section close in on the head of the wall.
    """
    canvas.delete("all")
    tan = math.tan(math.radians(st["pitch"]))
    key = edge_key(st, "eave")
    wall = (st.get("walls") or {}).get(key)
    plate = plate_of(st, key)
    notch = notch_points(st, key)
    h_far = max((wall["inner"] if wall else 0.0) + 0.75, (notch[0][0] + 0.3) if notch else 0.0)
    stacks = stack(st)
    polys = []
    for i in range(len(st["layers"])):
        under, plumb = stacks[i]
        end = eave_end(st, i, wall)
        if end[0][0] < h_far:
            poly = end + [(h_far, h_far * tan + under + plumb), (h_far, h_far * tan + under)]
            polys.append((i, poly + (notch if i == st["rafter"] else [])))
    points = [p for _, poly in polys for p in poly]
    low = min(z for _, z in points) - 0.55
    left = min(h for h, _ in points) - 0.08
    box = (left, low, h_far, max(z for _, z in points) + (0.42 if dims else 0))
    if focus == "plate" and plate:
        box = (plate["h0"] - 0.42, plate["bottom"] - 0.32, plate["h1"] + 0.40, plate["top"] + 0.42)
    fit = Fit(canvas, box)
    for skin in (wall["skins"] if wall else []):
        if plate and skin["h0"] >= plate["h0"] - 0.001:  # the plate's skin, and the ones inside it, stop under the plate
            top = [(skin["h1"], plate["bottom"]), (skin["h0"], plate["bottom"])]
        elif st["rafter"] > 0 and inner_finish(wall) and skin is max(wall["skins"], key=lambda x: x["h1"]):
            (h_in, z_in), (h_back, z_back) = eave_end(st, 0, wall)  # the plaster meets the internal finish in a mitre
            top = [(h_in, z_in), (h_back, z_back)]
        else:                                            # the others run up to meet the underside of the rafter zone
            top = [(skin["h1"], skin["h1"] * tan), (skin["h0"], skin["h0"] * tan)]
        fit.poly([(skin["h0"], low), (skin["h1"], low)] + top, fill=blend(skin["color"], theme["panel"], 0.35), outline=theme["strong"], width=1)
    for i, poly in polys:
        layer = st["layers"][i]
        fit.poly(poly, fill=blend(layer_color(layer, colors), theme["panel"], 0.5), outline=theme["ink"] if i == st["rafter"] else theme["strong"], width=1)
        if i == st["rafter"] and st["fill"].get("on"):  # the insulation in it, the ventilated void left over it
            insulation = fill_cut(st, key, poly)
            if len(insulation) >= 3:
                color = colors.get(st["fill"]["material"]) or ROLE_COLORS["insulation"]
                fit.poly(insulation, fill=blend(color, theme["panel"], 0.6), outline=theme["strong"], width=1, stipple="gray50")
    if plate:
        corners = [(plate["h0"], plate["bottom"]), (plate["h1"], plate["bottom"]), (plate["h1"], plate["top"]), (plate["h0"], plate["top"])]
        fit.poly(corners, fill=blend(ROLE_COLORS["structure"], theme["panel"], 0.75), outline=theme["ink"], width=1)
        fit.line(corners[0], corners[2], fill=theme["ink"])
        fit.line(corners[1], corners[3], fill=theme["ink"])
    fit.line((0, low), (0, 0), fill=theme["quiet"], dash=(4, 3))  # the roof's outline as it was drawn
    if not dims:
        return
    if focus == "plate" and plate:  # the notch: its seat along the plate's top, its depth square to the slope
        rad = math.radians(st["pitch"])
        corner = (plate["h0"], plate["top"])
        foot = (corner[0] + plate["notch"] * math.sin(rad), corner[1] - plate["notch"] * math.cos(rad))
        fit.line(corner, (plate["h0"] + plate["seat"], plate["top"]), fill=theme["accent"], width=3)
        fit.line(corner, foot, fill=theme["accent"], width=3)
        fit.text((plate["h0"] + plate["seat"] / 2, plate["top"] + 0.07), f"seat {round(plate['seat'] * 1000)}", fill=theme["ink"], font=("TkDefaultFont", 8))
        fit.text((plate["h0"] - 0.03, plate["top"] - 0.02), f"notch {round(plate['notch'] * 1000)}", fill=theme["ink"], anchor="e", font=("TkDefaultFont", 8))
        return
    top = len(st["layers"]) - 1
    face = wall["outer"] if wall else 0.0
    level = face * tan + stacks[top][0] + stacks[top][1] + 0.14  # just over the roof at the wall's face
    edge = eave_end(st, st["rafter"], wall)[-1][0]
    if face - edge > 0.02:
        fit.dim((edge, level), (face, level), f"overhang {round((face - edge) * 1000)}", theme)
    tip = eave_end(st, top, wall)[0][0]
    if top > st["rafter"] and abs(edge - tip) > 0.005:
        fit.dim((min(tip, edge), level + 0.2), (max(tip, edge), level + 0.2), f"{round((edge - tip) * 1000)}", theme)


def draw_gable(canvas, st: dict, theme: dict, colors: dict[str, str], dims: bool = True) -> None:
    """The gable in section, cut along the ridge: every layer ends in a vertical cut, over the gable wall's skins."""
    canvas.delete("all")
    wall = (st.get("walls") or {}).get(edge_key(st, "gable"))
    far = (wall["inner"] if wall else 0.0) + 0.75
    stacks = stack(st)
    boxes = []
    for i in range(len(st["layers"])):
        under, plumb = stacks[i]
        u0 = gable_reach(st, i, wall)
        if u0 < far:
            boxes.append((i, u0, under, under + plumb))
    low = min(b[2] for b in boxes) - 0.55
    left = min(b[1] for b in boxes) - 0.08
    high = max(b[3] for b in boxes)
    fit = Fit(canvas, (left, low, far, high + (0.42 if dims else 0)))
    for skin in (wall["skins"] if wall else []):
        fit.poly([(skin["h0"], low), (skin["h1"], low), (skin["h1"], 0), (skin["h0"], 0)],
                 fill=blend(skin["color"], theme["panel"], 0.35), outline=theme["strong"], width=1)
    for i, u0, z0, z1 in boxes:
        layer = st["layers"][i]
        fit.poly([(u0, z0), (far, z0), (far, z1), (u0, z1)], fill=blend(layer_color(layer, colors), theme["panel"], 0.5),
                 outline=theme["ink"] if i == st["rafter"] else theme["strong"], width=1)
    fit.line((0, low), (0, 0), fill=theme["quiet"], dash=(4, 3))
    if not dims:
        return
    top = len(st["layers"]) - 1
    face = wall["outer"] if wall else 0.0
    edge = gable_reach(st, st["rafter"], wall)
    if face - edge > 0.02:
        fit.dim((edge, high + 0.14), (face, high + 0.14), f"overhang {round((face - edge) * 1000)}", theme)
    tip = gable_reach(st, top, wall)
    if top > st["rafter"] and abs(edge - tip) > 0.005:
        fit.dim((min(tip, edge), high + 0.34), (max(tip, edge), high + 0.34), f"{round((edge - tip) * 1000)}", theme)


# ---------------------------------------------------------------------------
# 5. Wizard (the window)
# ---------------------------------------------------------------------------

STEPS = ["Roof", "Build-up", "Eaves", "Wall plate", "Gable", "Review"]


class Wizard:
    """The window: the steps down the left, the step's fields and its diagram, Back / Next / Apply at the foot."""

    def __init__(self, st: dict, editing: bool, types: list[dict], colors: dict[str, str], autopilot: dict | None = None):
        import tkinter as tk
        from tkinter import ttk

        self.tk, self.ttk = tk, ttk
        self.st, self.types, self.colors = st, types, colors
        self.applied = False
        self.step = len(STEPS) - 1 if editing else 0
        self.autopilot = autopilot
        self.root = tk.Tk()
        self.root.title("Concept Roof")
        self.root.geometry("1060x680+90+40")
        self.root.minsize(1000, 640)
        self.root.protocol("WM_DELETE_WINDOW", self.cancel)
        self.vars: list = []
        self.render()
        if autopilot:
            self.root.after(700, self.autopilot_next)

    # -- look -------------------------------------------------------------

    @property
    def theme(self) -> dict:
        return THEMES.get(self.st.get("theme"), THEMES["graphite"])

    def label(self, parent, text, quiet=False, caps=False, bold=False, size=9, **kw):
        t = self.theme
        font = ("TkFixedFont", 8) if caps else ("TkDefaultFont", size, "bold" if bold else "normal")
        kw.setdefault("fg", t["quiet"] if quiet or caps else t["ink"])
        return self.tk.Label(parent, text=text.upper() if caps else text, bg=parent["bg"], font=font, **kw)

    def button(self, parent, text, command, primary=False, state="normal"):
        t = self.theme
        return self.tk.Button(parent, text=text.upper(), command=command, state=state, relief="flat", bd=0, padx=14, pady=5,
                              font=("TkDefaultFont", 8, "bold"), cursor="hand2",
                              bg=t["accent"] if primary else t["raised"], fg=t["on_accent"] if primary else t["ink"],
                              activebackground=t["accent"], activeforeground=t["on_accent"],
                              highlightthickness=1, highlightbackground=t["strong"], disabledforeground=t["quiet"])

    def entry(self, parent, value: str, on_change, width=8):
        t = self.theme
        var = self.tk.StringVar(value=value)
        self.vars.append(var)
        box = self.tk.Entry(parent, textvariable=var, width=width, justify="right", relief="flat", bg=t["raised"], fg=t["ink"],
                            insertbackground=t["ink"], highlightthickness=1, highlightbackground=t["rule"], highlightcolor=t["accent"])
        var.trace_add("write", lambda *_: on_change(var.get()))
        return box

    def check(self, parent, text: str, value: bool, on_change):
        """A tick box: on_change(True or False) when it is clicked."""
        t = self.theme
        var = self.tk.BooleanVar(value=value)
        self.vars.append(var)
        return self.tk.Checkbutton(parent, text=text, variable=var, command=lambda: on_change(bool(var.get())), bg=t["panel"],
                                   fg=t["ink"], activebackground=t["panel"], activeforeground=t["ink"], selectcolor=t["raised"],
                                   highlightthickness=0, bd=0, font=("TkDefaultFont", 9), anchor="w")

    def choice(self, parent, value: str, options: list[str], on_change, width=10):
        t = self.theme
        var = self.tk.StringVar(value=value)
        self.vars.append(var)
        menu = self.tk.OptionMenu(parent, var, *options, command=lambda v: on_change(str(v)))
        menu.config(bg=t["raised"], fg=t["ink"], activebackground=t["wash"], activeforeground=t["ink"], relief="flat",
                    highlightthickness=1, highlightbackground=t["rule"], width=width, anchor="w", font=("TkDefaultFont", 9))
        menu["menu"].config(bg=t["raised"], fg=t["ink"], activebackground=t["accent"], activeforeground=t["on_accent"])
        return menu

    def row(self, parent, name: str):
        """A line of the form: its label on the left, room for its fields on the right."""
        t = self.theme
        line = self.tk.Frame(parent, bg=t["panel"])
        line.pack(fill="x", pady=2)
        self.label(line, name, quiet=True).pack(side="left")
        return line

    # -- the frame of the window -------------------------------------------

    def render(self) -> None:
        tk, t = self.tk, self.theme
        for child in self.root.winfo_children():
            child.destroy()
        self.vars = []
        self.root.configure(bg=t["bg"])
        rail = tk.Frame(self.root, bg=t["bg"], width=170)
        rail.pack(side="left", fill="y", padx=(14, 0), pady=14)
        self.label(rail, "Concept Roof", caps=True).pack(anchor="w", pady=(2, 14))
        for k, name in enumerate(STEPS):
            on = k == self.step
            item = tk.Label(rail, text=f"{k + 1}   {name}", anchor="w", width=16, padx=8, pady=6, cursor="hand2",
                            font=("TkDefaultFont", 10, "bold" if on else "normal"),
                            fg=t["accent"] if on else t["ink"], bg=t["wash"] if on else t["bg"])
            item.pack(anchor="w", pady=1)
            item.bind("<Button-1>", lambda _e, k=k: self.go(k))
        tk.Frame(rail, bg=t["bg"]).pack(fill="y", expand=True)
        self.button(rail, "Paper" if self.st.get("theme") != "paper" else "Graphite", self.switch_theme).pack(anchor="w")

        main = tk.Frame(self.root, bg=t["bg"])
        main.pack(side="left", fill="both", expand=True, padx=14, pady=14)
        foot = tk.Frame(main, bg=t["bg"])
        foot.pack(side="bottom", fill="x", pady=(10, 0))
        self.message = self.label(foot, "", quiet=True)
        self.message.pack(side="left")
        last = self.step == len(STEPS) - 1
        self.apply_button = None
        if last:  # Apply only once the roof has been reviewed; until then Next leads on
            self.apply_button = self.button(foot, "Apply", self.apply, primary=True)
            self.apply_button.pack(side="right")
        else:
            self.button(foot, "Next", lambda: self.go(self.step + 1), primary=True).pack(side="right")
        self.button(foot, "Back", lambda: self.go(self.step - 1), state="normal" if self.step > 0 else "disabled").pack(side="right", padx=6)
        self.button(foot, "Cancel", self.cancel).pack(side="right")

        body = tk.Frame(main, bg=t["panel"], highlightthickness=1, highlightbackground=t["rule"])
        body.pack(fill="both", expand=True)
        self.form = tk.Frame(body, bg=t["panel"], width=430)
        self.form.pack(side="left", fill="y", padx=14, pady=12)
        self.form.pack_propagate(False)
        self.picture = tk.Frame(body, bg=t["panel"])
        self.picture.pack(side="left", fill="both", expand=True, padx=(0, 12), pady=12)
        self.label(self.form, STEPS[self.step], caps=True).pack(anchor="w", pady=(0, 8))
        self.after_refresh = None
        [self.step_roof, self.step_build_up, self.step_eaves, self.step_plate, self.step_gable, self.step_review][self.step]()
        self.refresh()

    def canvas(self, height=470, width=400):
        t = self.theme
        c = self.tk.Canvas(self.picture, width=width, height=height, bg=t["panel"], highlightthickness=1, highlightbackground=t["rule"])
        c.pack(pady=(0, 6))
        return c

    def go(self, step: int) -> None:
        self.step = max(0, min(len(STEPS) - 1, step))
        self.render()

    def switch_theme(self) -> None:
        self.st["theme"] = "graphite" if self.st.get("theme") == "paper" else "paper"
        self.render()

    def refresh(self) -> None:
        """Redraw the step's diagram and say what is wrong, after any change."""
        problems = check(self.st)
        self.message.config(text=problems[0] if problems else "", fg=self.theme["accent"] if problems else self.theme["quiet"])
        if self.apply_button is not None:
            self.apply_button.config(state="disabled" if problems else "normal")
        try:
            self.redraw()
            if self.after_refresh:
                self.after_refresh()
        except (ConceptRoofError, ValueError, ZeroDivisionError, KeyError):
            pass

    def number(self, text: str, scale: float = 1.0) -> float | None:
        try:
            return float(text.replace(",", ".")) * scale
        except ValueError:
            return None

    def set(self, where: dict | list, key, text: str, scale: float = 0.001) -> None:
        """Put a typed number into the settings (millimetres into metres by default) and redraw."""
        value = self.number(text, scale)
        if value is not None:
            where[key] = value
            self.refresh()

    # -- the steps -----------------------------------------------------------

    def step_roof(self) -> None:
        st = self.st
        self.label(self.form, ("Read from the walls you selected: hipped all round to start with, its ridges, hips and valleys "
                               "following their plan; each end below can be made a gable, a hip, a half hip or a gablet."
                               if st.get("from_walls") else
                               "Read from the roof you drew. " + ("Its ridges, hips and valleys come from Lapin's roof; each end of the "
                   "building below can be a gable, a hip, a half hip or a gablet." if is_plan(st) else
                   "Click an edge on the plan to switch it between pitched (an eave) and gable, or set its ends below.")) +
                   " After Apply, each edge's overhang can be moved on the plan: drag the dashed outline.",
                   quiet=True, wraplength=420, justify="left").pack(anchor="w", pady=(0, 10))
        self.entry(self.row(self.form, "Pitch (°)"), f"{st['pitch']:g}", lambda v: self.set(st, "pitch", v, 1.0)).pack(side="right")
        self.entry(self.row(self.form, "Eaves overhang (mm)"), f"{st['eaves_overhang'] * 1000:g}", lambda v: self.set(st, "eaves_overhang", v)).pack(side="right")
        self.entry(self.row(self.form, "Gable overhang (mm)"), f"{st['gable_overhang'] * 1000:g}", lambda v: self.set(st, "gable_overhang", v)).pack(side="right")
        found = st.get("walls") or {}
        count = {kind: sum(1 for key in found if edge_kind(st, key) == kind) for kind in ("eave", "gable")}
        self.label(self.form, f"Walls found under the roof: {count['eave']} at the eaves, {count['gable']} at the gables. "
                   "An overhang is measured from the outer face of the wall under it, or from the drawn outline where there is no wall.",
                   quiet=True, wraplength=420, justify="left").pack(anchor="w", pady=(14, 0))
        self.button(self.form, "Use the walls selected in Lapin", self.use_selected_walls).pack(anchor="w", pady=(10, 0))
        self.mirrored_block()
        ends = roof_ends(st)
        if ends:
            self.label(self.form, "Ends", caps=True).pack(anchor="w", pady=(14, 4))
            names = list(END_FORMS.values())
            for n_end, (key, end) in enumerate(sorted(ends.items(), key=lambda kv: kv[1]["edge"]), 1):
                own = (st.get("ends") or {}).get(key) or {}
                form = own.get("form", end["form"])
                row = self.row(self.form, f"End {n_end}")
                self.choice(row, END_FORMS[form], names, lambda v, key=key: self.pick_end(key, next(f for f, n in END_FORMS.items() if n == v)),
                            width=10).pack(side="right")
                if form in ("half", "gablet"):
                    what = "gable up to" if form == "half" else "hip up to"
                    height = own.get("height") or end_height_default(st, end["width"])
                    self.entry(self.row(self.form, f"   its {what} (mm over the eaves)"), f"{height * 1000:g}",
                               lambda v, key=key: self.set_end_height(key, v)).pack(side="right")
        if st.get("overhangs"):
            self.label(self.form, f"{len(st['overhangs'])} edge(s) have overhangs of their own, set on the plan.",
                       quiet=True, wraplength=420, justify="left").pack(anchor="w", pady=(12, 0))
            self.button(self.form, "Back to the overhangs above", self.clear_overhangs).pack(anchor="w", pady=(6, 0))
        self.plan = self.canvas()
        self.plan.bind("<Button-1>", self.click_plan)
        self.redraw = lambda: setattr(self, "edges", draw_plan(self.plan, st, self.theme))

    def pick_end(self, key: str, form: str) -> None:
        """An end made a gable, a hip, a half hip or a gablet."""
        st = self.st
        to_plan(st)
        st.setdefault("ends", {}).setdefault(key, {})["form"] = form
        apply_ends(st)
        self.render()

    def set_end_height(self, key: str, text: str) -> None:
        value = self.number(text, 0.001)
        if value is not None and value > 0:
            self.st.setdefault("ends", {}).setdefault(key, {})["height"] = value
            apply_ends(self.st)
            self.refresh()

    def clear_overhangs(self) -> None:
        self.st.pop("overhangs", None)
        self.render()

    def mirrored_block(self) -> None:
        """Say which walls have their layers the wrong way round, with a button to flip them in Lapin."""
        ids = mirrored_walls(self.st)
        if not ids:
            return
        self.label(self.form, mirrored_note(ids), fg=self.theme["accent"], wraplength=420, justify="left").pack(anchor="w", pady=(10, 0))
        self.button(self.form, f"Flip {'it' if len(ids) == 1 else 'them'} in Lapin", lambda: self.flip_mirrored(ids)).pack(anchor="w", pady=(6, 0))

    def flip_mirrored(self, ids: list[str]) -> None:
        try:
            flip_walls(self.st, ids)
        except Exception as e:  # noqa: BLE001 - Lapin refused: say so and leave the walls as they are
            self.message.config(text=f"The walls could not be flipped: {e}", fg=self.theme["accent"])
            return
        self.render()
        self.message.config(text=f"Flipped {len(ids)} wall{'' if len(ids) == 1 else 's'} in Lapin (undo there if need be).",
                            fg=self.theme["quiet"])

    def use_selected_walls(self) -> None:
        """Take the walls selected in Lapin's window as the walls that carry the roof."""
        try:
            kinds = {n["id"]: n["type"] for n in snapshot()["nodes"]}
            walls = [e.id for e in lapin.selection() if kinds.get(e.id) == "IfcWall"]
        except Exception:  # noqa: BLE001 - no window to ask, or Lapin could not say
            walls = []
        if walls:
            find_walls(self.st, walls)
            self.render()
        else:
            self.message.config(text="Select the walls under the roof in Lapin first.", fg=self.theme["accent"])

    def click_plan(self, event) -> None:
        """Switch the clicked edge between eave and gable; its opposite follows and the other pair takes the other kind."""
        if is_plan(self.st):
            return  # the slopes come from Lapin's roof: edges are switched on the roof that was drawn
        best = None
        for k, (ax, ay), (bx, by) in getattr(self, "edges", []):
            dx, dy = bx - ax, by - ay
            t = max(0.0, min(1.0, ((event.x - ax) * dx + (event.y - ay) * dy) / (dx * dx + dy * dy or 1)))
            d = math.hypot(event.x - (ax + t * dx), event.y - (ay + t * dy))
            if best is None or d < best[0]:
                best = (d, k)
        if best and best[0] < 28:
            k = best[1]
            kind = "gable" if self.st["kinds"][k] == "eave" else "eave"
            other = "eave" if kind == "gable" else "gable"
            self.st["kinds"] = [kind if j % 2 == k % 2 else other for j in range(4)]
            find_walls_again(self.st)
            self.render()

    def step_build_up(self) -> None:
        st, t = self.st, self.theme
        sources = ["Tiles on rafters (default)"] + [x["name"] for x in self.types]
        current = next((x["name"] for x in self.types if x["id"] == st.get("roof_type")), None)
        if current is None and st["layers"] != DEFAULT_LAYERS:
            sources.insert(0, "As it is now")
            current = "As it is now"
        self.label(self.form, "Start from a roof type of the project, then add, remove and reorder layers as you need. "
                   "The dot marks the rafter zone.", quiet=True, wraplength=420, justify="left").pack(anchor="w", pady=(0, 10))
        self.choice(self.row(self.form, "Start from"), current or sources[0], sources, self.pick_type, width=26).pack(side="right")
        head = self.tk.Frame(self.form, bg=t["panel"])
        head.pack(fill="x", pady=(14, 2))
        self.label(head, "Layers, top first", caps=True).pack(side="left")
        self.label(head, "mm", caps=True, width=17).pack(side="right")
        self.label(head, "Material", caps=True, width=15).pack(side="right")
        rafter = self.tk.IntVar(value=st["rafter"])
        self.vars.append(rafter)
        for i in range(len(st["layers"]) - 1, -1, -1):
            layer = st["layers"][i]
            line = self.tk.Frame(self.form, bg=t["panel"])
            line.pack(fill="x", pady=1)
            self.tk.Radiobutton(line, variable=rafter, value=i, command=lambda: self.pick_rafter(rafter.get()), bg=t["panel"],
                                activebackground=t["panel"], selectcolor=t["raised"], fg=t["accent"], highlightthickness=0).pack(side="left")
            name = self.entry(line, layer["name"], lambda v, layer=layer: self.set_text(layer, "name", v), width=15)
            name.config(justify="left")
            name.pack(side="left")
            for text, command in (("\u2715", lambda i=i: self.edit_layers(remove_layer, i)), ("\u2193", lambda i=i: self.edit_layers(move_layer, i, False)),
                                  ("\u2191", lambda i=i: self.edit_layers(move_layer, i, True))):
                self.tk.Button(line, text=text, command=command, relief="flat", bd=0, width=2, bg=t["raised"], fg=t["ink"], cursor="hand2",
                               activebackground=t["accent"], activeforeground=t["on_accent"], highlightthickness=1,
                               highlightbackground=t["rule"]).pack(side="right", padx=1)
            self.entry(line, f"{layer['thickness'] * 1000:g}", lambda v, layer=layer: self.set(layer, "thickness", v), width=5).pack(side="right", padx=4)
            material = self.entry(line, layer.get("material", ""), lambda v, layer=layer: self.set_text(layer, "material", v), width=14)
            material.config(justify="left")
            material.pack(side="right")
        self.button(self.form, "+ Add a layer on top", lambda: self.edit_layers(add_layer)).pack(anchor="w", pady=(8, 0))
        fill = st["fill"]
        self.label(self.form, "In the rafter zone", caps=True).pack(anchor="w", pady=(14, 4))
        self.choice(self.row(self.form, "Insulation between the rafters"), "on" if fill["on"] else "off", ["on", "off"], self.pick_fill,
                    width=7).pack(side="right")
        if fill["on"]:
            material = self.entry(self.row(self.form, "Its material"), fill["material"],
                                  lambda v: (fill.__setitem__("material", v.strip()), self.refresh()), width=22)
            material.config(justify="left")
            material.pack(side="right")
            self.entry(self.row(self.form, "Ventilated void over it (mm)"), f"{fill['void'] * 1000:g}",
                       lambda v: self.set(fill, "void", v)).pack(side="right")
        ridge = st.setdefault("ridge", dict(DEFAULT_RIDGE))
        line = self.row(self.form, "Half-round ridge and hip tiles")
        line.pack_configure(pady=(14, 2))
        self.choice(line, RIDGE_FIXINGS[ridge.get("fixing", "dry")] if ridge["on"] else "none", [*RIDGE_FIXINGS.values(), "none"],
                    self.pick_ridge, width=14).pack(side="right")
        if ridge["on"]:
            self.check(line, "hip irons", ridge.get("iron", True), lambda v: self.set_ridge("iron", v)).pack(side="right", padx=8)
            if any(st.get("curves") or []):  # a cone: a finial on its apex
                self.check(line, "finials", ridge.get("finial", True), lambda v: self.set_ridge("finial", v)).pack(side="right", padx=8)
        if ridge["on"] and ridge.get("fixing", "dry") == "mortar":
            apex = self.row(self.form, "Where hips meet it")
            self.choice(apex, RIDGE_APEX[ridge.get("apex", "mitre")], list(RIDGE_APEX.values()),
                        lambda v: self.pick_ridge_apex(next(k for k, t in RIDGE_APEX.items() if t == v)), width=18).pack(side="right")
            bed = self.row(self.form, "Mortar under the tiles")
            self.choice(bed, RIDGE_BEDS[ridge.get("bed", "solid")], list(RIDGE_BEDS.values()),
                        lambda v: self.set_ridge("bed", next(k for k, t in RIDGE_BEDS.items() if t == v)), width=18).pack(side="right")
            if ridge.get("apex", "mitre") == "over":
                self.entry(apex, f"{float(ridge.get('tilt', DEFAULT_RIDGE['tilt'])):g}", lambda v: self.set(ridge, "tilt", v, scale=1.0), width=4).pack(side="right", padx=6)
                self.label(apex, "tipped °", quiet=True).pack(side="right")
        self.label(self.form, "The soffit and the notch act on the rafter zone, and the layers under it stop at the wall. "
                   "A material is a name: Lapin makes it if the project has none of that name.",
                   quiet=True, wraplength=420, justify="left").pack(anchor="w", pady=(12, 0))
        slice_ = self.canvas()
        self.redraw = lambda: draw_build_up(slice_, st, self.theme, self.colors)

    def pick_ridge(self, value: str) -> None:
        """Ridge and hip tiles: on a dry ridge, mortar bedded, or none."""
        ridge = self.st["ridge"]
        ridge["on"] = value != "none"
        ridge["fixing"] = next((k for k, t in RIDGE_FIXINGS.items() if t == value), ridge.get("fixing", "dry"))
        self.render()

    def pick_ridge_apex(self, value: str) -> None:
        self.st["ridge"]["apex"] = value
        self.render()

    def set_ridge(self, key: str, value) -> None:
        self.st["ridge"][key] = value
        self.refresh()

    def pick_fill(self, value: str) -> None:
        self.st["fill"]["on"] = value == "on"
        self.render()

    def set_text(self, where: dict, key: str, text: str) -> None:
        where[key] = text.strip()
        self.st["roof_type"] = None if key == "material" else self.st.get("roof_type")
        self.refresh()

    def edit_layers(self, change, *args) -> None:
        """Add, remove or move a layer, then draw the step again."""
        change(self.st, *args)
        self.render()

    def pick_type(self, name: str) -> None:
        st = self.st
        if name == "As it is now":
            return
        chosen = next((x for x in self.types if x["name"] == name), None)
        st["roof_type"] = chosen["id"] if chosen else None
        st["layers"] = [dict(layer) for layer in (chosen["layers"] if chosen else DEFAULT_LAYERS)]
        st["rafter"] = -1
        st["eaves"]["proj"], st["eaves"]["cut"], st["gable"]["proj"] = [], [], []
        fit_layers(st)
        self.render()

    def pick_rafter(self, index: int) -> None:
        self.st["rafter"] = index
        self.refresh()

    def step_eaves(self) -> None:
        st, t = self.st, self.theme
        self.label(self.form, "How far each layer runs past the overhang, and how its end is cut.",
                   quiet=True, wraplength=420, justify="left").pack(anchor="w", pady=(0, 8))
        head = self.tk.Frame(self.form, bg=t["panel"])
        head.pack(fill="x")
        self.label(head, "Layer", caps=True).pack(side="left")
        self.label(head, "Cut", caps=True, width=11).pack(side="right")
        self.label(head, "Past (mm)", caps=True, width=10).pack(side="right")
        for i in range(len(st["layers"]) - 1, -1, -1):
            layer = st["layers"][i]
            line = self.tk.Frame(self.form, bg=t["panel"])
            line.pack(fill="x", pady=2)
            self.tk.Frame(line, bg=layer_color(layer, self.colors), width=10, height=10).pack(side="left", padx=(0, 6))
            self.label(line, layer["name"]).pack(side="left")
            if i >= st["rafter"]:
                self.choice(line, st["eaves"]["cut"][i], ["plumb", "square"], lambda v, i=i: self.pick_cut(i, v), width=7).pack(side="right")
            else:
                self.label(line, "at the wall", quiet=True, width=12).pack(side="right")
            self.entry(line, f"{st['eaves']['proj'][i] * 1000:g}", lambda v, i=i: self.set(st["eaves"]["proj"], i, v), width=7).pack(side="right", padx=6)
        self.label(self.form, "Soffit", caps=True).pack(anchor="w", pady=(16, 4))
        self.choice(self.row(self.form, "Under the rafter zone"), st["eaves"]["soffit"], ["slope", "flat"], self.pick_soffit, width=7).pack(side="right")
        self.entry(self.row(self.form, "Plumb face left above a flat soffit (mm)"), f"{st['eaves']['soffit_face'] * 1000:g}",
                   lambda v: self.set(st["eaves"], "soffit_face", v), width=7).pack(side="right")
        self.label(self.form, "A flat soffit cuts the pointed foot of the rafter zone off level. It needs a plumb cut.",
                   quiet=True, wraplength=420, justify="left").pack(anchor="w", pady=(8, 0))
        section = self.canvas()
        self.redraw = lambda: draw_eaves(section, st, self.theme, self.colors)

    def pick_cut(self, i: int, cut: str) -> None:
        self.st["eaves"]["cut"][i] = cut
        self.refresh()

    def pick_soffit(self, soffit: str) -> None:
        self.st["eaves"]["soffit"] = soffit
        self.refresh()

    def step_plate(self) -> None:
        st, t = self.st, self.theme
        plate = st["plate"]
        wall = (st.get("walls") or {}).get(edge_key(st, "eave"))
        self.label(self.form, "A timber plate along each eave, on one skin of the wall below. The rafter zone is notched over it; "
                   "the roof stays where it is and the plate's level follows the notch. Gables have no plate.",
                   quiet=True, wraplength=420, justify="left").pack(anchor="w", pady=(0, 10))
        if not wall:
            self.label(self.form, "No wall was found under the eaves, so there is nothing to put a plate on. "
                       "Select the walls on the Roof step.", wraplength=420, justify="left").pack(anchor="w")
            self.canvas()
            self.redraw = lambda: None
            return
        self.choice(self.row(self.form, "Wall plate"), "on" if plate["on"] else "off", ["on", "off"], self.pick_plate, width=7).pack(side="right")
        skins = [s["name"] for s in wall["skins"]]
        self.choice(self.row(self.form, "Sits on the wall's"), plate_skin(wall, plate.get("skin"))["name"], skins,
                    lambda v: self.pick(plate, "skin", v), width=18).pack(side="right")
        self.check(self.form, "Match the width of the layer it sits on", plate.get("match", True),
                   lambda v: self.pick(plate, "match", v)).pack(anchor="w", pady=(2, 4))
        if plate.get("match", True):
            self.label(self.row(self.form, "Width (mm)"), f"{plate_width(st, wall) * 1000:g}, as the {plate_skin(wall, plate.get('skin'))['name'].lower()}").pack(side="right")
        else:
            self.entry(self.row(self.form, "Width (mm)"), f"{plate['width'] * 1000:g}", lambda v: self.set(plate, "width", v)).pack(side="right")
        self.mirrored_block()
        bare = [k for k in plate_keys(st) if (st.get("walls") or {}).get(k, {}).get("structural") is False]
        if bare:
            self.label(self.form, f"{len(bare)} of the walls under the eaves {'is' if len(bare) == 1 else 'are'} not structural in Lapin "
                       "(a partition, or its Structural tick cleared), so no plate is put on "
                       f"{'it' if len(bare) == 1 else 'them'}.", fg=t["accent"], wraplength=420, justify="left").pack(anchor="w", pady=(4, 4))
        self.entry(self.row(self.form, "Depth (mm)"), f"{plate['depth'] * 1000:g}", lambda v: self.set(plate, "depth", v)).pack(side="right")
        self.label(self.form, "Notch", caps=True).pack(anchor="w", pady=(16, 4))
        names = {"third": "one third", "depth": "a depth", "seat": "a seat length"}
        self.choice(self.row(self.form, "Set by"), names[plate["notch"]], list(names.values()),
                    lambda v: self.pick_notch(next(k for k, n in names.items() if n == v)), width=12).pack(side="right")
        if plate["notch"] != "third":
            what = "Depth, square to the slope (mm)" if plate["notch"] == "depth" else "Seat, along the plate's top (mm)"
            self.entry(self.row(self.form, what), f"{plate['notch_value'] * 1000:g}", lambda v: self.set(plate, "notch_value", v)).pack(side="right")
        readout = self.label(self.form, "", wraplength=420, justify="left")
        readout.pack(anchor="w", pady=(10, 0))
        self.label(self.form, "One third is a third of the rafter zone's depth, and at a low pitch no deeper than seats it on the plate's own width.",
                   quiet=True, wraplength=420, justify="left").pack(anchor="w", pady=(8, 0))
        section = self.canvas()
        self.redraw = lambda: draw_eaves(section, st, self.theme, self.colors, focus="plate")

        def say() -> None:
            p = plate_of(st, edge_key(st, "eave"))
            notes = warnings(st)
            readout.config(text=(f"Notch {round(p['notch'] * 1000)} mm deep, seat {round(p['seat'] * 1000)} mm. " if p else "No wall plate. ")
                           + " ".join(notes), fg=t["accent"] if notes else t["ink"])

        self.after_refresh = say

    def pick(self, where: dict, key: str, value) -> None:
        where[key] = value
        self.refresh()

    def pick_plate(self, value: str) -> None:
        self.st["plate"]["on"] = value == "on"
        self.refresh()

    def pick_notch(self, mode: str) -> None:
        plate = self.st["plate"]
        if mode != plate["notch"]:  # start the typed value from what the notch is now
            p = plate_of(self.st, edge_key(self.st, "eave"))
            if p and mode in ("depth", "seat"):
                plate["notch_value"] = round(p["notch"] if mode == "depth" else p["seat"], 3)
            plate["notch"] = mode
        self.render()

    def step_gable(self) -> None:
        st, t = self.st, self.theme
        self.label(self.form, "How far each layer runs past the gable overhang. Every layer is cut vertically here.",
                   quiet=True, wraplength=420, justify="left").pack(anchor="w", pady=(0, 8))
        head = self.tk.Frame(self.form, bg=t["panel"])
        head.pack(fill="x")
        self.label(head, "Layer", caps=True).pack(side="left")
        self.label(head, "Past (mm)", caps=True, width=10).pack(side="right")
        for i in range(len(st["layers"]) - 1, -1, -1):
            layer = st["layers"][i]
            line = self.tk.Frame(self.form, bg=t["panel"])
            line.pack(fill="x", pady=2)
            self.tk.Frame(line, bg=layer_color(layer, self.colors), width=10, height=10).pack(side="left", padx=(0, 6))
            self.label(line, layer["name"]).pack(side="left")
            self.entry(line, f"{st['gable']['proj'][i] * 1000:g}", lambda v, i=i: self.set(st["gable"]["proj"], i, v), width=7).pack(side="right")
        section = self.canvas()
        self.redraw = lambda: draw_gable(section, st, self.theme, self.colors)

    def step_review(self) -> None:
        st = self.st
        rafter = st["layers"][st["rafter"]]
        lines = [
            ("Form", form_of(st)),
            ("Ends", ", ".join(END_FORMS[((st.get("ends") or {}).get(k) or {}).get("form", e["form"])] for k, e in
                               sorted(roof_ends(st).items(), key=lambda kv: kv[1]["edge"])) or "none"),
            ("Pitch", f"{st['pitch']:g}°"),
            ("Overhangs", f"eaves {st['eaves_overhang'] * 1000:g}, gable {st['gable_overhang'] * 1000:g} mm"),
            ("Build-up", f"{len(st['layers'])} layers, {sum(layer['thickness'] for layer in st['layers']) * 1000:g} mm"),
            ("Rafter zone", f"{rafter['name']}, {rafter['thickness'] * 1000:g} mm"),
            ("Insulation", (f"{(rafter['thickness'] - st['fill']['void']) * 1000:g} mm {st['fill']['material']}, "
                            f"{st['fill']['void'] * 1000:g} mm ventilated void over it") if st["fill"].get("on") else "none"),
            ("Ridge and hips", (lambda r: f"half-round, {RIDGE_FIXINGS[r.get('fixing', 'dry')].lower()}"
                                + (f" ({RIDGE_BEDS[r.get('bed', 'solid')].lower()})" if r.get("fixing") == "mortar" else "")
                                + (", ridge over the hips" + f" tipped {float(r.get('tilt', DEFAULT_RIDGE['tilt'])):g}°"
                                   if r.get("fixing") == "mortar" and r.get("apex") == "over" else ", mitred")
                                + (", hip irons" if r.get("iron") else "")
                                + (", a finial on each cone" if r.get("finial", True) and any(st.get("curves") or []) else "")
                                if r.get("on") else "none")(st.get("ridge") or {})),
            ("Soffit", "flat" if st["eaves"]["soffit"] == "flat" else "follows the slope"),
            ("Wall plate", (lambda p: f"{round((p['h1'] - p['h0']) * 1000, 1):g} × {st['plate']['depth'] * 1000:g} on {p['skin']}, notch {round(p['notch'] * 1000)}"
                            if p else "none")(plate_of(st, edge_key(st, "eave")))),
            ("Walls to attach", str(len({w["id"] for w in (st.get("walls") or {}).values()}))),
        ]
        for name, value in lines:
            self.label(self.row(self.form, name), value).pack(side="right")
        for note in warnings(st):
            self.label(self.form, note, wraplength=420, justify="left", fg=self.theme["accent"]).pack(anchor="w", pady=(10, 0))
        self.mirrored_block()
        self.label(self.form, "Apply builds the roof as one undo step and attaches the walls"
                   + (", and removes the roof you drew." if st.get("sketch") else "."),
                   quiet=True, wraplength=420, justify="left").pack(anchor="w", pady=(14, 0))
        eaves, gable = self.canvas(height=232), self.canvas(height=232)

        def both() -> None:
            draw_eaves(eaves, st, self.theme, self.colors, dims=False)
            draw_gable(gable, st, self.theme, self.colors, dims=False)

        self.redraw = both

    # -- the end -------------------------------------------------------------

    def apply(self) -> None:
        if not check(self.st):
            self.applied = True
            self.root.destroy()

    def cancel(self) -> None:
        self.root.destroy()

    def autopilot_next(self) -> None:
        """For the tests: show every step in turn (a screenshot of each when asked), then press Apply or Cancel."""
        pilot = self.autopilot
        shot = pilot.get("shot")
        if shot:
            import subprocess
            self.root.update()
            subprocess.run(shot + [pilot["dir"] + f"/step-{pilot.setdefault('n', 0) + 1}-{self.st.get('theme', 'graphite')}.png"], check=False)
        pilot["n"] = pilot.get("n", 0) + 1
        todo = pilot.setdefault("todo", list(pilot.get("script") or [("go", k) for k in range(1, len(STEPS))]))
        if not todo:
            (self.apply if pilot.get("apply") else self.cancel)()
            return
        action, value = todo.pop(0)
        if action == "go":
            self.go(value)
        elif action == "set":
            value(self.st)
            self.render()
        self.root.after(500, self.autopilot_next)


def mirrored_walls(st: dict) -> list[str]:
    """The walls under the roof whose first layer (Lapin's exterior face: the brick of a cavity wall) faces into the
    building: drawn clockwise round it, or flipped. Their wall plate (on the core) and overhangs (from the outer face)
    follow the layers as they are, so the roof comes out mirrored too."""
    return sorted({w["id"] for w in (st.get("walls") or {}).values() if w.get("mirrored")})


def mirrored_note(ids: list[str]) -> str:
    one = len(ids) == 1
    return (f"{len(ids)} wall{'' if one else 's'} under the roof {'has its' if one else 'have their'} first layer (Lapin's "
            f"exterior face) inside the building, so {'its' if one else 'their'} layers are the wrong way round: the wall "
            "plate goes on the core where it is, and the overhangs are measured from what is now the outer face.")


def flip_walls(st: dict, ids: list[str]) -> None:
    """Flip the walls in Lapin (their faces swap, their ends stay; one undo step there) and read them again."""
    lapin.execute("architecture.flipWall", {"ids": ids})
    find_walls_again(st)


def find_walls_again(st: dict) -> None:
    """After the eaves and gables swap, sort the same walls again."""
    ids = sorted({w["id"] for w in (st.get("walls") or {}).values()})
    find_walls(st, ids or None)


def fields_only(st: dict) -> bool:
    """Without tkinter: Lapin's own dialog, with no diagram. Returns False when the user cancels."""
    mirrored = mirrored_walls(st)
    flip = {"flip": lapin.ui.checkbox(True)} if mirrored else {}
    v = lapin.ui.ask("Concept Roof", {
        "pitch": lapin.ui.number(st["pitch"], unit="°", min=5, max=75),
        "eaves": lapin.ui.number(st["eaves_overhang"] * 1000, unit="mm", min=0),
        "gable": lapin.ui.number(st["gable_overhang"] * 1000, unit="mm", min=0),
        "tiles": lapin.ui.number(st["eaves"]["proj"][-1] * 1000, unit="mm"),
        "flat": lapin.ui.checkbox(st["eaves"]["soffit"] == "flat"),
        **flip,
    }, text="This Python has no tkinter, so there is no diagram. Pitch, the two overhangs, how far the top layer runs past them, and a flat soffit."
       + (" " + mirrored_note(mirrored) + " Tick flip to flip them first." if mirrored else ""))
    if v is None:
        return False
    if mirrored and v.get("flip"):
        flip_walls(st, mirrored)
    st["pitch"], st["eaves_overhang"], st["gable_overhang"] = v["pitch"], v["eaves"] / 1000, v["gable"] / 1000
    st["eaves"]["proj"][-1] = st["gable"]["proj"][-1] = v["tiles"] / 1000
    st["eaves"]["soffit"] = "flat" if v["flat"] else "slope"
    return True


def concept_roof_tool() -> None:
    """The tool in My tools: open the wizard on the selected roof, and build what it says."""
    try:
        st, roof_id = starting_point()
        snap = snapshot()
        try:
            import tkinter  # noqa: F401
        except ImportError:
            go = fields_only(st)
        else:
            wizard = Wizard(st, editing=roof_id is not None, types=roof_types(snap), colors=material_colors(snap),
                            autopilot=globals().get("CONCEPT_ROOF_AUTOPILOT"))
            wizard.root.mainloop()
            go = wizard.applied
        if not go:
            print("Concept Roof: cancelled, nothing changed.")
            return
        made = build(st, roof_id)
        print(f"Concept Roof: {'rebuilt' if roof_id else 'built'} {made}.")
    except ConceptRoofError as e:
        # Raised again so Lapin shows the message as a notice when the Script panel is closed; nothing was changed.
        raise SystemExit(f"Concept Roof: {e}") from None


if __name__ == "__main__":
    if globals().pop("CONCEPT_ROOF_MODE", None) == "follow":  # run again by Lapin: an overhang outline was edited
        follow()
    else:
        concept_roof_tool()
