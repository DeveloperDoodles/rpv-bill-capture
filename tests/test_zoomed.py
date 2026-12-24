"""Reading a zoomed-out bill: boxes drawn by hand contain ruled lines and bits of other lines."""

import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw

from rpv_app import ocr
from rpv_app.bill import Bill, _subtract_credit, check_known_code, read_bill
from rpv_app.calibrate import build
from rpv_app.config import Settings
from rpv_app.parse import parse_code, parse_page, parse_party_name


class TestIsolateLine(unittest.TestCase):
    def _box(self):
        """A 'word' in the middle, a ruled line above it, and cut-off text at the bottom."""
        im = Image.new("L", (120, 30), 255)
        d = ImageDraw.Draw(im)
        d.line((0, 4, 119, 4), fill=0)
        for x in range(20, 70, 10):
            d.rectangle((x, 9, x + 5, 19), fill=0)
        for x in range(20, 100, 10):
            d.rectangle((x, 26, x + 5, 29), fill=0)
        return im

    def test_only_the_whole_line_is_kept(self):
        out, left, right, _ = ocr.isolate_line(self._box())
        self.assertEqual((left, right), (False, False))
        dark = out.point(lambda p: 255 if p < 128 else 0).getbbox()
        self.assertEqual((dark[2] - dark[0], dark[3] - dark[1]), (46, 11))

    def test_empty_box_is_returned_unchanged(self):
        self.assertEqual(ocr.isolate_line(Image.new("L", (50, 20), 255))[0].size, (50, 20))

    def test_a_digit_cut_by_the_edge_is_noticed(self):
        self.assertEqual(ocr.isolate_line(self._box().crop((23, 0, 120, 30)))[1:3], (True, False))
        self.assertEqual(ocr.isolate_line(self._box().crop((0, 0, 62, 30)))[1:3], (False, True))


class TestSmallParsers(unittest.TestCase):
    def test_page(self):
        self.assertEqual(parse_page("PageNo: 1 / 2."), (1, 2))
        self.assertIsNone(parse_page("PageNo: 3 / 2"))
        self.assertIsNone(parse_page("Pa eNo: 1 2."))

    def test_party(self):
        self.assertEqual(parse_party_name("SOME PHARMA(AP37)"), "SOME PHARMA")
        self.assertEqual(parse_code("SOME MEDICAL (HYD) STORES(RGS) - Dah").value, "RGS")
        self.assertEqual(parse_code("SOME PHARMA(AP37").value, "AP37")

    def test_code_checked_against_kaarya(self):
        known = {"AP01": "", "APD": ""}
        b = Bill(code="APO1")
        check_known_code(b, known)
        self.assertEqual((b.code, b.problem_fields), ("AP01", {"code"}))  # corrected, but the clerk is told
        b = Bill(code="NEW1")
        check_known_code(b, known)
        self.assertEqual((b.code, b.problem_fields), ("NEW1", {"code"}))
        b = Bill(code="APD")
        check_known_code(b, known)
        self.assertEqual(b.issues, [])


class TestCreditNote(unittest.TestCase):
    def test_subtracted_from_bill_amount(self):
        b = Bill(net="1000.00")
        _subtract_credit(b, "250.50", Settings())
        self.assertEqual((b.net, b.issues), ("749.50", []))
        b = Bill(net="1000.00")
        _subtract_credit(b, "0.00", Settings())
        self.assertEqual((b.net, b.issues), ("1000.00", []))
        _subtract_credit(b, "2x", Settings())
        self.assertEqual((b.net, b.problem_fields), ("1000.00", {"net"}))


class TestCalibrationFile(unittest.TestCase):
    def test_next_button_is_a_point_not_a_box(self):
        box = {"x1": 10, "y1": 20, "x2": 30, "y2": 40}
        d = build({"code": box, "next_button": box}, (1366, 768))
        self.assertEqual((d["next_button"], list(d["regions"]), d["screen_size"]), ({"x": 20, "y": 30}, ["code"], [1366, 768]))


class TestRealBillsZoomedOut(unittest.TestCase):
    """Real bills drawn at the size of a zoomed-out RPV (private, git-ignored files)."""

    FOLDER = os.path.join(os.path.dirname(__file__), "data", "zoomed")

    def test_all_read(self):
        index = os.path.join(self.FOLDER, "expected.json")
        if not os.path.exists(index):
            self.skipTest("no zoomed pages")
        st = Settings()
        try:
            ocr.setup_tesseract(st)
        except ocr.TesseractMissing:
            self.skipTest("Tesseract not installed")
        with open(index) as f:
            pages = json.load(f)
        clear = 0

        def read(p):
            im = Image.open(os.path.join(self.FOLDER, p["file"])).convert("RGB")
            return read_bill(im, {"mode": "fields", "regions": p["regions"], "screen_size": list(im.size)}, st)

        with ThreadPoolExecutor(4) as pool:
            bills = list(pool.map(read, pages))
        for p, b in zip(pages, bills):
            if p["net"]:
                self.assertEqual((b.inv_no, b.net), (p["inv_no"], p["net"]), p["file"])
                self.assertEqual(b.code.replace("O", "0"), p["code"].replace("O", "0"), p["file"])
                clear += not b.issues
            else:  # not the last page
                self.assertTrue(b.more_pages and not b.net and "LAST page" in b.issues[0], p["file"])
        self.assertGreaterEqual(clear, 0.8 * sum(1 for p in pages if p["net"]))


if __name__ == "__main__":
    unittest.main()
