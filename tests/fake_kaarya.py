"""A tiny stand-in for Kaarya's sign-in and Sales Entries, following the real API's rules."""

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


class FakeKaarya:
    def __init__(self):
        self.bills, self.duplicates, self.by_request = [], [], {}
        self.users = {"asha": ("secret", "Asha K"), "ravi": ("secret2", "Ravi M"), "nosales": ("x", "No Sales")}
        self.sessions = {}
        self.range = None          # (first, last) accepted today
        self.lose_replies = 0      # save the bill, then drop the connection
        self.error = 0             # answer everything with this status
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, code, data, headers=()):
                raw = json.dumps(data).encode() if data is not None else b""
                self.send_response(code)
                for k, v in headers:
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def handle_any(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n)) if n else {}
                u = urlparse(self.path)
                if fake.error:
                    return self.reply(fake.error, {"detail": "broken"})
                if u.path == "/api/health":
                    return self.reply(200, {"ok": True})
                if u.path == "/api/auth/login":
                    pw, name = fake.users.get(body["username"], (None, None))
                    if pw is None or pw != body["password"]:
                        return self.reply(401, {"detail": "Invalid username or password."})
                    tok = f"tok{len(fake.sessions)}"
                    fake.sessions[tok] = (body["username"], "csrf-" + tok)
                    return self.reply(200, {"user": {"username": body["username"], "full_name": name}, "csrf_token": "csrf-" + tok},
                                      [("Set-Cookie", f"kaarya_session={tok}; Path=/; HttpOnly")])
                m = re.search(r"kaarya_session=(\w+)", self.headers.get("Cookie") or "")
                sess = fake.sessions.get(m.group(1)) if m else None
                if not sess:
                    return self.reply(401, {"detail": "Not signed in or session expired."})
                if self.command != "GET" and self.headers.get("X-CSRF-Token") != sess[1]:
                    return self.reply(403, {"detail": "Missing or invalid CSRF token."})
                if sess[0] == "nosales":
                    return self.reply(403, {"detail": "Sales Entries is turned off for employees."})
                return self.sales(u, body, sess[0])

            do_GET = do_POST = do_PATCH = handle_any

            def sales(self, u, body, user):
                key = lambda b: re.sub(r"\s+", "", b).lower()
                if u.path == "/api/sales/counts":
                    return self.reply(200, {})
                if u.path == "/api/sales/parties":
                    return self.reply(200, sorted({b["party_code"] for b in fake.bills}))
                if u.path == "/api/sales/check":
                    q = key(parse_qs(u.query)["bill_no"][0])
                    return self.reply(200, [b for b in fake.bills if key(b["bill_no"]) == q])
                if self.command == "PATCH":
                    e = fake.bills[int(u.path.rsplit("/", 1)[1]) - 1]
                    if any(b is not e and key(b["bill_no"]) == key(body["bill_no"]) for b in fake.bills):
                        return self.reply(409, {"detail": "Two bills can't have the same number."})
                    e.update(bill_no=body["bill_no"], party_code=body["party_code"], amount=float(body["amount"]), urgent=body["urgent"])
                    return self.reply(200, e)
                rid = body.get("client_request_id")
                if rid in fake.by_request:
                    return self.reply(200, fake.by_request[rid])
                if any(key(b["bill_no"]) == key(body["bill_no"]) for b in fake.bills):
                    fake.duplicates.append(body)
                    return self.reply(409, {"detail": f"Bill {body['bill_no']} is already in the register."})
                n = int(re.sub(r"\D", "", body["bill_no"]))
                if fake.range and not fake.range[0] <= n <= fake.range[1]:
                    return self.reply(422, {"detail": f"Bill {body['bill_no']} was NOT saved. Today's bills run from {fake.range[0]} to {fake.range[1]}."})
                e = {"id": len(fake.bills) + 1, "day_seq": len(fake.bills) + 1, "bill_no": body["bill_no"],
                     "party_code": body["party_code"].upper(), "amount": float(body["amount"]), "urgent": body["urgent"],
                     "entry_date": "2026-12-24", "created_by": {"full_name": fake.users[user][1]}, "user": user}
                fake.bills.append(e)
                fake.by_request[rid] = e
                if fake.lose_replies:
                    fake.lose_replies -= 1
                    self.connection.close()
                    return None
                return self.reply(201, e)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
