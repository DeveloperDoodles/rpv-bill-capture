"""
Read one bill from a screenshot: OCR the calibrated regions, parse and validate.

The clerk calibrates one box per detail on the printed bill:
  - code:    the party line, "PARTY NAME(AP37)"
  - net:     the NETAmount number
  - inv_no:  the invoice number
  - credit:  only when NETAmount is cut off by the paper and `net` is around Bill Amount: the SRCNAmt
             number, which is subtracted (NETAmount = Bill Amount - SRCNAmt)
  - page_no: "PageNo: 1 / 2". Needed: on page 1 of 2, an item's price sits where the total would be

`read_header_image` reads the older "Code: / Name: / Net : / InvNo :" block; it is kept for the
accuracy check on saved crops.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Optional

from PIL import Image

from . import capture, ocr
from .config import Settings
from .parse import (FieldResult, closest_code, parse_code, parse_invoice, parse_net, parse_page, parse_party_name,
                    split_header_text)

FIELDS = ("code", "net", "inv_no")


@dataclass
class Bill:
    code: str = ""
    net: str = ""
    inv_no: str = ""
    name: str = ""
    date: str = ""
    confidence: dict = field(default_factory=dict)   # field → 0–100
    issues: list = field(default_factory=list)       # reasons to review
    notes: list = field(default_factory=list)        # auto-corrections made
    raw: dict = field(default_factory=dict)          # field → raw OCR text
    images: dict = field(default_factory=dict)       # crop name → PIL image (not logged)
    user_modified: bool = False
    agreed: set = field(default_factory=set)         # fields confirmed by a second, independent reading
    problem_fields: set = field(default_factory=set) # fields the clerk should look at
    page: Optional[tuple] = None     # (page, pages) when the page number could be read
    request_id: str = ""             # sent with the bill, so that a retry is never counted twice

    @property
    def needs_review(self) -> bool:
        return bool(self.issues)

    @property
    def more_pages(self) -> bool:
        """This is not the bill's last page, so the amount isn't on it."""
        return bool(self.page) and self.page[0] < self.page[1]

    def values(self) -> dict:
        return {"code": self.code, "net": self.net, "inv_no": self.inv_no, "name": self.name,
                "date": self.date}


_LABEL_WORD = re.compile(r"^(code|name|net|amount|invno|inv|no)?[:;.]*$", re.IGNORECASE)


def _value_confidence(words: list[tuple[str, float]]) -> float:
    """Confidence of the value part of a 'Label : value' line (label words ignored)."""
    i = 0
    while i < len(words) and _LABEL_WORD.match(words[i][0]):
        i += 1
    value_words = words[i:] or words
    return min(c for _, c in value_words) if value_words else 0.0


def _limit(key: str, settings: Settings) -> float:
    return settings.amount_confidence_threshold if key == "net" else settings.confidence_threshold


def _parse_one(key: str, text: str, settings: Settings, party_codes) -> FieldResult:
    if key == "code":
        return parse_code(text, party_codes)
    if key == "net":
        return parse_net(text, settings.max_amount, settings.require_decimals)
    return parse_invoice(text, settings.invoice_prefix, settings.invoice_digits)


def _second_settings(settings: Settings) -> Settings:
    """Different image clean-up for an independent second reading."""
    return replace(settings, binarize=not settings.binarize)


def _field_confidence(key: str, result: "ocr.OcrResult") -> float:
    if key == "code":
        # "PARTY NAME(AP37)": only the bracketed code matters, not the name words.
        coded = [c for ws in result.lines for w, c in ws if "(" in w or ")" in w]
        if coded:
            return min(coded)
    return result.confidence


def read_bill(frame: Image.Image, calibration: dict, settings: Settings,
              party_codes: Optional[dict] = None) -> Bill:
    """OCR the calibrated regions of a full-screen frame and return a validated Bill."""
    capture.check_screen_matches(frame, calibration)
    regions = calibration["regions"]

    if calibration.get("mode") == "header":
        return read_header_image(capture.crop(frame, regions["header"]), settings, party_codes)

    bill = Bill()
    raw, cut_through = {}, set()
    for key in FIELDS:
        img = capture.crop(frame, regions[key])
        bill.images[key] = img
        result = ocr.read(img, key, settings, isolate=True)
        first = _parse_one(key, result.text, settings, party_codes)
        if not first.ok:  # a very tight box can lose letters that touch its edge: try the whole box
            whole = ocr.read(img, key, settings)
            parsed = _parse_one(key, whole.text, settings, party_codes)
            if parsed.ok:
                result, first = whole, parsed
        raw[key] = result.text
        bill.confidence[key] = _field_confidence(key, result)
        if first.ok and bill.confidence[key] < _limit(key, settings):
            second = ocr.read(img, key, _second_settings(settings), isolate=True)
            if _parse_one(key, second.text, settings, party_codes).value == first.value:
                bill.agreed.add(key)
        _, left, right, tight = ocr.isolate_line(img)
        # Of the party line only the code matters, which is whole when its closing bracket was read. An
        # invoice number that lost a digit is too short to pass anyway.
        if key == "code":
            cut = right and ")" not in raw[key]
        else:
            cut = left or right or (tight and key == "net")
        if first.value and cut:
            cut_through.add(key)
    if regions.get("page_no"):
        img = capture.crop(frame, regions["page_no"])
        bill.images["page_no"] = img
        for options in ({"isolate": True}, {}):
            raw["page_no"] = ocr.read(img, "page_no", settings, **options).text
            bill.page = parse_page(raw["page_no"])
            if bill.page:
                break
    if regions.get("credit"):
        img = capture.crop(frame, regions["credit"])
        bill.images["credit"] = img
        raw["credit"] = ocr.read(img, "net", settings, isolate=True).text
    bill.raw = dict(raw)
    bill.name = parse_party_name(raw["code"])
    apply_parse(bill, raw, settings, party_codes)
    check_confidence(bill, settings)
    if "credit" in raw:
        _subtract_credit(bill, raw["credit"], settings)
    for key in sorted(cut_through):
        bill.issues.append(f"The {dict(code='party', net='amount', inv_no='invoice')[key]} box cuts through the value, "
                           "so a digit may be missing. Calibrate again with a wider box")
        bill.problem_fields.add(key)
    _check_place(bill)
    return bill


def _subtract_credit(bill: Bill, text: str, settings: Settings) -> None:
    credit = parse_net(text, settings.max_amount, settings.require_decimals)
    if credit.value == "0.00":
        return  # most bills
    if credit.issues:
        bill.issues.append("SRCNAmt (the credit note) couldn't be read: subtract it if it isn't 0.00")
        bill.problem_fields.add("net")
    elif bill.net:
        bill.notes.append(f"Bill Amount {bill.net} less credit note {credit.value}")
        bill.net = f"{Decimal(bill.net) - Decimal(credit.value):.2f}"
        if Decimal(bill.net) <= 0:
            bill.issues.append("The credit note is as large as the bill")
            bill.problem_fields.add("net")


def _check_place(bill: Bill) -> None:
    """Notice a wrong page, and a bill that isn't where it was during calibration."""
    if bill.more_pages:
        # Whatever is in the amount box on this page is a line of the item list, not the total.
        bill.net = ""
        bill.issues = [f"This is page {bill.page[0]} of {bill.page[1]}: go to the LAST page, the amount is there"]
        bill.problem_fields = {"net"}
        return
    if not bill.page and bill.net:
        bill.issues.append("The page number couldn't be read: make sure this is the bill's LAST page")
        bill.problem_fields.add("net")
    if not bill.inv_no or ("inv_no" in bill.problem_fields and "code" in bill.problem_fields and not bill.code):
        bill.issues.insert(0, "The bill isn't where it was during calibration. Check RPV's zoom and window size, "
                              "or calibrate again")


def _header_values(result, settings, party_codes) -> dict:
    raw = split_header_text(result.text)
    return {k: _parse_one(k, raw.get(k, ""), settings, party_codes) for k in FIELDS}


def read_header_image(img: Image.Image, settings: Settings,
                      party_codes: Optional[dict] = None) -> Bill:
    """Read a crop of the whole 'Code / Name / Net / InvNo' block."""
    bill = Bill()
    bill.images["header"] = img
    result = ocr.read(img, "header", settings)
    raw = split_header_text(result.text)
    bill.raw = dict(raw, _full=result.text)
    for words in result.lines:
        line = " ".join(w for w, _ in words)
        for key in split_header_text(line):
            bill.confidence.setdefault(key, _value_confidence(words))
    for key in FIELDS:
        bill.confidence.setdefault(key, 0.0)
    bill.name = raw.get("name", "")

    first = _header_values(result, settings, party_codes)
    doubtful = [k for k in FIELDS if first[k].ok and bill.confidence[k] < _limit(k, settings)]
    if doubtful:
        second = _header_values(ocr.read(img, "header", _second_settings(settings)), settings, party_codes)
        bill.agreed.update(k for k in doubtful if second[k].value == first[k].value)

    apply_parse(bill, raw, settings, party_codes)
    check_confidence(bill, settings)
    return bill


def apply_parse(bill: Bill, raw: dict, settings: Settings, party_codes: Optional[dict]) -> None:
    results: dict[str, FieldResult] = {k: _parse_one(k, raw.get(k, ""), settings, party_codes) for k in FIELDS}
    for key, r in results.items():
        setattr(bill, key, r.value)
        bill.issues.extend(r.issues)
        if r.issues:
            bill.problem_fields.add(key)
        bill.notes.extend(r.notes)
    if party_codes and bill.code in party_codes and party_codes[bill.code]:
        bill.name = party_codes[bill.code]


def check_confidence(bill: Bill, settings: Settings) -> None:
    labels = {"code": "Code", "net": "Amount", "inv_no": "Invoice"}
    for key in FIELDS:
        conf = bill.confidence.get(key, 0.0)
        if conf >= _limit(key, settings):
            continue
        if key in bill.agreed:
            bill.notes.append(f"{labels[key]}: low OCR confidence ({conf:.0f}%), confirmed by a second reading")
        else:
            bill.issues.append(f"{labels[key]} was hard to read ({conf:.0f}% confidence)")
            bill.problem_fields.add(key)


_LOOKALIKE = str.maketrans("OQDIL|SBZG", "0001115826")


def check_known_code(bill: Bill, known: dict) -> None:
    """
    Compare the party code with the codes already used in Kaarya. A code never seen there is marked:
    it is either a new party or a misread. If it only differs by look-alike characters (O and 0)
    from exactly one known code, that one is filled in, still marked for the clerk.
    """
    if not known or not bill.code or bill.code in known or "code" in bill.problem_fields:
        return
    twins = [k for k in known if k.translate(_LOOKALIKE) == bill.code.translate(_LOOKALIKE)]
    if len(twins) == 1:
        bill.issues.append(f"Party code read as {bill.code}; changed to {twins[0]}, which is used in Kaarya")
        bill.code = twins[0]
    else:
        bill.code = re.sub(r"O(?=\d)|(?<=\d)O", "0", bill.code)  # an O beside a digit is a zero: AP01, not APO1
        close = closest_code(bill.code, known)
        bill.issues.append(f"Party code {bill.code} was never used in Kaarya: new party, or misread?"
                           + (f" (similar: {close})" if close else ""))
    bill.problem_fields.add("code")


def revalidate(values: dict, settings: Settings, party_codes: Optional[dict]) -> tuple[dict, list]:
    """Re-check values typed by the clerk. Returns (clean values, issues that block saving)."""
    code = parse_code(values.get("code", ""), party_codes)
    net = parse_net(values.get("net", ""), settings.max_amount, require_decimals=False)
    inv = parse_invoice(values.get("inv_no", ""), settings.invoice_prefix, settings.invoice_digits)
    blocking = [i for i in code.issues + net.issues + inv.issues
                if "not in the party list" not in i]  # clerk may add a new party
    clean = {"code": code.value, "net": net.value, "inv_no": inv.value, "name": values.get("name", "")}
    if party_codes and clean["code"] in party_codes and party_codes[clean["code"]]:
        clean["name"] = party_codes[clean["code"]]
    return clean, blocking
