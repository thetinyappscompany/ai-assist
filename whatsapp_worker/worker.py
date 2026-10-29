#!/usr/bin/env python3
"""AI Assist WhatsApp worker — the Python replacement for the Go node.

Same contract as before, so nothing in Frappe changes:

    POST /session/{id}/connect   start (or resume) a session; returns a QR
    POST /session/{id}/send      send a text message
    POST /session/{id}/logout    unlink and forget the session
    GET  /session/{id}/status    connection state
    GET  /health                 process + session summary

It binds to localhost only and every endpoint requires the shared node secret,
because anything that can reach it can send as any paired number.

Why a separate process at all: a WhatsApp session is a long-lived websocket.
Frappe's web workers restart every few thousand requests and are killed at the
request timeout, so the session cannot live inside gunicorn whatever language
it is written in. It also gets its own virtualenv — neonize needs protobuf 7,
while the bench pins 6 for the Google Cloud libraries.
"""

import json
import logging
import os
import random
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import requests
from neonize.client import NewClient
from neonize.events import ConnectedEv, DisconnectedEv, LoggedOutEv, MessageEv, PairStatusEv
from neonize.utils import build_jid

log = logging.getLogger("wa-worker")

LISTEN = os.environ.get("WA_LISTEN", "127.0.0.1:8088")
FRAPPE = os.environ.get("WA_FRAPPE_URL", "http://127.0.0.1:8000").rstrip("/")
SECRET = os.environ.get("WA_NODE_SECRET", "")
STORE = os.environ.get("WA_STORE", "/home/frappe/wa-sessions")

MIN_SEND_GAP = 4.0  # seconds between sends on one number, before jitter


class Session:
    """One paired WhatsApp number."""

    def __init__(self, sid):
        self.id = sid
        self.qr = ""
        self.phone = ""
        self.connected = False
        self.client = None
        self._last_send = 0.0
        self._send_lock = threading.Lock()

    def pace(self):
        """Space sends out, with jitter. Machine-regular traffic is itself a
        signal to WhatsApp's abuse detection."""
        with self._send_lock:
            gap = MIN_SEND_GAP + random.uniform(0, 2)
            wait = gap - (time.time() - self._last_send)
            if wait > 0:
                time.sleep(wait)
            self._last_send = time.time()


SESSIONS = {}
LOCK = threading.Lock()


def post(path, payload):
    """Hand an event back to Frappe. Never raises into the receive loop."""
    try:
        r = requests.post(
            f"{FRAPPE}{path}",
            json=payload,
            headers={"X-Node-Secret": SECRET, "Content-Type": "application/json"},
            timeout=30,
        )
        if r.status_code >= 400:
            log.warning("post %s: HTTP %s %s", path, r.status_code, r.text[:200])
    except requests.RequestException as e:
        log.warning("post %s: %s", path, e)


def notify(**kw):
    post("/api/method/ai_assist.whatsapp.api.session_event", kw)


def _digits(s):
    return "".join(c for c in str(s or "") if c.isdigit())


def start_session(sid, want_qr=True):
    """Create the client, wire its events, and connect in a background thread."""
    with LOCK:
        s = SESSIONS.get(sid)
        if s and s.connected:
            return s
        s = Session(sid)
        SESSIONS[sid] = s

    os.makedirs(STORE, exist_ok=True)
    client = NewClient(os.path.join(STORE, f"{sid}.db"))
    s.client = client

    @client.event(ConnectedEv)
    def _on_connected(cl, e):
        s.connected = True
        s.qr = ""
        try:
            s.phone = _digits(cl.get_me().JID.User)
        except Exception:
            pass
        log.info("session %s connected (%s)", sid, s.phone)
        notify(instance=sid, status="Connected", phone_number=s.phone, qr="")

    @client.event(PairStatusEv)
    def _on_pair(cl, e):
        try:
            s.phone = _digits(e.ID.User)
        except Exception:
            pass
        notify(instance=sid, status="Connected", phone_number=s.phone, qr="")

    @client.event(DisconnectedEv)
    def _on_disconnected(cl, e):
        s.connected = False
        notify(instance=sid, status="Disconnected")

    @client.event(LoggedOutEv)
    def _on_logged_out(cl, e):
        s.connected = False
        notify(instance=sid, status="Disconnected")

    @client.event(MessageEv)
    def _on_message(cl, e):
        try:
            info = e.Info
            if info.MessageSource.IsFromMe:
                return  # our own echoes are logged by the send path
            msg = e.Message
            text = msg.conversation or ""
            if not text and msg.extendedTextMessage.text:
                text = msg.extendedTextMessage.text
            kind, mime, fname = "text", "", ""
            if msg.imageMessage.mimetype:
                kind, mime = "image", msg.imageMessage.mimetype
                text = text or msg.imageMessage.caption
            elif msg.documentMessage.mimetype:
                kind = "document"
                mime, fname = msg.documentMessage.mimetype, msg.documentMessage.fileName
            elif msg.audioMessage.mimetype:
                kind, mime = "audio", msg.audioMessage.mimetype

            post("/api/method/ai_assist.whatsapp.api.incoming", {
                "instance": sid,
                "id": info.ID,
                "from": _digits(info.MessageSource.Sender.User),
                "to": _digits(info.MessageSource.Chat.User),
                "type": kind,
                "text": text,
                "mime": mime,
                "file_name": fname,
                "push_name": info.Pushname,
                "is_group": bool(info.MessageSource.IsGroup),
            })
        except Exception:
            log.exception("failed handling an inbound message")

    # The pairing code arrives through its own callback, and it must be
    # registered BEFORE connect() or the first code is missed entirely.
    def _on_qr(cl, raw):
        code = raw.decode() if isinstance(raw, (bytes, bytearray)) else str(raw)
        s.qr = code
        log.info("session %s: pairing code issued", sid)
        notify(instance=sid, status="Pairing", qr=code)

    # NewClient exposes it as client.qr(...) (an alias of event.qr); registering
    # on event directly leaves neonize's default printer in place.
    try:
        client.qr(_on_qr)
    except Exception:
        try:
            client.event.qr(_on_qr)
        except Exception:
            log.exception("could not register the QR handler for %s", sid)

    def run():
        try:
            client.connect()           # blocks for the life of the session
        except Exception:
            log.exception("session %s ended", sid)
            s.connected = False

    threading.Thread(target=run, daemon=True, name=f"wa-{sid}").start()

    if want_qr:
        for _ in range(40):            # give the code a moment to arrive
            if s.qr or s.connected:
                break
            time.sleep(0.5)
    return s


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _auth(self):
        got = self.headers.get("X-Node-Secret") or ""
        if not SECRET or not secrets.compare_digest(got, SECRET):
            self._json(401, {"error": "unauthorized"})
            return False
        return True

    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return {}

    def do_GET(self):
        if not self._auth():
            return
        if self.path == "/health":
            with LOCK:
                return self._json(200, {"ok": True, "sessions": {
                    k: ("connected" if v.connected else "disconnected") for k, v in SESSIONS.items()}})
        parts = self.path.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "session" and parts[2] == "status":
            s = SESSIONS.get(parts[1])
            if not s:
                return self._json(200, {"status": "Disconnected"})
            return self._json(200, {
                "status": "Connected" if s.connected else ("Pairing" if s.qr else "Disconnected"),
                "phone_number": s.phone, "qr": s.qr})
        self._json(404, {"error": "not found"})

    def do_POST(self):
        if not self._auth():
            return
        parts = self.path.strip("/").split("/")
        if len(parts) != 3 or parts[0] != "session":
            return self._json(404, {"error": "not found"})
        sid, action = parts[1], parts[2]

        if action == "connect":
            s = start_session(sid)
            return self._json(200, {
                "status": "Connected" if s.connected else "Pairing",
                "qr": s.qr, "already": s.connected})

        if action == "send":
            body = self._body()
            s = SESSIONS.get(sid)
            if not s or not s.connected:
                return self._json(409, {"error": "session not connected"})
            to = _digits(body.get("to"))
            if len(to) < 8:
                return self._json(400, {"error": "recipient must be a full international number"})
            s.pace()
            try:
                res = s.client.send_message(build_jid(to), body.get("text") or "")
                return self._json(200, {"ok": True, "id": getattr(res, "ID", "")})
            except Exception as e:
                if "463" in str(e):
                    notify(instance=sid, restricted=True,
                           detail="reachout timelock (463): messages to new contacts are being refused")
                    return self._json(429, {"error": str(e), "restricted": True})
                return self._json(502, {"error": str(e)[:300]})

        if action == "logout":
            s = SESSIONS.pop(sid, None)
            if s and s.client:
                try:
                    s.client.logout()
                except Exception:
                    pass
            notify(instance=sid, status="Disconnected", qr="")
            return self._json(200, {"ok": True})

        self._json(404, {"error": "unknown action"})


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not SECRET:
        raise SystemExit("WA_NODE_SECRET is required — refusing to start an unauthenticated worker")
    os.makedirs(STORE, exist_ok=True)

    # Bring previously paired sessions back up; without this a restart silently
    # stops delivering messages.
    for f in sorted(os.listdir(STORE)):
        if f.endswith(".db"):
            sid = f[:-3]
            log.info("restoring session %s", sid)
            try:
                start_session(sid, want_qr=False)
            except Exception:
                log.exception("restore %s failed", sid)

    host, _, port = LISTEN.partition(":")
    srv = ThreadingHTTPServer((host, int(port or 8088)), Handler)
    log.info("wa-worker listening on %s (frappe: %s, store: %s)", LISTEN, FRAPPE, STORE)
    srv.serve_forever()


if __name__ == "__main__":
    main()
