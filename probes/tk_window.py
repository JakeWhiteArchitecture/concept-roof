# lapin: name="Concept Roof window test", version="0.0.1", requires="scripting"
"""Probe 1: can a script run inside Lapin open its own window?

Paste this into Lapin's Script panel (Preferences -> Developer extras) and press Run.
A small dark window should open with a roof outline and the number of walls in the model.
Lapin waits while it is open; press APPLY to close it.
"""

import threading
import tkinter as tk

import lapinbim as lapin

BG, PANEL, INK, QUIET, RULE, ACCENT = "#161513", "#1c1b19", "#e9e4da", "#a39b8c", "#34312c", "#e07a4f"

print("tk", tk.TkVersion, "| main thread:", threading.current_thread() is threading.main_thread())

root = tk.Tk()
root.title("Concept Roof")
root.geometry("420x270+80+80")
root.configure(bg=BG)

tk.Label(root, text="CONCEPT ROOF  ·  WINDOW TEST", fg=QUIET, bg=BG, font=("TkFixedFont", 9)).pack(anchor="w", padx=12, pady=(12, 0))
canvas = tk.Canvas(root, width=396, height=150, bg=PANEL, highlightthickness=1, highlightbackground=RULE)
canvas.pack(padx=12, pady=8)
canvas.create_polygon(30, 120, 200, 30, 370, 120, 370, 100, 200, 10, 30, 100, fill="#3a2c24", outline=ACCENT, width=2)
canvas.create_text(200, 136, text=f"walls in the model: {len(lapin.model.walls)}", fill=INK)

pressed = {}


def apply() -> None:
    pressed["apply"] = True
    root.destroy()


tk.Button(root, text="APPLY", command=apply, bg=ACCENT, fg=PANEL, activebackground=ACCENT, relief="flat", padx=14, pady=4).pack(anchor="e", padx=12)

# The automated probe sets AUTOCLOSE_MS so the window closes by itself; run by hand, it waits for you.
if globals().get("AUTOCLOSE_MS"):
    root.after(int(globals()["AUTOCLOSE_MS"]), apply)

root.mainloop()
print("window closed, apply pressed:", pressed.get("apply", False))
