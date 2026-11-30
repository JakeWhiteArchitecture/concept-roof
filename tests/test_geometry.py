"""The geometry of a Concept Roof, checked without Lapin: run with  python -m unittest discover tests"""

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
    st.update(changes)
    cr.fit_layers(st)
    return st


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
        self.assertEqual([p["name"] for p in parts], ["Rafter zone", "Tiling zone"])
        self.assertEqual(parts[1]["color"], "#b0563d")
        self.assertEqual(parts[0]["material"], "Softwood")


if __name__ == "__main__":
    unittest.main()
