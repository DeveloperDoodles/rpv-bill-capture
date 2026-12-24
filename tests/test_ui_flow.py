"""
The whole program with its real windows: sign in, capture, check, save, and auto-Next until the last bill.
The bills are drawn here (made-up names), and a small stand-in answers for Kaarya.
"""

import os
import tempfile
import tkinter as tk
import unittest

from PIL import Image, ImageDraw, ImageFont

from rpv_app import calibrate, capture, ocr, qol, ui
from rpv_app.config import Settings
from rpv_app.kaarya import KaaryaClient
from rpv_app.session import Session
from rpv_app.store import AuditLog, PendingQueue
from tests.fake_kaarya import FakeKaarya

BILLS = [("L90001", "SOME PHARMA(AP37)", "13546.00", "1 / 1"), ("L90002", "OTHER MEDICALS(AP38)", "145.52", "1 / 2"),
         ("L90002", "OTHER MEDICALS(AP38)", "28153.00", "2 / 2"), ("L90003", "THIRD STORES(RGS)", "9563.00", "1 / 1")]
BOXES = {"code": (30, 92, 560, 124), "inv_no": (1050, 92, 1220, 124), "net": (980, 600, 1270, 640),
         "page_no": (950, 170, 1220, 204), "next_button": (240, 10, 300, 34)}


def draw(bill):
    inv, party, amount, page = bill
    im = Image.new("RGB", (1300, 700), "white")
    d = ImageDraw.Draw(im)
    f = ImageFont.load_default(20)
    for y in (84, 210, 590):
        d.line((20, y, 1280, y), fill="black", width=2)
    d.text((40, 108), party, fill="black", font=f, anchor="lm")
    d.text((960, 108), "InvNo :", fill="black", font=f, anchor="lm")
    d.text((1060, 108), inv, fill="black", font=f, anchor="lm")
    d.text((960, 187), f"PageNo: {page}", fill="black", font=f, anchor="lm")
    d.text((1255, 620), amount, fill="black", font=f, anchor="rm")
    return im


class TestWholeProgram(unittest.TestCase):
    def setUp(self):
        try:
            tk.Tk().destroy()
        except tk.TclError:
            self.skipTest("no screen")
        self.st = Settings()
        try:
            ocr.setup_tesseract(self.st)
        except ocr.TesseractMissing:
            self.skipTest("Tesseract not installed")

    def test_sign_in_capture_check_save_and_next(self):
        kaarya, page, state, seen = FakeKaarya(), [0], {}, []
        self.addCleanup(kaarya.stop)
        saved = (qol.load_ui_state, qol.save_ui_state, capture.screenshot, ui.LoginDialog.__init__, ui.CheckDialog.__init__)

        def restore():
            (qol.load_ui_state, qol.save_ui_state, capture.screenshot, ui.LoginDialog.__init__, ui.CheckDialog.__init__) = saved
        self.addCleanup(restore)
        qol.load_ui_state = lambda path=None: dict(state)
        qol.save_ui_state = lambda d, path=None: state.update(d)
        capture.screenshot = lambda: draw(BILLS[page[0]])

        def when_open(parent, dialog, attribute, act):
            def check(tries=0):
                try:
                    ready = hasattr(dialog, attribute) and dialog.win.grab_current()
                    if tries > 400:  # about 16 seconds: never block a test run
                        seen.append(f"{type(dialog).__name__} did not open properly")
                        dialog.win.destroy()
                        return
                except tk.TclError:
                    return
                act() if ready else parent.after(40, check, tries + 1)
            parent.after(40, check)

        def login(self_, parent, session, message=""):
            def act():
                self_.user.set("asha")
                self_.pw.set("secret")
                self_.submit()
            when_open(parent, self_, "btn", act)
            saved[3](self_, parent, session, message)

        def check(self_, parent, bill, session, on_save, **kw):
            def act():
                seen.append((self_.vars["inv_no"].get(), self_.vars["code"].get(), self_.vars["net"].get()))
                self_.on_save()
                if self_.result is None:  # not saved: don't wait for a person
                    seen.append(self_.msg.cget("text"))
                    self_.win.destroy()
            when_open(parent, self_, "save_btn", act)
            saved[4](self_, parent, bill, session, on_save, **kw)

        ui.LoginDialog.__init__, ui.CheckDialog.__init__ = login, check
        boxes = {k: dict(zip(("x1", "y1", "x2", "y2"), v)) for k, v in BOXES.items()}
        cal = calibrate.build(boxes, (1300, 700))
        self.st.sounds, self.st.check_for_updates, self.st.next_click_delay, self.st.capture_hotkey = False, False, 0.2, ""
        d = tempfile.mkdtemp()
        s = Session(self.st, cal, kaarya=KaaryaClient(kaarya.url), audit=AuditLog(d), queue=PendingQueue(os.path.join(d, "q")))
        clicks = []

        def click(x, y):
            clicks.append((x, y))
            page[0] = min(page[0] + 1, len(BILLS) - 1)

        w = ui.CaptureWindow(s, clicker=click)
        result = {}

        def go():
            try:
                w.on_sign()
                w.auto_next.set(True)
                w.on_capture()
                result["status"] = w.status.cget("text")
            finally:
                w.root.after(50, w.on_close)

        w.root.report_callback_exception = lambda *e: (result.setdefault("error", e[1]), w.root.destroy())
        w.root.after(100, go)
        w.root.after(60000, w.root.destroy)
        w.root.mainloop()

        self.assertNotIn("error", result, repr(result.get("error")))
        want = [("90001", "AP37", "13546.00"), ("90002", "AP38", "28153.00"), ("90003", "RGS", "9563.00")]
        self.assertEqual(seen, want)
        self.assertEqual([(b["bill_no"], b["party_code"], f"{b['amount']:.2f}") for b in kaarya.bills], want)
        self.assertEqual(clicks[0], (270, 22))
        self.assertIn("last bill", result["status"])


if __name__ == "__main__":
    unittest.main()
