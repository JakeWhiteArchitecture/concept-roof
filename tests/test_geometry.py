"""The geometry of a Concept Roof, checked without Lapin: run with  python -m unittest discover tests"""

import copy
import math
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import concept_roof as cr  # noqa: E402

OUTLINE = [(0, 0), (8, 0), (8, 6), (0, 6)]
KINDS = ["eave", "gable", "eave", "gable"]


def settings(**changes):
    st = cr.new_settings(OUTLINE, KINDS, base_z=3.0, storey="storey", pitch=35.0, eaves_overhang=0.3, gable_overhang=0.2)
    st["plate"]["on"] = False  # most tests are about the roof alone; the Plates tests switch it on
    st.update(changes)
    cr.fit_layers(st)
    return st


WALL = {"id": "w", "outer": -0.253, "inner": 0.065, "skins": [
    {"name": "Brick", "h0": -0.253, "h1": -0.15, "core": False, "color": "#b5654a"},
    {"name": "Cavity insulation", "h0": -0.15, "h1": -0.05, "core": False, "color": "#e9d98a"},
    {"name": "Blockwork", "h0": -0.05, "h1": 0.05, "core": True, "color": "#9a9a9a"},
    {"name": "Plaster", "h0": 0.05, "h1": 0.065, "core": False, "color": "#e8e2d6"}]}


def walled(pitch=35.0, **changes):
    """A roof over four cavity walls, with wall plates on."""
    st = settings(pitch=pitch, **changes)
    st["walls"] = {key: dict(WALL, id=key) for key in ("eave_a", "eave_b", "gable_a", "gable_b")}
    st["plate"] = dict(cr.DEFAULT_PLATE)
    return st


def crosses_itself(points):
    """Does a closed outline cross itself? (two edges that are not neighbours meeting)"""
    def turn(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    n = len(points)
    for i in range(n):
        a, b = points[i], points[(i + 1) % n]
        for j in range(i + 2, n):
            if (j + 1) % n == i:
                continue
            c, d = points[j], points[(j + 1) % n]
            if turn(a, b, c) * turn(a, b, d) < -1e-12 and turn(c, d, a) * turn(c, d, b) < -1e-12:
                return True
    return False


def edges_of(faces):
    """How many faces use each edge of a solid, whatever way round: 2 everywhere when it is closed."""
    count = {}
    for face in faces:
        pts = [tuple(p) for p in face["outer"]]
        for a, b in zip(pts, pts[1:] + pts[:1]):
            key = tuple(sorted((a, b)))
            count[key] = count.get(key, 0) + 1
    return count


class Frame(unittest.TestCase):
    def test_axes_of_a_rectangle(self):
        f = cr.frame_of(settings())
        self.assertAlmostEqual(f["length"], 8)
        self.assertAlmostEqual(f["span"], 6)
        self.assertEqual((f["u"], f["v"]), ((1.0, 0.0), (0.0, 1.0)))

    def test_the_other_pair_as_eaves(self):
        f = cr.frame_of(settings(kinds=["gable", "eave", "gable", "eave"]))
        self.assertAlmostEqual(f["length"], 6)
        self.assertAlmostEqual(f["span"], 8)

    def test_a_turned_rectangle(self):
        c, s = math.cos(0.5), math.sin(0.5)
        outline = [(x * c - y * s + 10, x * s + y * c - 4) for x, y in OUTLINE]
        st = settings(outline=[list(p) for p in outline])
        self.assertAlmostEqual(cr.frame_of(st)["span"], 6)
        self.assertEqual(cr.check(st), [])

    def test_refuses_a_hip_and_a_skewed_outline(self):
        with self.assertRaises(cr.ConceptRoofError):
            cr.frame_of(settings(kinds=["eave"] * 4))
        with self.assertRaises(cr.ConceptRoofError):
            cr.frame_of(settings(outline=[[0, 0], [8, 0], [9, 6], [0, 6]]))


class Layers(unittest.TestCase):
    def test_the_stack_is_measured_plumb_from_the_rafter_zone(self):
        st = settings()
        cos = math.cos(math.radians(35))
        (r_under, r_plumb), (t_under, t_plumb) = cr.stack(st)
        self.assertEqual(r_under, 0)
        self.assertAlmostEqual(r_plumb, 0.150 / cos)
        self.assertAlmostEqual(t_under, 0.150 / cos)
        self.assertAlmostEqual(t_plumb, 0.070 / cos)

    def test_a_layer_under_the_rafter_zone_goes_below_it(self):
        lining = {"name": "Lining", "material": "Plasterboard", "thickness": 0.06, "role": "finish"}
        st = settings(layers=[lining] + [dict(layer) for layer in cr.DEFAULT_LAYERS])
        self.assertEqual(st["rafter"], 1)
        self.assertAlmostEqual(cr.stack(st)[0][0], -0.06 / math.cos(math.radians(35)))

    def test_a_plumb_end_stands_at_the_overhang(self):
        st = settings()
        (h0, z0), (h1, z1) = cr.eave_end(st, 0)
        self.assertAlmostEqual(h0, -0.3)
        self.assertAlmostEqual(h1, -0.3)
        self.assertAlmostEqual(z0, -0.3 * math.tan(math.radians(35)))
        self.assertAlmostEqual(z1 - z0, 0.150 / math.cos(math.radians(35)))

    def test_a_square_end_is_square_to_the_slope(self):
        st = settings()
        st["eaves"]["cut"][1] = "square"
        (h0, z0), (h1, z1) = cr.eave_end(st, 1)
        self.assertAlmostEqual(h0, -(0.3 + 0.05))  # the top layer runs 50 mm past the overhang
        self.assertAlmostEqual(math.hypot(h1 - h0, z1 - z0), 0.070)
        slope = (math.cos(math.radians(35)), math.sin(math.radians(35)))
        self.assertAlmostEqual((h1 - h0) * slope[0] + (z1 - z0) * slope[1], 0)

    def test_a_flat_soffit_cuts_the_foot_off_level(self):
        st = settings()
        st["eaves"]["soffit"], st["eaves"]["soffit_face"] = "flat", 0.09
        (hf, zf), (he, ze), (ht, zt) = cr.eave_end(st, 0)
        self.assertAlmostEqual(zf, ze)
        self.assertAlmostEqual(zt - ze, 0.09)
        self.assertAlmostEqual(he, -0.3)
        self.assertAlmostEqual(zf, hf * math.tan(math.radians(35)))  # where the level cut meets the sloping underside

    def test_a_lining_stops_at_the_wall_inner_face(self):
        lining = {"name": "Lining", "material": "Plasterboard", "thickness": 0.06, "role": "finish"}
        st = settings(layers=[lining] + [dict(layer) for layer in cr.DEFAULT_LAYERS])
        wall = {"id": "w", "skins": [], "outer": -0.25, "inner": 0.065}
        st["walls"] = {"eave_a": wall, "gable_a": dict(wall, id="g")}
        self.assertAlmostEqual(cr.eave_end(st, 0, wall)[0][0], 0.065)
        self.assertAlmostEqual(cr.layer_run(st, 0)[0], 0.065)
        self.assertAlmostEqual(cr.layer_run(st, 0)[1], 8.0)  # no wall was found under the other gable

    def test_the_internal_finish_mitres_with_the_walls_plaster(self):
        lining = {"name": "Lining", "material": "Plasterboard", "thickness": 0.06, "role": "finish"}
        st = settings(layers=[lining] + [dict(layer) for layer in cr.DEFAULT_LAYERS])
        st["walls"] = {"eave_a": dict(WALL)}
        (h_face, z_face), (h_back, z_back) = cr.eave_end(st, 0, WALL)
        self.assertAlmostEqual(h_face, WALL["inner"])               # its underside stops at the wall's inner face
        self.assertAlmostEqual(h_back, WALL["inner"] - 0.015)       # its top at the back of the 15 mm plaster
        under, plumb = cr.stack(st)[0]
        tan = math.tan(math.radians(35))
        self.assertAlmostEqual(z_face, h_face * tan + under)
        self.assertAlmostEqual(z_back, h_back * tan + under + plumb)
        for i in range(len(st["layers"])):
            self.assertEqual(cr.open_edges(cr.plan_layer_faces(cr.as_plan(st), i)), 0)

    def test_the_finishes_over_the_lowest_run_on_to_the_back_of_the_plaster(self):
        board = {"name": "Plasterboard", "material": "Plasterboard", "thickness": 0.015, "role": "finish"}
        lining = {"name": "Lining", "material": "Internal lining", "thickness": 0.06, "role": "finish"}
        st = settings(layers=[board, lining] + [dict(layer) for layer in cr.DEFAULT_LAYERS])
        (_, _), (back, top) = cr.eave_end(st, 0, WALL)
        (h0, z0), (h1, z1) = cr.eave_end(st, 1, WALL)
        self.assertAlmostEqual(h0, WALL["inner"] - 0.015)   # over the plaster, at the back of it: no slot left beside the mitre
        self.assertAlmostEqual(h1, h0)                      # cut plumb
        self.assertAlmostEqual(z0, top)                     # sitting on the plasterboard's mitred top

    def test_an_overhang_is_measured_from_the_wall_outer_face(self):
        st = settings()
        wall = {"id": "w", "skins": [], "outer": -0.25, "inner": 0.065}
        st["walls"] = {"gable_a": wall}
        self.assertAlmostEqual(cr.eave_end(st, 0, wall)[0][0], -0.25 - 0.3)
        self.assertAlmostEqual(cr.eave_end(st, 0)[0][0], -0.3)            # no wall: from the outline
        self.assertAlmostEqual(cr.layer_run(st, 0)[0], -0.25 - 0.2)
        self.assertAlmostEqual(cr.layer_run(st, 0)[1], 8.2)

    def test_layers_run_past_the_gables(self):
        st = settings()
        self.assertEqual(cr.layer_run(st, 0), (-0.2, 8.2))
        self.assertEqual(cr.layer_run(st, 1), (-0.25, 8.25))


class Solids(unittest.TestCase):
    def cases(self):
        plain = settings()
        square = settings()
        square["eaves"]["cut"] = ["plumb", "square"]
        flat = settings()
        flat["eaves"]["soffit"] = "flat"
        lining = {"name": "Lining", "material": "Plasterboard", "thickness": 0.06, "role": "finish"}
        three = settings(layers=[lining] + [dict(layer) for layer in cr.DEFAULT_LAYERS])
        return {"plain": plain, "square": square, "flat": flat, "three": three}

    def test_every_layer_is_a_closed_solid(self):
        for name, st in self.cases().items():
            for i in range(len(st["layers"])):
                with self.subTest(case=name, layer=i):
                    uses = edges_of(cr.layer_faces(st, i))
                    self.assertTrue(all(n == 2 for n in uses.values()), "an edge is not shared by exactly two faces")

    def test_every_face_looks_outward_whichever_way_the_outline_was_drawn(self):
        for name, st in self.cases().items():
            clockwise = dict(st, outline=[list(p) for p in reversed(OUTLINE)])
            for which, case in (("anticlockwise", st), ("clockwise", clockwise)):
                for i in range(len(case["layers"])):
                    with self.subTest(case=name, outline=which, layer=i):
                        self.assertAlmostEqual(cr.signed_volume(cr.layer_faces(case, i)), cr.layer_volume(case, i), places=3)  # corners are rounded to a micron

    def test_the_section_does_not_cross_itself_at_the_ridge(self):
        st = settings()
        section = cr.layer_section(st, 0)
        ridge = [p for p in section if abs(p[0] - 3.0) < 1e-9]
        self.assertEqual(len(ridge), 2)
        self.assertAlmostEqual(ridge[0][1] - ridge[1][1], 0.150 / math.cos(math.radians(35)))

    def test_a_plain_layer_measures_thickness_times_slope_area(self):
        st = settings()
        cos = math.cos(math.radians(35))
        slope_length = (3.0 + 0.3) / cos  # ridge to the plumb cut, measured on the slope
        expected = 2 * slope_length * 0.150 * (8 + 2 * 0.2)
        self.assertAlmostEqual(cr.layer_volume(st, 0), expected, places=6)

    def test_bad_settings_are_named(self):
        self.assertEqual(cr.check(settings()), [])
        self.assertTrue(cr.check(settings(pitch=2)))
        wide = settings()
        wide["eaves"]["proj"][0] = -3.5  # the rafter zone pulled back past the ridge
        self.assertTrue(cr.check(wide))

    def test_parts_carry_a_name_a_colour_and_a_material(self):
        parts = cr.roof_parts(settings(), {"Clay tile": "#b0563d"})
        names = [p["name"] for p in parts]
        self.assertEqual(names[-1], "Tiling zone")
        self.assertEqual(set(names[:-1]), {"Rafter zone", "Insulation"})  # the rafter zone in pieces round the insulation
        self.assertEqual(parts[-1]["color"], "#b0563d")
        ridge = cr.ridge_parts(settings(), {"Clay tile": "#b0563d"})  # an element of their own
        self.assertEqual(sorted(p["name"] for p in ridge), ["Ridge batten", "Ridge tiles"])  # the end caps one with the tile
        tile, batten = (next(p for p in ridge if p["name"] == n) for n in ("Ridge tiles", "Ridge batten"))
        self.assertEqual(tile["material"], "Ridge tile")  # a material of its own, no tiling hatch in elevation
        self.assertEqual(tile["color"], "#b0563d")  # in the roof's colour until the project has the material
        self.assertEqual(batten["material"], "Softwood")
        self.assertEqual(parts[0]["material"], "Rafter zone")  # its own material, drawn like an air space


class Ridge(unittest.TestCase):
    """Half-round tiles along the ridges and hips, on a batten (dry) or a mortar bed, a hip iron at each hip's foot."""

    def hipped(self, fixing="dry"):
        st = Ends().plan("L")
        st["ends"] = {k: {"form": "hip"} for k in cr.find_ends(st)}
        cr.apply_ends(st)
        st["ridge"] = dict(cr.DEFAULT_RIDGE, fixing=fixing)
        return st

    def test_every_ridge_and_hip_gets_a_run(self):
        runs = cr.ridge_runs(cr.as_plan(self.hipped()))
        kinds = sorted(r["kind"] for r in runs)
        self.assertEqual(kinds.count("ridge"), 2)
        self.assertEqual(kinds.count("hip"), 5)  # two at each hipped end, one at the L's outside corner
        self.assertEqual(sum(r["foot"] is not None for r in runs), 5)

    def test_every_plan_and_end_form_builds_closed_ridge_pieces(self):
        for name in ("L", "T", "U", "Z", "L-narrow-wing"):
            for form in cr.END_FORMS:
                for fixing in ("dry", "mortar"):
                    st = Ends().plan(name)
                    st["ends"] = {k: {"form": form} for k in cr.find_ends(st)}
                    cr.apply_ends(st)
                    st["ridge"] = dict(cr.DEFAULT_RIDGE, fixing=fixing)
                    for part in cr.ridge_parts(st):
                        where = f"{name}, {form}, {fixing}, {part['name']}"
                        self.assertTrue(all(c == 2 for c in edges_of(part["faces"]).values()), where)
                        self.assertTrue(all(c == 2 for c in edges_of(cr.for_lapin(part["faces"])).values()), where)
                        self.assertGreater(cr.signed_volume(part["faces"]), 0, where)

    def test_every_pitch_gives_pieces_lapin_takes(self):
        """Closed, outward and with no face too small for Lapin, as handed to it, from 10 to 60 degrees: the tile's
        underside meets the tiles at a different place at every pitch, and steep tiles sit up on the apex."""
        def area(points):
            n = [0.0, 0.0, 0.0]
            for a, b in zip(points, points[1:] + points[:1]):
                n[0] += (a[1] - b[1]) * (a[2] + b[2])
                n[1] += (a[2] - b[2]) * (a[0] + b[0])
                n[2] += (a[0] - b[0]) * (a[1] + b[1])
            return math.sqrt(sum(c * c for c in n)) / 2
        for k in range(4, 25):
            for name in ("rectangle", "L", "T"):
                for fixing in ("dry", "mortar"):
                    if name == "rectangle":
                        st = walled()
                        cr.to_plan(st)
                    else:
                        st = Ends().plan(name)
                        st["ends"] = {e: {"form": "hip"} for e in cr.find_ends(st)}
                        cr.apply_ends(st)
                    st["pitch"] = k * 2.5
                    st["ridge"] = dict(cr.DEFAULT_RIDGE, fixing=fixing)
                    for part in cr.ridge_parts(st):
                        faces = cr.for_lapin(part["faces"])
                        where = f"{name}, {k * 2.5} degrees, {fixing}, {part['name']}"
                        self.assertTrue(all(c == 2 for c in edges_of(faces).values()), where)
                        self.assertGreater(min(area(f["outer"]) for f in faces), 1e-8, where)
                        self.assertGreater(cr.signed_volume(part["faces"]), 0, where)

    def test_no_two_runs_lie_on_each_other(self):
        for name in ("L", "T", "U", "Z", "L-narrow-wing"):
            for form in cr.END_FORMS:
                st = Ends().plan(name)
                st["ends"] = {k: {"form": form} for k in cr.find_ends(st)}
                cr.apply_ends(st)
                runs = cr.ridge_runs(cr.as_plan(st))
                for i, r in enumerate(runs):
                    for o in runs[i + 1:]:
                        same = {tuple(round(c, 4) for c in p) for p in (r["a"], r["b"])} == {tuple(round(c, 4) for c in p) for p in (o["a"], o["b"])}
                        self.assertFalse(same, f"{name}, {form}: a run twice")
        st = Ends().plan("T")
        st["ends"] = {k: {"form": "hip"} for k in cr.find_ends(st)}
        cr.apply_ends(st)
        runs = cr.ridge_runs(cr.as_plan(st))
        at = [p for r in runs for p in (r["a"], r["b"]) if r["kind"] == "ridge"]
        self.assertEqual(sum(1 for p in at if math.dist(p, (7.0, 3.0)) < 1e-6), 3)  # the T's three ridges meet at its stem

    def test_both_fixings_build_closed_solids_resting_on_the_tiles(self):
        for fixing, under, end in (("dry", "Ridge batten", None), ("mortar", "Ridge mortar", None)):
            st = self.hipped(fixing)
            st["ridge"]["iron"] = True
            parts = cr.ridge_parts(st)
            self.assertEqual({p["name"] for p in parts}, {"Ridge tiles", under, "Hip iron"} | ({end} if end else set()), fixing)
            # each dry hip's end cap one with its tile; a bedded one's mortar runs out to its end
            for part in parts:
                self.assertTrue(all(c == 2 for c in edges_of(part["faces"]).values()), f"{fixing}, {part['name']}")
                self.assertGreater(cr.signed_volume(part["faces"]), 0, f"{fixing}, {part['name']}")
            self.assertEqual(sum(p["name"] == "Hip iron" for p in parts), 5)

    def test_the_ridge_tile_sits_on_the_slopes_and_reaches_the_verge(self):
        st = walled()
        cr.to_plan(st)
        (run,) = cr.ridge_runs(cr.as_plan(st))
        tile = next(p for p in cr.ridge_parts(st) if p["name"] == "Ridge tiles")
        xs = [q[0] for f in tile["faces"] for q in f["outer"]]
        ys = [q[1] for f in tile["faces"] for q in f["outer"]]
        t = cr.DEFAULT_RIDGE["thickness"]  # its end caps proud of the verges by the tile's thickness
        lo, hi = min(run["a"][0], run["b"][0]), max(run["a"][0], run["b"][0])
        self.assertAlmostEqual(min(xs), lo - t, places=3)
        self.assertAlmostEqual(max(xs), hi + t, places=3)
        self.assertAlmostEqual(max(ys) - min(ys), cr.DEFAULT_RIDGE["width"], places=3)  # level ridge: its full width on plan
        z, _ = cr._top_plane(st, st["slopes"][0])
        edge = {}  # the tile's edge at each end of the run: the highest corner there along its edge (the cap hangs below)
        for f in tile["faces"]:
            for q in f["outer"]:
                if abs(abs(q[1] - run["a"][1]) - 0.125) < 1e-4 and lo - 1e-6 < q[0] < hi + 1e-6:
                    edge[round(q[0], 4)] = max(edge.get(round(q[0], 4), -1e9), q[2])
        self.assertTrue(edge)
        self.assertGreaterEqual(min(edge.values()), z((0.0, min(ys))) - 1e-4)  # its edges on the tiles, not in them

    def test_at_a_hipped_end_the_hips_meet_on_the_ridges_line_and_stop_where_it_ends(self):
        st = walled()
        cr.to_plan(st)
        st["ends"] = {k: {"form": "hip"} for k in cr.find_ends(st)}
        cr.apply_ends(st)
        plan = cr.as_plan(st)
        runs = cr.ridge_runs(plan)
        (ridge,) = [r for r in runs if r["kind"] == "ridge"]
        y = ridge["a"][1]
        x0, x1 = sorted((ridge["a"][0], ridge["b"][0]))
        cuts = cr._run_cuts(plan, runs, cr.DEFAULT_RIDGE["width"])
        for run, (c0, c1) in zip(runs, cuts):
            if run["kind"] != "hip":
                continue
            faces = cr._run_solid(cr._section_of(st, 0.5)[0][2], (*run["a"], 0.0), *self.frame(run), (c0, c1))
            pts = [q for f in faces for q in f["outer"]]
            side = 1 if (run["a"][1] + run["b"][1]) / 2 > y else -1
            self.assertGreater(min((q[1] - y) * side for q in pts), -1e-6)  # its own side of the ridge's line
            self.assertTrue(all(q[0] < x0 + 1e-6 for q in pts) or all(q[0] > x1 - 1e-6 for q in pts))  # not past the ridge's end

    def test_no_strip_of_a_tiles_curve_is_a_sliver(self):
        # where a three-way mitre's crease crosses the curve it takes a corner, the strips spread evenly round it:
        # none narrower than Lapin can keep flat (it rounds to 0.1 mm)
        for form in ("hip", "half"):
            for pitch in (30.0, 35.0, 40.0, 45.0):
                st = self.over("rectangle", form, pitch)
                st["ridge"] = dict(cr.DEFAULT_RIDGE)
                for part in cr.ridge_parts(st):
                    if part["name"] != "Ridge tiles":
                        continue
                    for f in part["faces"]:
                        p = f["outer"]
                        if len(p) == 4 and math.dist(p[1], p[2]) > 0.3:  # a strip along the run
                            self.assertGreater(min(math.dist(p[0], p[1]), math.dist(p[2], p[3])), cr.RIDGE_FACET_MIN,
                                               f"{form} at {pitch}")

    def test_the_curve_takes_a_corner_at_each_crease_and_none_near_an_edge(self):
        r = 0.125
        even = cr._arc_angles([], r)
        self.assertEqual(len(even), cr.RIDGE_FACETS + 1)
        angles = cr._arc_angles([1.0], r)
        self.assertIn(1.0, angles)
        steps = [b - a for a, b in zip(angles, angles[1:])]
        least = 2 * math.asin(cr.RIDGE_FACET_MIN / (2 * r))
        self.assertGreater(min(steps), least)
        self.assertEqual(cr._arc_angles([least / 2], r), even)                # too near the edge: no corner of its own
        self.assertEqual(len(cr._arc_angles([1.0, 1.0 + least / 2], r)), len(angles))  # too near another crease

    def test_a_dry_hip_runs_on_to_the_tiles_eaves_and_its_end_cap_stands_proud_of_them(self):
        st = self.hipped()
        plan = cr.as_plan(st)
        runs = cr.ridge_runs(plan)
        parts = cr.ridge_parts(st)
        self.assertFalse(any(p["name"] == "Ridge end cap" for p in parts))  # each cap one with its tile
        tiles = iter(p for p in parts if p["name"] == "Ridge tiles")
        t = cr.DEFAULT_RIDGE["thickness"]
        for run, tile in zip(runs, tiles):
            self.assertEqual(cr.open_edges(tile["faces"]), 0)
            self.assertGreater(cr.signed_volume(tile["faces"]), 0)
            if run["foot"] is None:
                continue
            vee = cr._foot_planes(plan, run, run["foot"], square=True)  # the tiles' own eaves faces, unrounded
            pts = [q for f in tile["faces"] for q in f["outer"]]
            out = [max(cr._dot(n, q) - off for n, off in vee) for q in pts]
            self.assertAlmostEqual(max(out), t, places=4)  # the end cap the tile's thickness proud of them
            for n, off in vee:  # its face parallel to each
                self.assertGreater(sum(1 for q in pts if abs(cr._dot(n, q) - off - t) < 1e-4), 4)
            f = cr._run_frame(plan, run)
            proud = [q for q, o in zip(pts, out) if o > t - 1e-4]
            self.assertLess(min(q[2] for q in proud), min(q[2] for q, o in zip(pts, out) if o < -1e-3) - 0.03)  # down over the tiles' depth
            self.assertAlmostEqual(max(cr._dot(f["w"], q) for q in proud), max(cr._dot(f["w"], q) for q in pts), delta=0.002)  # over the curve

    def test_a_bedded_hip_runs_on_to_be_cut_off_flush_with_the_tiles_square_cut_eaves(self):
        st = self.hipped("mortar")
        st["ridge"]["iron"] = True
        self.assertEqual(st["eaves"]["cut"][-1], "square")
        plan = cr.as_plan(st)
        runs = cr.ridge_runs(plan)
        parts = cr.ridge_parts(st)
        tiles = iter(p for p in parts if p["name"] == "Ridge tiles")
        irons = iter(p for p in parts if p["name"] == "Hip iron")
        feet = [r for r in runs if r["foot"] is not None]
        self.assertEqual(len(feet), 5)
        for run, tile in zip(runs, tiles):
            if run["foot"] is None:
                continue
            iron = next(irons)
            planes = cr._foot_planes(plan, run, run["foot"], square=True)
            self.assertEqual(len(planes), 2)
            for n, off in planes:
                self.assertLess(abs(n[2]), 0.99)
                self.assertLess(n[2], -0.1)  # square to the slope: leaning back under, as the tiles' own eaves face
            pts = [q for fc in tile["faces"] for q in fc["outer"]]
            for n, off in planes:  # nothing past either face, and the tile cut on each, flush with the tiles
                over = [cr._dot(n, q) - off for q in pts]
                self.assertLess(max(over), 1e-4)
                self.assertGreater(sum(1 for x in over if x > -1e-4), 4)
            f = cr._run_frame(plan, run)
            out = f["u"] if run["foot"] == 1 else tuple(-c for c in f["u"])
            far = max(cr._dot(out, q) for q in pts)
            self.assertGreater(max(cr._dot(out, q) for fc in iron["faces"] for q in fc["outer"]), far)  # the scroll in front
        mortar = [p for p in parts if p["name"] == "Ridge mortar"]
        for run in feet:  # the bed out to the faces too, no end fill
            planes = cr._foot_planes(plan, run, run["foot"], square=True)
            for n, off in planes:
                self.assertTrue(any(abs(cr._dot(n, q) - off) < 1e-4 for p in mortar for fc in p["faces"] for q in fc["outer"]))

    def test_under_a_bedded_hips_foot_the_tiles_give_way_to_mortar_one_with_the_bed(self):
        st = self.hipped("mortar")
        plan = cr.as_plan(st)
        top = len(plan["layers"]) - 1
        runs = cr.ridge_runs(plan)
        parts = cr.ridge_parts(st)
        mortar = [p for p in parts if p["name"] == "Ridge mortar"]
        self.assertEqual(len(mortar), len(runs))  # the bed and the mortar at its foot one solid, run by run
        for p in mortar:
            self.assertEqual(cr.open_edges(p["faces"]), 0)
            self.assertGreater(cr.signed_volume(p["faces"]), 0)
        lay = cr._ridge_layout(plan)
        self.assertEqual(len(lay["feet"]), 5)
        r_in = cr.DEFAULT_RIDGE["width"] / 2 - cr.DEFAULT_RIDGE["thickness"]
        layer = [q for sh in cr.plan_layer_shells(plan, top) for f in sh for q in f["outer"]]
        for foot, bed in lay["feet"].items():
            x_l, x_r = bed["x"]
            self.assertTrue(r_in * 0.9 < x_r < r_in and abs(x_l + x_r) < 1e-6)  # where the tile's underside meets the tiles
            up, d = bed["up"], bed["d"]
            for q in layer:  # the tiles notched out under it
                along = (q[0] - foot[0]) * up[0] + (q[1] - foot[1]) * up[1]
                across = abs((q[0] - foot[0]) * up[1] - (q[1] - foot[1]) * up[0])
                self.assertFalse(-0.3 < along < d - 1e-5 and across < x_r - 1e-5, q)
        # the point where the two eaves faces meet rounded off, the tile and its mortar both
        radius = cr.HIP_FOOT_ROUND * cr.DEFAULT_RIDGE["width"] / 2
        for run in runs:
            if run["foot"] is None:
                continue
            (n1, o1), (n2, o2) = cr._foot_planes(plan, run, run["foot"], square=True)
            along = cr._unit(cr._cross(n1, n2))
            foot = run["a"] if run["foot"] == 0 else run["b"]
            near = [q for p in parts if p["name"] in ("Ridge tiles", "Ridge mortar") for f in p["faces"] for q in f["outer"]
                    if math.dist(q[:2], foot) < 0.4]
            self.assertTrue(near)
            corner = math.pi - math.acos(cr._dot(n1, n2))  # the faces' angle, inside
            least = radius * (1 / math.sin(corner / 2) - 1)  # how far a round of that radius keeps from their edge
            det = cr._dot(n1, cr._cross(n2, along))
            p0 = tuple((o1 * cr._cross(n2, along)[i] + o2 * cr._cross(along, n1)[i]) / det for i in range(3))  # on the edge
            for q in near:
                rel = tuple(q[i] - p0[i] for i in range(3))
                self.assertGreater(math.sqrt(cr._dot(cr._cross(rel, along), cr._cross(rel, along))), 0.8 * least, q)
        st["ridge"]["fixing"] = "dry"
        self.assertEqual(cr._ridge_layout(cr.as_plan(st))["feet"], {})  # a dry hip keeps its tiles
        self.assertFalse(cr.DEFAULT_RIDGE["iron"])  # no hip irons at concept stage, unless asked for

    def test_a_bedded_ridge_is_solid_under_its_tiles_unless_bedded_along_the_edges(self):
        st = self.hipped("mortar")
        def mortar(bed):
            st["ridge"]["bed"] = bed
            beds = [p for p in cr.ridge_parts(st) if p["name"] == "Ridge mortar"]
            for p in beds:
                self.assertEqual(cr.open_edges(p["faces"]), 0, bed)
            return len(beds), sum(cr.signed_volume(p["faces"]) for p in beds)
        (n_solid, v_solid), (n_edges, v_edges) = mortar("solid"), mortar("edges")
        self.assertEqual(n_edges, 2 * n_solid + 5)  # a bed under each edge, not one under each tile, and at each hip's foot its own
        self.assertGreater(v_solid, 1.5 * v_edges)  # filling it, crown and all
        plan = cr.as_plan(st)
        st["ridge"]["bed"] = "solid"
        m = cr._run_frame(plan, cr.ridge_runs(plan)[0])["m"]
        (ring, onto), = cr._mortar_beds(plan, m, cr._tile_centre(plan, m))
        r_in = cr.DEFAULT_RIDGE["width"] / 2 - cr.DEFAULT_RIDGE["thickness"]
        self.assertAlmostEqual(max(w for v, w in ring), cr._tile_centre(plan, m) + r_in, places=6)  # up to the crown
        self.assertTrue(any(onto) and not all(onto))  # up under the tile, and down on the tiles

    def test_at_an_ls_corner_the_hip_stops_at_the_ridges_tiles(self):
        st = self.hipped("mortar")
        st["ridge"]["apex"] = "over"  # mitred three ways otherwise
        plan = cr.as_plan(st)
        runs = cr.ridge_runs(plan)
        cuts = cr._run_cuts(plan, runs, cr.DEFAULT_RIDGE["width"])
        corner = [(r, e) for r, ends in enumerate(cuts) for e in (0, 1) if ends[e]["union"]]
        self.assertEqual(len(corner), 1)  # the one hip at the L's outside corner
        (r, e), = corner
        planes = cuts[r][e]["planes"]
        f = cr._run_frame(plan, runs[r])
        tile = cr._run_solid(cr._section_of(plan, f["m"])[0][2], f["pa"], f["u"], f["v"], f["w"], cuts[r])
        pts = [q for face in tile for q in face["outer"]]
        for q in pts:  # each corner of the hip's tiles past at least one ridge's tiles: no overlap
            self.assertTrue(any(n[0] * q[0] + n[1] * q[1] < off + 1e-6 for n, off in planes))
        node = runs[r]["a"] if e == 0 else runs[r]["b"]
        half = cr.DEFAULT_RIDGE["width"] / 2
        inner = (node[0] - (planes[0][0][0] + planes[1][0][0]) * half, node[1] - (planes[0][0][1] + planes[1][0][1]) * half)
        self.assertLess(min(math.dist(q[:2], inner) for q in pts), 1e-3)  # and into the ridges' corner: no gap

    def test_a_ridges_end_at_a_verge_is_closed(self):
        t = cr.DEFAULT_RIDGE["thickness"]
        for fixing in ("dry", "mortar"):
            st = walled()
            cr.to_plan(st)
            st["ridge"] = dict(cr.DEFAULT_RIDGE, fixing=fixing)
            (run,) = cr.ridge_runs(cr.as_plan(st))
            parts = cr.ridge_parts(st)
            xs = lambda name: [q[0] for p in parts if p["name"] == name for f in p["faces"] for q in f["outer"]]  # noqa: E731
            lo, hi = min(run["a"][0], run["b"][0]), max(run["a"][0], run["b"][0])
            (tile,) = [p for p in parts if p["name"] == "Ridge tiles"]
            self.assertEqual(cr.open_edges(tile["faces"]), 0)
            # a closed end, one with the tile, its thickness proud of the verge, over the curve to the tiles
            self.assertFalse(any(p["name"] in ("Ridge end cap", "Ridge end") for p in parts))
            self.assertAlmostEqual(min(xs("Ridge tiles")), lo - t, places=6)
            self.assertAlmostEqual(max(xs("Ridge tiles")), hi + t, places=6)
            cap = [q for f in tile["faces"] for q in f["outer"] if q[0] > hi + t - 1e-6]
            z = [q[2] for q in cap]
            top, _ = cr._top_plane(st, st["slopes"][0])
            ys = [q[1] for f in tile["faces"] for q in f["outer"]]
            self.assertGreater(max(z) - min(z), cr.DEFAULT_RIDGE["width"] / 2 + 0.03)  # crown to edges, and down over the tiles
            self.assertLess(min(z), top((hi, min(ys))) - 0.03)  # below where the tile's edge sits on the tiles
            self.assertEqual(len({q for q in cap if abs(q[2] - min(z)) < 1e-6}), 2)  # a straight foot across
            behind = "Ridge batten" if fixing == "dry" else "Ridge mortar"  # what holds it up to the verge, behind the cap
            self.assertAlmostEqual(max(xs(behind)), hi, places=6)
            self.assertAlmostEqual(min(xs(behind)), lo, places=6)

    def test_a_dry_ridge_is_mitred_three_ways_where_runs_meet(self):
        for name in ("L", "T"):
            st = Ends().plan(name)
            st["ends"] = {k: {"form": "hip"} for k in cr.find_ends(st)}
            cr.apply_ends(st)
            st["ridge"] = dict(cr.DEFAULT_RIDGE, fixing="dry")
            plan = cr.as_plan(st)
            runs = cr.ridge_runs(plan)
            frames = [cr._run_frame(plan, run) for run in runs]
            cuts = cr._run_cuts(plan, runs, cr.DEFAULT_RIDGE["width"])
            centres = cr._three_way(plan, runs, frames, cuts)
            tiles = [p for p in cr.ridge_parts(st) if p["name"] == "Ridge tiles"]
            self.assertEqual(len(tiles), len(runs))
            half = cr.DEFAULT_RIDGE["width"] / 2
            for r, (run, f, h0) in enumerate(zip(runs, frames, centres)):
                self.assertGreaterEqual(h0, -half * f["m"] - 1e-9)  # never down into the tiles
                for end in (0, 1):
                    for n, off in cuts[r][end]["planes"]:
                        if n[2] == 0.0:
                            continue  # a free end's upright plane
                        # every mitre plane passes through the run's axis: the axes meet in one point
                        axis = tuple(f["pa"][i] + f["w"][i] * h0 for i in range(3))
                        s = (off - cr._dot(n, axis)) / cr._dot(n, f["u"])
                        q = tuple(axis[i] + f["u"][i] * s for i in range(3))
                        p = run["a"] if end == 0 else run["b"]
                        self.assertLess(math.dist(q[:2], p), 1e-6, f"{name}, run {r}")
                        # and nothing of its tile past its own side of it: the tiles do not overlap
                        pts = [x for face in tiles[r]["faces"] for x in face["outer"]]
                        self.assertLess(max(cr._dot(n, x) for x in pts), off + 1e-5, f"{name}, run {r}")

    def over(self, name="rectangle", form="hip", pitch=35.0):
        st = walled() if name == "rectangle" else Ends().plan(name)
        if name == "rectangle":
            cr.to_plan(st)
        st["ends"] = {k: {"form": form} for k in cr.find_ends(st)}
        cr.apply_ends(st)
        st["pitch"] = pitch
        st["ridge"] = dict(cr.DEFAULT_RIDGE, fixing="mortar", apex="over")
        return st

    def test_over_the_hips_the_last_ridge_tile_tips_up_over_their_mitre(self):
        st = self.over()
        plan = cr.as_plan(st)
        plan["ridge"] = st["ridge"]
        runs = cr.ridge_runs(plan)
        frames = [cr._run_frame(plan, run) for run in runs]
        cuts = cr._run_cuts(plan, runs, st["ridge"]["width"])
        tipped = cr._cocked_ends(plan, runs, frames, cuts)
        self.assertEqual(sum(len(e) for e in tipped.values()), 2)  # one at each hipped end
        tiles = [p for p in cr.ridge_parts(st) if p["name"] == "Ridge tiles"]
        self.assertEqual(len(tiles), len(runs) + 2)
        half = st["ridge"]["width"] / 2
        for r, ends in tipped.items():
            for e, c in ends.items():
                self.assertAlmostEqual(math.degrees(math.asin(c["tp"][2])), cr.DEFAULT_RIDGE["tilt"], places=6)  # by the set angle
                node = runs[r]["a"] if e == 0 else runs[r]["b"]
                made = cr._cocked_parts(plan, frames[r], c, lambda name, key, shell: {"name": name, "faces": shell})
                tile = next(p for p in made if p["name"] == "Ridge tiles")
                # it runs on about half its width past the hips' meeting, covering their mitre
                reach = max(c["t"][0] * (q[0] - node[0]) + c["t"][1] * (q[1] - node[1]) for f in tile["faces"] for q in f["outer"])
                self.assertGreater(reach, half * 0.8)
                along = [cr._dot(tuple(q[i] - c["hinge"][i] for i in range(3)), c["tp"]) for f in tile["faces"] for q in f["outer"]]
                self.assertAlmostEqual(max(along), cr.RIDGE_TILE, places=4)  # 600 mm from its hinge, its end square to it

    def test_over_the_hips_the_hips_run_on_under_the_tipped_tile(self):
        st = self.over()
        plan = cr.as_plan(st)
        plan["ridge"] = st["ridge"]
        runs = cr.ridge_runs(plan)
        frames = [cr._run_frame(plan, run) for run in runs]
        cuts = cr._run_cuts(plan, runs, st["ridge"]["width"])
        tipped = cr._cocked_ends(plan, runs, frames, cuts)
        half = st["ridge"]["width"] / 2
        for ends in tipped.values():
            for c in ends.values():
                # past their meeting, to the ridge's line: about half the width over the sine of 45 degrees
                self.assertAlmostEqual(c["under"], half * math.sqrt(2), delta=0.02)
                self.assertLess(c["under"], c["back"])  # and still under the tipped tile

    def test_the_tipped_tile_angle_is_checked(self):
        st = self.over()
        self.assertEqual(cr.check(st), [])
        st["ridge"]["tilt"] = 25
        self.assertTrue(cr.check(st))
        st["ridge"]["fixing"] = "dry"  # a dry ridge is always mitred: the angle does not apply
        self.assertEqual(cr.check(st), [])

    def test_over_the_hips_every_piece_closes_and_every_hip_runs_its_length(self):
        for name, form in (("rectangle", "hip"), ("L", "hip"), ("L", "half"), ("T", "hip"), ("U", "half")):
            for pitch in (15.0, 30.0, 45.0, 60.0):
                st = self.over(name, form, pitch)
                runs = cr.ridge_runs(cr.as_plan(st))
                parts = cr.ridge_parts(st)
                tiles = [p for p in parts if p["name"] == "Ridge tiles"]
                where = f"{name}, {form}, {pitch}"
                for part in parts:
                    self.assertTrue(all(c == 2 for c in edges_of(cr.for_lapin(part["faces"])).values()), f"{where}, {part['name']}")
                    self.assertGreater(cr.signed_volume(part["faces"]), 0, f"{where}, {part['name']}")
                for run in runs:  # the hips' tops are cut down under the tipped tile, nowhere else
                    if run["kind"] == "hip":
                        for end in (run["a"], run["b"]):
                            near = min(math.dist(q[:2], end) for t in tiles for f in t["faces"] for q in f["outer"])
                            self.assertLess(near, 0.3, where)

    def frame(self, run):
        u = cr._unit((run["b"][0] - run["a"][0], run["b"][1] - run["a"][1], 0.0))
        return u, cr._cross((0.0, 0.0, 1.0), u), (0.0, 0.0, 1.0)

    def test_it_can_be_left_off(self):
        st = self.hipped()
        st["ridge"]["on"] = False
        self.assertEqual(cr.ridge_parts(st), [])


class Plates(unittest.TestCase):
    def test_the_plate_sits_on_the_structural_skin(self):
        p = cr.plate_of(walled(), "eave_a")
        self.assertEqual(p["skin"], "Blockwork")
        self.assertAlmostEqual(p["h0"], -0.05)
        self.assertAlmostEqual(p["h1"], 0.05)
        self.assertAlmostEqual(p["top"] - p["bottom"], 0.05)

    def test_the_notch_is_a_third_of_the_rafter_zone_square_to_the_slope(self):
        st = walled()
        p = cr.plate_of(st, "eave_a")
        self.assertAlmostEqual(p["notch"], 0.05)
        self.assertAlmostEqual(p["seat"], 0.05 / math.sin(math.radians(35)))
        seat_start, corner, heel_foot = cr.notch_points(st, "eave_a")
        tan = math.tan(math.radians(35))
        self.assertAlmostEqual(seat_start[1], seat_start[0] * tan)      # the seat starts on the rafter zone's underside
        self.assertAlmostEqual(heel_foot[1], heel_foot[0] * tan)        # and the heel ends on it
        self.assertAlmostEqual(corner[1], p["top"])                     # the seat lies on the plate's top
        self.assertAlmostEqual(corner[0], p["h0"])                      # the heel stands on its outer face
        cos, sin = math.cos(math.radians(35)), math.sin(math.radians(35))
        self.assertAlmostEqual((corner[1] - corner[0] * tan) * cos, 0.05)   # the corner is 50 mm into the rafter zone, square to it
        self.assertAlmostEqual(sin, sin)

    def test_the_notch_can_be_set_by_depth_or_by_seat(self):
        st = walled()
        st["plate"].update(notch="depth", notch_value=0.03)
        self.assertAlmostEqual(cr.plate_of(st, "eave_a")["notch"], 0.03)
        st["plate"].update(notch="seat", notch_value=0.08)
        p = cr.plate_of(st, "eave_a")
        self.assertAlmostEqual(p["seat"], 0.08)
        self.assertAlmostEqual(p["notch"], 0.08 * math.sin(math.radians(35)))

    def test_the_roof_stays_and_the_plate_follows_the_notch(self):
        shallow, deep = walled(), walled()
        shallow["plate"].update(notch="depth", notch_value=0.02)
        deep["plate"].update(notch="depth", notch_value=0.08)
        self.assertEqual(cr.layer_section(shallow, 1), cr.layer_section(deep, 1))          # the tiles do not move
        self.assertGreater(cr.plate_of(deep, "eave_a")["top"], cr.plate_of(shallow, "eave_a")["top"])

    def test_plates_stop_at_the_gable_walls_inner_faces(self):
        st = walled()
        self.assertEqual(cr.plate_run(st), (0.065, 8 - 0.065))
        xs = [p[0] for face in cr.plate_faces(st, "eave_a") for p in face["outer"]]
        self.assertAlmostEqual(min(xs), 0.065)
        self.assertAlmostEqual(max(xs), 8 - 0.065)

    def test_no_plate_without_a_wall_or_when_switched_off(self):
        st = walled()
        st["walls"].pop("eave_b")
        self.assertIsNone(cr.plate_of(st, "eave_b"))
        self.assertIsNone(cr.plate_faces(st, "eave_b"))
        st["plate"]["on"] = False
        self.assertIsNone(cr.plate_of(st, "eave_a"))

    def test_the_notched_rafter_zone_is_one_closed_solid_of_the_right_size(self):
        st = walled()
        faces = cr.layer_faces(st, 0)
        self.assertTrue(all(n == 2 for n in edges_of(faces).values()))
        self.assertAlmostEqual(cr.signed_volume(faces), cr.layer_volume(st, 0), places=3)
        plain_roof = walled()
        plain_roof["plate"]["on"] = False
        notch = 0.5 * 0.05 * (0.05 / math.sin(math.radians(35)) / math.cos(math.radians(35)))   # half depth times its length on the slope
        self.assertAlmostEqual(cr.layer_volume(plain_roof, 0) - cr.layer_volume(st, 0), 2 * notch * (8 - 0.13), places=5)

    def test_the_notch_stops_short_of_the_gable_ends(self):
        st = walled()
        faces = cr.layer_faces(st, 0)
        corner = cr.notch_points(st, "eave_a")[1]
        xs = sorted({p[0] for face in faces for p in face["outer"] if abs(p[1] - corner[0]) < 1e-6 and abs(p[2] - (3.0 + corner[1])) < 1e-6})
        self.assertEqual(xs, [0.065, 7.935])

    def test_at_a_low_pitch_the_usual_notch_seats_on_the_plates_own_width(self):
        st = walled(pitch=10.0)
        p = cr.plate_of(st, "eave_a")
        self.assertAlmostEqual(p["seat"], 0.1)                      # not the 288 mm a full third would need
        self.assertLess(p["notch"], 0.05)
        self.assertEqual(cr.warnings(st), [])
        self.assertAlmostEqual(cr.plate_of(walled(pitch=45.0), "eave_a")["notch"], 0.05)   # steeper, the full third

    def test_a_seat_longer_than_the_plate_is_a_warning_not_an_error(self):
        st = walled(pitch=10.0)
        st["plate"].update(notch="depth", notch_value=0.05)
        self.assertEqual(cr.check(st), [])
        self.assertTrue(any("seat" in w for w in cr.warnings(st)))
        self.assertEqual(cr.warnings(walled()), [])


class Pitches(unittest.TestCase):
    """Every pitch from 5° to 75°, with the options that change the shape, must give sound solids or say why not."""

    def variants(self, pitch):
        base = walled(pitch)
        square = walled(pitch)
        square["eaves"]["cut"] = ["plumb", "square"]
        flat = walled(pitch)
        flat["eaves"]["soffit"] = "flat"
        tight = walled(pitch, eaves_overhang=0.0, gable_overhang=0.0)
        wide = walled(pitch, eaves_overhang=0.9, gable_overhang=0.6)
        lining = {"name": "Lining", "material": "Plasterboard", "thickness": 0.06, "role": "finish"}
        lined = walled(pitch, layers=[lining] + [dict(layer) for layer in cr.DEFAULT_LAYERS])
        lined["plate"] = dict(cr.DEFAULT_PLATE)
        bare = settings(pitch=pitch)
        return {"base": base, "square": square, "flat": flat, "tight": tight, "wide": wide, "lined": lined, "no walls": bare}

    def test_solids_are_sound_at_every_pitch(self):
        refused = []
        for pitch in (5, 7.5, 10, 15, 20, 22.5, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75):
            for name, st in self.variants(pitch).items():
                with self.subTest(pitch=pitch, variant=name):
                    problems = cr.check(st)
                    if problems:
                        refused.append((pitch, name, problems[0]))
                        continue
                    for i in range(len(st["layers"])):
                        for notch in ("cut", "line"):
                            self.assertFalse(crosses_itself(cr.layer_section(st, i, notch=notch)), f"layer {i} crosses itself")
                        faces = cr.layer_faces(st, i)
                        self.assertTrue(all(n == 2 for n in edges_of(faces).values()), f"layer {i} is not closed")
                        self.assertGreater(cr.signed_volume(faces), 0)
                        self.assertAlmostEqual(cr.signed_volume(faces), cr.layer_volume(st, i), places=3)
                    for key in ("eave_a", "eave_b"):
                        faces = cr.plate_faces(st, key)
                        if faces:
                            self.assertTrue(all(n == 2 for n in edges_of(faces).values()))
                            self.assertAlmostEqual(cr.signed_volume(faces), 0.1 * 0.05 * (8 - 0.13), places=5)
        # Only the flat soffit is ever refused, and only where its level cut would run back into the wall plate.
        self.assertTrue(all(name == "flat" and "wall plate" in why for _, name, why in refused), refused)
        self.assertEqual(sorted({pitch for pitch, _, _ in refused}), [5])


class Editing(unittest.TestCase):
    def test_layers_can_be_added_moved_and_removed_and_keep_their_answers(self):
        st = settings()
        st["eaves"]["cut"] = ["plumb", "square"]
        cr.add_layer(st)
        self.assertEqual([layer["name"] for layer in st["layers"]], ["Rafter zone", "Tiling zone", "New layer"])
        self.assertEqual(len(st["eaves"]["proj"]), 3)
        cr.move_layer(st, 2, up=False)                       # the new layer goes under the tiles
        self.assertEqual([layer["name"] for layer in st["layers"]], ["Rafter zone", "New layer", "Tiling zone"])
        self.assertEqual(st["eaves"]["cut"], ["plumb", "plumb", "square"])
        cr.move_layer(st, 0, up=True)                        # the rafter zone moves up and is still the rafter zone
        self.assertEqual(st["layers"][st["rafter"]]["name"], "Rafter zone")
        cr.move_layer(st, st["rafter"], up=False)
        cr.remove_layer(st, st["rafter"])                    # the rafter zone cannot be removed
        self.assertEqual(len(st["layers"]), 3)
        cr.remove_layer(st, 1)
        self.assertEqual([layer["name"] for layer in st["layers"]], ["Rafter zone", "Tiling zone"])
        self.assertEqual(st["eaves"]["cut"], ["plumb", "square"])
        self.assertEqual(cr.check(st), [])

    def test_the_tiles_are_cut_square_at_the_eaves_by_default(self):
        st = settings()
        self.assertEqual(st["eaves"]["cut"], ["plumb", "square"])  # the rafter zone plumb, the tiling zone square
        st["layers"].append({"name": "Membrane", "material": "", "thickness": 0.002, "role": ""})
        st["eaves"]["cut"] = []
        cr.fit_layers(st)
        self.assertEqual(st["eaves"]["cut"], ["plumb", "plumb", "square"])  # only the top layer
        self.assertEqual(cr.check(st), [])

    def test_the_default_build_up_has_no_batten_layer(self):
        self.assertEqual([layer["name"] for layer in cr.DEFAULT_LAYERS], ["Rafter zone", "Tiling zone"])

    def test_old_settings_gain_a_switched_off_plate(self):
        st = settings()
        del st["plate"], st["made"]
        self.assertFalse(cr.upgrade(st)["plate"]["on"])


if __name__ == "__main__":
    unittest.main()


PLANS = __import__("json").loads((pathlib.Path(__file__).parent / "plans.json").read_text())  # Lapin's roof preview for each plan


def plan_settings(name, walls=False, **changes):
    """A Concept Roof on one of the saved plans, its slopes cut from Lapin's ridges, hips and valleys."""
    pv = PLANS[name]
    st = cr.new_settings(pv["outline"], pv["kinds"], base_z=3.0, storey="storey", pitch=35.0, eaves_overhang=0.3, gable_overhang=0.2)
    st["lines"] = cr.roof_lines(pv["outline"], pv["kinds"], pv["eaves"], pv["lines"])  # as sketch_settings reads them
    st["slopes"] = cr.slopes_from_lines(pv["outline"], pv["kinds"], pv["eaves"], st["lines"])
    st["base"] = {"kinds": list(st["kinds"]), "lines": [dict(x) for x in st["lines"]]}  # as Lapin's roof gave them
    cr.apply_ends(st)  # the slopes again from the exact outline, as each build does (check)
    st["plate"]["on"] = walls
    if walls:
        st["walls"] = {f"e{k}": dict(WALL, id=f"w{k}") for k in range(len(pv["outline"]))}
    st.update(changes)
    cr.fit_layers(st)
    return st


def offset_area(outline, kinds, eave, gable):
    """The area of an outline with its eaves pushed out by `eave` and its gables by `gable`, the corners met."""
    lines = []
    for k in range(len(outline)):
        o, d, m = cr.edge_frame({"outline": outline}, k)
        h = -(eave if kinds[k] == "eave" else gable)
        lines.append(((o[0] + m[0] * h, o[1] + m[1] * h), d))
    return abs(cr.signed_area([cr._meet(*lines[k - 1], *lines[k]) for k in range(len(outline))]))


class Plans(unittest.TestCase):
    """Roofs on L, T, U and Z plans, with valleys and hips."""

    def test_a_gable_rectangle_comes_out_the_same_either_way(self):
        flat = walled()
        flat["eaves"]["soffit"] = "flat"
        for st in (settings(), walled(), walled(pitch=50.0), flat):
            plan = dict(st, slopes=cr.slopes_from_lines(st["outline"], st["kinds"], [(-0.2, -0.3), (8.2, -0.3), (8.2, 6.3), (-0.2, 6.3)],
                                                        [{"kind": "ridge", "a": [-0.2, 3], "b": [8.2, 3]}]))
            plan["walls"] = {f"e{k}": st["walls"][key] for key, k in (("eave_a", 0), ("gable_b", 1), ("eave_b", 2), ("gable_a", 3)) if key in st["walls"]}
            for i in range(len(st["layers"])):
                faces = cr.plan_layer_faces(plan, i)
                self.assertEqual(cr.open_edges(faces), 0)
                self.assertAlmostEqual(cr.signed_volume(faces), cr.layer_volume(st, i), places=4)

    def test_slopes_are_read_from_lapins_ridges_hips_and_valleys(self):
        self.assertEqual({name: len(plan_settings(name)["slopes"]) for name in PLANS},
                         {"L": 4, "L-gables": 4, "L-narrow-wing": 5, "T": 6, "U": 6, "Z": 6, "pentagon": 5,
                          "hexagon": 6, "circle": 24, "thin-wing": 7, "octagon": 8, "T-short-leg": 7})

    def test_each_line_is_named_from_the_slopes_either_side_not_from_lapins_preview(self):
        """Lapin's preview calls the hexagon's and the circle's hips verges where many meet, the thin wing's ridge a
        mansard's break, and the U's short hip, from a wing's lower ridge up to the main one, a valley. Every slope rises
        at the one pitch from its own edge, so where two meet the roof falls away (level: a ridge; sloping: a hip) or folds
        in (a valley): each is read as what it is, and built."""
        def kinds(name):
            return sorted(x["kind"] for x in plan_settings(name)["lines"])
        self.assertEqual(kinds("hexagon"), ["hip"] * 6)
        self.assertEqual(kinds("circle"), ["hip"] * 32)
        self.assertEqual(kinds("thin-wing"), ["hip"] * 6 + ["ridge"] * 3 + ["valley"] * 3)
        st = plan_settings("thin-wing")
        self.assertIn({"kind": "ridge", "a": [3.25, 13.25], "b": [3.25, 5.25]}, st["lines"])  # Lapin's "break"
        st = plan_settings("U")
        self.assertIn({"kind": "hip", "a": [11.5, 3.5], "b": [11, 3]}, st["lines"])  # Lapin's "valley"
        for name in ("hexagon", "circle", "thin-wing"):  # and they build: each layer and the ridge closed, as Lapin takes them
            st = plan_settings(name, walls=True)
            self.assertEqual(cr.check(st), [])
            for fixing in ("dry", "mortar"):
                st["ridge"] = dict(cr.DEFAULT_RIDGE, fixing=fixing)
                for part in cr.roof_parts(st) + cr.ridge_parts(st):
                    self.assertEqual(lapin_open_edges(cr.weld(part["faces"])), 0, (name, fixing, part["name"]))
        self.assertEqual(len(cr.ridge_runs(cr.as_plan(plan_settings("hexagon")))), 6)  # a hip tile up each hip

    def test_a_ridge_lapins_outline_creases_is_one_run(self):
        """On a T whose leg is shorter than its arms, Lapin's outline runs a crease from the leg's ridge up to the main
        ridge: the bar's front slope either side is one plane, but the main ridge comes in two runs, meeting there, and
        their tiles showed a seam. Two runs end to end on one line, where nothing else meets them and their slopes are
        the same planes, are one ridge."""
        runs = [r for r in cr.ridge_runs(plan_settings("T-short-leg", walls=True)) if r["kind"] == "ridge"]
        self.assertEqual(sorted((tuple(r["a"]), tuple(r["b"])) for r in runs), [((3.0, 3.0), (17.0, 3.0)), ((10.0, -1.0), (10.0, 2.0))])
        st = plan_settings("T-short-leg", walls=True)
        for part in cr.ridge_parts(st):
            self.assertEqual(lapin_open_edges(cr.weld(part["faces"])), 0, part["name"])

    def test_where_many_hips_meet_no_ridge_part_has_corners_a_hair_apart(self):
        """At a circle's middle, 32 hips meet: their battens' ends put corners micrometres apart, which Lapin, keeping
        points to a tenth of a millimetre, made one, leaving a face of no area (two battens it would not take)."""
        st = plan_settings("circle", walls=True)
        for fixing in ("dry", "mortar"):
            st["ridge"] = dict(cr.DEFAULT_RIDGE, fixing=fixing)
            for part in cr.ridge_parts(st):
                pts = {q for f in part["faces"] for q in f["outer"]}
                near = [(p, q) for p in pts for q in pts if p < q and math.dist(p, q) < 2e-5]
                self.assertEqual(near, [], (fixing, part["name"]))

    def test_lines_that_do_not_meet_are_refused_not_built_as_half_a_roof(self):
        # A line stopping short (here a hip, 1 mm off the junction it runs up to) left the slopes either side as one: a
        # plan built with a slope missing. It is refused, with the point, as is the check of settings that come to it.
        pv = PLANS["pentagon"]
        lines = [dict(x) for x in pv["lines"]]
        lines[0] = dict(lines[0], b=[lines[0]["b"][0], lines[0]["b"][1] + 0.001])
        with self.assertRaisesRegex(cr.ConceptRoofError, "do not meet"):
            cr.slopes_from_lines(pv["outline"], pv["kinds"], pv["eaves"], lines)
        st = plan_settings("pentagon")
        st["base"]["lines"] = [x for x in lines if x["kind"] in ("ridge", "hip", "valley")]
        self.assertRegex(" ".join(cr.check(st)), "do not meet")

    def test_a_corner_with_no_hip_is_refused_not_built_as_one_slope_over_two_edges(self):
        # Lapin's preview names some hips verges (a hexagon's, where six meet at a point): without them the slopes of two
        # edges were one piece, built as one plane rising from one of them. Here the pentagon's hip from (5, 9.36) left out.
        pv = PLANS["pentagon"]
        lines = [x for x in pv["lines"] if not (x["kind"] == "hip" and 5.0 in (x["a"][0], x["b"][0]) and
                                                9.36 < max(x["a"][1], x["b"][1]) < 9.37)]
        self.assertEqual(len(lines), len(pv["lines"]) - 1)
        with self.assertRaisesRegex(cr.ConceptRoofError, r"no hip or valley from the corner at \(5\.000, 9\.000\)"):  # the plan's corner
            cr.slopes_from_lines(pv["outline"], pv["kinds"], pv["eaves"], lines)

    def test_an_irregular_pentagon_roof_closes_as_lapin_takes_it(self):
        # Lapin gives the hips' junctions to 0.1 mm: each slope put a junction at a height of its own, so the layers did not
        # close there; each is now where the slopes' planes meet. Its two hips between junctions reach no eaves, so they
        # have no foot (a bedded one notched the tiles at the junction, two pieces touching along an upright edge).
        for fixing in ("dry", "mortar"):
            st = plan_settings("pentagon", walls=True)
            st["ridge"].update(on=True, fixing=fixing)
            self.assertEqual(cr.check(st), [], fixing)
            self.assertEqual(len(st["slopes"]), 5)
            self.assertEqual(sorted(r["foot"] is not None for r in cr.ridge_runs(st)), [False] * 2 + [True] * 5)
            for part in cr.roof_parts(st) + cr.ridge_parts(st):
                self.assertEqual(lapin_open_edges(cr.for_lapin(part["faces"])), 0, f"{fixing}: {part['name']}")

    def test_five_hips_meeting_at_one_apex_give_ridge_tiles_lapin_takes(self):
        # On an irregular pentagon with walls, two of a hip's cut planes at the apex cross the section a micrometre apart:
        # one point once rounded, which left faces of no area (Lapin refused the tiles). Every face has area; edges pair.
        for fixing in ("dry", "mortar"):
            st = plan_settings("pentagon", walls=True)
            st["ridge"].update(on=True, fixing=fixing)
            for part in cr.ridge_parts(st):
                faces = cr.for_lapin(part["faces"])
                self.assertEqual(cr.open_edges(faces), 0, f"{fixing}: {part['name']}")
                for f in faces:
                    p = f["outer"]
                    self.assertEqual(len(set(p)), len(p), f"{fixing}: {part['name']}, a corner repeated")
                    n = [sum(p[i - 1][(c + 1) % 3] * p[i][(c + 2) % 3] - p[i - 1][(c + 2) % 3] * p[i][(c + 1) % 3]
                             for i in range(len(p))) for c in range(3)]
                    self.assertGreater(math.hypot(*n), 1e-9, f"{fixing}: {part['name']}, a face of no area")

    def test_the_valley_of_an_l_runs_at_45_degrees(self):
        [valley] = [x for x in plan_settings("L")["lines"] if x["kind"] == "valley"]
        (ax, ay), (bx, by) = valley["a"], valley["b"]
        self.assertAlmostEqual(abs(by - ay), abs(bx - ax))

    def test_every_layer_is_one_closed_solid_of_the_right_size(self):
        for name in PLANS:
            st = plan_settings(name)
            st["eaves"]["cut"] = ["plumb"] * len(st["layers"])  # cut plumb, each layer is its plan area times its plumb depth
            for i in range(len(st["layers"])):
                faces = cr.plan_layer_faces(st, i)
                self.assertEqual(cr.open_edges(faces), 0, f"{name}, layer {i}")
                expected = cr.stack(st)[i][1] * offset_area(st["outline"], st["kinds"], 0.3 + st["eaves"]["proj"][i], 0.2 + st["gable"]["proj"][i])
                self.assertAlmostEqual(cr.signed_volume(faces) / expected, 1.0, places=4, msg=f"{name}, layer {i}")
            self.assertEqual(cr.check(st), [], name)

    def test_with_walls_plates_and_notches_every_solid_closes(self):
        for name in PLANS:
            st = plan_settings(name, walls=True)
            for i in range(len(st["layers"])):
                self.assertEqual(cr.open_edges(cr.plan_layer_faces(st, i)), 0, f"{name}, layer {i}")
            for k in cr.eave_edges(st):
                faces = cr.plan_plate_faces(st, k)
                self.assertIsNotNone(faces, f"{name}, plate {k}")
                self.assertEqual(cr.open_edges(faces), 0, f"{name}, plate {k}")
                self.assertGreater(cr.signed_volume(faces), 0)

    def test_plates_meet_in_a_mitre_at_a_corner_and_stop_at_a_gable_wall(self):
        st = plan_settings("L", walls=True)
        valley = (6.0, 6.0)  # the L's inside corner, between eaves 2 and 3
        ends = []
        for k in (2, 3):
            pts = {p[:2] for face in cr.plan_plate_faces(st, k) for p in face["outer"]}
            ends.append({p for p in pts if abs((p[0] - valley[0]) - (p[1] - valley[1])) < 1e-5})  # on the corner's bisector
        self.assertEqual(len(ends[0]), 2)
        self.assertEqual(ends[0], ends[1])                       # the two plates share their mitred end
        xs = [p[0] for face in cr.plan_plate_faces(st, 0) for p in face["outer"]]
        self.assertAlmostEqual(max(xs), 12 - WALL["inner"], places=5)   # eave 0 stops at the gable wall's inner face

    def test_the_rafter_zone_is_notched_over_the_plates(self):
        plain_roof, notched = plan_settings("L", walls=True), plan_settings("L", walls=True)
        plain_roof["plate"]["on"] = False
        r = notched["rafter"]
        self.assertLess(cr.signed_volume(cr.plan_layer_faces(notched, r)), cr.signed_volume(cr.plan_layer_faces(plain_roof, r)))
        self.assertAlmostEqual(cr.signed_volume(cr.plan_layer_faces(notched, r + 1)), cr.signed_volume(cr.plan_layer_faces(plain_roof, r + 1)), places=6)


class ForLapin(unittest.TestCase):
    def test_awkward_faces_go_as_triangles_with_no_corner_on_a_straight_edge(self):
        st = walled(pitch=22.5, layers=[{"name": "Plasterboard", "thickness": 0.015, "role": "finish"},
                                        {"name": "Lining", "thickness": 0.060, "role": "finish"},
                                        {"name": "Rafter zone", "thickness": 0.150, "role": "structure"},
                                        {"name": "Tiling zone", "thickness": 0.070, "role": "finish"}], rafter=2)
        st["fill"] = dict(cr.DEFAULT_FILL, on=True)
        for part in cr.roof_parts(st):
            faces = cr.for_lapin(part["faces"])
            self.assertTrue(all(c == 2 for c in edges_of(faces).values()), part["name"])     # still closed
            self.assertAlmostEqual(cr.signed_volume(faces), cr.signed_volume(part["faces"]), places=9)
            for f in faces:
                pts = f["outer"]
                if len(pts) > 3:   # left whole: convex, every corner a corner
                    self.assertTrue(cr._convex(pts) and not cr._straight_corners(pts))
                else:
                    self.assertGreater(cr._area3(pts), 1e-9)

    def test_a_plain_convex_face_is_left_as_it_is(self):
        square = [{"outer": [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]}]
        self.assertEqual(cr.for_lapin(square), square)


class PlateRules(unittest.TestCase):
    BRICK = {"id": "w", "outer": -0.145, "inner": 0.14, "skins": [
        {"name": "Render", "h0": -0.145, "h1": -0.125, "core": False}, {"name": "Brick", "h0": -0.125, "h1": 0.125, "core": True},
        {"name": "Plaster", "h0": 0.125, "h1": 0.14, "core": False}]}

    def test_the_plate_matches_the_layer_it_sits_on_by_default(self):
        st = walled()
        self.assertTrue(st["plate"]["match"])
        p = cr.plate_of(st, "eave_a")
        self.assertAlmostEqual(p["h1"] - p["h0"], 0.100, places=6)          # the blockwork, 100 mm
        st["walls"] = {k: dict(self.BRICK, id=k) for k in st["walls"]}
        p = cr.plate_of(st, "eave_a")
        self.assertAlmostEqual(p["h1"] - p["h0"], 0.250, places=6)          # a 250 mm brick wall: a 250 mm plate
        self.assertAlmostEqual((p["h0"] + p["h1"]) / 2, 0.0, places=6)      # centred on the brick
        self.assertEqual(cr.check(st), [])

    def test_unticked_the_plate_takes_the_width_set(self):
        st = walled()
        st["walls"] = {k: dict(self.BRICK, id=k) for k in st["walls"]}
        st["plate"].update(match=False, width=0.100)
        p = cr.plate_of(st, "eave_a")
        self.assertAlmostEqual(p["h1"] - p["h0"], 0.100, places=6)

    def test_a_wall_that_is_not_structural_gets_no_plate(self):
        st = walled()
        st["walls"]["eave_a"]["structural"] = False
        self.assertIsNone(cr.plate_of(st, "eave_a"))
        self.assertIsNotNone(cr.plate_of(st, "eave_b"))
        self.assertEqual(cr.check(st), [])
        for i in range(len(st["layers"])):
            self.assertTrue(all(c == 2 for c in edges_of(cr.layer_faces(st, i)).values()))

    def test_a_wall_with_no_layers_is_one_layer_the_whole_of_it(self):
        st = walled()
        st["walls"] = {k: {"id": k, "outer": -0.2, "inner": 0.1, "skins": [{"name": "Wall", "h0": -0.2, "h1": 0.1, "core": True}]}
                       for k in st["walls"]}
        p = cr.plate_of(st, "eave_a")
        self.assertAlmostEqual(p["h1"] - p["h0"], 0.300, places=6)
        self.assertEqual(cr.check(st), [])


class GableMitre(unittest.TestCase):
    LAYERS = [{"name": "Plasterboard", "thickness": 0.015, "role": "finish"},
              {"name": "Lining", "thickness": 0.060, "role": "finish"},
              {"name": "Rafter zone", "thickness": 0.150, "role": "structure"},
              {"name": "Tiling zone", "thickness": 0.070, "role": "finish"}]

    def test_the_plasterboard_mitres_over_the_gable_walls_plaster(self):
        st = walled(layers=copy.deepcopy(self.LAYERS), rafter=2)
        cr.to_plan(st)
        wedges = cr.gable_mitres(st)
        self.assertEqual(len(wedges), 4)                        # two slopes meet each of two gables
        for w in wedges:
            self.assertTrue(all(c == 2 for c in edges_of(w).values()))
            xs = [p[0] for f in w for p in f["outer"]]
            # in the plaster: 50 to 65 mm inside the gable's line, at one end or the other
            self.assertTrue(abs(min(xs) - 0.05) < 1e-6 or abs(max(xs) - 7.95) < 1e-6, (min(xs), max(xs)))
            self.assertAlmostEqual(max(xs) - min(xs), 0.015, places=6)

    def test_no_mitre_without_an_internal_finish(self):
        st = walled()
        cr.to_plan(st)
        self.assertEqual(cr.gable_mitres(st), [])


class Insulation(unittest.TestCase):
    """The insulation between the rafters, a ventilated void over it."""

    def test_it_closes_where_it_stops_just_where_the_plate_does(self):
        # walls with no insulation of their own (render, brick, plaster: Lapin's default): the insulation stops at the
        # gable walls' inner faces, where the wall plates stop too; its ends must still be faces
        st = walled(fill=dict(cr.DEFAULT_FILL, on=True))
        wall = {"id": "w", "outer": -0.145, "inner": 0.14, "skins": [
            {"name": "Render", "h0": -0.145, "h1": -0.125, "core": False}, {"name": "Brick", "h0": -0.125, "h1": 0.125, "core": True},
            {"name": "Plaster", "h0": 0.125, "h1": 0.14, "core": False}]}
        st["walls"] = {key: dict(wall, id=key) for key in st["walls"]}
        self.assertEqual(cr.check(st), [])
        for shell in cr.plan_fill_shells(st) + cr.rafter_shells(st):
            self.assertTrue(all(c == 2 for c in edges_of(shell).values()))

    def test_it_fills_the_rafter_zone_up_to_the_void_over_the_whole_plan(self):
        st = settings()  # no walls: it runs to the drawn outline all round
        faces = cr.plan_fill_faces(st)
        self.assertEqual(edges_of_open(faces), 0)
        depth = (0.150 - 0.050) / math.cos(math.radians(35))
        self.assertAlmostEqual(cr.signed_volume(faces), depth * 8 * 6, places=4)

    def test_the_void_is_what_is_left_of_the_rafter_zone_above_it(self):
        thin, thick = settings(), settings()
        thick["fill"] = dict(thick["fill"], void=0.025)
        ratio = cr.signed_volume(cr.plan_fill_faces(thick)) / cr.signed_volume(cr.plan_fill_faces(thin))
        self.assertAlmostEqual(ratio, 0.125 / 0.100, places=4)

    def test_it_runs_over_the_wall_heads_to_the_walls_own_insulation(self):
        st = walled()
        faces = cr.plan_fill_faces(st)
        self.assertEqual(edges_of_open(faces), 0)
        xs = [p[0] for f in faces for p in f["outer"]]
        ys = [p[1] for f in faces for p in f["outer"]]
        self.assertAlmostEqual(min(xs), -0.15, places=5)                   # over the gable walls too, to their insulation
        self.assertAlmostEqual(max(xs), 8.15, places=5)
        self.assertAlmostEqual(min(ys), -0.15, places=5)                   # the cavity insulation's outer face
        self.assertAlmostEqual(max(ys), 6.15, places=5)

    def test_it_follows_the_notch_over_the_plates(self):
        notched, plain_roof = walled(), walled()
        plain_roof["plate"]["on"] = False
        self.assertLess(cr.signed_volume(cr.plan_fill_faces(notched)), cr.signed_volume(cr.plan_fill_faces(plain_roof)))

    def test_on_a_plan_with_valleys_each_slope_is_a_closed_solid(self):
        for name in PLANS:
            st = plan_settings(name, walls=True)
            st["fill"] = dict(cr.DEFAULT_FILL)
            shells = cr.plan_fill_shells(st)
            self.assertGreaterEqual(len(shells), sum(len(slope["loops"]) for slope in st["slopes"]), name)  # in stretches at the notches
            for shell in shells:
                self.assertEqual(edges_of_open(shell), 0, name)
                self.assertTrue(all(c == 2 for c in edges_of(shell).values()), name)  # each edge between exactly two faces

    def test_switched_off_or_too_deep_a_void(self):
        st = settings()
        st["fill"]["on"] = False
        self.assertEqual(cr.plan_fill_faces(st), [])
        st["fill"].update(on=True, void=0.149)
        self.assertTrue(cr.check(st))


def edges_of_open(faces):
    return cr.open_edges(faces)


def lapin_open_edges(faces):
    """Edges not used once each way, Lapin's rule for one solid: an edge two faces use the same way (two pieces
    touching along a line) is open too."""
    count = {}
    for f in faces:
        p = f["outer"]
        for k in range(len(p)):
            e = (p[k], p[(k + 1) % len(p)])
            count[e] = count.get(e, 0) + 1
    return sum(1 for (a, b), c in count.items() if c != 1 or count.get((b, a), 0) != 1)


class RafterPieces(unittest.TestCase):
    """With insulation in it, the rafter zone is drawn in pieces round the insulation, none overlapping."""

    def test_the_pieces_and_the_insulation_make_up_the_rafter_zone(self):
        for st in (settings(), walled()):
            pieces = cr.rafter_shells(st)
            for shell in pieces + cr.plan_fill_shells(st):
                self.assertEqual(cr.open_edges(shell), 0)
                self.assertTrue(all(c == 2 for c in edges_of(shell).values()))
            total = sum(cr.signed_volume(shell) for shell in pieces) + cr.signed_volume(cr.plan_fill_faces(st))
            self.assertAlmostEqual(total, cr.layer_volume(st, st["rafter"]), places=4)

    def test_on_every_plan(self):
        for name in PLANS:
            st = plan_settings(name, walls=True)
            st["fill"] = dict(cr.DEFAULT_FILL)
            plan_whole = cr.signed_volume(cr.plan_layer_faces(st, st["rafter"]))
            total = sum(cr.signed_volume(shell) for shell in cr.rafter_shells(st)) + cr.signed_volume(cr.plan_fill_faces(st))
            self.assertAlmostEqual(total / plan_whole, 1.0, places=4, msg=name)


class Ends(unittest.TestCase):
    """A building's ends: gable, hip, half hip or gablet; never the hips at an L's inside corner."""

    def plan(self, name):
        st = plan_settings(name, walls=True)
        st["fill"] = dict(cr.DEFAULT_FILL)
        st["base"] = {"kinds": list(st["kinds"]), "lines": [dict(x) for x in st["lines"]]}
        return st

    def test_a_us_two_gables_on_one_line_each_take_their_own_ridge(self):
        st = self.plan("U")
        ends = cr.find_ends(st)
        self.assertEqual({k: e["ridge"][0] for k, e in ends.items()}, {"e2": 3, "e6": 8})
        st["ends"] = {k: {"form": "hip"} for k in ends}
        cr.apply_ends(st)  # both wings' ridges come back to their hips: none left loose, a piece of slope on each edge
        self.assertEqual(sum(len(slope["loops"]) for slope in st["slopes"]), 8)

    def test_ends_are_the_buildings_ends_only(self):
        self.assertEqual({k: e["form"] for k, e in cr.find_ends(self.plan("L")).items()}, {"e1": "gable", "e4": "gable"})
        self.assertEqual({k: e["form"] for k, e in cr.find_ends(self.plan("T")).items()}, {"e1": "hip", "e4": "gable", "e7": "hip"})

    def test_every_form_on_every_plan_builds_closed_solids(self):
        rect = walled()
        rect["fill"] = dict(cr.DEFAULT_FILL)
        cr.to_plan(rect)
        for name, st in [(n, self.plan(n)) for n in ("L", "T", "U", "Z", "L-narrow-wing")] + [("rectangle", rect)]:
            for form in cr.END_FORMS:
                case = copy.deepcopy(st)
                case["ends"] = {k: {"form": form} for k in cr.find_ends(st)}
                cr.apply_ends(case)
                self.assertEqual(cr.check(case), [], f"{name}, {form}")
                for part in cr.roof_parts(case):
                    self.assertTrue(all(c == 2 for c in edges_of(part["faces"]).values()), f"{name}, {form}, {part['name']}")

    def test_a_gablets_verge_sits_on_the_hip_slope_under_it(self):
        st = self.plan("L")
        st["ends"] = {k: {"form": "gablet"} for k in cr.find_ends(st)}
        cr.apply_ends(st)
        tan = math.tan(math.radians(st["pitch"]))
        top = sum(cr.stack(st)[-1])
        found = 0
        for slope in st["slopes"]:
            for i in range(len(st["layers"])):
                for faces, _, _ in cr.gablet_verges(st, slope, i):
                    found += 1
                    self.assertTrue(all(c == 2 for c in edges_of(faces).values()))
                    end = next(e["end"] for loop in slope["loops"] for e in loop if e.get("line") == "gablet")
                    ef = cr.edge_frame(st, end)
                    over = [p[2] - (st["base_z"] + cr.h_of(ef, p) * tan + top) for f in faces for p in f["outer"]]
                    self.assertGreater(min(over), -1e-6)                      # nothing of it below the hip's tiles
                    self.assertLess(min(over), 1e-6 + cr.VERGE_MARGIN)       # and its foot down on them
        self.assertGreater(found, 0)

    def test_a_hips_tiles_run_up_under_a_gablets_verge_to_meet_it_cut_square(self):
        st = self.plan("L")
        st["ends"] = {k: {"form": "gablet"} for k in cr.find_ends(st)}
        cr.apply_ends(st)
        plan = cr.as_plan(st)
        half = plan["ridge"]["width"] / 2
        shift = cr.gablet_shift(plan, len(plan["layers"]) - 1, False)
        hips = [r for r in cr.ridge_runs(plan) if r["kind"] == "hip" and r["verge"]]
        self.assertGreater(len(hips), 0)
        for run in hips:
            end, m = run["verge"]
            top, low = (run["a"], run["b"]) if end == 0 else (run["b"], run["a"])
            L = math.dist(low, top)
            d = ((top[0] - low[0]) / L, (top[1] - low[1]) / L)
            corner = min((p for p in (e[k] for slope in plan["slopes"] for loop in slope["loops"] for e in loop
                                      if e.get("line") == "gablet" for k in ("a", "b"))
                          if abs((p[0] - top[0]) * d[1] - (p[1] - top[1]) * d[0]) < 1e-6),
                         key=lambda p: math.dist(p, top))  # the face corner the hip's line runs to
            out = lambda p: (corner[0] - p[0]) * m[0] + (corner[1] - p[1]) * m[1]  # out from the gablet face (m points in)
            self.assertGreater(out(top), 1e-3)                                    # short of the gablet face
            self.assertLess(out(top), shift - 1e-3)                               # past the verge's line, up under it
            # the square end's corners stay short of the face too
            for s in (1, -1):
                self.assertGreater(out((top[0] - d[1] * half * s, top[1] + d[0] * half * s)), 0)
            # and it meets the verge: nothing of the verge stands off the roof within the tiles' width below its end
            meets = cr._verge_meet(plan, run["slopes"], low, d, half)
            self.assertTrue(meets)
            self.assertAlmostEqual(min(meets), L, places=6)

    def test_a_half_hip_is_a_gable_below_and_a_hip_slope_above(self):
        st = self.plan("L")
        st["ends"] = {"e1": {"form": "half", "height": 1.0}}
        cr.apply_ends(st)
        self.assertEqual(st["kinds"][1], "gable")
        [up] = [s for s in st["slopes"] if s.get("raised") is not None]
        self.assertEqual(up["eave"], 1)
        self.assertAlmostEqual(up["raised"], 1.0, places=6)
        self.assertIsNone(cr.plate_of(st, "e1"))                     # no plate on the gable under it

    def test_a_gablet_is_a_hip_below_and_a_small_gable_above(self):
        st = self.plan("L")
        st["ends"] = {"e1": {"form": "gablet", "height": 1.0}}
        cr.apply_ends(st)
        self.assertEqual(st["kinds"][1], "eave")
        self.assertIsNotNone(cr.plate_of(st, "e1"))                  # its eave carries a plate
        self.assertEqual(sum(1 for line in st["lines"] if line["kind"] == "gablet"), 2)

    def test_back_to_a_gable_gives_the_roof_it_had(self):
        st = self.plan("L")
        before = [cr.signed_volume(cr.plan_layer_faces(st, i)) for i in range(len(st["layers"]))]
        st["ends"] = {"e1": {"form": "hip"}}
        cr.apply_ends(st)
        st["ends"] = {"e1": {"form": "gable"}}
        cr.apply_ends(st)
        after = [cr.signed_volume(cr.plan_layer_faces(st, i)) for i in range(len(st["layers"]))]
        for a, b in zip(before, after):
            self.assertAlmostEqual(a, b, places=5)


class Overhangs(unittest.TestCase):
    """Each edge's overhang, set by moving the roof's outline on the plan."""

    def test_the_outline_lies_at_each_edges_overhang(self):
        st = plan_settings("L", walls=True)
        pts = cr.overhang_outline(st)
        o, d, m = cr.edge_frame(st, 0)
        self.assertAlmostEqual(cr.h_of((o, d, m), pts[0]), WALL["outer"] - 0.3, places=5)

    def test_a_side_moved_out_sets_that_edges_overhang(self):
        st = plan_settings("L", walls=True)
        pts = [list(p) for p in cr.overhang_outline(st)]
        _, _, m = cr.edge_frame(st, 2)
        for j in (2, 3):
            pts[j] = [pts[j][0] - m[0] * 0.25, pts[j][1] - m[1] * 0.25]
        self.assertTrue(cr.overhangs_from(st, pts))
        self.assertAlmostEqual(st["overhangs"]["e2"], 0.55, places=4)
        self.assertEqual(sorted(st["overhangs"]), ["e2"])
        for i in range(len(st["layers"])):
            self.assertEqual(cr.open_edges(cr.plan_layer_faces(st, i)), 0)
        self.assertAlmostEqual(cr.h_of(cr.edge_frame(st, 2), cr.overhang_outline(st)[2]), WALL["outer"] - 0.55, places=5)

    def test_eaves_overhanging_by_different_amounts_close_where_they_meet(self):
        """Either side of a hip or a valley, one slope runs on down the line past the other's end: each layer still
        closes as Lapin takes it (each edge once each way), here moving the L's side that made a pinch at its valley."""
        for name, k in (("L", 2), ("T", 2), ("T", 7), ("pentagon", 1), ("pentagon", 4)):
            for d in (0.25, -0.15):
                st = plan_settings(name, walls=True)
                st["overhangs"] = {f"e{k}": st["eaves_overhang"] + d}
                for part in cr.roof_parts(st):
                    self.assertEqual(lapin_open_edges(cr.weld(part["faces"])), 0, (name, k, d, part["name"]))

    def test_an_unmoved_outline_changes_nothing(self):
        st = plan_settings("L", walls=True)
        self.assertFalse(cr.overhangs_from(st, cr.overhang_outline(st)))


def curved_settings(segments, walls=True, pitch=35.0):
    """A Concept Roof read from wall lines ({a, b, rise}, a curved wall's rise off its chord) as walls_settings reads
    them, with no Lapin: on a convex plan the slopes are the eaves' envelope. Each edge's wall is the segment's own."""
    outline, curves, smooth = cr.curved_outline(segments)
    n = len(outline)
    st = cr.new_settings(outline, ["eave"] * n, base_z=3.0, storey="storey", pitch=pitch, eaves_overhang=0.3, gable_overhang=0.2)
    if any(curves):
        st["curves"], st["smooth"] = curves, smooth
    cr.plan_slopes(st)
    st["plate"]["on"] = walls
    if walls:
        st["walls"] = {}
        for k in range(n):
            c = curves[k]
            st["walls"][f"e{k}"] = dict(WALL, id=f"arc{c['centre']}" if c else f"w{k}", skins=[dict(s) for s in WALL["skins"]])
    cr.fit_layers(st)
    return st


def quarter(r):
    return -r * (1 - math.cos(math.pi / 4))


APSE = [{"a": (0, 0), "b": (8, 0), "rise": 0}, {"a": (8, 0), "b": (11, 3), "rise": quarter(3)},
        {"a": (11, 3), "b": (8, 6), "rise": quarter(3)}, {"a": (8, 6), "b": (0, 6), "rise": 0}, {"a": (0, 6), "b": (0, 0), "rise": 0}]
CIRCLE = [{"a": (8, 4), "b": (4, 8), "rise": quarter(4)}, {"a": (4, 8), "b": (0, 4), "rise": quarter(4)},
          {"a": (0, 4), "b": (4, 0), "rise": quarter(4)}, {"a": (4, 0), "b": (8, 4), "rise": quarter(4)}]


class CurvedPlans(unittest.TestCase):
    """Plans read from curved walls: chords by Lapin's rule, slopes meeting as a cone's, one plate along a curve."""

    def test_chords_follow_lapins_rule(self):
        r = 3.0
        step = 2 * math.acos(1 - 0.001 / r)
        self.assertEqual(cr.chord_count(r, math.pi / 2), math.ceil(math.pi / 2 / step))
        self.assertEqual(cr.chord_count(0.001, math.pi), 12)              # a tiny curve: no chord turning more than 15°
        self.assertEqual(cr.chord_count(1000.0, math.pi / 2), 180)        # a huge one: no chord turning less than half a degree
        self.assertEqual(cr.chord_count(r, 1e-9), 1)

    def test_an_arc_from_its_rise(self):
        half = cr.arc_of((0, 0), (6, 0), 3.0)                             # a half round to the left of its chord
        self.assertAlmostEqual(half["radius"], 3.0)
        self.assertAlmostEqual(half["centre"][0], 3.0)
        self.assertAlmostEqual(half["centre"][1], 0.0)
        self.assertAlmostEqual(half["sweep"], math.pi)
        self.assertEqual(half["sense"], -1)                               # from (0, 0) round by (3, 3): clockwise
        q = cr.arc_of((8, 0), (11, 3), quarter(3))                        # bulging to the chord's right
        self.assertAlmostEqual(q["radius"], 3.0)
        self.assertAlmostEqual(math.dist(q["centre"], (8, 3)), 0.0)
        self.assertAlmostEqual(q["sweep"], math.pi / 2)

    def test_chords_touch_the_curve_and_a_straight_wall_runs_on_along_its_tangent(self):
        outline, curves, smooth = cr.curved_outline(APSE)
        self.assertGreater(cr.signed_area(outline), 0)                    # anticlockwise
        n = len(outline)
        for k in range(n):
            if curves[k]:
                c, r = curves[k]["centre"], curves[k]["radius"]
                a, b = outline[k], outline[(k + 1) % n]
                d = math.dist(a, b)
                off = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / d
                self.assertAlmostEqual(off, r, places=9)                  # every chord touches the arc
        # the straight walls take the curve's half chords at its ends: no corner where a wall runs on into the curve
        self.assertNotIn([8.0, 0.0], outline)
        self.assertNotIn([8.0, 6.0], outline)
        n_q = cr.chord_count(3.0, math.pi / 2)                            # each quarter wall's chords
        # each quarter: its chords and a half chord at either end; the end halves run on in the straight walls, and the two
        # halves where the quarters meet on one tangent are one chord
        self.assertEqual(sum(1 for c in curves if c), 2 * n_q - 1)
        self.assertEqual(sum(smooth), 2 * n_q)                             # its corners, each smooth

    def test_a_cones_slopes_meet_at_one_point_over_the_centre_on_creases(self):
        st = curved_settings(CIRCLE, walls=False)
        lines = st["lines"]
        self.assertTrue(lines)
        self.assertTrue(all(line["kind"] == "crease" for line in lines))    # a round plan: no hips, all creases
        tops = [p for line in lines for p in (line["a"], line["b"]) if math.dist(p, (4, 4)) < 1e-6]
        self.assertEqual(len(tops), len(lines))                            # every crease runs up to the apex

    def test_the_apses_cone_meets_the_main_roof_on_its_ridge(self):
        st = curved_settings(APSE, walls=False)
        kinds = sorted({line["kind"] for line in st["lines"]})
        self.assertIn("crease", kinds)
        self.assertIn("ridge", kinds)
        self.assertNotIn("valley", kinds)
        self.assertEqual(cr.check(st), [])

    def test_a_curved_wall_carries_one_plate_along_its_chords(self):
        st = curved_settings(APSE)
        runs = cr.plate_runs(st)
        curved = [r for r in runs if len(r) > 1]
        self.assertEqual(len(curved), 1)                                   # the half round: one run of chords
        self.assertEqual(len(runs), 4)                                     # and the three straight eaves
        self.assertEqual(len(cr.plate_keys(st)), 4)
        run = curved[0]
        faces = cr.plan_plate_faces(st, run[0])
        self.assertEqual(cr.open_edges(faces), 0)
        for k in run[1:]:
            self.assertIsNone(cr.plan_plate_faces(st, k))                  # made once, for the first chord
        p = cr.plate_of(st, f"e{run[0]}")
        r = 3.0
        mid = r - (p["h0"] + p["h1"]) / 2
        # nearly a half ring (each end a mitre on the bisector with the straight plate before and after)
        expected = math.pi * mid * (p["h1"] - p["h0"]) * (p["top"] - p["bottom"])
        self.assertAlmostEqual(cr.signed_volume(faces) / expected, 1.0, delta=0.02)
        far = [math.dist(q[:2], (8, 3)) for f in faces for q in f["outer"]]
        # its faces in from the curve as the wall's, its corners no more than Lapin's chord tolerance (1 mm) off
        self.assertLess(max(far), r - p["h0"] + 1.5e-3)
        self.assertGreater(min(far), r - p["h1"] - 1e-6)

    def test_four_quarter_walls_carry_four_plates_mitred_where_they_meet(self):
        st = curved_settings(CIRCLE)
        st["walls"] = {k: dict(w, id=f"q{i}") for i, (k, w) in enumerate(sorted(st["walls"].items(), key=lambda kv: int(kv[0][1:])))}
        for k, c in enumerate(st["curves"]):  # each quarter's chords under that quarter's wall
            q = int(((math.atan2(st["outline"][k][1] - 4, st["outline"][k][0] - 4) - math.atan2(0, 4)) % (2 * math.pi)) // (math.pi / 2 + 1e-9))
            st["walls"][f"e{k}"]["id"] = f"q{q}"
        runs = cr.plate_runs(st)
        self.assertEqual(sum(len(r) for r in runs), len(st["outline"]))
        self.assertTrue(all(len(r) > 1 for r in runs))
        total = 0.0
        for run in runs:
            faces = cr.plan_plate_faces(st, run[0])
            self.assertEqual(cr.open_edges(faces), 0)
            total += cr.signed_volume(faces)
        p = cr.plate_of(st, "e0")
        ring = 2 * math.pi * (4 - (p["h0"] + p["h1"]) / 2) * (p["h1"] - p["h0"]) * (p["top"] - p["bottom"])
        self.assertAlmostEqual(total / ring, 1.0, delta=0.01)              # the plates together: the whole ring, no gap or overlap


# Lapin's roof preview over an L read from its walls, every edge an eave (pitch 35°, overhang 0.3), as outline_preview got it
L_WALLS = [(0, 0), (10, 0), (10, 4), (4, 4), (4, 9), (0, 9)]
L_WALLS_PREVIEW = {
    "kinds": ["eave"] * 6,
    "eaves": [[-0.3, -0.3], [10.3, -0.3], [10.3, 4.3], [4.3, 4.3], [4.3, 9.3], [-0.3, 9.3]],
    "lines": [{"kind": "hip", "a": [10.3, -0.3], "b": [8, 2]}, {"kind": "ridge", "a": [8, 2], "b": [2, 2]},
              {"kind": "hip", "a": [-0.3, -0.3], "b": [2, 2]}, {"kind": "hip", "a": [10.3, 4.3], "b": [8, 2]},
              {"kind": "valley", "a": [4.3, 4.3], "b": [2, 2]}, {"kind": "hip", "a": [4.3, 9.3], "b": [2, 7]},
              {"kind": "ridge", "a": [2, 7], "b": [2, 2]}, {"kind": "hip", "a": [-0.3, 9.3], "b": [2, 7]}]}


class InsideCorners(unittest.TestCase):
    """A plan with inside corners read from its walls: Lapin's own roof over it gives the lines (outline_preview)."""

    def setUp(self):
        self.asked = []
        self.real = cr.outline_preview

        def fake(outline, st):
            self.asked.append([list(p) for p in outline])
            return L_WALLS_PREVIEW
        cr.outline_preview = fake

    def tearDown(self):
        cr.outline_preview = self.real

    def test_an_l_read_from_its_walls_takes_lapins_valley_and_hips(self):
        st = curved_settings([{"a": a, "b": b, "rise": 0} for a, b in zip(L_WALLS, L_WALLS[1:] + L_WALLS[:1])], walls=True)
        self.assertEqual(len(self.asked), 1)                               # Lapin asked once, for the walls' outline
        self.assertEqual(self.asked[0], [list(map(float, p)) for p in L_WALLS])
        kinds = sorted(line["kind"] for line in st["lines"])
        self.assertEqual(kinds.count("valley"), 1)
        self.assertEqual(kinds.count("ridge"), 2)
        self.assertEqual(kinds.count("hip"), 5)
        self.assertEqual(len(st["slopes"]), 6)
        self.assertEqual(cr.check(st), [])
        for i in range(len(st["layers"])):
            self.assertEqual(cr.open_edges(cr.plan_layer_faces(st, i)), 0)
        self.assertEqual(len(cr.plate_keys(st)), 6)                        # a plate under each wall, mitred under hips and valley
        for key in cr.plate_keys(st):
            self.assertEqual(cr.open_edges(cr.plan_plate_faces(st, int(key[1:]))), 0)

    def test_a_convex_plan_needs_no_preview(self):
        curved_settings(APSE, walls=False)
        self.assertEqual(self.asked, [])


# An L whose wing ends in a half round as wide as itself (walls running on into it along its tangent), and Lapin's
# preview over the half square Concept Roof sends in its place (LAPIN-WORKAROUND L-21), as Lapin gave it.
L_ROUND_END = [{"a": a, "b": b, "rise": rise} for a, b, rise in [
    ((0, 6), (6, 6), 0), ((6, 6), (6, 0), 0), ((6, 0), (12, 0), -3.0), ((12, 0), (12, 12), 0), ((12, 12), (0, 12), 0),
    ((0, 12), (0, 6), 0)]]
L_ROUND_END_PREVIEW = {
    "kinds": ["eave"] * 6,
    "eaves": [[-0.3, 5.7], [5.7, 5.7], [5.7, -3.3], [12.3, -3.3], [12.3, 12.3], [-0.3, 12.3]],
    "lines": [{"kind": "valley", "a": [5.7, 5.7], "b": [9, 9]}, {"kind": "ridge", "a": [9, 9], "b": [3, 9]},
              {"kind": "hip", "a": [-0.3, 5.7], "b": [3, 9]}, {"kind": "hip", "a": [5.7, -3.3], "b": [9, 0]},
              {"kind": "ridge", "a": [9, 0], "b": [9, 9]}, {"kind": "hip", "a": [12.3, -3.3], "b": [9, 0]},
              {"kind": "hip", "a": [12.3, 12.3], "b": [9, 9]}, {"kind": "hip", "a": [-0.3, 12.3], "b": [3, 9]}]}
L_ROUND_INSIDE = [{"a": a, "b": b, "rise": rise} for a, b, rise in [
    ((0, 6), (3, 6), 0), ((3, 6), (6, 3), -quarter(3)), ((6, 3), (6, 0), 0), ((6, 0), (12, 0), 0), ((12, 0), (12, 12), 0),
    ((12, 12), (0, 12), 0), ((0, 12), (0, 6), 0)]]


class RoundEnds(unittest.TestCase):
    """LAPIN-WORKAROUND L-21: Lapin's preview leaves out the ridge of a wing ending in a half round. Lapin is asked
    about a half square there instead, and the lines inside the round end are swapped for its creases."""

    def setUp(self):
        self.asked = []
        self.real = cr.outline_preview
        self.answer = L_ROUND_END_PREVIEW

        def fake(outline, st):
            self.asked.append([[round(c, 6) for c in p] for p in outline])
            return self.answer
        cr.outline_preview = fake

    def tearDown(self):
        cr.outline_preview = self.real

    def test_a_wing_ending_in_a_half_round_is_asked_about_as_a_half_square(self):
        st = curved_settings(L_ROUND_END, walls=True)
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(sorted(map(tuple, self.asked[0])),
                         sorted([(0, 6), (6, 6), (6, -3), (12, -3), (12, 12), (0, 12)]))
        ridges = [frozenset((tuple(x["a"]), tuple(x["b"]))) for x in st["lines"] if x["kind"] == "ridge"]
        self.assertIn(frozenset(((9.0, 0.0), (9.0, 9.0))), ridges)          # the wing's ridge, to the round's centre
        creases = [x for x in st["lines"] if x["kind"] == "crease"]
        on_curve = sum(1 for c in st["curves"] if c) + 1                    # each chord's corner, both ends included
        self.assertEqual(len(creases), on_curve)
        for x in creases:                                                   # every crease from the eaves to the centre
            self.assertIn([9.0, 0.0], (x["a"], x["b"]))
        self.assertFalse(any(x["kind"] == "hip" and x["b"][1] < -1e-6 and x["a"][1] < -1e-6 for x in st["lines"]))
        self.assertEqual(cr.check(st), [])
        for i in range(len(st["layers"])):
            self.assertEqual(cr.open_edges(cr.plan_layer_faces(st, i)), 0)
        for key in cr.plate_keys(st):
            self.assertEqual(cr.open_edges(cr.plan_plate_faces(st, int(key[1:]))), 0)

    def test_lapins_lines_not_meeting_over_the_centre_send_the_curve_as_it_is(self):
        outline, curves, smooth = cr.curved_outline(L_ROUND_END)
        rough, cones = cr._coarse_curves(outline, ["eave"] * len(outline), curves, smooth)
        fine = cr.offset_outline(outline, [0.3] * len(outline))
        good = cr._cone_lines(L_ROUND_END_PREVIEW["lines"], cones, fine, 0.3)
        self.assertIsNotNone(good)
        bent = [dict(x) for x in L_ROUND_END_PREVIEW["lines"]]
        bent[3] = {"kind": "hip", "a": [5.7, -3.3], "b": [8, -1]}           # a junction inside the round end
        self.assertIsNone(cr._cone_lines(bent, cones, fine, 0.3))

    def test_a_rounded_inside_corner_is_sent_as_it_is(self):
        outline, curves, smooth = cr.curved_outline(L_ROUND_INSIDE)
        self.assertIsNone(cr._coarse_curves(outline, ["eave"] * len(outline), curves, smooth))


ROUNDED_CORNERS = [{"a": (2, 0), "b": (8, 0), "rise": 0}, {"a": (8, 0), "b": (10, 2), "rise": quarter(2)},
                   {"a": (10, 2), "b": (10, 4), "rise": 0}, {"a": (10, 4), "b": (8, 6), "rise": quarter(2)},
                   {"a": (8, 6), "b": (2, 6), "rise": 0}, {"a": (2, 6), "b": (0, 4), "rise": quarter(2)},
                   {"a": (0, 4), "b": (0, 2), "rise": 0}, {"a": (0, 2), "b": (2, 0), "rise": quarter(2)}]


@unittest.skipIf(cr._m3d is None, "the finial is made with manifold3d")
class Finials(unittest.TestCase):
    """A terracotta finial on each cone's apex at the top of the roof, cut to the tiles and round the ridge."""

    def finials(self, st):
        return [p for p in cr.ridge_parts(st) if p["name"] == "Finial"]

    def test_a_round_plan_has_one_finial_standing_on_its_cone(self):
        st = curved_settings(CIRCLE, walls=False)
        apexes = cr.cone_apexes(st)
        self.assertEqual(len(apexes), 1)
        self.assertEqual(apexes[0]["at"], (4.0, 4.0))
        (fin,) = self.finials(st)
        self.assertEqual(cr.open_edges(fin["faces"]), 0)
        self.assertGreater(cr.signed_volume(fin["faces"]), 0.003)
        tops = [cr._top_plane(cr.as_plan(st), slope)[0] for slope in apexes[0]["slopes"]]
        for face in fin["faces"]:                                           # nowhere under the tiles' top
            for p in face["outer"]:
                self.assertGreater(p[2], min(z(p[:2]) for z in tops) - 1e-3)
        zs = [p[2] for f in fin["faces"] for p in f["outer"]]
        self.assertGreater(max(zs) - apexes[0]["z"], 0.45)                  # about half a metre tall

    def test_a_finial_is_hollow_and_has_no_sliver_lapin_would_refuse(self):
        for plan in (CIRCLE, APSE):
            st = curved_settings(plan, walls=False)
            (fin,) = self.finials(st)
            for face in fin["faces"]:  # Lapin refuses a face of no area, and welds points to 0.1 mm: none comes near
                a, b, c = face["outer"]
                self.assertGreater(math.hypot(*cr._cross([b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)])), 1e-10)
                for p in face["outer"]:
                    self.assertEqual(tuple(round(v, 4) for v in p), tuple(p))
            self.assertEqual(cr.open_edges(fin["faces"]), 0)
            (x0, y0), z0 = cr.cone_apexes(st)[0]["at"], cr.cone_apexes(st)[0]["z"]
            solid = cr._manifold_of(fin["faces"])
            inside = cr._m3d.Manifold.cube((0.02, 0.02, 0.02), True).translate((x0, y0, z0 + 0.09))  # under the collar
            self.assertLess((solid ^ inside).volume(), 1e-9)
            stem = cr._m3d.Manifold.cube((0.02, 0.02, 0.02), True).translate((x0, y0, max(p[2] for f in fin["faces"] for p in f["outer"]) - 0.30))
            self.assertGreater((solid ^ stem).volume(), 7e-6)               # the stem is solid

    def test_a_round_end_finial_sits_over_the_ridge_tiles_without_overlapping_them(self):
        st = curved_settings(APSE, walls=False)
        (fin,) = self.finials(st)
        solid = cr._manifold_of(fin["faces"])
        self.assertIsNotNone(solid)
        lay = cr._ridge_layout(cr.as_plan(st))
        x0, y0 = cr.cone_apexes(st)[0]["at"]
        for run, f, h0 in zip(lay["runs"], lay["frames"], lay["centres"]):
            if min(math.dist(run["a"], (x0, y0)), math.dist(run["b"], (x0, y0))) > 0.3:
                continue
            z, _ = cr._top_plane(cr.as_plan(st), run["slopes"][0])
            f = dict(f, length=math.dist(f["pa"], (run["b"][0], run["b"][1], z(run["b"]))))
            hc = cr._tile_centre(cr.as_plan(st), f["m"]) if h0 is None else h0
            tiles = cr._run_envelope(f, hc, st["ridge"]["width"] / 2 - 0.002, (0.0, 0.0, 0.0))
            self.assertLess((solid ^ tiles).volume(), 1e-7)                 # the ridge tiles run in under it
            self.assertGreater((solid ^ cr._run_envelope(f, hc, st["ridge"]["width"] / 2 + 0.03, (0.0, 0.0, 0.0))).volume(), 1e-5)

    def test_the_ridge_runs_into_the_finial_open_ended(self):
        st = curved_settings(APSE, walls=False)
        apex = tuple(round(c, 4) for c in cr.cone_apexes(st)[0]["at"])

        def apex_ends(st):
            lay = cr._ridge_layout(cr.as_plan(st))
            return [lay["cuts"][r][end] for r, run in enumerate(lay["runs"]) for end, p in ((0, run["a"]), (1, run["b"]))
                    if tuple(round(c, 4) for c in p) == apex]
        ends = apex_ends(st)
        self.assertTrue(ends)
        self.assertFalse(any(e["verge"] for e in ends))                     # no end cap hidden in the bonnet
        st["ridge"]["finial"] = False
        self.assertTrue(all(e["verge"] for e in apex_ends(st)))             # with no finial, closed as at a verge

    def test_a_rounded_corner_whose_hip_runs_up_from_its_apex_has_none(self):
        st = curved_settings(ROUNDED_CORNERS, walls=False)
        self.assertEqual(cr.cone_apexes(st), [])
        self.assertEqual(self.finials(st), [])

    def test_finials_can_be_left_out(self):
        st = curved_settings(CIRCLE, walls=False)
        st["ridge"]["finial"] = False
        self.assertEqual(self.finials(st), [])


class MirroredWalls(unittest.TestCase):
    """A wall's first layer is Lapin's exterior face: inside the building, its layers are the wrong way round."""

    NODES = {m: {"name": m, "props": {"color": "#000000"}} for m in ("Brick", "Cavity insulation", "Blockwork", "Plaster")}
    LAYERS = [{"material": "Brick", "thickness": 0.103}, {"material": "Cavity insulation", "thickness": 0.100},
              {"material": "Blockwork", "thickness": 0.100, "core": True}, {"material": "Plaster", "thickness": 0.015}]

    def spans(self, usage):
        return [(s["name"], round(s["from"], 3), round(s["to"], 3)) for s in cr.layer_skins(usage, self.LAYERS, self.NODES)]

    def test_layers_run_left_from_the_offset(self):
        self.assertEqual(self.spans({"directionSense": "POSITIVE", "offsetFromReferenceLine": -0.253}),
                         [("Brick", -0.253, -0.15), ("Cavity insulation", -0.15, -0.05), ("Blockwork", -0.05, 0.05), ("Plaster", 0.05, 0.065)])

    def test_a_flipped_wall_lays_them_to_the_right(self):
        # as Lapin keeps a wall after Flip: the same layers mirrored across its line, the brick now on its left face
        self.assertEqual(self.spans({"directionSense": "NEGATIVE", "offsetFromReferenceLine": 0.253}),
                         [("Brick", 0.15, 0.253), ("Cavity insulation", 0.05, 0.15), ("Blockwork", -0.05, 0.05), ("Plaster", -0.065, -0.05)])

    def wall(self, a, b, usage):
        return {"id": "w", "start": a, "end": b, "arc": 0.0, "structural": True, "skins": cr.layer_skins(usage, self.LAYERS, self.NODES)}

    def test_drawn_anticlockwise_the_brick_is_outside(self):
        # the edge along y = 0 of an anticlockwise plan, the inside up (+y); the wall drawn the same way
        entry = cr.wall_along([self.wall((0, 0), (8, 0), {"offsetFromReferenceLine": -0.253})], (0, 0), (1, 0), 8.0, (0, 1))
        self.assertEqual(min(entry["skins"], key=lambda s: s["h0"])["name"], "Brick")
        self.assertNotIn("mirrored", entry)

    def test_drawn_clockwise_it_is_mirrored(self):
        entry = cr.wall_along([self.wall((8, 0), (0, 0), {"offsetFromReferenceLine": -0.253})], (0, 0), (1, 0), 8.0, (0, 1))
        self.assertEqual(min(entry["skins"], key=lambda s: s["h0"])["name"], "Plaster")
        self.assertTrue(entry["mirrored"])
        st = settings(walls={"eave_a": entry})
        self.assertEqual(cr.mirrored_walls(st), ["w"])

    def test_clockwise_and_flipped_is_right_again(self):
        entry = cr.wall_along([self.wall((8, 0), (0, 0), {"directionSense": "NEGATIVE", "offsetFromReferenceLine": 0.253})],
                              (0, 0), (1, 0), 8.0, (0, 1))
        self.assertEqual(min(entry["skins"], key=lambda s: s["h0"])["name"], "Brick")
        self.assertNotIn("mirrored", entry)
        self.assertEqual([(s["name"], s["h0"], s["h1"]) for s in entry["skins"]][2], ("Blockwork", -0.05, 0.05))

    def test_a_wall_of_one_layer_is_never_mirrored(self):
        one = {"id": "w", "start": (8, 0), "end": (0, 0), "arc": 0.0,
               "skins": [{"name": "Wall", "from": -0.1, "to": 0.2, "core": True, "color": "#b8b8b8"}]}
        self.assertNotIn("mirrored", cr.wall_along([one], (0, 0), (1, 0), 8.0, (0, 1)))
