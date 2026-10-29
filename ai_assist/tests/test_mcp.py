"""Tests for the connector: the protocol it speaks, and the one thing it cannot do.

The protocol half is here because a connector is wired up once, by hand, inside
somebody else's product. If `initialize` answers wrongly, the customer sees "could
not connect" in Claude and has nothing to read and nobody to ask.

The other half is the submit gate. This app was rewritten once to move the rule
"a model may draft but never submit" off the customer's site, because a customer
is Administrator there and could edit it. The connector brings an executor back
onto that site, so the guarantee is now a property of a dispatcher that has no
submit branch. That is worth a test that fails loudly if anyone ever adds one.
"""

import json
import unittest
from unittest import mock

import frappe

from ai_assist import mcp
from ai_assist.mcp import catalogue, execute


class _Req:
	"""Just enough of a werkzeug request for serve() and frappe.utils.get_url."""

	def __init__(self, method="POST", body=b"", ua="test-client/1.0"):
		self.method = method
		self._body = body
		self.headers = {"User-Agent": ua}
		self.host = "test.localhost"

	def get_data(self, as_text=False):
		return self._body.decode() if as_text else self._body


BASE_PROFILE = {"enabled": True, "read_only": False, "role": None,
                "doctypes": [], "rate_limit": 0}


def _post(payload, user="jane@example.com", **profile):
	"""Drive serve() once and give back (response, parsed body)."""
	body = payload if isinstance(payload, (bytes, str)) else json.dumps(payload)
	if isinstance(body, str):
		body = body.encode()

	frappe.local.request = _Req(body=body)
	frappe.local.session = frappe._dict(user=user, data=frappe._dict())

	with mock.patch.object(catalogue, "_profile", return_value=dict(BASE_PROFILE, **profile)):
		res = mcp.serve()

	raw = res.get_data(as_text=True)
	return res, (json.loads(raw) if raw else None)


class TestProtocol(unittest.TestCase):
	def test_an_unauthenticated_caller_is_told_where_to_sign_in(self):
		res, body = _post({"jsonrpc": "2.0", "id": 1, "method": "initialize"},
		                  user="Guest")
		self.assertEqual(res.status_code, 401)
		# Without this header the client has no way to start the OAuth dance,
		# and the connector simply fails to add.
		self.assertIn("oauth-protected-resource", res.headers["WWW-Authenticate"])

	def test_an_unauthenticated_caller_learns_nothing_else(self):
		# Not whether the connector is on, not what it would expose.
		res, body = _post({"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
		                  user="Guest", enabled=False)
		self.assertEqual(res.status_code, 401)

	def test_initialize_agrees_on_a_version_we_speak(self):
		res, body = _post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
		                   "params": {"protocolVersion": "2025-03-26"}})
		self.assertEqual(body["result"]["protocolVersion"], "2025-03-26")
		self.assertEqual(body["result"]["capabilities"]["tools"], {"listChanged": False})

	def test_initialize_falls_back_to_our_newest(self):
		res, body = _post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
		                   "params": {"protocolVersion": "1999-01-01"}})
		self.assertEqual(body["result"]["protocolVersion"], mcp.PROTOCOL_VERSIONS[0])

	def test_a_notification_is_acknowledged_with_no_body(self):
		res, body = _post({"jsonrpc": "2.0", "method": "notifications/initialized"})
		self.assertEqual(res.status_code, 202)
		self.assertIsNone(body)

	def test_get_is_refused_because_there_is_no_stream(self):
		frappe.local.request = _Req(method="GET")
		frappe.local.session = frappe._dict(user="jane@example.com", data=frappe._dict())
		res = mcp.serve()
		self.assertEqual(res.status_code, 405)

	def test_a_disabled_connector_says_so(self):
		res, body = _post({"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
		                  enabled=False)
		self.assertEqual(body["error"]["code"], -32002)

	def test_a_request_with_no_method_is_refused(self):
		res, body = _post({"jsonrpc": "2.0", "id": 9})
		self.assertEqual(body["error"]["code"], -32600)

	def test_ping_answers_even_when_the_caller_is_barred(self):
		# So a client that is not allowed in stays connected and keeps showing
		# the reason, instead of dropping the connector and losing it.
		res, body = _post({"jsonrpc": "2.0", "id": 10, "method": "ping"},
		                  role="Accounts Manager")
		self.assertEqual(body["result"], {})

	def test_unparseable_json_is_a_parse_error(self):
		res, body = _post(b"{not json")
		self.assertEqual(body["error"]["code"], -32700)

	def test_batches_are_refused_rather_than_half_handled(self):
		res, body = _post([{"jsonrpc": "2.0", "id": 1, "method": "ping"}])
		self.assertEqual(body["error"]["code"], -32600)

	def test_an_unknown_method_is_an_unknown_method(self):
		res, body = _post({"jsonrpc": "2.0", "id": 3, "method": "tools/invent"})
		self.assertEqual(body["error"]["code"], -32601)

	def test_ping_answers(self):
		res, body = _post({"jsonrpc": "2.0", "id": 4, "method": "ping"})
		self.assertEqual(body["result"], {})

	def test_the_role_gate_names_the_role_to_ask_for(self):
		res, body = _post({"jsonrpc": "2.0", "id": 11, "method": "tools/list"},
		                  role="Accounts Manager")
		self.assertEqual(body["error"]["code"], -32004)
		self.assertIn("Accounts Manager", body["error"]["message"])

	def test_the_hourly_limit_refuses_rather_than_slows(self):
		with mock.patch.object(mcp, "_spent", return_value=True):
			res, body = _post({"jsonrpc": "2.0", "id": 12, "method": "tools/list"},
			                  rate_limit=5)
		self.assertEqual(body["error"]["code"], -32005)

	def test_a_tool_outside_the_catalogue_is_never_executed(self):
		called = []
		with mock.patch.object(catalogue, "tools", return_value=[{"name": "aggregate"}]):
			with mock.patch.object(execute, "run",
			                       side_effect=lambda *a: called.append(a) or ("", False)):
				res, body = _post({
					"jsonrpc": "2.0", "id": 5, "method": "tools/call",
					"params": {"name": "submit_record", "arguments": {}},
				})
		self.assertEqual(body["error"]["code"], -32602)
		self.assertEqual(called, [])

	def test_a_failing_tool_is_a_result_not_a_protocol_error(self):
		# The model has to be able to read the reason and try something else.
		with mock.patch.object(catalogue, "tools", return_value=[{"name": "aggregate"}]):
			with mock.patch.object(execute, "run", return_value=('{"error":"no such field"}', True)):
				with mock.patch.object(mcp, "_log"):
					res, body = _post({
						"jsonrpc": "2.0", "id": 6, "method": "tools/call",
						"params": {"name": "aggregate", "arguments": {"doctype": "Sales Invoice"}},
					})
		self.assertNotIn("error", body)
		self.assertTrue(body["result"]["isError"])
		self.assertIn("no such field", body["result"]["content"][0]["text"])


class TestNoSubmit(unittest.TestCase):
	def test_the_dispatcher_has_no_submit_branch(self):
		text, failed = execute.run("submit_record", {"doctype": "Sales Invoice",
		                                             "name": "SINV-0001"})
		self.assertTrue(failed)
		self.assertIn("no tool called", json.loads(text)["error"])

	def test_docstatus_cannot_be_smuggled_in(self):
		cleaned = execute._clean({"customer": "A", "docstatus": 1, "name": "X",
		                          "owner": "root@example.com"})
		self.assertEqual(cleaned, {"customer": "A"})

	def test_credentials_are_not_readable_through_the_connector(self):
		for doctype in ("AI Assist Settings", "OAuth Bearer Token", "Email Account"):
			text, failed = execute.run("get_document", {"doctype": doctype, "name": "x"})
			self.assertTrue(failed, doctype)
			self.assertIn("credentials", json.loads(text)["error"], doctype)

	def test_the_connector_may_not_grant_itself_roles(self):
		text, failed = execute.run("create_record", {"doctype": "User",
		                                             "data": {"email": "x@y.z"}})
		self.assertTrue(failed)
		self.assertIn("may not create", json.loads(text)["error"])


class TestCatalogue(unittest.TestCase):
	def test_a_stale_list_beats_no_list(self):
		# The customer wired this into Claude last week; an outage here must not
		# look to them like a product that lost its features.
		stored = {"tools": [{"name": "aggregate",
		                     "annotations": {"readOnlyHint": True}}], "prompts": []}
		with mock.patch.object(catalogue, "_stored", return_value=(stored, None)):
			with mock.patch("ai_assist.ai.brain.mcp_catalogue",
			                side_effect=RuntimeError("unreachable")):
				self.assertEqual(catalogue.catalogue(), stored)

	def test_a_site_that_never_fetched_one_says_why(self):
		with mock.patch.object(catalogue, "_stored", return_value=(None, None)):
			with mock.patch("ai_assist.ai.brain.mcp_catalogue",
			                side_effect=RuntimeError("not connected yet")):
				with self.assertRaises(catalogue.NoCatalogue) as caught:
					catalogue.catalogue()
		self.assertIn("not connected", str(caught.exception))

	def test_a_fresh_fetch_is_stored(self):
		fetched = {"tools": [{"name": "list_documents"}], "prompts": [{"name": "p"}]}
		with mock.patch.object(catalogue, "_stored", return_value=(None, None)):
			with mock.patch("ai_assist.ai.brain.mcp_catalogue", return_value=fetched):
				with mock.patch.object(catalogue, "_store") as stored:
					self.assertEqual(catalogue.catalogue(), fetched)
		stored.assert_called_once_with(fetched)

	def test_a_list_stored_before_prompts_existed_still_reads(self):
		# Written by an earlier version of this app; upgrading must not empty
		# the connector until the next fetch.
		with mock.patch.object(frappe.db, "get_single_value",
		                       side_effect=lambda dt, f, **kw: (
		                           json.dumps([{"name": "aggregate"}])
		                           if f == "mcp_catalogue" else None)):
			stored, _on = catalogue._stored()
		self.assertEqual(stored, {"tools": [{"name": "aggregate"}], "prompts": []})


class TestReadOnlyConnector(unittest.TestCase):
	"""A site can hand out a connector that cannot write, whatever the roles say."""

	TOOLS = [
		{"name": "aggregate", "annotations": {"readOnlyHint": True}},
		{"name": "create_record", "annotations": {"readOnlyHint": False}},
	]

	def test_the_write_tools_are_not_offered(self):
		with mock.patch.object(catalogue, "catalogue",
		                       return_value={"tools": self.TOOLS, "prompts": []}):
			with mock.patch.object(catalogue, "_profile",
			                       return_value=dict(BASE_PROFILE, read_only=True)):
				self.assertEqual([t["name"] for t in catalogue.tools()], ["aggregate"])

	def test_asking_for_one_anyway_is_told_why_not(self):
		with mock.patch.object(catalogue, "catalogue",
		                       return_value={"tools": self.TOOLS, "prompts": []}):
			res, body = _post({
				"jsonrpc": "2.0", "id": 1, "method": "tools/call",
				"params": {"name": "create_record", "arguments": {"doctype": "ToDo"}},
			}, read_only=True)
		self.assertEqual(body["error"]["code"], -32006)
		self.assertIn("read-only", body["error"]["message"])

	def test_a_name_nobody_publishes_is_still_simply_unknown(self):
		with mock.patch.object(catalogue, "catalogue",
		                       return_value={"tools": self.TOOLS, "prompts": []}):
			res, body = _post({
				"jsonrpc": "2.0", "id": 2, "method": "tools/call",
				"params": {"name": "submit_record", "arguments": {}},
			}, read_only=True)
		self.assertEqual(body["error"]["code"], -32602)


class TestDoctypeAllowlist(unittest.TestCase):
	def test_a_doctype_off_the_list_is_refused_before_it_runs(self):
		with mock.patch.object(catalogue, "_profile",
		                       return_value=dict(BASE_PROFILE,
		                                         doctypes=["Sales Invoice"])):
			self.assertIsNone(mcp._limited_doctype({"doctype": "Sales Invoice"}))
			self.assertIn("Customer", mcp._limited_doctype({"doctype": "Customer"}))

	def test_an_empty_list_limits_nothing(self):
		with mock.patch.object(catalogue, "_profile", return_value=dict(BASE_PROFILE)):
			self.assertIsNone(mcp._limited_doctype({"doctype": "Anything At All"}))


class TestResults(unittest.TestCase):
	def test_a_json_answer_is_offered_in_parsed_form_too(self):
		blocks = mcp._content('{"count": 23}')
		self.assertEqual(blocks[0]["type"], "text")
		self.assertEqual(mcp._parsed('{"count": 23}'), {"count": 23})

	def test_a_bare_list_is_not_structured_content(self):
		# structuredContent must be an object; a list would make a client throw.
		self.assertIsNone(mcp._parsed("[1, 2, 3]"))
		self.assertIsNone(mcp._parsed("not json at all"))

	def test_a_created_document_comes_with_something_to_open(self):
		text = json.dumps({"doctype": "ToDo", "name": "abc",
		                   "url": "https://site/app/todo/abc"})
		kinds = [b["type"] for b in mcp._content(text)]
		self.assertEqual(kinds, ["text", "resource_link"])

	def test_an_oversized_answer_stays_valid_json(self):
		# The whole point: a model handed half an object invents the rest.
		rows = [{"name": f"ROW-{i:05d}", "padding": "x" * 200} for i in range(400)]
		text = execute._fit({"returned": len(rows), "data": rows}, "narrow it")
		parsed = json.loads(text)
		self.assertTrue(parsed["truncated"])
		self.assertLess(len(parsed["data"]), 400)
		self.assertIn("left out", parsed["note"])
		self.assertLessEqual(len(text), execute.MAX_RESULT_CHARS)

	def test_a_small_answer_is_left_alone(self):
		text = execute._fit({"count": 2})
		self.assertEqual(json.loads(text), {"count": 2})


class TestPrompts(unittest.TestCase):
	PROMPTS = [{
		"name": "who_owes_me",
		"title": "Who owes me money",
		"description": "d",
		"arguments": [{"name": "company", "description": "c",
		               "required": False, "default": "my default company"}],
		"template": "owed at {company}",
	}, {
		"name": "customer_history",
		"title": "One customer",
		"description": "d",
		"arguments": [{"name": "customer", "description": "c", "required": True,
		               "default": ""}],
		"template": "all about {customer}",
	}]

	def test_the_menu_carries_no_working_parts(self):
		summary = mcp._prompt_summary(self.PROMPTS[0])
		self.assertNotIn("template", summary)
		self.assertNotIn("default", summary["arguments"][0])

	def test_an_optional_argument_falls_back_to_its_default(self):
		with mock.patch.object(catalogue, "prompts", return_value=self.PROMPTS):
			res, body = _post({"jsonrpc": "2.0", "id": 1, "method": "prompts/get",
			                   "params": {"name": "who_owes_me", "arguments": {}}})
		self.assertEqual(body["result"]["messages"][0]["content"]["text"],
		                 "owed at my default company")

	def test_a_given_argument_wins(self):
		with mock.patch.object(catalogue, "prompts", return_value=self.PROMPTS):
			res, body = _post({"jsonrpc": "2.0", "id": 2, "method": "prompts/get",
			                   "params": {"name": "who_owes_me",
			                              "arguments": {"company": "Acme"}}})
		self.assertEqual(body["result"]["messages"][0]["content"]["text"], "owed at Acme")

	def test_a_missing_required_argument_is_refused(self):
		with mock.patch.object(catalogue, "prompts", return_value=self.PROMPTS):
			res, body = _post({"jsonrpc": "2.0", "id": 3, "method": "prompts/get",
			                   "params": {"name": "customer_history", "arguments": {}}})
		self.assertEqual(body["error"]["code"], -32602)

	def test_an_unknown_prompt_is_refused(self):
		with mock.patch.object(catalogue, "prompts", return_value=self.PROMPTS):
			res, body = _post({"jsonrpc": "2.0", "id": 4, "method": "prompts/get",
			                   "params": {"name": "nope"}})
		self.assertEqual(body["error"]["code"], -32602)


class TestResources(unittest.TestCase):
	def test_both_resources_are_listed(self):
		res, body = _post({"jsonrpc": "2.0", "id": 1, "method": "resources/list"})
		self.assertEqual([r["uri"] for r in body["result"]["resources"]],
		                 ["erpnext://context", "erpnext://doctypes"])

	def test_a_resource_reads_through_the_same_tool(self):
		with mock.patch.object(execute, "run", return_value=('{"user": "a@b.c"}', False)):
			res, body = _post({"jsonrpc": "2.0", "id": 2, "method": "resources/read",
			                   "params": {"uri": "erpnext://context"}})
		self.assertEqual(body["result"]["contents"][0]["mimeType"], "application/json")

	def test_an_unknown_uri_is_refused(self):
		res, body = _post({"jsonrpc": "2.0", "id": 3, "method": "resources/read",
		                   "params": {"uri": "erpnext://nope"}})
		self.assertEqual(body["error"]["code"], -32602)
