"""
RPV Bill Capture: reads bills off the RPV screen and saves them in Kaarya's Sales Entries.

    python -m rpv_app                  open the capture window
    python -m rpv_app --practice       the same, but nothing is sent to Kaarya
    python -m rpv_app --calibrate      mark where the details are on the RPV screen
    python -m rpv_app --test           read the current RPV screen once and print the result
    python -m rpv_app --setup          set Kaarya's address
    python -m rpv_app --doctor         check everything and say what's wrong
    python -m rpv_app --accuracy DIR   measure reading accuracy on saved crops (see accuracy.py)
    python -m rpv_app --pdf-check FILE print the exact bill values in an RPV PDF (for test data)
"""

from __future__ import annotations

import argparse
import sys
import time

from . import __version__


def _fail(msg: str, popup: bool = False) -> int:
    print(f"\nERROR: {msg}\n")
    if popup:  # the capture window may be started without a visible console
        try:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("RPV Bill Capture", msg)
            root.destroy()
        except Exception:
            pass
    return 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="rpv_app", description="RPV bills → Kaarya Sales Entries")
    p.add_argument("--practice", "--dry-run", action="store_true", help="capture without sending anything to Kaarya")
    p.add_argument("--calibrate", action="store_true", help="mark where the details are on the RPV screen")
    p.add_argument("--test", action="store_true", help="read the current screen once and print it")
    p.add_argument("--setup", action="store_true", help="set Kaarya's address")
    p.add_argument("--doctor", action="store_true", help="check everything and print what's wrong")
    p.add_argument("--accuracy", metavar="DIR", help="measure OCR accuracy on saved crops")
    p.add_argument("--pdf-check", nargs="+", metavar="FILE", help="show what an RPV PDF contains")
    p.add_argument("--version", action="version", version=f"RPV Bill Capture {__version__}")
    args = p.parse_args(argv)

    if args.setup:
        return first_setup()
    if args.doctor:
        from .doctor import run as run_doctor
        return run_doctor()

    popup = not any((args.calibrate, args.test, args.accuracy, args.pdf_check))
    from .config import load_calibration, load_party_codes, load_settings
    try:
        settings = load_settings()
    except Exception as e:
        return _fail(f"settings.json has a problem: {e}", popup)

    if args.accuracy:
        from . import accuracy
        return accuracy.run(args.accuracy, settings)
    if args.pdf_check:
        return _pdf_check(settings, args.pdf_check)

    from . import ocr
    try:
        ocr.setup_tesseract(settings)
    except ocr.TesseractMissing as e:
        return _fail(str(e), popup)

    if args.calibrate:
        from . import calibrate
        return 0 if calibrate.run(settings) else 1

    calibration = load_calibration()
    if not calibration or calibration.get("mode") != "fields" or "page_no" not in calibration.get("regions", {}):
        return _fail("This PC hasn't been calibrated yet.\nRun Calibrate first (run.bat, option 2).", popup)
    party_codes = load_party_codes(settings)
    if args.test:
        return _test_screen(settings, calibration, party_codes)

    if not args.practice and not settings.kaarya_url:
        return _fail("Kaarya's address isn't set.\nRun Setup first (run.bat, option 5).", popup)

    from . import qol
    from .kaarya import KaaryaClient
    from .session import Session
    from .ui import CaptureWindow
    lock = qol.SingleInstance()
    if not lock.ok:
        return _fail("RPV Bill Capture is already open on this PC.\nLook for its window (it may be behind RPV).", popup)
    try:
        qol.cleanup_logs(settings.keep_logs_days)
        client = None if args.practice else KaaryaClient(settings.kaarya_url, settings.kaarya_ca_file)
        CaptureWindow(Session(settings, calibration, kaarya=client, practice=args.practice, party_codes=party_codes)).run()
    finally:
        lock.release()
    return 0


def first_setup() -> int:
    """Ask for Kaarya's address and try it."""
    from .config import load_settings, update_settings
    from .kaarya import KaaryaClient, KaaryaError, normalise_url
    print("\n=== RPV Bill Capture: Kaarya's address ===\n")
    try:
        current = load_settings().kaarya_url
    except Exception:
        current = ""
    print("Open Kaarya in Chrome on this PC and copy its address, e.g. https://192.168.1.100")
    while True:
        answer = input(f"  Address [Enter = {current}]: " if current else "  Address: ").strip() or current
        try:
            url = normalise_url(answer)
        except ValueError as e:
            print(f"  {e}\n")
            continue
        if url:
            break
    update_settings({"kaarya_url": url})
    print(f"\nSaved: {url}")
    try:
        KaaryaClient(url)._call("GET", "/api/health")
        print("[OK] Kaarya answers.")
    except KaaryaError as e:
        print(f"[WARNING] {e}")
        print("          You can carry on: the address is saved.")
    return 0


def _pdf_check(settings, paths) -> int:
    from .config import load_party_codes
    from .pdf_import import read_pdf
    codes, bad = load_party_codes(settings), 0
    for path in paths:
        print(f"\n{path}\n  {'Invoice':8s} {'Code':6s} {'Date':12s} {'Net':>11s}  Pages   Party")
        for pb in read_pdf(path, settings, codes):
            b = pb.bill
            print(f"{'OK ' if pb.ok else 'BAD'} {b.inv_no:8s} {b.code:6s} {b.date:12s} {b.net:>11s}  "
                  f"{','.join(map(str, pb.pages)):6s}  {b.name}")
            for prob in pb.problems:
                print(f"      PROBLEM: {prob}")
            bad += not pb.ok
    print(f"\n{bad} bill(s) with problems." if bad else "\nAll bills passed every check.")
    return 1 if bad else 0


def _test_screen(settings, calibration, party_codes) -> int:
    from . import capture
    from .bill import read_bill
    from .kaarya import kaarya_bill_no
    from .store import AuditLog
    print("Reading the screen in 3 seconds. Bring RPV to the front…")
    time.sleep(3)
    frame = capture.screenshot()
    started = time.time()
    try:
        bill = read_bill(frame, calibration, settings, party_codes)
    except capture.ScreenChanged as e:
        return _fail(str(e))
    print("-" * 50)
    print(f"  Bill No      {kaarya_bill_no(bill.inv_no, settings.invoice_prefix, settings.send_invoice_prefix)}")
    print(f"  Party Code   {bill.code}   {bill.name}")
    print(f"  Amount       {bill.net}")
    if bill.page:
        print(f"  Page         {bill.page[0]} of {bill.page[1]}")
    print("-" * 50)
    print("To check:\n  • " + "\n  • ".join(bill.issues) if bill.issues else "Read clearly.")
    print(f"Reading took {time.time() - started:.1f} seconds.")
    paths = AuditLog().save_images(bill.images)
    print("Pictures of the boxes: " + ", ".join(paths.values()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
