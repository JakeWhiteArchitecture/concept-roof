"""The roof follows its overhang outline: build a Concept Roof on an L, move one side of its dashed outline from another
connection (as dragging it on the plan does), and check Lapin runs Concept Roof again and the roof takes the new overhang,
as one undo step, with nothing failing.

    python tests/follow_check.py

Lapin must be running (LAPIN_PORT), with lapinbim on the path and Solid Operations installed.
"""

import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import lapinbim as lapin  # noqa: E402

import concept_roof as cr  # noqa: E402
import lapin_tools as lt  # noqa: E402
import matrix  # noqa: E402


def main() -> int:
    lt.stop_scripts()
    corners, kinds = matrix.L_PLAN
    ctx = lt.project(corners, kinds, 40.0, 0.3, 0.2)
    st = cr.sketch_settings(ctx["sketch"])
    roof = cr.build(st)  # with the outline drawn and followed
    (roof_id, st), = cr.concept_roofs()
    assert roof_id == roof and st.get("overhang_draft"), "the roof should draw its overhang outline"
    listed = cr.plain(lapin.query("scripting.list", {}))
    scripts = listed.get("scripts", listed) if isinstance(listed, dict) else listed
    assert any(x.get("name") == cr.FOLLOW_SCRIPT for x in scripts), "Concept Roof should be saved into the project to follow"
    before = cr.overhang_of(st, "e0", "eave")
    pts = [list(p) for p in st["overhang_pts"]]
    _, _, m = cr.edge_frame(st, 0)
    for j in (0, 1):  # edge 0's side of the outline, 300 mm further out
        pts[j] = [pts[j][0] - m[0] * 0.3, pts[j][1] - m[1] * 0.3]
    with lapin.Lapin() as other:
        other.drafting.update_draft(id=st["overhang_draft"], shape={"type": "polyline", "pts": pts, "closed": True})
    deadline, now = time.time() + 120, st
    while time.time() < deadline:
        (_, now), = cr.concept_roofs()
        if abs(cr.overhang_of(now, "e0", "eave") - before - 0.3) < 0.002:
            break
        time.sleep(1)
    after = cr.overhang_of(now, "e0", "eave")
    print(f"edge 0's overhang: {before * 1000:.0f} mm, then {after * 1000:.0f} mm; undo step: {lapin.state().undo_label!r}")
    assert abs(after - before - 0.3) < 0.002, "the roof should take the outline's new overhang"
    assert cr.FOLLOW_SCRIPT.removesuffix(".py") in (lapin.state().undo_label or ""), "it should be one undo step of the follow script"
    bad = lt.problems()
    assert not bad, f"{len(bad)} elements with a problem after following: {list(bad.values())[:2]}"
    print("OK: the roof followed its outline, as one undo step, with nothing failing.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
