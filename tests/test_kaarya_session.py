"""The Kaarya connection and the capture workflow, against a small stand-in server."""

import os
import tempfile
import unittest

from rpv_app.bill import Bill
from rpv_app.config import Settings
from rpv_app.kaarya import KaaryaClient, KaaryaError, NotSignedIn, Unreachable, kaarya_bill_no, normalise_url
from rpv_app.session import Session
from rpv_app.store import AuditLog, PendingQueue
from tests.fake_kaarya import FakeKaarya

COUNT = [0]


def bill(inv="L81678", code="APD", net="97142.00"):
    COUNT[0] += 1
    b = Bill(code=code, net=net, inv_no=inv)
    b.request_id = f"req-{COUNT[0]}"
    return b


class Base(unittest.TestCase):
    def setUp(self):
        self.k = FakeKaarya()
        self.addCleanup(self.k.stop)
        self.dir = tempfile.mkdtemp()

    def session(self, user="asha", pw="secret", practice=False, url=None):
        c = KaaryaClient(url or self.k.url, timeout=3)
        s = Session(Settings(), {}, kaarya=c, practice=practice, audit=AuditLog(self.dir),
                    queue=PendingQueue(os.path.join(self.dir, "q.jsonl")))
        if user:
            c.sign_in(user, pw)
            s.username = c.username
        return s


class TestAddress(unittest.TestCase):
    def test_addresses(self):
        self.assertEqual(normalise_url("192.168.1.100"), "https://192.168.1.100")
        self.assertEqual(normalise_url("https://kaarya.local/sales?x=1"), "https://kaarya.local")
        self.assertEqual(normalise_url("http://localhost:8000"), "http://localhost:8000")
        self.assertEqual(normalise_url(""), "")

    def test_plain_http_refused_on_the_network(self):
        with self.assertRaises(ValueError):
            normalise_url("http://192.168.1.100")

    def test_bill_number_without_L(self):
        self.assertEqual(kaarya_bill_no("L81678"), "81678")
        self.assertEqual(kaarya_bill_no("81678"), "81678")
        self.assertEqual(kaarya_bill_no("L81678", keep_prefix=True), "L81678")


class TestSignIn(Base):
    def test_wrong_password(self):
        with self.assertRaisesRegex(KaaryaError, "Wrong username"):
            KaaryaClient(self.k.url).sign_in("asha", "nope")

    def test_account_without_sales_entries(self):
        c = KaaryaClient(self.k.url)
        with self.assertRaisesRegex(KaaryaError, "turned off"):
            c.sign_in("nosales", "x")
        self.assertFalse(c.signed_in)

    def test_unreachable(self):
        with self.assertRaises(Unreachable):
            KaaryaClient("http://127.0.0.1:9", timeout=2).sign_in("asha", "secret")

    def test_expired(self):
        s = self.session()
        self.k.sessions.clear()
        with self.assertRaises(NotSignedIn):
            s.kaarya.find_bill("1")
        self.assertFalse(s.online)


class TestSaving(Base):
    def test_saved_like_kaarya_wants_it(self):
        s = self.session()
        r = s.save(bill(), urgent=True)
        self.assertEqual((r.status, r.serial), ("saved", 1))
        e = self.k.bills[0]
        self.assertEqual((e["bill_no"], e["party_code"], e["amount"], e["urgent"], e["user"]),
                         ("81678", "APD", 97142.0, True, "asha"))

    def test_bill_already_in_kaarya_is_not_sent(self):
        self.session("ravi", "secret2").save(bill())
        r = self.session().save(bill())
        self.assertEqual(r.status, "duplicate")
        self.assertIn("Ravi M", r.message)
        self.assertIn("same bill", r.message)
        self.assertEqual((len(self.k.bills), self.k.duplicates), (1, []))  # Kaarya's Duplicates stays clean

    def test_duplicate_with_other_details_says_so(self):
        self.session("ravi", "secret2").save(bill())
        self.assertIn("DIFFERENT", self.session().save(bill(net="5.00")).message)

    def test_same_bill_twice_in_a_row(self):
        s = self.session()
        s.save(bill())
        self.assertEqual(s.save(bill()).status, "duplicate")

    def test_number_outside_todays_range(self):
        self.k.range = (81000, 81600)
        r = self.session().save(bill())
        self.assertEqual(r.status, "refused")
        self.assertIn("81000 to 81600", r.message)
        self.assertFalse(r.done)

    def test_practice_sends_nothing(self):
        s = self.session(practice=True)
        self.assertEqual(s.save(bill()).status, "practice")
        self.assertEqual(self.k.bills, [])

    def test_expired_sign_in_keeps_the_bill_on_screen(self):
        s = self.session()
        self.k.sessions.clear()
        r = s.save(bill())
        self.assertEqual((r.status, r.done, len(s.queue)), ("signin", False, 0))

    def test_correct_last_bill(self):
        s = self.session()
        s.save(bill(net="79142.00"))
        r = s.correct_last({"inv_no": "L81679", "code": "GA", "net": "97142.00"}, False)
        self.assertEqual(r.status, "saved")
        self.assertEqual((self.k.bills[0]["bill_no"], self.k.bills[0]["party_code"], self.k.bills[0]["amount"]),
                         ("81679", "GA", 97142.0))
        self.assertEqual(s.save(bill()).status, "saved")  # 81678 is free again


class TestWaitingBills(Base):
    def test_kept_when_kaarya_is_down_then_sent(self):
        s = self.session()
        self.k.error = 502
        r = s.save(bill(), urgent=True)
        self.assertEqual((r.status, len(s.queue)), ("queued", 1))
        self.k.error = 0
        self.assertEqual(s.send_waiting()[:2], (1, 0))
        self.assertEqual((self.k.bills[0]["bill_no"], self.k.bills[0]["urgent"]), ("81678", True))

    def test_lost_reply_is_not_saved_twice(self):
        s = self.session()
        self.k.lose_replies = 1
        self.assertEqual(s.save(bill()).status, "queued")  # saved by Kaarya, but we never heard
        self.assertEqual(len(self.k.bills), 1)
        self.assertEqual(s.send_waiting()[:2], (1, 0))
        self.assertEqual((len(self.k.bills), self.k.duplicates), (1, []))

    def test_only_the_owner_sends_a_waiting_bill(self):
        s = self.session()
        self.k.error = 502
        s.save(bill())
        self.k.error = 0
        ravi = self.session("ravi", "secret2")
        sent, left, msgs = ravi.send_waiting()
        self.assertEqual((sent, left), (0, 1))
        self.assertIn("asha", msgs[0])
        self.assertEqual(self.session().send_waiting()[:2], (1, 0))
        self.assertEqual(self.k.bills[0]["user"], "asha")

    def test_refused_bill_stays_with_the_reason(self):
        s = self.session()
        self.k.error = 502
        s.save(bill())
        self.k.error, self.k.range = 0, (1, 2)
        self.assertEqual(s.send_waiting()[:2], (0, 1))
        item = s.queue.load()[0]
        self.assertIn("NOT saved", item["reason"])
        s.discard_waiting(item["id"])
        self.assertEqual(len(s.queue), 0)

    def test_waiting_bill_counts_as_captured(self):
        s = self.session()
        self.k.error = 502
        s.save(bill())
        self.k.error = 0
        self.assertEqual(self.session().save(bill()).status, "duplicate")

    def test_password_is_never_written_to_disk(self):
        s = self.session()
        s.save(bill())
        self.k.error = 502
        s.save(bill("L81680"))
        for root, _, files in os.walk(self.dir):
            for f in files:
                with open(os.path.join(root, f), "rb") as fh:
                    self.assertNotIn(b"secret", fh.read())


if __name__ == "__main__":
    unittest.main()
