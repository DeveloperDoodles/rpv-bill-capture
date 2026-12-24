"""Tkinter windows: sign in, capture, check each bill, and the bills waiting to be sent."""

from __future__ import annotations

import time
import tkinter as tk
from tkinter import messagebox
from typing import Optional

from . import qol
from .bill import Bill, revalidate
from .capture import ScreenChanged
from .kaarya import KaaryaError
from .session import SaveResult, Session

GREEN, RED, ORANGE, BLUE, GREY = "#2e7d32", "#c62828", "#e65100", "#0052cc", "#555"
FIELD_ROWS = (("inv_no", "Bill No"), ("code", "Party Code"), ("net", "Amount"))


def _place_near(win: tk.Toplevel, parent: tk.Misc) -> None:
    """Open beside the parent, but always fully on the screen."""
    win.update_idletasks()
    w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    x = min(max(parent.winfo_rootx() - 60, 0), max(win.winfo_screenwidth() - w - 10, 0))
    y = min(max(parent.winfo_rooty() - 20, 0), max(win.winfo_screenheight() - h - 60, 0))
    win.geometry(f"+{x}+{y}")


class LoginDialog:
    """Sign in with the clerk's own Kaarya account. `ok` is True once signed in."""

    def __init__(self, parent: tk.Misc, session: Session, message: str = ""):
        self.s, self.ok = session, False
        self.win = w = tk.Toplevel(parent)
        w.title("Sign in to Kaarya")
        w.attributes("-topmost", True)
        w.resizable(False, False)
        tk.Label(w, text="Sign in to Kaarya", font=("Arial", 13, "bold")).pack(padx=20, pady=(14, 2))
        tk.Label(w, text="Use your own Kaarya username and password.\nThe bills you save will show your name.",
                 fg=GREY, font=("Arial", 9)).pack(padx=20)
        form = tk.Frame(w)
        form.pack(padx=20, pady=10)
        self.user = tk.StringVar(value=session.username or qol.load_ui_state().get("username", ""))
        self.pw = tk.StringVar()
        for r, (label, var, show) in enumerate((("Username", self.user, ""), ("Password", self.pw, "*"))):
            tk.Label(form, text=label + ":", font=("Arial", 11)).grid(row=r, column=0, sticky="e", padx=4, pady=4)
            e = tk.Entry(form, textvariable=var, show=show, font=("Arial", 12), width=20)
            e.grid(row=r, column=1, pady=4)
            if (r == 0 and not self.user.get()) or (r == 1 and self.user.get()):
                e.focus_set()
        self.error = tk.Label(w, text=message, fg=RED, font=("Arial", 9, "bold"), wraplength=320)
        self.error.pack(padx=20)
        row = tk.Frame(w)
        row.pack(pady=(6, 14))
        self.btn = tk.Button(row, text="Sign in", width=12, font=("Arial", 11, "bold"), bg="#4CAF50", command=self.submit)
        self.btn.pack(side="left", padx=5)
        tk.Button(row, text="Cancel", width=10, command=w.destroy).pack(side="left", padx=5)
        w.bind("<Return>", lambda e: self.submit())
        w.bind("<Escape>", lambda e: w.destroy())
        _place_near(w, parent)
        w.grab_set()
        parent.wait_window(w)

    def submit(self):
        self.btn.config(state="disabled")
        self.error.config(text="Signing in…", fg=BLUE)
        self.win.update_idletasks()
        try:
            self.s.kaarya.sign_in(self.user.get(), self.pw.get())
        except KaaryaError as e:
            self.pw.set("")
            self.error.config(text=str(e), fg=RED)
            self.btn.config(state="normal")
            return
        self.s.username = self.s.kaarya.username
        qol.save_ui_state({"username": self.s.username})  # the name only, never the password
        self.ok = True
        self.win.destroy()


class CheckDialog:
    """
    Shows what was read next to a picture of it. The clerk checks EVERY bill here, corrects it if
    needed, and saves. The window stays open until the bill is saved or skipped, so a refused bill
    can be corrected on the spot.
    """

    def __init__(self, parent: tk.Misc, bill: Bill, session: Session, on_save, title: str = "Check this bill",
                 urgent: bool = False):
        self.bill, self.s, self.on_save_cb = bill, session, on_save
        self.result: Optional[SaveResult] = None  # stays None when skipped
        self.win = w = tk.Toplevel(parent)
        w.title(title)
        w.attributes("-topmost", True)
        w.resizable(False, False)

        doubtful = bool(bill.issues)
        tk.Label(w, text="CHECK the fields marked red" if doubtful else "Read clearly. Check it and press Enter",
                 font=("Arial", 13, "bold"), fg=RED if doubtful else GREEN).pack(pady=(10, 4), padx=12)

        form = tk.Frame(w)
        form.pack(padx=12, pady=4)
        self.vars, self._photos, entries = {}, [], []
        values = {"inv_no": session.bill_no(bill.inv_no), "code": bill.code, "net": bill.net}
        for r, (key, label) in enumerate(FIELD_ROWS):
            problem = key in bill.problem_fields
            tk.Label(form, text=label, font=("Arial", 12, "bold")).grid(row=r * 2, column=0, sticky="e", padx=6)
            var = tk.StringVar(value=values[key])
            entry = tk.Entry(form, textvariable=var, font=("Consolas", 17, "bold"), width=15,
                             bg="#ffd6d6" if problem else "white")
            entry.grid(row=r * 2, column=1, pady=(8, 0), sticky="w")
            tk.Label(form, text="check" if problem else "", fg=RED, font=("Arial", 10, "bold"), width=6).grid(
                row=r * 2, column=2, sticky="w")
            img = bill.images.get(key)
            if img is not None:
                photo = qol.tk_image(self._fit(img), w)
                self._photos.append(photo)
                tk.Label(form, image=photo, relief="solid", bd=1).grid(row=r * 2 + 1, column=1, columnspan=2,
                                                                       sticky="w", pady=(2, 4))
            self.vars[key] = var
            entries.append((problem, entry))
        if bill.name:
            tk.Label(w, text=bill.name, fg=GREY, font=("Arial", 10)).pack()

        self.urgent = tk.BooleanVar(value=urgent)
        tk.Checkbutton(w, text="URGENT (first in line at Rack 1)", variable=self.urgent, fg=RED,
                       font=("Arial", 10, "bold")).pack()
        self.msg = tk.Label(w, text="\n".join("• " + i for i in bill.issues), justify="left", fg=RED,
                            font=("Arial", 10), wraplength=460)
        self.msg.pack(padx=12, pady=4)

        btns = tk.Frame(w)
        btns.pack(pady=(2, 12))
        self.save_btn = tk.Button(btns, text="Save  (Enter)", width=16, font=("Arial", 12, "bold"), bg="#4CAF50",
                                  command=self.on_save)
        self.save_btn.pack(side="left", padx=6)
        tk.Button(btns, text="Don't save  (Esc)", width=16, command=w.destroy).pack(side="left", padx=6)
        w.bind("<Return>", lambda e: self.on_save())
        w.bind("<Escape>", lambda e: w.destroy())

        # The cursor starts in the first field that needs checking; otherwise Enter saves straight away.
        first = next((e for p, e in entries if p), entries[0][1])
        first.focus_set()
        first.select_range(0, "end")
        _place_near(w, parent)
        w.lift()
        w.focus_force()
        first.focus_set()
        w.grab_set()
        parent.wait_window(w)

    @staticmethod
    def _fit(img, max_w: int = 440, max_h: int = 60):
        """Enlarge small crops (RPV is zoomed out) so that the clerk can compare them easily."""
        scale = min(3.0, max_w / max(img.width, 1), max_h / max(img.height, 1))
        return img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))))

    def on_save(self):
        typed = {k: v.get() for k, v in self.vars.items()}
        clean, blocking = revalidate(typed, self.s.settings, self.s.party_codes)
        if blocking:
            self.msg.config(text="Can't save yet: " + "; ".join(blocking), fg=RED)
            return
        b = self.bill
        if any(clean[k] != getattr(b, k) for k in ("code", "net", "inv_no")):
            b.user_modified = True
        for k in ("code", "net", "inv_no"):
            setattr(b, k, clean[k])
        self.save_btn.config(state="disabled")
        self.msg.config(text="Saving…", fg=BLUE)
        self.win.update_idletasks()
        res = self.on_save_cb(b, self.urgent.get())
        if res.status == "signin":
            if LoginDialog(self.win, self.s, res.message).ok:
                self.win.grab_set()
                res = self.on_save_cb(b, self.urgent.get())
        if res.done:
            self.result = res
            self.win.destroy()
            return
        qol.beep("error", self.s.settings.sounds, self.win)
        self.win.grab_set()
        self.msg.config(text=res.message, fg=RED)
        self.save_btn.config(state="normal")


class WaitingDialog:
    """The bills kept on this PC because Kaarya couldn't be reached, and why."""

    def __init__(self, parent: tk.Misc, session: Session):
        self.s = session
        self.win = w = tk.Toplevel(parent)
        w.title("Bills waiting to be sent")
        w.attributes("-topmost", True)
        tk.Label(w, text="These bills are only on this PC until they are sent to Kaarya.",
                 font=("Arial", 10, "bold")).pack(padx=12, pady=(12, 4))
        self.box = tk.Listbox(w, width=88, height=10, font=("Consolas", 9))
        self.box.pack(padx=12)
        self.info = tk.Label(w, text="", fg=BLUE, font=("Arial", 9), wraplength=600, justify="left")
        self.info.pack(padx=12, pady=4)
        row = tk.Frame(w)
        row.pack(pady=(2, 12))
        tk.Button(row, text="Send now", width=14, font=("Arial", 10, "bold"), bg="#4CAF50", command=self.send).pack(side="left", padx=5)
        tk.Button(row, text="Remove selected", width=16, command=self.remove).pack(side="left", padx=5)
        tk.Button(row, text="Close", width=10, command=w.destroy).pack(side="left", padx=5)
        self.refresh()
        _place_near(w, parent)
        w.grab_set()
        parent.wait_window(w)

    def refresh(self):
        self.items = self.s.queue.load()
        self.box.delete(0, "end")
        for it in self.items:
            b = it["bill"]
            self.box.insert("end", f"{self.s.bill_no(b['inv_no']):8s} {b['code']:8s} {b['net']:>11s}  {it.get('username', ''):12s} {it.get('reason', '')}")

    def send(self):
        self.info.config(text="Sending…")
        self.win.update_idletasks()
        sent, left, msgs = self.s.send_waiting()
        self.info.config(text=f"Sent {sent}, still waiting {left}.\n" + "\n".join(msgs[:8]))
        self.refresh()

    def remove(self):
        sel = self.box.curselection()
        if not sel:
            self.info.config(text="Click a bill in the list first.")
            return
        it = self.items[sel[0]]
        number = self.s.bill_no(it["bill"]["inv_no"])
        if messagebox.askyesno("Remove this bill?", f"Bill {number} will NOT be sent to Kaarya.\n\nRemove it from this PC?",
                               default="no", icon="warning", parent=self.win):
            self.s.discard_waiting(it["id"])
            self.refresh()


class CaptureWindow:
    RECENT_MAX = 12

    def __init__(self, session: Session, clicker=None):
        from . import __version__
        self.s = session
        self.busy = False
        self.recent: list = []  # (text, colour)
        self.click = clicker or qol.click_at
        self.root = root = tk.Tk()
        root.title(f"RPV Bill Capture {__version__}")
        root.attributes("-topmost", True)
        root.resizable(False, False)

        self.mode = tk.Label(root, font=("Arial", 9, "bold"), wraplength=360)
        self.mode.pack(pady=(10, 0), padx=10)
        self.btn = tk.Button(root, text="CAPTURE BILL", font=("Arial", 16, "bold"), bg="#4CAF50", height=2,
                             command=self.on_capture)
        self.btn.pack(fill="x", padx=16, pady=(8, 4))

        self.hotkey = qol.GlobalHotkey(session.settings.capture_hotkey)
        key = session.settings.capture_hotkey
        hint = f"Click Next in RPV, then press {key} (or click Capture)." if self.hotkey.ok else \
            "Click Next in RPV, then click Capture."
        if self.hotkey.error and key:
            hint += f"\n(Shortcut key off: {self.hotkey.error})"
        tk.Label(root, text=hint, fg=GREY, font=("Arial", 9), justify="center").pack()

        # Clicking RPV's Next button for the clerk: only when it was marked during calibration.
        self.next_at = (session.calibration or {}).get("next_button")
        self.auto_next = tk.BooleanVar(value=bool(self.next_at and qol.load_ui_state().get("auto_next")))
        if self.next_at:
            tk.Checkbutton(root, text="Click Next in RPV for me after each bill", variable=self.auto_next,
                           font=("Arial", 9), command=lambda: qol.save_ui_state({"auto_next": self.auto_next.get()})).pack()

        self.status = tk.Label(root, text="Ready.", font=("Arial", 10, "bold"), fg=BLUE, justify="center", wraplength=360)
        self.status.pack(pady=(8, 4), padx=10)
        self.counts = tk.Label(root, text="", font=("Arial", 9), fg=GREY)
        self.counts.pack()
        self.recent_box = tk.Listbox(root, height=6, font=("Consolas", 9), activestyle="none", highlightthickness=0)
        self.recent_box.pack(fill="x", padx=16, pady=(6, 0))

        row = tk.Frame(root)
        row.pack(pady=(8, 2))
        self.correct_btn = tk.Button(row, text="Correct last bill", command=self.on_correct, state="disabled")
        self.correct_btn.pack(side="left", padx=3)
        self.wait_btn = tk.Button(row, text="Waiting bills", command=self.on_waiting)
        self.wait_btn.pack(side="left", padx=3)
        row2 = tk.Frame(root)
        row2.pack(pady=(2, 6))
        self.sign_btn = tk.Button(row2, text="Sign in", command=self.on_sign)
        self.sign_btn.pack(side="left", padx=3)
        tk.Button(row2, text="Open Kaarya", command=lambda: qol.open_web(session.settings.kaarya_url),
                  state="normal" if session.settings.kaarya_url else "disabled").pack(side="left", padx=3)
        tk.Button(row2, text="Open logs", command=lambda: qol.open_folder(session.audit.folder)).pack(side="left", padx=3)
        self.update_note = tk.Label(root, text="", fg=ORANGE, font=("Arial", 8, "bold"), wraplength=360)
        self.update_note.pack(pady=(0, 6))

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._restore_position()
        self.refresh()
        self.updates = qol.UpdateChecker(session.settings.check_for_updates)

    # ── helpers ──────────────────────────────────────────────────────────

    def set_status(self, text: str, color: str = BLUE):
        self.status.config(text=text, fg=color)
        self.root.update_idletasks()

    def beep(self, kind: str):
        qol.beep(kind, self.s.settings.sounds, self.root)

    def refresh(self):
        if self.s.practice:
            text, color = "PRACTICE: nothing is sent to Kaarya", ORANGE
        elif self.s.online:
            text, color = f"Signed in to Kaarya as {self.s.kaarya.user_name}", GREEN
        else:
            text, color = "NOT SIGNED IN to Kaarya", RED
        self.mode.config(text=text, fg=color)
        self.sign_btn.config(text="Sign out" if self.s.online else "Sign in",
                             state="disabled" if self.s.practice else "normal")
        st, waiting = self.s.stats, len(self.s.queue)
        self.counts.config(text=f"Saved {st.saved} · Not saved {st.skipped} · Waiting to be sent {waiting}",
                           fg=RED if waiting else GREY)
        self.wait_btn.config(text=f"Waiting bills ({waiting})" if waiting else "Waiting bills",
                             state="normal" if waiting else "disabled")
        self.correct_btn.config(state="normal" if self.s.last_saved else "disabled")

    def add_recent(self, text: str, color: str):
        self.recent.insert(0, (f"{time.strftime('%H:%M')}  {text}", color))
        del self.recent[self.RECENT_MAX:]
        self.recent_box.delete(0, "end")
        for i, (line, col) in enumerate(self.recent):
            self.recent_box.insert("end", line)
            self.recent_box.itemconfig(i, fg=col)

    def _restore_position(self):
        st = qol.load_ui_state()
        try:
            x, y = int(st["x"]), int(st["y"])
            if qol.position_on_screen(x, y, self.root.winfo_screenwidth(), self.root.winfo_screenheight()):
                self.root.geometry(f"+{x}+{y}")
        except (KeyError, ValueError, TypeError):
            pass

    # ── capturing ────────────────────────────────────────────────────────

    def on_capture(self):
        if self.busy:
            return
        self.busy = True
        self.btn.config(state="disabled")
        try:
            step = self._capture_one(advance=False)
            while step and self.auto_next.get() and self.next_at:
                step = self._capture_one(advance=True)
        finally:
            self.busy = False
            self.btn.config(state="normal")
            self.refresh()

    def _read(self, advance: bool) -> Optional[Bill]:
        """Hide this window, optionally click RPV's Next, take the picture and read it."""
        from . import capture
        self.root.withdraw()
        self.root.update()
        time.sleep(0.25)  # let the window disappear
        try:
            if advance:
                self.click(self.next_at["x"], self.next_at["y"])
                time.sleep(max(0.2, float(self.s.settings.next_click_delay)))
            frame = capture.screenshot()
        finally:
            self.root.deiconify()
            self.root.attributes("-topmost", True)
        self.set_status("Reading…")
        return self.s.read_screen(frame)

    def _capture_one(self, advance: bool) -> bool:
        """One bill, from picture to Kaarya. Returns True if auto-Next may go on."""
        try:
            bill = self._read(advance)
            # Page 1 of 2: with auto-Next on, turn pages until the one with the amount.
            pages = 0
            while bill.more_pages and self.auto_next.get() and self.next_at and pages < 40:
                pages += 1
                before = (bill.inv_no, bill.page)
                bill = self._read(advance=True)
                if (bill.inv_no, bill.page) == before:
                    break
        except ScreenChanged as e:
            self.beep("error")
            self.set_status("The screen changed. Calibrate again.", RED)
            messagebox.showerror("Calibrate again", str(e), parent=self.root)
            return False
        except Exception as e:
            self.beep("error")
            self.set_status(f"Could not read the screen: {e}", RED)
            return False

        number = self.s.bill_no(bill.inv_no) or "?"
        if advance and number in self.s.taken and not bill.issues:
            self.beep("check")
            self.set_status(f"Stopped: RPV still shows bill {number}.\nThat was the last bill, or Next didn't work.", ORANGE)
            return False
        self.beep("check" if bill.issues else "ok")
        dlg = CheckDialog(self.root, bill, self.s, self.s.save)
        if dlg.result is None:
            self.s.skip(bill)
            self.set_status(f"Not saved: bill {number}.", GREY)
            self.add_recent(f"{number:8s} not saved", GREY)
            return False  # the clerk stopped here: auto-Next doesn't run on by itself
        res, number = dlg.result, self.s.bill_no(bill.inv_no)
        color = {"saved": GREEN, "practice": ORANGE, "queued": RED}[res.status]
        where = {"saved": f"SI {res.serial}", "practice": "practice", "queued": "WAITING"}[res.status]
        self.beep("error" if res.status == "queued" else "ok")
        self.set_status(f"{res.message}\n{number}  |  {bill.code}  |  {bill.net}", color)
        self.add_recent(f"{number:8s} {bill.code:7s} {bill.net:>11s}  {where}", color)
        self.refresh()
        return True

    # ── buttons ──────────────────────────────────────────────────────────

    def on_correct(self):
        old = self.s.last_saved
        if not old or self.busy:
            return
        bill = Bill(code=str(old["party_code"]), net=f"{float(old['amount']):.2f}",
                    inv_no=revalidate({"inv_no": str(old["bill_no"])}, self.s.settings, None)[0]["inv_no"])
        dlg = CheckDialog(self.root, bill, self.s, lambda b, urgent: self.s.correct_last(b.values(), urgent),
                          title="Correct the last bill", urgent=bool(old.get("urgent")))
        if dlg.result:
            self.set_status(dlg.result.message, GREEN)
            self.add_recent(f"{self.s.bill_no(bill.inv_no):8s} {bill.code:7s} {bill.net:>11s}  corrected", BLUE)
        self.refresh()

    def on_waiting(self):
        WaitingDialog(self.root, self.s)
        self.refresh()

    def on_sign(self, message: str = ""):
        if self.s.online:
            self.s.kaarya.sign_out()
        elif self.s.kaarya and LoginDialog(self.root, self.s, message).ok:
            self.set_status(f"Signed in as {self.s.kaarya.user_name}.", GREEN)
            self._send_waiting()
        self.refresh()

    def on_close(self):
        waiting = len(self.s.queue)
        if waiting and not messagebox.askyesno(
                "Bills not sent", f"{waiting} bill(s) are not in Kaarya yet. They are kept on this PC and sent "
                "the next time you sign in here.\n\nClose anyway?", parent=self.root):
            return
        qol.save_ui_state({"x": self.root.winfo_x(), "y": self.root.winfo_y()})
        self.hotkey.stop()
        self.root.destroy()

    # ── timers ───────────────────────────────────────────────────────────

    def _free(self) -> bool:
        return not self.busy and not self.root.grab_current()

    def _poll_hotkey(self):
        if self.hotkey.pressed() and self._free():
            self.on_capture()
        self.root.after(100, self._poll_hotkey)

    def _send_waiting(self):
        if self.s.online and len(self.s.queue):
            sent, left, _ = self.s.send_waiting()
            if sent:
                self.add_recent(f"sent {sent} waiting bill(s)", GREEN)
            if left:
                self.set_status(f"{left} bill(s) still waiting. Open 'Waiting bills' to see why.", ORANGE)
        self.refresh()

    def _background(self):
        if self._free() and not self.s.practice:
            self._send_waiting()
        self.root.after(int(self.s.settings.auto_upload_minutes * 60_000), self._background)

    def _poll_update(self):
        if not self.updates.done:
            self.root.after(1000, self._poll_update)
        elif self.updates.result:
            self.update_note.config(text=f"Version {self.updates.result} is available: close this window and run update.bat")

    def run(self):
        if self.hotkey.ok:
            self.root.after(100, self._poll_hotkey)
        if self.s.settings.auto_upload_minutes and self.s.settings.auto_upload_minutes > 0:
            self.root.after(int(self.s.settings.auto_upload_minutes * 60_000), self._background)
        if not self.s.practice and not self.s.online:
            self.root.after(300, self.on_sign)
        self.root.after(1500, self._poll_update)
        self.root.mainloop()
        st = self.s.stats
        print(f"\nFinished: {st.captured} captured, {st.saved} saved, {st.skipped} not saved, "
              f"{len(self.s.queue)} waiting to be sent.")
