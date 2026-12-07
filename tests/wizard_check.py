"""The wizard, driven by itself inside Lapin: it shows every step, changes a few answers and presses Apply.

It starts a NEW project, so save your work first:   python tests/wizard_check.py [--l] [folder for screenshots]

--l builds the roof on an L-shaped plan (a valley, a hip and two gables) instead of a rectangle; --ends makes one end
of the roof a half hip and the other a gablet, on the Roof step.

On Linux the window needs a screen (DISPLAY). CONCEPT_ROOF_PYTHON names a Python with tkinter when Lapin's has none.
Screenshots are taken with ImageMagick's `import` when a folder is given and it is installed.
"""

import os
import pathlib
import shutil
import sys
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.append(str(pathlib.Path(__file__).resolve().parents[2] / "solid-operations"))  # a copy beside this one, if not installed
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import lapinbim as lapin  # noqa: E402

import concept_roof as cr  # noqa: E402
import lapin_check  # noqa: E402

PILOT = '''
def _wizard_shot(path, command=%(shot)r):  # the test's screenshot, so the tool itself starts no other program
    if command:
        import subprocess
        subprocess.run(command + [path], check=False)


CONCEPT_ROOF_AUTOPILOT = {
    "dir": %(dir)r, "shot": _wizard_shot, "apply": True,
    "script": [%(ends)s
        ("go", 1),
        ("set", lambda st: (add_layer(st), st["layers"][-1].update(name="Battens and felt", material="Softwood battens", thickness=0.03),
                            move_layer(st, len(st["layers"]) - 1, False))),
        ("set", lambda st: remove_layer(st, len(st["layers"]) - 2)),
        ("go", 2),
        ("set", lambda st: (st["eaves"]["cut"].__setitem__(len(st["layers"]) - 1, "square"), st["eaves"].__setitem__("soffit", "flat"))),
        ("go", 3),
        ("set", lambda st: st["plate"].update(notch="seat", notch_value=0.075)),
        ("set", lambda st: st["plate"].update(notch="third")),
        ("go", 4), ("go", 5),
        ("set", lambda st: st.__setitem__("theme", "paper")),
        ("go", 3), ("go", 1),
        ("set", lambda st: st.__setitem__("theme", "graphite")),
        ("go", 5),
    ],
}
'''


def main(argv: list[str]) -> int:
    plan = "--l" in argv
    ends = "--ends" in argv
    argv = [a for a in argv if a not in ("--l", "--ends")]
    folder = str(pathlib.Path(argv[0]).resolve()) if argv else ""
    if folder:
        pathlib.Path(folder).mkdir(parents=True, exist_ok=True)
    shot = ["import", "-window", "root"] if folder and shutil.which("import") else None
    ctx = lapin_check.setup(lapin_check.L_CORNERS, lapin_check.L_KINDS) if plan else lapin_check.setup()
    pick = ""
    if ends:  # the first end found a half hip, the second a gablet
        pick = """
        ("set", lambda st: (to_plan(st), st.__setitem__("ends", dict(zip(sorted(roof_ends(st), key=lambda k: int(k[1:])),
                                                                         [{"form": "half"}, {"form": "gablet"}]))), apply_ends(st))),
        ("go", 0),
        ("set", lambda st: st["ridge"].update(fixing="mortar", apex="over")),  # bedded, the ridge over the hips"""
    head = PILOT % {"dir": folder, "shot": shot, "ends": pick}
    if os.environ.get("DISPLAY"):
        head += f"import os; os.environ.setdefault('DISPLAY', {os.environ['DISPLAY']!r})\n"
    code = head + pathlib.Path(cr.__file__).read_text(encoding="utf-8")
    events, done = [], threading.Event()

    def on(event) -> None:
        e = cr.plain(event)
        events.append(e)
        if e.get("type") == "done":
            done.set()

    off = lapin.on("script.output", on)
    params = {"code": code, "name": "Concept Roof"}
    if os.environ.get("CONCEPT_ROOF_PYTHON"):
        params["python"] = os.environ["CONCEPT_ROOF_PYTHON"]
    lapin.call("script.run", params)
    done.wait(120)
    off()
    end = next((e for e in events if e.get("type") == "done"), {})
    text = "".join(e.get("text", "") for e in events if e.get("type") in ("out", "err")).strip()
    print("the script said:", text[-600:])
    if not end.get("ok"):
        print("the run failed:", end.get("error"), "\n", end.get("traceback"))
        return 1
    coverings = [n for n in cr.snapshot()["nodes"] if n["type"] == "IfcCovering"]
    assert len(coverings) == 1, f"one element of ridge and hip tiles, not {len(coverings)}"
    (roof_id, built), = cr.concept_roofs()
    assert built.get("ridge_made") == coverings[0]["id"] and built["ridge"]["fixing"] == ("mortar" if ends else "dry"), built["ridge"]
    assert built["ridge"].get("apex", "mitre") == ("over" if ends else "mitre"), built["ridge"]
    plates = [n for n in cr.snapshot()["nodes"] if n["type"] == "IfcMember"]
    assert len(plates) == (4 if plan else 2) + (1 if ends else 0), plates  # a gablet's end is an eave, with a plate
    roofs = [n for n in cr.snapshot()["nodes"] if n["type"] == "IfcRoof"]
    assert len(roofs) == 1 and roofs[0]["name"] == "Concept Roof", [r["name"] for r in roofs]
    st = cr.stored_settings(cr.plain(lapin.model[roofs[0]["id"]].attrs))
    assert st["eaves"]["soffit"] == "flat" and st["eaves"]["cut"][-1] == "square", st["eaves"]
    assert [layer["name"] for layer in st["layers"]] == ["Plasterboard", "Lining", "Rafter zone", "Tiling zone"], st["layers"]   # the layer added was removed again
    assert len(st["made"]) == (4 if plan else 2) + (1 if ends else 0) and st["plate"]["notch"] == "third", st["plate"]
    if ends:
        assert sorted(e["form"] for e in st["ends"].values()) == ["gablet", "half"], st["ends"]
        assert any(s.get("raised") for s in st["slopes"]), "a half hip's hip slope rises from its gable"
    else:
        assert bool(st.get("slopes")) == plan and (not plan or len(st["slopes"]) == 4), st.get("slopes")
    assert ctx["sketch"] not in {n["id"] for n in cr.snapshot()["nodes"]}
    print(f"OK: the wizard ran through {len(os.listdir(folder)) if folder else 'its'} steps and built one Concept Roof in {end.get('seconds')} s.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
