"""Where Lapin's batt symbol breaks: insulation bands drawn in a section, one situation at a time, and the batt's loops
counted on each face.

Lapin draws batt insulation (the BATT hatch) as a chain of loops, their round heads against one face of the band and the
next against the other. It draws a loop only if the loop fits the band, to a tolerance of a ten-millionth of the band's
half-depth; where the band's faces come out of Lapin's section a hair from parallel, every loop on one face is left out.
This bench finds the situations where that happens: for each case it makes a new project, a body of mineral wool in the
shape asked for, a section through it, exports the section as DXF, and counts the batt strokes that reach each face.

A band is "broken" when it draws no batt at all, or one face has less than 60 % of the other's loop heads.

    python tests/batt_cases.py                  every group
    python tests/batt_cases.py pitch ends        only those groups
    python tests/batt_cases.py --csv out.csv     also write every case's numbers

Lapin must be running (LAPIN_PORT), with the lapinbim package on the path.
"""

import base64
import csv
import math
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import lapinbim as lapin  # noqa: E402

import concept_roof as cr  # noqa: E402

MAT = "Mineral wool insulation"
Z0 = 3.0
OUT = pathlib.Path(tempfile.mkdtemp(prefix="batt-cases-"))


# -- the bands: sections (s, z) in metres, s along the band's run on plan, z up from Z0 -------------------------------

def sloped(deg: float, depth: float = 0.15, length: float = 3.5, start: str = "plumb", end: str = "plumb", rise: int = 1):
    """A band of `depth` (square to its slope) rising at `deg` over `length` on plan; each end plumb, square to the slope,
    "top" (the top runs 150 mm further) or "under" (the underside does)."""
    k = math.tan(math.radians(deg)) * rise
    plumb = depth / math.cos(math.radians(deg))
    def at(s, top):
        return (s, s * k + (plumb if top else 0.0))
    lo_u, lo_t = 0.0, 0.0
    hi_u, hi_t = length, length
    shift = depth * math.sin(math.radians(deg)) * rise  # a square end: the top stands back along s by this much
    if start == "square":
        lo_t = shift
    elif start == "top":
        lo_t = -0.15
    elif start == "under":
        lo_u = -0.15
    if end == "square":
        hi_t = length + shift
    elif end == "top":
        hi_t = length + 0.15
    elif end == "under":
        hi_u = length + 0.15
    if rise < 0:  # falling: mirror which way a square end leans
        lo_t, hi_t = (lo_t if start != "square" else -shift), (hi_t if end != "square" else length - shift)
    return [at(lo_u, False), at(hi_u, False), at(hi_t, True), at(lo_t, True)]


def notched(deg: float, depth: float = 0.15, length: float = 3.5):
    """A band with a wall plate's notch in its underside at the low end, as Concept Roof's insulation over an eave."""
    k = math.tan(math.radians(deg))
    plumb = depth / math.cos(math.radians(deg))
    seat = 0.025
    return [(-0.15, -0.15 * k), (-0.05, -0.05 * k), (-0.05, seat), (seat / k, seat), (length, length * k),
            (length, length * k + plumb), (-0.15, -0.15 * k + plumb)]


def flat(depth: float = 0.15, length: float = 3.5):
    return [(0.0, 0.0), (length, 0.0), (length, depth), (0.0, depth)]


def ridge(deg: float, depth: float = 0.15, half: float = 3.0):
    """Two bands rising to a ridge from either side, plumb at the ridge."""
    k = math.tan(math.radians(deg))
    plumb = depth / math.cos(math.radians(deg))
    a = [(0.0, 0.0), (half, half * k), (half, half * k + plumb), (0.0, plumb)]
    b = [(half, half * k), (2 * half, 0.0), (2 * half, plumb), (half, half * k + plumb)]
    return [a, b]


# -- one case in Lapin ------------------------------------------------------------------------------------------------

def prism(section, origin, u, width: float = 1.0, digits: int | None = 6):
    """A section (s, z) swept a width across its run on plan: the run along unit u from origin, across along u turned
    a quarter left. Corners rounded to `digits` decimals as Concept Roof rounds them (None: full precision)."""
    sec = cr.anticlockwise(section)
    v = (-u[1], u[0])
    def p(s, y, z):
        q = (origin[0] + u[0] * s + v[0] * y, origin[1] + u[1] * s + v[1] * y, Z0 + z)
        return tuple(round(c, digits) for c in q) if digits is not None else q
    p0 = [p(s, 0.0, z) for s, z in sec]
    p1 = [p(s, width, z) for s, z in sec]
    faces = [{"outer": p0}, {"outer": p1[::-1]}]
    for k in range(len(sec)):
        faces.append({"outer": [p0[k], p1[k], p1[(k + 1) % len(sec)], p0[(k + 1) % len(sec)]]})
    return cr.outward(faces)


def dxf_lines(path):
    lines = open(path, encoding="latin-1").read().splitlines()
    pairs = [(lines[i].strip(), lines[i + 1].strip()) for i in range(0, len(lines) - 1, 2)]
    out, cur, inside = {"HATCH": [], "CUT": []}, None, False
    for code, val in pairs:
        if code == "2" and val == "ENTITIES":
            inside = True
        if code == "0" and val == "ENDSEC":
            inside = False
        if not inside:
            continue
        if code == "0":
            cur = {"type": val, "layer": None, "c": {}}
            if val == "LINE":
                out.setdefault("_all", []).append(cur)
        elif cur is not None:
            if code == "8":
                cur["layer"] = val
            cur["c"][code] = val
    for e in out.pop("_all", []):
        if e["layer"] in out:
            c = e["c"]
            out[e["layer"]].append(((float(c["10"]), float(c["20"])), (float(c["11"]), float(c["21"]))))
    return out


def run_case(sections, *, origin=(0.0, 0.0), plan_deg: float = 0.0, cut_deg: float = 0.0, scale: int = 20,
             digits: int | None = 6, hatch_scale: float | None = None):
    """Draw the bands (all in one body) and section them; the DXF's batt strokes and cut lines, in mm."""
    lapin.call("project.new", {})
    cr.own_materials({"layers": [{"material": MAT}], "plate": {}, "fill": {"material": MAT, "on": True}}, cr.snapshot())
    if hatch_scale is not None:
        mat = next(n["id"] for n in cr.snapshot()["nodes"] if n["type"] == "IfcMaterial" and n["name"] == MAT)
        lapin.material.update(id=mat, section={"hatch": "BATT", "hatchScale": hatch_scale})
    storey = lapin.model.storey().id
    u = (math.cos(math.radians(plan_deg)), math.sin(math.radians(plan_deg)))
    parts = [{"name": f"band{k}", "material": MAT, "color": "#e9d98a", "faces": prism(s, origin, u, digits=digits)}
             for k, s in enumerate(sections)]
    lapin.create_body("IfcBuildingElementProxy", {"parts": parts}, storey=storey, name="bands")
    reach = max(s for sec in sections for s, _ in sec)
    lo = min(s for sec in sections for s, _ in sec)
    mid = (lo + reach) / 2
    c = (origin[0] + u[0] * mid - u[1] * 0.5, origin[1] + u[1] * mid + u[0] * 0.5)  # the middle of the band, across
    w = (math.cos(math.radians(plan_deg + cut_deg)), math.sin(math.radians(plan_deg + cut_deg)))
    half = (reach - lo) / 2 / max(math.cos(math.radians(cut_deg)), 0.2) + 1.0
    v = cr.plain(lapin.view.create(kind="section", name="cut", start=[c[0] - w[0] * half, c[1] - w[1] * half],
                                   end=[c[0] + w[0] * half, c[1] + w[1] * half], depth=0.2, scale=scale))
    r = cr.plain(lapin.call("export.dxf", {"id": v["id"] if isinstance(v, dict) else v}))
    path = OUT / "case.dxf"
    path.write_bytes(base64.b64decode(r["data"]))
    return dxf_lines(path)


# -- reading the batt -------------------------------------------------------------------------------------------------

def faces_of(cuts):
    """The band's two faces: the two longest cut lines that run side by side (nearly parallel)."""
    cuts = sorted(cuts, key=lambda s: -math.dist(*s))
    if not cuts:
        return None
    a = cuts[0]
    da = (a[1][0] - a[0][0], a[1][1] - a[0][1])
    for b in cuts[1:]:
        db = (b[1][0] - b[0][0], b[1][1] - b[0][1])
        cos = abs(da[0] * db[0] + da[1] * db[1]) / (math.hypot(*da) * math.hypot(*db))
        if cos > 0.999 and distance(a, b[0]) > 1.0:
            return a, b
    return None


def distance(line, p):
    (x1, y1), (x2, y2) = line
    L = math.hypot(x2 - x1, y2 - y1)
    return abs((x2 - x1) * (y1 - p[1]) - (x1 - p[0]) * (y2 - y1)) / L


def count(strokes, faces):
    """Stroke ends lying on each face (within 2 % of the band's depth): the loops' heads there."""
    a, b = faces
    depth = distance(a, ((b[0][0] + b[1][0]) / 2, (b[0][1] + b[1][1]) / 2))
    na = nb = 0
    for s in strokes:
        for p in s:
            na += distance(a, p) < 0.02 * depth
            nb += distance(b, p) < 0.02 * depth
    return na, nb


def verdict(strokes, faces):
    if not strokes:
        return "NO BATT", 0, 0
    if not faces:
        return "?", 0, 0
    na, nb = count(strokes, faces)
    if min(na, nb) < 0.6 * max(na, nb):
        return "ONE FACE", na, nb
    return "ok", na, nb


def check(name, sections, **kw):
    """One case: (name, verdict per band, the numbers)."""
    d = run_case(sections, **kw)
    if len(sections) == 1:
        v, na, nb = verdict(d["HATCH"], faces_of(d["CUT"]))
        return [(name, v, len(d["HATCH"]), na, nb)]
    # bands side by side (a ridge): split the drawing where they meet, at the middle of the cut lines' span
    xs = [p[0] for s in d["CUT"] for p in s]
    split = (min(xs) + max(xs)) / 2
    rows = []
    for side, keep in (("left", lambda x: x < split), ("right", lambda x: x > split)):
        hs = [s for s in d["HATCH"] if keep((s[0][0] + s[1][0]) / 2)]
        cs = [s for s in d["CUT"] if keep((s[0][0] + s[1][0]) / 2)]
        v, na, nb = verdict(hs, faces_of(cs))
        rows.append((f"{name} ({side})", v, len(hs), na, nb))
    return rows


# -- the groups -------------------------------------------------------------------------------------------------------

def groups():
    g = {}
    g["pitch"] = [(f"pitch {d}°", [sloped(d)], {}) for d in [x / 2 for x in range(10, 171, 5)]]  # 5° to 85°, every 2.5°
    g["pitch-fine"] = [(f"pitch {d}°", [sloped(d)], {}) for d in [35 + x / 2 for x in range(0, 21)]]  # 35° to 45°, every 0.5°
    g["exact"] = [(f"pitch {d}° full precision", [sloped(d)], {"digits": None}) for d in (30, 37, 40, 42.5, 45)]
    g["depth"] = [(f"{int(t * 1000)} mm at {d}°", [sloped(d, depth=t)], {}) for d in (30, 40) for t in (0.025, 0.05, 0.1, 0.15, 0.2, 0.3)]
    g["length"] = [(f"{L} m long at {d}°", [sloped(d, length=L)], {}) for d in (30, 40) for L in (0.3, 1.0, 3.5, 8.0)]
    g["ends"] = [(f"{a} / {b} ends at {d}°", [sloped(d, start=a, end=b)], {})
                 for d in (30, 40) for a, b in (("plumb", "plumb"), ("square", "square"), ("top", "plumb"), ("under", "plumb"),
                                                ("plumb", "top"), ("plumb", "under"), ("top", "top"), ("under", "under"))]
    g["ends"] += [(f"notched at {d}°", [notched(d)], {}) for d in (22.5, 30, 35, 40, 45)]
    g["direction"] = [(f"{'rising' if r > 0 else 'falling'} at {d}°", [sloped(d, rise=r)], {}) for d in (30, 40) for r in (1, -1)]
    g["plan"] = [(f"turned {a}° on plan, {d}°", [sloped(d)], {"plan_deg": a}) for d in (30, 40) for a in (0, 15, 30, 45, 90, 135)]
    g["far"] = [(f"{int(o):,} m from the origin, {d}°", [sloped(d)], {"origin": (o, o)})
                for d in (30, 40) for o in (0.0, 100.0, 1000.0, 10000.0, 400000.0)]
    g["scale"] = [(f"1:{s} at {d}°", [sloped(d)], {"scale": s}) for d in (30, 40) for s in (5, 10, 20, 50, 100)]
    g["hatch-scale"] = [(f"hatch scale {h} at {d}°", [sloped(d)], {"hatch_scale": h}) for d in (30, 40) for h in (0.5, 0.8, 1.0, 1.15)]
    g["flat"] = [(f"flat, {int(t * 1000)} mm, {int(o):,} m out", [flat(t)], {"origin": (o, o)})
                 for t in (0.05, 0.15) for o in (0.0, 1000.0, 400000.0)]
    g["ridge"] = [(f"ridge at {d}°", ridge(d), {}) for d in (22.5, 30, 35, 40, 45)]
    g["oblique"] = [(f"section {a}° off square, {d}°", [sloped(d)], {"cut_deg": a}) for d in (30, 40) for a in (0, 10, 20, 30, 45)]
    return g


def main(argv):
    out_csv = None
    if "--csv" in argv:
        k = argv.index("--csv")
        out_csv = argv[k + 1]
        argv = argv[:k] + argv[k + 2:]
    every = groups()
    names = argv or list(every)
    rows = []
    for gname in names:
        print(f"== {gname}", flush=True)
        for name, sections, kw in every[gname]:
            try:
                got = check(name, sections, **kw)
            except Exception as e:  # noqa: BLE001
                got = [(name, "ERROR", 0, 0, 0)]
                print(f"   {name}: {e}", flush=True)
            for row in got:
                rows.append((gname,) + row)
                print(f"   {row[1]:9} {row[0]:45} strokes {row[2]:5}  heads on the faces {row[3]:4} / {row[4]:4}", flush=True)
    broken = [r for r in rows if r[2] != "ok"]
    print(f"\n{len(rows)} bands, {len(broken)} broken")
    if out_csv:
        with open(out_csv, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["group", "case", "verdict", "strokes", "heads face A", "heads face B"])
            w.writerows(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
