# WhatsApp worker (Python)

Replaces the Go node. Same HTTP contract, so nothing in the Frappe app changes.

## Why it is a separate process with its own venv

A WhatsApp session is a long-lived websocket. Frappe's web workers restart every
few thousand requests and are killed at the request timeout, so the session
cannot live inside gunicorn — in **any** language. That constraint is about the
process model, not about Go, Python or Node.

It also needs its own virtualenv: neonize requires protobuf 7, while the bench
pins protobuf 6 for the Google Cloud libraries another app depends on.

## Run

```bash
WA_NODE_SECRET=<same as site_config wa_gateway_node_secret> \
WA_FRAPPE_URL=http://your-site:8000 \
WA_STORE=/home/frappe/wa-sessions \
WA_LISTEN=127.0.0.1:8088 \
./venv/bin/python worker.py
```

Sessions are stored as `<instance>.db` under `WA_STORE` and restored on boot.
Put that directory on a backed-up volume — losing it means every number
re-scans its QR.
