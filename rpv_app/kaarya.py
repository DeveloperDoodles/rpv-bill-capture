"""
Talks to Kaarya: signs a clerk in and adds bills to its Sales Entries.

Uses only the Python standard library, so there is nothing extra to install on old PCs.

  - The clerk signs in with their own Kaarya account. The password goes to Kaarya once and is
    never stored; the session lives in memory until the app is closed.
  - Each bill carries a `client_request_id`. If a reply is lost and the bill is sent again,
    Kaarya recognises it and doesn't add it twice.
  - HTTPS uses the certificates Windows trusts, so a PC that opens Kaarya in Chrome without a
    warning works here too.
"""

from __future__ import annotations

import http.cookiejar
import json
import re
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional


class KaaryaError(RuntimeError):
    """Something went wrong; the message is written for the clerk."""


class Unreachable(KaaryaError):
    """Kaarya can't be reached right now. The bill can wait and be sent later."""


class NotSignedIn(KaaryaError):
    """The sign-in has expired (or never happened)."""


class Duplicate(KaaryaError):
    """The bill number is already in the register."""


class Refused(KaaryaError):
    """Kaarya looked at the bill and refused it (e.g. a number outside today's range)."""


def normalise_url(text: str) -> str:
    """
    '192.168.1.100' or 'https://kaarya.local/sales' → 'https://192.168.1.100', 'https://kaarya.local'.
    Plain http is only accepted for this computer itself: anywhere else it would send the
    clerk's password across the network unprotected.
    """
    text = (text or "").strip()
    if not text:
        return ""
    if "://" not in text:
        text = "https://" + text
    u = urllib.parse.urlsplit(text)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError(f"'{text}' is not a web address. Use the address you open Kaarya with, e.g. https://192.168.1.100")
    if u.scheme == "http" and u.hostname not in ("localhost", "127.0.0.1"):
        raise ValueError("Use the https:// address of Kaarya, so that passwords stay protected.")
    return f"{u.scheme}://{u.netloc}"


def kaarya_bill_no(inv_no: str, prefix: str = "L", keep_prefix: bool = False) -> str:
    """'L81678' → '81678', the way bill numbers are typed in Kaarya."""
    s = re.sub(r"\s+", "", str(inv_no)).upper()
    p = prefix.upper()
    return s[len(p):] if p and not keep_prefix and s.startswith(p) else s


class KaaryaClient:
    def __init__(self, url: str, ca_file: str = "", timeout: float = 8):
        self.url = normalise_url(url)
        self.timeout = timeout
        self.user: Optional[dict] = None
        self._csrf = ""
        self._ca_file = ca_file
        self._opener = self._new_opener()

    def _new_opener(self):
        ctx = ssl.create_default_context(cafile=self._ca_file or None)
        if self._ca_file:
            ctx.load_default_certs()
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({}),  # Kaarya is on the office network: never through a proxy
            urllib.request.HTTPSHandler(context=ctx),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
        )

    # ── Requests ─────────────────────────────────────────────────────────

    def _call(self, method: str, path: str, body: Optional[dict] = None, query: Optional[dict] = None):
        """Returns (HTTP status, decoded JSON). Raises Unreachable when there is no usable answer."""
        if not self.url:
            raise KaaryaError("The Kaarya address isn't set. Run Setup (run.bat option 6).")
        url = self.url + path
        if query:
            url += "?" + urllib.parse.urlencode(query)
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Accept": "application/json", "User-Agent": "RPVBillCapture"})
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if self._csrf and method != "GET":
            req.add_header("X-CSRF-Token", self._csrf)
        try:
            with self._opener.open(req, timeout=self.timeout) as r:
                return r.status, self._decode(r.read())
        except urllib.error.HTTPError as e:
            payload = self._decode(e.read())
            if e.code >= 500:
                raise Unreachable(f"Kaarya had a problem (error {e.code}).")
            return e.code, payload
        except (urllib.error.URLError, socket.timeout, ConnectionError, ssl.SSLError, OSError) as e:
            raise Unreachable(self._explain(e))

    @staticmethod
    def _decode(raw: bytes):
        if not raw:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise Unreachable("The answer didn't come from Kaarya. Check the address in settings.")

    def _explain(self, e: Exception) -> str:
        reason = getattr(e, "reason", e)
        text = str(reason)
        if isinstance(reason, ssl.SSLError) or "CERTIFICATE_VERIFY_FAILED" in text:
            if "CERTIFICATE_VERIFY_FAILED" in text:
                return ("This PC doesn't trust Kaarya's certificate yet. Install kaarya-root-ca.crt "
                        "(Kaarya install guide, part 8), then try again.")
            return f"Couldn't make a secure connection to Kaarya ({text})."
        if isinstance(reason, socket.gaierror):
            return f"Couldn't find {self.url}. Check the address, or use Kaarya's IP address instead."
        return f"Couldn't reach Kaarya at {self.url}. Check the network and that Kaarya is running."

    @staticmethod
    def _detail(payload, fallback: str) -> str:
        d = payload.get("detail") if isinstance(payload, dict) else None
        if isinstance(d, str) and d:
            return d
        if isinstance(d, list) and d and isinstance(d[0], dict):  # validation list
            return "; ".join(str(x.get("msg", "")) for x in d if x.get("msg")) or fallback
        return fallback

    # ── Signing in ───────────────────────────────────────────────────────

    @property
    def signed_in(self) -> bool:
        return self.user is not None

    @property
    def user_name(self) -> str:
        return (self.user or {}).get("full_name") or (self.user or {}).get("username") or ""

    @property
    def username(self) -> str:
        return (self.user or {}).get("username") or ""

    def sign_in(self, username: str, password: str) -> dict:
        if not username.strip() or not password:
            raise KaaryaError("Enter your Kaarya username and password.")
        self.user, self._csrf = None, ""
        self._opener = self._new_opener()  # forget any earlier session
        code, data = self._call("POST", "/api/auth/login", {"username": username.strip(), "password": password})
        if code == 401:
            raise KaaryaError("Wrong username or password.")
        if code != 200 or not isinstance(data, dict) or "csrf_token" not in data:
            raise KaaryaError(self._detail(data, f"Kaarya didn't accept the sign-in (error {code})."))
        self._csrf = data["csrf_token"]
        self.user = data["user"]
        # Can this account use Sales Entries? Better to know now than at the first bill.
        code, data = self._call("GET", "/api/sales/counts")
        if code != 200:
            self.user = None
            raise KaaryaError(self._detail(data, "This account can't use Sales Entries."))
        return self.user

    def _expired(self):
        self.user, self._csrf = None, ""
        raise NotSignedIn("Your Kaarya sign-in has expired. Sign in again.")

    def sign_out(self) -> None:
        if self.user:
            try:
                self._call("POST", "/api/auth/logout")
            except KaaryaError:
                pass
        self.user, self._csrf = None, ""

    # ── Sales Entries ────────────────────────────────────────────────────

    def find_bill(self, bill_no: str) -> Optional[dict]:
        """The bill already in the register with this number, or None."""
        code, data = self._call("GET", "/api/sales/check", query={"bill_no": bill_no})
        if code == 401:
            self._expired()
        if code != 200 or not isinstance(data, list):
            raise KaaryaError(self._detail(data, f"Kaarya couldn't check the bill (error {code})."))
        return data[0] if data else None

    def party_codes(self) -> list:
        """Party codes used in Sales Entries before. Only a help for spotting misreads: [] if unavailable."""
        try:
            code, data = self._call("GET", "/api/sales/parties")
        except KaaryaError:
            return []
        return [str(c) for c in data] if code == 200 and isinstance(data, list) else []

    def add_bill(self, bill_no: str, party_code: str, amount: str, urgent: bool, request_id: str) -> dict:
        code, data = self._call("POST", "/api/sales", {
            "bill_no": bill_no, "party_code": party_code, "amount": amount,
            "urgent": bool(urgent), "client_request_id": request_id})
        if code in (200, 201) and isinstance(data, dict):
            return data
        if code == 401:
            self._expired()
        if code == 409:
            raise Duplicate(self._detail(data, f"Bill {bill_no} is already in Kaarya."))
        raise Refused(self._detail(data, f"Kaarya refused the bill (error {code})."))

    def correct_bill(self, entry_id: int, bill_no: str, party_code: str, amount: str, urgent: bool) -> dict:
        code, data = self._call("PATCH", f"/api/sales/{int(entry_id)}", {
            "bill_no": bill_no, "party_code": party_code, "amount": amount, "urgent": bool(urgent)})
        if code == 200 and isinstance(data, dict):
            return data
        if code == 401:
            self._expired()
        if code == 409:
            raise Duplicate(self._detail(data, f"Bill {bill_no} is already in Kaarya."))
        raise Refused(self._detail(data, f"Kaarya refused the correction (error {code})."))


def describe_existing(e: dict) -> str:
    """One line about a bill already in the register, for the duplicate warning."""
    by = (e.get("created_by") or {}).get("full_name", "")
    parts = [f"party {e.get('party_code', '?')}", f"amount {e.get('amount', '?')}"]
    if e.get("entry_date"):
        parts.append(f"entered on {e['entry_date']}")
    return ", ".join(parts) + (f" by {by}" if by else "")
