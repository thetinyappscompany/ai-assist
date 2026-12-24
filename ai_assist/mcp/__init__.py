# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""This site's ERPNext, reachable from Claude or ChatGPT.

Everything else in this app answers a question with a model we pay for. This
does not. An MCP client brings its own model, so a call arrives here with the
thinking already done somewhere else, and all that is wanted from us is the
data, in the shape a model can use, under the permissions of whoever connected.

Four decisions are worth knowing before reading the code.

**Who the caller is.** A bearer token issued by this site's own OAuth provider,
which Frappe validates before this module is reached, so `frappe.session.user`
is a real person with real roles. We mint nothing and impersonate nobody. The
flip side is that a connector is exactly as powerful as the user who authorised
it, which is why the setup page tells an admin to make a user for it instead of
connecting as themselves.

**How little we had to build.** Frappe 16 already ships the whole handshake the
MCP authorisation spec asks for: protected-resource metadata, authorisation
server metadata, PKCE, and dynamic client registration. A customer pastes one
URL into Claude and the rest happens without us. What is left for us is this
file: JSON-RPC in, JSON out.

**Stateless.** No session id is issued, so no `Mcp-Session-Id` comes back and
the client is not asked to carry one. Every request stands alone, which is what
a Frappe worker is good at and means nothing to clean up after a client walks
away mid-conversation.

**One request, one JSON answer.** The transport allows an SSE stream instead,
and nothing here needs one: there is no progress to report on a query that takes
80ms, and no server-initiated message we would want to send. A GET therefore
gets 405, which is the documented way to say this server has no stream.
"""

import json
import time

import frappe
from frappe import _
from frappe.utils import cint, now_datetime
from werkzeug.wrappers import Response

from ai_assist import __version__
from ai_assist.mcp import catalogue, execute

# Ours, newest first. A client names the version it wants; we answer with the
# newest of these that is not newer than the one it asked for, and with our
# newest if we have never heard of theirs.
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")

SERVER_NAME = "ai-assist"
SETTINGS = "AI Assist Settings"

# Two things worth being able to pin into a conversation rather than ask for:
# where you are, and what this site keeps. Both are the tools' own answers, so
# they cost nothing to offer and a client that prefers resources to tools finds
# the connector useful rather than empty.
RESOURCES = [
	{
		"uri": "erpnext://context",
		"name": "This site",
		"title": "Site, user and financial year",
		"description": (
			"Who you are signed in as, the default company and every company "
			"you can see, today's date and the open financial year."
		),
		"mimeType": "application/json",
	},
	{
		"uri": "erpnext://doctypes",
		"name": "Document types",
		"title": "What this site keeps",
		"description": (
			"Every kind of document on this site that you have permission to "
			"read, including the ones added for this business."
		),
		"mimeType": "application/json",
	},
]

# Read by the client's model before it calls anything. Short on purpose: the
# tool descriptions carry the detail, and this is the part a client may place in
# a system prompt the user is paying for.
INSTRUCTIONS = (
	"These tools read and write one ERPNext site, as the user who authorised the "
	"connection, so Frappe permissions apply to every call.\n"
	"Use aggregate for any total or count. Never add up rows from list_documents: "
	"that list is capped and the total would be wrong.\n"
	"Documents you create are DRAFTS. There is no tool here that can submit one, "
	"so say that the user must open the draft and submit it themselves."
)


def _json(payload, status=200, headers=None):
	r = Response(json.dumps(payload, default=str), status=status, mimetype="application/json")
	for k, v in (headers or {}).items():
		r.headers[k] = v
	return r


def _result(rid, result):
	return _json({"jsonrpc": "2.0", "id": rid, "result": result})


def _error(rid, code, message, status=200):
	return _json({"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}, status=status)


def _challenge():
	"""401, and where to go to fix it.

	The header is how a client discovers the authorisation server and starts the
	OAuth dance. Frappe adds the same one on a 401 when protected-resource
	metadata is switched on; we write it ourselves so that a connector does not
	silently stop being discoverable because someone cleared a checkbox.
	"""
	url = frappe.utils.get_url("/.well-known/oauth-protected-resource")
	return _json(
		{"jsonrpc": "2.0", "id": None, "error": {"code": -32001, "message": "Authorisation required."}},
		status=401,
		headers={"WWW-Authenticate": f'Bearer resource_metadata="{url}"'},
	)


def _gate():
	"""Why this caller may not proceed, or None.

	Three separate questions, asked in the order that gives the most useful
	answer: is the connector open at all, is this person allowed to use it, and
	have they used it more than this site agreed to.
	"""
	p = catalogue._profile()
	if not p["enabled"]:
		return (
			-32002,
			_(
				"The AI Assist connector is switched off on this site. An administrator "
				"can turn it on from AI Assist setup."
			),
		)

	if p["role"] and p["role"] not in frappe.get_roles():
		# Deliberately names the role. The person reading this is an employee
		# who needs to ask someone for it, not an attacker learning something.
		return (
			-32004,
			_(
				"Your account is not allowed to use the AI Assist connector. Ask an "
				"administrator for the {0} role."
			).format(p["role"]),
		)

	if p["rate_limit"] and _spent(p["rate_limit"]):
		return (
			-32005,
			_(
				"That is {0} connector calls in the last hour, which is this site's "
				"limit. It clears as the hour rolls on."
			).format(p["rate_limit"]),
		)
	return None


def _spent(limit):
	"""Count this user's calls in the current hour; True once over the line.

	An agent in a loop can make thousands of calls without anyone noticing, and
	the person who finds out is whoever is waiting for the site to respond. The
	window is a plain hourly bucket: cheap, and wrong only at the boundary.
	"""
	try:
		key = f"ai_assist:mcp:rate:{frappe.session.user}:{now_datetime().strftime('%Y%m%d%H')}"
		cache = frappe.cache()
		used = cint(cache.get_value(key))
		if used >= limit:
			return True
		cache.set_value(key, used + 1, expires_in_sec=3900)
		return False
	except Exception:
		# A broken cache must not close the door.
		return False


def _negotiate(asked):
	"""The protocol version to run this conversation in."""
	if asked in PROTOCOL_VERSIONS:
		return asked
	return PROTOCOL_VERSIONS[0]


# Open to guests on purpose: without a session the caller gets the sign-in challenge and nothing else.
@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])  # nosemgrep: guest-whitelisted-method
def serve():
	"""One MCP request.

	Guest first and always: an unauthenticated caller learns only that it needs a
	token and where to get one, not whether this site has the connector switched
	on or what it would expose.
	"""
	if frappe.request.method == "GET":
		return _error(None, -32000, "This endpoint takes POST only.", status=405)

	if frappe.session.user in (None, "", "Guest"):
		return _challenge()

	# Frappe parses the body in init_request, before any of this runs, and what
	# it does with the result decides which of the branches below can fire over
	# HTTP. Malformed JSON it refuses itself, with a 417 in its own dialect, so
	# the parse branch is reachable only from a direct caller such as the
	# self-test. A JSON array it keeps, in form_dict["data"], so a batched
	# request does arrive here and is answered properly. A bare scalar it also
	# refuses. Worth knowing before anyone deletes one of these as dead.
	raw = frappe.request.get_data(as_text=True) or ""
	try:
		msg = json.loads(raw) if raw.strip() else {}
	except ValueError:
		return _error(None, -32700, "Parse error.")
	if isinstance(msg, list):
		# Batching left the protocol in 2025-06-18 and we never had it.
		return _error(None, -32600, "This server does not take batched requests.")
	if not isinstance(msg, dict) or not (msg.get("method") or "").strip():
		return _error(None, -32600, "Invalid request: no method.")

	rid = msg.get("id")
	method = (msg.get("method") or "").strip()
	params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

	# A notification has no id and gets no body, only an acknowledgement.
	if rid is None and method.startswith("notifications/"):
		return Response(status=202)

	refusal = _gate()
	if refusal and method != "ping":
		return _error(rid, refusal[0], refusal[1])

	if method == "initialize":
		return _result(
			rid,
			{
				"protocolVersion": _negotiate((params.get("protocolVersion") or "").strip()),
				"capabilities": {
					"tools": {"listChanged": False},
					"prompts": {"listChanged": False},
					"resources": {"listChanged": False, "subscribe": False},
				},
				"serverInfo": {
					"name": SERVER_NAME,
					"title": "AI Assist",
					"version": __version__,
				},
				"instructions": INSTRUCTIONS,
			},
		)

	if method == "ping":
		return _result(rid, {})

	if method == "tools/list":
		try:
			return _result(rid, {"tools": catalogue.tools()})
		except catalogue.NoCatalogue as e:
			return _error(rid, -32003, str(e))

	if method == "tools/call":
		return _call(rid, params)

	if method == "prompts/list":
		try:
			return _result(rid, {"prompts": [_prompt_summary(p) for p in catalogue.prompts()]})
		except catalogue.NoCatalogue as e:
			return _error(rid, -32003, str(e))

	if method == "prompts/get":
		return _prompt(rid, params)

	if method == "resources/list":
		return _result(rid, {"resources": RESOURCES})

	if method == "resources/templates/list":
		return _result(rid, {"resourceTemplates": []})

	if method == "resources/read":
		return _read_resource(rid, params)

	return _error(rid, -32601, f"Unknown method {method}.")


def _call(rid, params):
	"""tools/call: check it is allowed, run it, log it, answer."""
	name = (params.get("name") or "").strip()
	args = params.get("arguments")
	if args is None:
		args = {}
	if not isinstance(args, dict):
		return _error(rid, -32602, "arguments must be an object.")

	try:
		offered = {t.get("name") for t in catalogue.tools()}
	except catalogue.NoCatalogue as e:
		return _error(rid, -32003, str(e))

	# tools() has already dropped the writes on a read-only connector, so a name
	# that is missing here may simply be one this site does not offer. Say which,
	# or the model will keep trying.
	if name not in offered:
		# Asked a second time, and a second time it may have nothing to say. A
		# tool we cannot place is then simply unknown, which is the answer below.
		try:
			published = {t.get("name") for t in (catalogue.catalogue().get("tools") or [])}
		except catalogue.NoCatalogue:
			published = set()
		if name in published:
			return _error(
				rid,
				-32006,
				_(
					"{0} is not available: this connector is read-only. Nothing on this "
					"site can be created or changed through it."
				).format(name),
			)
		return _error(rid, -32602, f"Unknown tool {name}.")

	limited = _limited_doctype(args, tool=name)
	if limited:
		return _error(rid, -32006, limited)

	started = time.monotonic()
	text, failed = execute.run(name, args)
	_log(name, args, text, failed, int((time.monotonic() - started) * 1000))

	# A tool that could not do its job reports that inside its own result, so
	# the model reads the reason and can try something else. Only the protocol
	# failing is a protocol error.
	out = {"content": _content(text), "isError": bool(failed)}
	parsed = _parsed(text)
	if parsed is not None and not failed:
		# Both forms, deliberately. The text is what a model reads; the parsed
		# copy is what a client can total, chart or put in a table without
		# asking a model to retype numbers it already has.
		out["structuredContent"] = parsed
	return _result(rid, out)


# Where a tool call can name a field: each of these can reach through a link,
# or into a document's rows, and so read a document type nobody named.
_NAMES_FIELDS = ("fields", "filters", "order_by", "group_by", "sum_fields")


def _strings(value):
	"""Every piece of text in a tool argument, keys included."""
	if isinstance(value, str):
		yield value
	elif isinstance(value, dict):
		for key, inner in value.items():
			yield from _strings(key)
			yield from _strings(inner)
	elif isinstance(value, (list, tuple)):
		for inner in value:
			yield from _strings(inner)


def _reaches_elsewhere(args, asked):  # nosemgrep: overusing-args
	"""True when a field or filter reads some other document type than the one asked for."""
	for key in _NAMES_FIELDS[:1] + _NAMES_FIELDS[2:]:
		for text in _strings(args.get(key)):
			# "customer.territory" follows a link, "items.item_code" and a
			# backticked table name read the rows.
			if "." in text or "`" in text:
				return True
	filters = args.get("filters")
	if isinstance(filters, str) and filters.strip():
		try:
			filters = json.loads(filters)
		except ValueError:
			# Not something we can read, so not something we can vouch for.
			return True
	if isinstance(filters, dict):
		return any("." in str(key) or "`" in str(key) for key in filters)
	for row in filters if isinstance(filters, (list, tuple)) else []:
		if not isinstance(row, (list, tuple)):
			continue
		# [doctype, field, operator, value] names its own document type.
		if len(row) >= 4 and str(row[0]) != asked:
			return True
		named = row[1] if len(row) >= 4 else (row[0] if row else "")
		if "." in str(named) or "`" in str(named):
			return True
	return False


# `args` is the arguments object of a tool call, named the way the protocol names it.
def _limited_doctype(args, tool=None):  # nosemgrep: overusing-args
	"""Why this site will not let the connector near that doctype, or None.

	An allowlist is a blunter instrument than permissions and that is the point:
	an admin can hand out a connector that only ever touches invoices and
	payments, without rebuilding anybody's roles to achieve it.

	So it has to hold for every way a document type can be read, not only for
	the argument called `doctype`: a report reads the type it is about, and a
	field or a filter can follow a link into another.
	"""
	allowed = catalogue._profile()["doctypes"]
	if not allowed:
		return None
	listed = ", ".join(allowed)
	asked = (args.get("doctype") or "").strip()
	if asked and asked not in allowed:
		return _("This connector is limited to {0}, so it cannot read or change {1}.").format(listed, asked)
	if tool == "run_report":
		report = (args.get("report_name") or "").strip()
		about = frappe.db.get_value("Report", report, "ref_doctype") if report else None
		if not about or about not in allowed:
			return _("This connector is limited to {0}, so it cannot run the report {1}.").format(
				listed, report or "?"
			)
	if tool == "list_reports" and not asked:
		return _("This connector is limited to {0}. Ask for the reports of one of those.").format(listed)
	if asked and _reaches_elsewhere(args, asked):
		return _(
			"This connector is limited to {0}, so a field or filter may not reach into another "
			"document type. Use the fields of {1} itself."
		).format(listed, asked)
	return None


def _parsed(text):
	"""The tool's own JSON, if that is what it produced."""
	try:
		value = json.loads(text)
	except (TypeError, ValueError):
		return None
	# A bare list or number is not a valid structuredContent payload.
	return value if isinstance(value, dict) else None


def _content(text):
	"""The content blocks for one tool result.

	A document that was just created or commented on gets a resource_link beside
	the text, so a client can show it as something to open rather than leaving a
	URL buried in JSON for the model to repeat, or not.
	"""
	blocks = [{"type": "text", "text": text}]
	parsed = _parsed(text) or {}
	url, doctype, docname = parsed.get("url"), parsed.get("doctype"), parsed.get("name")
	if url and doctype and docname:
		blocks.append(
			{
				"type": "resource_link",
				"uri": url,
				"name": f"{doctype} {docname}",
				"description": _("Open {0} {1} in ERPNext").format(doctype, docname),
				"mimeType": "text/html",
			}
		)
	return blocks


def _prompt_summary(p):
	"""What the protocol carries: no template, and no defaults.

	The template is the instruction we wrote and the client has no use for it
	until the prompt is actually picked; the defaults are ours to apply. Sending
	either would be sending working parts of the product to a place that only
	needs to draw a menu.
	"""
	return {
		"name": p.get("name"),
		"title": p.get("title"),
		"description": p.get("description"),
		"arguments": [
			{"name": a.get("name"), "description": a.get("description"), "required": bool(a.get("required"))}
			for a in (p.get("arguments") or [])
		],
	}


def _prompt(rid, params):
	"""prompts/get: one filled-in instruction, ready to send."""
	name = (params.get("name") or "").strip()
	given = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}

	try:
		found = next((p for p in catalogue.prompts() if p.get("name") == name), None)
	except catalogue.NoCatalogue as e:
		return _error(rid, -32003, str(e))
	if not found:
		return _error(rid, -32602, f"Unknown prompt {name}.")

	values = {}
	for a in found.get("arguments") or []:
		key = a.get("name")
		value = (given.get(key) or "").strip() if isinstance(given.get(key), str) else given.get(key)
		if not value:
			if a.get("required"):
				return _error(rid, -32602, f"{key} is required for this prompt.")
			value = a.get("default") or ""
		values[key] = value

	try:
		text = (found.get("template") or "").format(**values)
	except KeyError as e:
		# A template referring to an argument it does not declare is our bug,
		# not the caller's, and it should read like one.
		return _error(rid, -32603, f"This prompt is misconfigured: missing {e}.")

	return _result(
		rid,
		{
			"description": found.get("description"),
			"messages": [{"role": "user", "content": {"type": "text", "text": text}}],
		},
	)


def _read_resource(rid, params):
	"""resources/read: the same answers the tools give, under a URI."""
	uri = (params.get("uri") or "").strip()
	if uri == "erpnext://context":
		text, failed = execute.run("get_context", {})
	elif uri == "erpnext://doctypes":
		text, failed = execute.run("list_doctypes", {"limit": 100})
	else:
		return _error(rid, -32602, f"Unknown resource {uri}.")
	if failed:
		return _error(rid, -32603, "That could not be read.")
	return _result(rid, {"contents": [{"uri": uri, "mimeType": "application/json", "text": text}]})


def _log(name, args, text, failed, duration_ms):
	"""One AI Call Log row per tool call, which is this connector's audit trail.

	Metered but free: `kind` is tool and no model is named, so the control plane
	prices the row at nothing, which is right, because a connector call spends
	none of our tokens. The client's own name goes in `agent`, the field that
	otherwise records which agent of ours answered; here the answer came from
	somebody else's model and knowing whose is the useful thing to keep.
	"""
	from ai_assist.ai import telemetry

	client = (frappe.get_request_header("User-Agent") or "")[:80]
	telemetry.set_context(channel="MCP", user=frappe.session.user, agent=client or None)
	try:
		telemetry.log_call(
			kind="tool",
			provider="mcp",
			prompt=json.dumps({"tool": name, "arguments": args}, default=str)[:4000],
			result={"text": text, "tool_calls": [{"name": name}]},
			duration_ms=duration_ms,
			status="Failed" if failed else "Success",
			error=text if failed else None,
		)
	finally:
		telemetry.clear_context()
