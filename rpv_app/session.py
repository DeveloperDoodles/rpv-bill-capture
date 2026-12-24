"""
The capture workflow, without any UI: read a bill, check it isn't in Kaarya yet, send it.

Kept separate from the windows so it can be tested.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Optional

from . import capture
from .bill import Bill, check_known_code, read_bill
from .config import Settings
from .kaarya import (Duplicate, KaaryaClient, KaaryaError, NotSignedIn, Refused, Unreachable, describe_existing,
                     kaarya_bill_no)
from .store import AuditLog, PendingQueue


@dataclass
class SaveResult:
    status: str          # "saved" | "queued" | "practice" | "duplicate" | "refused" | "signin"
    message: str
    serial: Optional[int] = None  # Kaarya's SI No of the day

    @property
    def done(self) -> bool:
        """The bill is dealt with: the clerk can go to the next one."""
        return self.status in ("saved", "queued", "practice")


@dataclass
class Stats:
    captured: int = 0
    saved: int = 0
    queued: int = 0
    skipped: int = 0
    corrected: int = 0


def same_amount(a, b) -> bool:
    try:
        return abs(float(str(a).replace(",", "")) - float(str(b).replace(",", ""))) < 0.005
    except ValueError:
        return False


@dataclass
class Session:
    settings: Settings
    calibration: dict
    kaarya: Optional[KaaryaClient] = None
    practice: bool = False
    party_codes: dict = field(default_factory=dict)
    audit: AuditLog = field(default_factory=AuditLog)
    queue: PendingQueue = field(default_factory=PendingQueue)
    stats: Stats = field(default_factory=Stats)
    username: str = ""                    # who signed in last (kept when the sign-in expires)
    last_saved: Optional[dict] = None     # Kaarya's own record of the last bill, for "Correct last bill"
    known_codes: Optional[dict] = None    # party codes already used in Kaarya (fetched once)
    taken: dict = field(default_factory=dict)  # bill numbers handled in this session → what happened

    # ── Reading ──────────────────────────────────────────────────────────

    def read_screen(self, frame=None) -> Bill:
        frame = frame if frame is not None else capture.screenshot()
        bill = read_bill(frame, self.calibration, self.settings, self.party_codes)
        bill.request_id = uuid.uuid4().hex
        if self.known_codes is None and self.online:
            self.known_codes = {c: "" for c in self.kaarya.party_codes()}
        check_known_code(bill, self.known_codes or {})
        self.stats.captured += 1
        return bill

    def bill_no(self, inv_no: str) -> str:
        """The bill number as Kaarya keeps it (81678)."""
        return kaarya_bill_no(inv_no, self.settings.invoice_prefix, self.settings.send_invoice_prefix)

    # ── Saving ───────────────────────────────────────────────────────────

    @property
    def online(self) -> bool:
        return bool(self.kaarya and self.kaarya.signed_in)

    def save(self, bill: Bill, urgent: bool = False) -> SaveResult:
        """
        Send one checked bill to Kaarya.

        A bill that is already in Kaarya is NOT sent: Kaarya would only add it to its Duplicates list.
        When Kaarya can't be reached, the bill waits on this PC and is sent later.
        """
        number = self.bill_no(bill.inv_no)
        if number in self.taken:
            result = SaveResult("duplicate", f"Bill {number} was already captured: {self.taken[number]}")
        elif self.queue.find_invoice(bill.inv_no):
            result = SaveResult("duplicate", f"Bill {number} is already waiting on this PC to be sent.")
        elif self.practice:
            result = SaveResult("practice", "Practice: nothing was sent to Kaarya")
        else:
            result = self._send(bill, number, urgent)

        if result.status == "saved":
            self.stats.saved += 1
        elif result.status == "queued":
            self.stats.queued += 1
        if result.done:
            self.taken[number] = result.message
        self._log(bill, result.status, result, urgent=urgent)
        return result

    def _send(self, bill: Bill, number: str, urgent: bool) -> SaveResult:
        try:
            if not self.kaarya:
                raise Unreachable("Kaarya isn't set up on this PC.")
            if not self.kaarya.signed_in:
                raise NotSignedIn("Sign in to Kaarya first.")
            existing = self.kaarya.find_bill(number)
            if existing:
                same = existing.get("party_code") == bill.code and same_amount(existing.get("amount"), bill.net)
                hint = ("It's the same bill. Did you click Next in RPV?" if same else
                        "The details are DIFFERENT, so check the bill number.")
                return SaveResult("duplicate", f"Bill {number} is already in Kaarya: {describe_existing(existing)}. {hint}")
            entry = self.kaarya.add_bill(number, bill.code, bill.net, urgent, bill.request_id)
            self.last_saved = entry
            if self.known_codes is not None:
                self.known_codes[bill.code] = ""  # confirmed by the clerk: not "new" any more
            return SaveResult("saved", f"Saved in Kaarya (SI No {entry.get('day_seq', '?')})", entry.get("day_seq"))
        except NotSignedIn as e:
            return SaveResult("signin", str(e))
        except Duplicate as e:  # someone else entered it a moment ago
            return SaveResult("duplicate", str(e))
        except Refused as e:
            return SaveResult("refused", str(e))
        except Unreachable as e:
            self.queue.add(bill.values(), bill.request_id, self.username, urgent, str(e))
            return SaveResult("queued", f"{e} The bill is kept on this PC and will be sent later.")
        except KaaryaError as e:
            return SaveResult("refused", str(e))

    def correct_last(self, values: dict, urgent: bool) -> SaveResult:
        """Change the bill saved last, in Kaarya."""
        if not (self.last_saved and self.kaarya):
            return SaveResult("refused", "There is no bill to correct yet.")
        old = self.last_saved
        number = self.bill_no(values["inv_no"])
        try:
            entry = self.kaarya.correct_bill(old["id"], number, values["code"], values["net"], urgent)
        except NotSignedIn as e:
            return SaveResult("signin", str(e))
        except KaaryaError as e:
            return SaveResult("refused", str(e))
        self.last_saved = entry
        self.taken.pop(str(old.get("bill_no")), None)
        self.taken[number] = "corrected"
        self.stats.corrected += 1
        self._record(action="corrected", before={k: old.get(k) for k in ("bill_no", "party_code", "amount")},
                     after={k: entry.get(k) for k in ("bill_no", "party_code", "amount")}, user=self.username)
        return SaveResult("saved", f"Bill {number} corrected in Kaarya", entry.get("day_seq"))

    def skip(self, bill: Bill, reason: str = "skipped by clerk") -> None:
        self.stats.skipped += 1
        self._log(bill, "skipped", None, reason=reason)

    # ── Records on this PC ───────────────────────────────────────────────

    def _record(self, **entry) -> None:
        try:
            self.audit.record(**entry)
        except Exception as e:  # logging must never stop the clerk
            print(f"Warning: could not write the log: {e}")

    def _log(self, bill: Bill, action: str, result: Optional[SaveResult], reason: str = "", urgent: bool = False) -> None:
        try:
            images = self.audit.save_images(bill.images)
        except Exception:
            images = {}
        self._record(action=action, reason=reason, user=self.username, values=bill.values(), raw_ocr=bill.raw,
                     confidence={k: round(v, 1) for k, v in bill.confidence.items()}, issues=bill.issues,
                     notes=bill.notes, changed_by_clerk=bill.user_modified, urgent=urgent,
                     message=result.message if result else "", images=images, practice=self.practice)

    # ── Waiting bills ────────────────────────────────────────────────────

    def send_waiting(self) -> tuple[int, int, list[str]]:
        """Send bills kept on this PC. Returns (sent, still waiting, messages)."""
        items = self.queue.load()
        if not items:
            return 0, 0, []
        if not self.online:
            return 0, len(items), ["Sign in to Kaarya first."]
        sent, msgs = 0, []
        me = self.kaarya.username
        for it in items:
            b = it["bill"]
            number = self.bill_no(b["inv_no"])
            owner = it.get("username") or me
            if owner != me:  # Kaarya records who entered a bill, so only that person may send it
                msgs.append(f"{number}: waiting until {owner} signs in")
                continue
            try:
                existing = self.kaarya.find_bill(number)
                if existing and existing.get("party_code") == b["code"] and same_amount(existing.get("amount"), b["net"]):
                    self.queue.remove(it["id"])
                    msgs.append(f"{number}: already in Kaarya")
                    sent += 1
                    continue
                if existing:
                    raise Refused(f"already in Kaarya with other details ({describe_existing(existing)})")
                entry = self.kaarya.add_bill(number, b["code"], b["net"], it.get("urgent", False), it["id"])
                self.queue.remove(it["id"])
                self._record(action="sent_later", values=b, user=me, captured_at=it.get("captured_at"))
                msgs.append(f"{number}: saved (SI No {entry.get('day_seq', '?')})")
                sent += 1
            except (Unreachable, NotSignedIn) as e:  # no point in trying the others now
                self.queue.update_reason(it["id"], str(e))
                msgs.append(f"{number}: {e}")
                break
            except KaaryaError as e:
                self.queue.update_reason(it["id"], str(e))
                msgs.append(f"{number}: NOT saved: {e}")
        return sent, len(self.queue), msgs

    def discard_waiting(self, item_id: str) -> None:
        """Take a waiting bill off this PC (the clerk entered it by hand, or it was wrong)."""
        for it in self.queue.load():
            if it["id"] == item_id:
                self._record(action="waiting_bill_removed", values=it["bill"], user=self.username, reason=it.get("reason", ""))
        self.queue.remove(item_id)
