"""Concept Roof in Lapin across every aspect: plans, end forms, pitches, overhangs, roof build-ups, wall types, walls not
structural, the wall plate's options, the eaves' options and where the model lies. Each case is built in a new project
and checked the same way:

  check    Concept Roof's own check passes (or, for a case it should refuse, refuses with a message)
  closed   Lapin takes the roof as a closed solid
  volume   Lapin's volume of the roof is the volume Concept Roof made (to 0.5 %)
  walls    no wall has a cut Lapin could not make
  poke     no wall corner stands above the roof (and none high up is left with no roof over it)
  plates   a wall plate on each structural eaves wall, and only there (when plates are on)
  rebuild  opened again and rebuilt at another pitch: the same roof, in place, still closed
  time     how long the build took (seconds); over TIME_LIMIT is a failure

    python tests/matrix.py                       every case
    python tests/matrix.py baseline pitch-60     cases whose names start with these
    python tests/matrix.py --list                the cases' names
    python tests/matrix.py --csv out.csv         also write the results

Cases held up by a problem in Lapin itself (KNOWN, by its register ID) are marked with the ID, not counted against
Concept Roof.

Lapin must be running (LAPIN_PORT), with lapinbim on the path and Solid Operations installed.
"""

import csv
import math
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import lapin_tools as lt  # noqa: E402

import concept_roof as cr  # noqa: E402

TIME_LIMIT = 60.0

RECT = [(0, 0), (10, 0), (10, 6), (0, 6)]
RECT_KINDS = ["eave", "gable", "eave", "gable"]
L_PLAN = ([(0, 6), (6, 6), (6, 0), (12, 0), (12, 12), (0, 12)], ["eave", "eave", "gable", "eave", "eave", "gable"])
T_PLAN = ([(0, 6), (4, 6), (4, 0), (10, 0), (10, 6), (14, 6), (14, 12), (0, 12)], ["eave", "eave", "gable"] + ["eave"] * 5)
U_PLAN = ([(0, 0), (12, 0), (12, 8), (8, 8), (8, 3), (4, 3), (4, 8), (0, 8)],
          ["eave", "eave", "gable", "eave", "eave", "eave", "gable", "eave"])


def turned(w, d, angle):
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    return [(x * c - y * s, x * s + y * c) for x, y in ((0, 0), (w, 0), (w, d), (0, d))]


def skewed(w, d, corner):
    k = d / math.tan(math.radians(corner))
    return [(0, 0), (w, 0), (w + k, d), (k, d)]


def arc(cx, cy, r, a0, a1, n):
    """n + 1 points on a circle about (cx, cy), from angle a0 to a1 (degrees), as a curve is drawn: short straight sides."""
    return [(round(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)), 4),
             round(cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n)), 4)) for i in range(n + 1)]


def polygon(n, r, start=90.0):
    return [(round(r * math.cos(math.radians(start + 360 * i / n)), 4), round(r * math.sin(math.radians(start + 360 * i / n)), 4))
            for i in range(n)]


def hipped(corners):
    return (corners, ["eave"] * len(corners))


# Floor plans of every kind: rectilinear, polygons, and curves (drawn, as in Lapin, as short straight sides).
SHAPES = {
    # rectilinear
    "Z": hipped([(0, 0), (8, 0), (8, 6), (14, 6), (14, 12), (6, 12), (6, 6), (0, 6)]),
    "H": hipped([(0, 0), (5, 0), (5, 5), (11, 5), (11, 0), (16, 0), (16, 14), (11, 14), (11, 9), (5, 9), (5, 14), (0, 14)]),
    "cross": hipped([(4, 0), (9, 0), (9, 4), (13, 4), (13, 9), (9, 9), (9, 13), (4, 13), (4, 9), (0, 9), (0, 4), (4, 4)]),
    "E": hipped([(0, 0), (12, 0), (12, 4), (5, 4), (5, 6), (12, 6), (12, 10), (5, 10), (5, 12), (12, 12), (12, 16), (0, 16)]),
    "stepped": hipped([(0, 0), (12, 0), (12, 4), (9, 4), (9, 8), (6, 8), (6, 12), (0, 12)]),
    "thin-wing": hipped([(0, 0), (10, 0), (10, 6), (4, 6), (4, 14), (2.5, 14), (2.5, 6), (0, 6)]),
    "L-hipped": hipped([(0, 6), (6, 6), (6, 0), (12, 0), (12, 12), (0, 12)]),
    "Z-gabled": ([(0, 0), (8, 0), (8, 6), (14, 6), (14, 12), (6, 12), (6, 6), (0, 6)],
                 ["eave", "eave", "eave", "gable", "eave", "eave", "eave", "gable"]),
    "cross-gabled": ([(4, 0), (9, 0), (9, 4), (13, 4), (13, 9), (9, 9), (9, 13), (4, 13), (4, 9), (0, 9), (0, 4), (4, 4)],
                     ["gable", "eave", "eave", "gable", "eave", "eave", "gable", "eave", "eave", "gable", "eave", "eave"]),
    # polygons
    "hexagon": hipped(polygon(6, 5.0)),
    "octagon": hipped(polygon(8, 5.0, 22.5)),
    "trapezoid": ([(0, 0), (12, 0), (10, 6), (2, 6)], ["eave", "gable", "eave", "gable"]),
    "trapezoid-hipped": hipped([(0, 0), (12, 0), (10, 6), (2, 6)]),
    "pentagon-irregular": hipped([(0, 0), (9, 0), (11, 5), (5, 9), (-1, 5)]),
    "triangle": hipped([(0, 0), (12, 0), (6, 8)]),
    "chamfered-corner": hipped([(0, 0), (10, 0), (10, 4), (8, 6), (0, 6)]),
    "chamfered-gabled": ([(0, 0), (10, 0), (10, 4), (8, 6), (0, 6)], ["eave", "gable", "eave", "eave", "gable"]),
    # curves
    "circle": hipped(polygon(24, 5.0)),
    "apse": hipped([(0, 0), (8, 0)] + arc(8, 3, 3, -90, 90, 8)[1:-1] + [(8, 6), (0, 6)]),
    "apse-gabled": ([(0, 0), (8, 0)] + arc(8, 3, 3, -90, 90, 8)[1:-1] + [(8, 6), (0, 6)],
                    ["eave"] + ["eave"] * 8 + ["eave", "gable"]),  # the straight side, the apse's 8 sides, the other side, the gable
    "bay-curved": hipped([(0, 0), (10, 0), (10, 6), (7, 6)] + arc(5, 6, 2, 0, 180, 8)[1:-1] + [(3, 6), (0, 6)]),
    "rounded-corners": hipped(arc(1, 1, 1, 180, 270, 4)[:-1] + arc(9, 1, 1, 270, 360, 4)[:-1] + arc(9, 5, 1, 0, 90, 4)[:-1]
                              + arc(1, 5, 1, 90, 180, 4)[:-1]),
    "bow-front": hipped([(0, 0), (12, 0), (12, 6)] + [(round(12 - 12 * i / 8, 4), round(6 + 1.2 * math.sin(math.pi * i / 8), 4)) for i in range(1, 8)] + [(0, 6)]),
}


def quarter(r):
    """The rise of a quarter circle's arc off its chord, bulging to the chord's right (out of an anticlockwise plan)."""
    return -r * (1 - math.cos(math.pi / 4))


def straight(corners):
    """A plan's outline as wall lines (a, b, rise), every wall straight."""
    return [(a, b, 0.0) for a, b in zip(corners, corners[1:] + corners[:1])]


# Plans read from their walls, no roof sketch: wall lines (a, b, rise), anticlockwise
WALL_PLANS = {
    "rect": straight(RECT),
    "L": straight(L_PLAN[0]),
    "T": straight(T_PLAN[0]),
    "U": straight(U_PLAN[0]),
    "apse": [((0, 0), (8, 0), 0), ((8, 0), (11, 3), quarter(3)), ((11, 3), (8, 6), quarter(3)), ((8, 6), (0, 6), 0),
             ((0, 6), (0, 0), 0)],
    "circle": [((8, 4), (4, 8), quarter(4)), ((4, 8), (0, 4), quarter(4)), ((0, 4), (4, 0), quarter(4)),
               ((4, 0), (8, 4), quarter(4))],
    # an L whose wing ends in a half round, its walls running on into it along its tangent
    "L-round-end": [((0, 6), (6, 6), 0), ((6, 6), (6, 0), 0), ((6, 0), (12, 0), -3.0), ((12, 0), (12, 12), 0),
                    ((12, 12), (0, 12), 0), ((0, 12), (0, 6), 0)],
    # an L whose wing's inner wall steps out 1 m for the 4 m nearest the inside corner: a wider stretch, a higher ridge,
    # a hip down to the stagger and a valley at it
    "L-stagger": straight([(0, 6), (5, 6), (5, 2), (6, 2), (6, 0), (12, 0), (12, 12), (0, 12)]),
    # Ts whose leg is shorter than the bar's arms: 4 wide and 3 long (Lapin's outline creases the bar's slope from the
    # leg's ridge up to the main one: the main ridge stays one), and 6 wide but 2 long (shorter than half its width)
    "T-short-leg": straight([(0, 0), (8, 0), (8, -3), (12, -3), (12, 0), (20, 0), (20, 6), (0, 6)]),
    "T-short-wide-leg": straight([(0, 0), (7, 0), (7, -2), (13, -2), (13, 0), (20, 0), (20, 6), (0, 6)]),
    # three or more wings: a cross with short arms, and an E whose middle leg is shorter than the outer two
    "cross": straight([(0, 0), (8, 0), (8, -3), (12, -3), (12, 0), (20, 0), (20, 6), (12, 6), (12, 9), (8, 9), (8, 6), (0, 6)]),
    "E": straight([(0, 0), (5, 0), (5, 6), (9.5, 6), (9.5, 3), (14.5, 3), (14.5, 6), (19, 6), (19, 0), (24, 0), (24, 12), (0, 12)]),
    # an L with its inside corner rounded: a concave quarter circle (radius 3) between the two walls
    "L-round-inside": [((0, 6), (3, 6), 0), ((3, 6), (6, 3), -quarter(3)), ((6, 3), (6, 0), 0), ((6, 0), (12, 0), 0),
                       ((12, 0), (12, 12), 0), ((12, 12), (0, 12), 0), ((0, 12), (0, 6), 0)],
}


BASE = {"corners": RECT, "kinds": RECT_KINDS, "pitch": 35.0, "eaves": 0.3, "gable": 0.2, "walls": "cavity", "layers": "four",
        "not_structural": (), "fill": True, "plate": True, "match": True, "cut": None, "soffit": None, "ends": None,
        "origin": (0.0, 0.0), "refuse": False, "ridge": "dry", "apex": "mitre", "lines": None}  # ridge: the ridge and hip tiles' fixing, or None for none


def case(name, **changes):
    return dict(BASE, name=name, **changes)


def cases():
    c = [case("baseline")]
    c += [case(f"pitch-{p:g}", pitch=p) for p in (15, 22.5, 28, 40, 45, 55, 60)]
    c += [case(f"overhang-{int(e * 1000)}-{int(g * 1000)}", eaves=e, gable=g) for e, g in ((0.0, 0.0), (0.15, 0.05), (0.6, 0.3), (1.0, 0.5))]
    c += [case(f"layers-{name}", layers=name) for name in ("default", "plywood", "thin")]
    c += [case(f"walls-{name}", walls=name) for name in ("default", "timber", "solid")]
    c += [case("walls-eave-not-structural", not_structural=(0,)),
          case("walls-gable-not-structural", not_structural=(1,)),
          case("walls-none-structural", not_structural=(0, 1, 2, 3))]
    c += [case("fill-off", fill=False), case("plate-off", plate=False), case("plate-width-set", match=False),
          case("eaves-square-flat", cut="square", soffit="flat"), case("eaves-flat-soffit", soffit="flat")]
    c += [case("ridge-off", ridge=None), case("ridge-mortar", ridge="mortar"),
          case("ridge-mortar-hip-hip", ridge="mortar", ends=["hip", "hip"]),
          case("ridge-mortar-60", ridge="mortar", pitch=60.0), case("ridge-dry-15", pitch=15.0, ends=["hip", "half"]),
          case("ridge-L-hips", corners=L_PLAN[0], kinds=L_PLAN[1], ends=["hip", "hip"]),
          case("ridge-T-mortar-hips", corners=T_PLAN[0], kinds=T_PLAN[1], ridge="mortar", ends=["hip", "hip", "hip"]),
          case("ridge-over-hip-hip", ridge="mortar", apex="over", ends=["hip", "hip"]),
          case("ridge-over-L-hips-45", corners=L_PLAN[0], kinds=L_PLAN[1], ridge="mortar", apex="over", ends=["hip", "hip"], pitch=45.0),
          case("ridge-over-T-half", corners=T_PLAN[0], kinds=T_PLAN[1], ridge="mortar", apex="over", ends=["half", "half", "half"]),
          case("ridge-dry-T-hips-50", corners=T_PLAN[0], kinds=T_PLAN[1], ends=["hip", "hip", "hip"], pitch=50.0)]
    c += [case("plan-small-4x3", corners=[(0, 0), (4, 0), (4, 3), (0, 3)]),
          case("plan-long-20x6", corners=[(0, 0), (20, 0), (20, 6), (0, 6)]),
          case("plan-turned-25", corners=turned(10, 6, 25)),
          case("plan-skewed-70", corners=skewed(10, 6, 70)),
          case("plan-L", corners=L_PLAN[0], kinds=L_PLAN[1]),
          case("plan-T", corners=T_PLAN[0], kinds=T_PLAN[1]),
          case("plan-U", corners=U_PLAN[0], kinds=U_PLAN[1])]
    c += [case("ends-hip-gable", ends=["hip", "gable"]), case("ends-hip-hip", ends=["hip", "hip"]),
          case("ends-half-gablet", ends=["half", "gablet"]), case("ends-gablet-gablet", ends=["gablet", "gablet"]),
          case("ends-half-half", ends=["half", "half"]),
          case("ends-L-half-gablet", corners=L_PLAN[0], kinds=L_PLAN[1], ends=["half", "gablet"]),
          case("ends-T-gablets", corners=T_PLAN[0], kinds=T_PLAN[1], ends=["gablet", "gablet", "gablet"])]
    # as people draw them: Lapin's walls and roof left as they come, the user's own roof, mixed
    c += [case("as-drawn-default", walls="default", layers="default", pitch=28.0, eaves=0.6, gable=0.3),
          case("as-drawn-plywood", walls="default", layers="plywood", pitch=28.0, eaves=0.6, gable=0.3),
          case("as-drawn-L", corners=L_PLAN[0], kinds=L_PLAN[1], walls="default", layers="default"),
          case("mixed-T-timber-plywood-45", corners=T_PLAN[0], kinds=T_PLAN[1], walls="timber", layers="plywood", pitch=45.0),
          case("mixed-L-gablet-default", corners=L_PLAN[0], kinds=L_PLAN[1], walls="default", layers="default", ends=["gablet", "hip"]),
          case("mixed-low-thin-solid", pitch=15.0, layers="thin", walls="solid", eaves=0.15, gable=0.05)]
    c += [case(f"shape-{name}", corners=corners, kinds=kinds) for name, (corners, kinds) in SHAPES.items()]
    c += [case("shape-hexagon-default", corners=SHAPES["hexagon"][0], kinds=SHAPES["hexagon"][1], walls="default", layers="default"),
          case("shape-circle-plywood-28", corners=SHAPES["circle"][0], kinds=SHAPES["circle"][1], layers="plywood", pitch=28.0)]
    # read from the walls alone, no roof sketch: every edge an eave, curves in chords (a cone over a round wall)
    c += [case(f"walls-{name}", lines=lines, kinds=None) for name, lines in WALL_PLANS.items()]
    c += [case("walls-L-round-end-gable", lines=WALL_PLANS["L-round-end"], kinds=None, ends=["gable"]),
          case("walls-L-gablet-ends", lines=WALL_PLANS["L"], kinds=None, ends=["gablet", "gablet"])]
    c += [case("origin-1km", origin=(1000.0, 1000.0)),
          case("origin-400km", origin=(400000.0, 400000.0), refuse=True)]  # Lapin takes no body more than 10 km out
    return c


def build_case(k: dict) -> dict:
    """Make the project, read the sketch as the wizard would, set the case's options and build."""
    ox, oy = k["origin"]
    if k["lines"]:  # read from the walls, as the wizard does from walls selected
        ctx = lt.wall_project([((a[0] + ox, a[1] + oy), (b[0] + ox, b[1] + oy), rise) for a, b, rise in k["lines"]], k["walls"])
        st = cr.walls_settings(ctx["walls"], pitch=k["pitch"], eaves_overhang=k["eaves"], gable_overhang=k["gable"],
                               layers=lt.LAYERS[k["layers"]])
    else:
        corners = [(x + ox, y + oy) for x, y in k["corners"]]
        ctx = lt.project(corners, k["kinds"], k["pitch"], k["eaves"], k["gable"], k["walls"], k["layers"], k["not_structural"])
        st = cr.sketch_settings(ctx["sketch"])
    st["fill"]["on"] = k["fill"]
    st["plate"]["on"] = k["plate"]
    st["plate"]["match"] = k["match"]
    if not k["match"]:
        st["plate"]["width"] = 0.100
    st["ridge"].update(on=bool(k["ridge"]), fixing=k["ridge"] or "dry", apex=k["apex"])
    if k["cut"]:
        st["eaves"]["cut"][-1] = k["cut"]
    if k["soffit"]:
        st["eaves"]["soffit"] = k["soffit"]
    if k["ends"]:
        cr.to_plan(st)
        ends = sorted(cr.roof_ends(st), key=lambda e: int(e[1:]))
        st["ends"] = {e: {"form": f} for e, f in zip(ends, k["ends"])}
        cr.apply_ends(st)
    return {"ctx": ctx, "st": st}


def run(k: dict) -> dict:
    row = {"case": k["name"], "check": "", "closed": "", "volume": "", "ridge": "", "walls": "", "poke": "", "plates": "",
           "rebuild": "", "time": "", "note": ""}
    lt.stop_scripts()
    try:
        made = build_case(k)
    except Exception as e:  # noqa: BLE001
        row["check"] = "ok" if k["refuse"] else "FAIL"
        row["note"] = f"setting up: {e}"[:200]
        return row
    st, ctx = made["st"], made["ctx"]
    problems = cr.check(st)
    if problems:
        row["check"] = "ok" if k["refuse"] else "FAIL"
        row["note"] = " ".join(problems)[:200]
        return row
    row["check"] = "ok"
    t0 = time.time()
    try:
        roof = cr.build(st, follow=False)
    except BaseException as e:  # noqa: BLE001 (SystemExit included)
        row["closed"] = "ok" if k["refuse"] else "FAIL"
        row["note"] = str(e)[:200]
        row["time"] = f"{time.time() - t0:.1f}"
        return row
    took = time.time() - t0
    row["time"] = f"{took:.1f}" + ("" if took <= TIME_LIMIT else " SLOW")
    if k["refuse"]:
        row["closed"] = "FAIL"
        row["note"] = "built, though it should have been refused"
        return row
    row["closed"] = "ok"
    ours = sum(cr.signed_volume(p["faces"]) for p in cr.roof_parts(st))
    theirs = lt.roof_volume(roof)
    row["volume"] = "ok" if theirs is not None and abs(theirs - ours) <= 0.005 * ours else f"FAIL {theirs} vs {ours:.4f}"
    want = sum(cr.signed_volume(p["faces"]) for p in cr.ridge_parts(st))
    made = st.get("ridge_made")
    if not want:
        row["ridge"] = "ok" if not made else "FAIL made, none wanted"
    else:
        got = lt.roof_volume(made) if made else None
        row["ridge"] = "ok" if got is not None and abs(got - want) <= 0.01 * want else f"FAIL {got} vs {want:.4f}"
    bad = lt.problems(ctx["walls"])
    row["walls"] = "ok" if not bad else f"FAIL {len(bad)}"
    through, uncovered = lt.poking_through(ctx["walls"])
    row["poke"] = "ok" if not through and not uncovered else f"FAIL {through} through, {uncovered} uncovered"
    expected = sum(1 for key in cr.plate_keys(st) if cr.plate_of(st, key))
    got = len(st.get("made") or {})
    structural = [key for key, w in (st.get("walls") or {}).items() if w.get("structural") is False]
    wanted = expected if st["plate"]["on"] else 0
    row["plates"] = "ok" if got == wanted and not (structural and any(key in (st.get("made") or {}) for key in structural)) \
        else f"FAIL made {got}, expected {wanted}"
    try:
        again, same = cr.starting_point()
        again["pitch"] = again["pitch"] + 5
        rebuilt = cr.build(again, same, follow=False)
        bad = lt.problems(ctx["walls"] + [rebuilt])
        row["rebuild"] = "ok" if rebuilt == same and not bad else f"FAIL {'another roof' if rebuilt != same else f'{len(bad)} problems'}"
    except BaseException as e:  # noqa: BLE001
        row["rebuild"] = "FAIL"
        row["note"] = f"rebuild: {e}"[:200]
    return row


COLUMNS = ["check", "closed", "volume", "ridge", "walls", "poke", "plates", "rebuild", "time"]


# Cases held up by a problem in Lapin itself, by its ID in the Lapin issues register: still run and shown, marked with the
# ID, but not counted against Concept Roof. One that passes is reported, so its entry (and any workaround) can go.
KNOWN = {
    "plan-turned-25": "L-02",  # a wall cut fails in some cutter orders
    "ridge-over-T-half": "L-02",  # its rebuild: the same with the ridge off
    **{f"shape-{s}": "L-02" for s in (  # the roof closes; a wall cut Lapin cannot make (not yet reduced)
        "octagon", "chamfered-gabled", "rounded-corners", "bow-front")},
}


def failed(row) -> bool:
    return any(str(row[c]).startswith("FAIL") or "SLOW" in str(row[c]) for c in COLUMNS)


def flag(row) -> str:
    known = KNOWN.get(row["case"])
    if failed(row):
        return f"  (Lapin {known})" if known else "  <<"
    return f"  passes now: is {known} fixed?" if known else ""


def main(argv):
    out_csv = None
    if "--csv" in argv:
        k = argv.index("--csv")
        out_csv, argv = argv[k + 1], argv[:k] + argv[k + 2:]
    every = cases()
    if "--list" in argv:
        print("\n".join(k["name"] for k in every))
        return 0
    chosen = [k for k in every if not argv or any(k["name"].startswith(a) for a in argv)]
    rows = []
    print(f"{'case':30} " + " ".join(f"{c:8}" for c in COLUMNS))
    for k in chosen:
        row = run(k)
        rows.append(row)
        print(f"{row['case']:30} " + " ".join(f"{str(row[c]).split(' ')[0] or '-':8}" for c in COLUMNS)
              + (f"  {row['note']}" if row["note"] else "") + flag(row), flush=True)
        for c in COLUMNS:
            if str(row[c]).startswith("FAIL") and " " in str(row[c]):
                print(f"{'':32}{c}: {row[c]}", flush=True)
    bad = [r for r in rows if failed(r) and r["case"] not in KNOWN]  # Concept Roof's own
    known = [r for r in rows if failed(r) and r["case"] in KNOWN]
    fixed = [r for r in rows if not failed(r) and r["case"] in KNOWN]
    print(f"\n{len(rows)} cases, {len(bad)} with a new failure" + (": " + ", ".join(r["case"] for r in bad) if bad else ""))
    if known:
        print(f"{len(known)} held up by Lapin: " + ", ".join(f"{r['case']} ({KNOWN[r['case']]})" for r in known))
    if fixed:
        print(f"{len(fixed)} that Lapin held up now pass: " + ", ".join(f"{r['case']} ({KNOWN[r['case']]})" for r in fixed))
    if out_csv:
        with open(out_csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["case"] + COLUMNS + ["note"])
            w.writeheader()
            w.writerows(rows)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
