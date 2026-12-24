"""
Calibration: show a screenshot of RPV and let the user draw a box around each detail.
The positions are saved to rpv_regions.json and used for every capture on this PC.
"""

from __future__ import annotations

import time
import tkinter as tk
from datetime import datetime
from tkinter import messagebox

from . import capture, qol
from .bill import read_bill
from .config import Settings, load_party_codes, save_calibration

# (key, what to draw, may be skipped)
STEPS = [
    ("code", "PARTY LINE with the code in brackets, e.g. SOME PHARMA(AP37). Make the box WIDE: some names are long", False),
    ("inv_no", "INVOICE NUMBER only, e.g. L81027 (without the word InvNo)", False),
    ("net", "NETAmount NUMBER only, e.g. 13546.00 (bottom right). Is it cut off by the paper? Then the BILL AMOUNT number. "
            "Leave room on the left for longer amounts", False),
    ("credit", "SRCNAmt NUMBER, only if you chose BILL AMOUNT in the step before. Otherwise press Skip", True),
    ("page_no", "PageNo line, e.g. PageNo: 1 / 2 (so that a bill is never captured on the wrong page)", False),
    ("next_button", "RPV's NEXT button, only if you want the app to click it for you", True),
]


def _intro(root: tk.Tk) -> bool:
    go = {"ok": False}
    w = tk.Toplevel(root)
    w.title("Calibration")
    w.attributes("-topmost", True)
    tk.Label(w, text="Before you start", font=("Arial", 13, "bold")).pack(padx=20, pady=(14, 6))
    tk.Label(w, justify="left", font=("Arial", 10), text=(
        "1. Open a bill in RPV, on its LAST page (where the amount is).\n"
        "2. Maximise RPV and set the zoom so that the WHOLE bill fits on the screen.\n"
        "3. Always use this same zoom when capturing: the app looks at fixed places.\n\n"
        "After you press Start you have 3 seconds. Don't touch the mouse.")).pack(padx=20)

    def start():
        go["ok"] = True
        w.destroy()

    row = tk.Frame(w)
    row.pack(pady=14)
    tk.Button(row, text="Start", width=12, font=("Arial", 11, "bold"), bg="#4CAF50", command=start).pack(side="left", padx=5)
    tk.Button(row, text="Cancel", width=10, command=w.destroy).pack(side="left", padx=5)
    w.bind("<Return>", lambda e: start())
    w.grab_set()
    root.wait_window(w)
    return go["ok"]


class RegionPicker:
    def __init__(self, root: tk.Tk, frame, steps):
        self.frame, self.steps, self.regions = frame, steps, {}
        self.i, self.rect, self.start, self.current = 0, None, None, None
        self.cancelled = False

        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        self.scale = min(sw * 0.97 / frame.width, (sh * 0.88 - 90) / frame.height, 1.0)
        disp = frame.resize((int(frame.width * self.scale), int(frame.height * self.scale)))

        self.win = w = tk.Toplevel(root)
        w.title("Calibration: draw the boxes")
        w.attributes("-topmost", True)
        self.prompt = tk.Label(w, font=("Arial", 12, "bold"), fg="#c62828", wraplength=int(sw * 0.9))
        self.prompt.pack(pady=4)
        self.photo = qol.tk_image(disp, w)
        self.canvas = tk.Canvas(w, width=disp.width, height=disp.height, cursor="crosshair")
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        self.canvas.pack()
        bar = tk.Frame(w)
        bar.pack(pady=4)
        self.ok_btn = tk.Button(bar, text="OK, next  (Enter)", command=self.accept, state="disabled", width=18)
        self.ok_btn.pack(side="left", padx=4)
        self.skip_btn = tk.Button(bar, text="Skip this one", command=self.skip, width=14)
        self.skip_btn.pack(side="left", padx=4)
        tk.Button(bar, text="Cancel  (Esc)", command=self.cancel, width=14).pack(side="left", padx=4)

        self.canvas.bind("<ButtonPress-1>", self.on_down)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_up)
        w.bind("<Return>", lambda e: self.accept())
        w.bind("<Escape>", lambda e: self.cancel())
        w.protocol("WM_DELETE_WINDOW", self.cancel)
        w.geometry("+0+0")
        self.show_step()
        w.grab_set()
        root.wait_window(w)

    def show_step(self):
        _, text, optional = self.steps[self.i]
        self.prompt.config(text=f"{self.i + 1} of {len(self.steps)}: drag a box around the {text}"
                                + ("   (optional)" if optional else ""))
        self.ok_btn.config(state="disabled")
        self.skip_btn.config(state="normal" if optional else "disabled")
        self.current = None

    def on_down(self, e):
        self.start = (e.x, e.y)
        if self.rect:
            self.canvas.delete(self.rect)
        self.rect = self.canvas.create_rectangle(e.x, e.y, e.x, e.y, outline="red", width=2)

    def on_drag(self, e):
        if self.start:
            self.canvas.coords(self.rect, *self.start, e.x, e.y)

    def on_up(self, e):
        if not self.start:
            return
        x1, x2 = sorted((self.start[0], e.x))
        y1, y2 = sorted((self.start[1], e.y))
        if x2 - x1 < 5 or y2 - y1 < 5:
            return
        s, f = self.scale, self.frame
        self.current = {"x1": max(0, int(x1 / s)), "y1": max(0, int(y1 / s)),
                        "x2": min(f.width, int(x2 / s)), "y2": min(f.height, int(y2 / s))}
        self.ok_btn.config(state="normal")

    def accept(self):
        if not self.current:
            return
        key, c, s = self.steps[self.i][0], self.current, self.scale
        self.regions[key] = c
        self.canvas.create_rectangle(c["x1"] * s, c["y1"] * s, c["x2"] * s, c["y2"] * s, outline="green", width=2)
        self.canvas.create_text(c["x1"] * s + 3, max(8, c["y1"] * s - 8), text=key, fill="green", anchor="w")
        self._advance()

    def skip(self):
        if self.steps[self.i][2]:
            self._advance()

    def _advance(self):
        if self.rect:
            self.canvas.delete(self.rect)
        self.rect = None
        self.i += 1
        if self.i >= len(self.steps):
            self.win.destroy()
        else:
            self.show_step()

    def cancel(self):
        self.cancelled = True
        self.win.destroy()


def build(regions: dict, size) -> dict:
    """The saved calibration. The Next button is a place to click, not a box to read."""
    regions = dict(regions)
    button = regions.pop("next_button", None)
    data = {"mode": "fields", "regions": regions, "screen_size": list(size),
            "created": datetime.now().isoformat(timespec="seconds")}
    if button:
        data["next_button"] = {"x": (button["x1"] + button["x2"]) // 2, "y": (button["y1"] + button["y2"]) // 2}
    return data


def run(settings: Settings) -> bool:
    capture.make_dpi_aware()
    root = tk.Tk()
    root.withdraw()
    if not _intro(root):
        root.destroy()
        return False
    root.update()
    time.sleep(3)
    frame = capture.screenshot()
    picker = RegionPicker(root, frame, STEPS)
    if picker.cancelled:
        root.destroy()
        print("Calibration cancelled. Nothing was changed.")
        return False
    data = build(picker.regions, frame.size)

    # Read the screenshot right away, so the user can see whether the boxes work.
    try:
        from . import ocr
        ocr.setup_tesseract(settings)
        b = read_bill(frame, data, settings, load_party_codes(settings))
        summary = f"Invoice:   {b.inv_no}\nParty code:   {b.code}\nAmount:   {b.net}"
        if "page_no" in data["regions"]:
            summary += f"\nPage:   {'%d of %d' % b.page if b.page else 'not read'}"
        if b.issues:
            summary += "\n\nTo check:\n• " + "\n• ".join(b.issues)
    except Exception as e:
        summary = f"Could not read the boxes: {e}"
    keep = messagebox.askyesno("Check the calibration",
                               f"This is what was read from the screen:\n\n{summary}\n\n"
                               "Are these values right?\n(Yes = save, No = throw away and try again)", parent=root)
    root.destroy()
    if keep:
        save_calibration(data)
        print("Calibration saved.")
        return True
    print("Calibration thrown away. The earlier one, if any, is still in use.")
    return False
