"""The wizard, driven by itself inside Lapin: it shows every step, changes a few answers and presses Apply.

It starts a NEW project, so save your work first:   python tests/wizard_check.py [folder for screenshots]

On Linux the window needs a screen (DISPLAY). CONCEPT_ROOF_PYTHON names a Python with tkinter when Lapin's has none.
Screenshots are taken with ImageMagick's `import` when a folder is given and it is installed.
"""

import os
import pathlib
import shutil
import sys
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import lapinbim as lapin  # noqa: E402

import concept_roof as cr  # noqa: E402
import lapin_check  # noqa: E402

PILOT = '''
CONCEPT_ROOF_AUTOPILOT = {
    "dir": %(dir)r, "shot": %(shot)r, "apply": True,
    "script": [
        ("go", 1), ("go", 2),
        ("set", lambda st: (st["eaves"]["cut"].__setitem__(len(st["layers"]) - 1, "square"), st["eaves"].__setitem__("soffit", "flat"))),
        ("go", 3), ("go", 4),
        ("set", lambda st: st.__setitem__("theme", "paper")),
        ("go", 2), ("go", 0),
        ("set", lambda st: st.__setitem__("theme", "graphite")),
        ("go", 4),
    ],
}
'''


def main(argv: list[str]) -> int:
    folder = str(pathlib.Path(argv[0]).resolve()) if argv else ""
    if folder:
        pathlib.Path(folder).mkdir(parents=True, exist_ok=True)
    shot = ["import", "-window", "root"] if folder and shutil.which("import") else None
    ctx = lapin_check.setup()
    head = PILOT % {"dir": folder, "shot": shot}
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
    roofs = [n for n in cr.snapshot()["nodes"] if n["type"] == "IfcRoof"]
    assert len(roofs) == 1 and roofs[0]["name"] == "Concept Roof", [r["name"] for r in roofs]
    st = cr.stored_settings(cr.plain(lapin.model[roofs[0]["id"]].attrs))
    assert st["eaves"]["soffit"] == "flat" and st["eaves"]["cut"][-1] == "square", st["eaves"]
    assert ctx["sketch"] not in {n["id"] for n in cr.snapshot()["nodes"]}
    print(f"OK: the wizard ran through {len(os.listdir(folder)) if folder else 'its'} steps and built one Concept Roof in {end.get('seconds')} s.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
