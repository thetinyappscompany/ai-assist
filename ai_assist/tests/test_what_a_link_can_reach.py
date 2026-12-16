# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Nothing that changes this site answers to a link.

Frappe checks the CSRF token on a POST and on nothing else. A browser that is
signed in sends its session along when its owner follows a link, so a method
that answers to GET can be run for them by anyone able to get a link in front
of them: an email, a chat message, a page that redirects. The caller never sees
the reply, but for a method that writes that is no comfort. The Builder did
exactly this once. One link staged a change and a second applied it.

So a whitelisted method either only reads, and is named below, or it takes POST
only. A new method fails this test until somebody decides which it is.

Nothing here touches the network or the database.
"""

import ast
import os
import unittest

import frappe

from ai_assist import api
from ai_assist.builder import api as builder
from ai_assist.mcp import probe


def allowed(method):
	"""The HTTP verbs Frappe lets `method` be called with. A list or a tuple, by Frappe version."""
	return list(frappe.allowed_http_methods_for_whitelisted_func[method])


APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Every method a GET may reach, and why that is safe: it reads, or it is not
# signed in with a browser session at all.
ONLY_READS = {
	# The alert form asking which fields a document has, for its condition.
	"ai_assist/doctype/ai_assist_alert/ai_assist_alert.py:fields_for",
	# And which kinds of document an alert can be about.
	"ai_assist/doctype/ai_assist_alert/ai_assist_alert.py:watchable",
	# What the account holds and what a top-up would cost. Nothing is bought.
	"ai/billing.py:account",
	"ai/billing.py:quote",
	"ai/billing.py:usage",
	"ai/enrol.py:status",
	"ai/licence.py:portal_url",
	# What the /assist page and the widget draw before anything is asked.
	"api.py:boot",
	"api.py:list_agents",
	# The Builder looking, not touching.
	"builder/api.py:describe",
	"builder/api.py:inspect",
	"builder/api.py:pending",
	"builder/api.py:review",
	# The welcome guide reading where this site stands, and its linking window
	# asking whether the scan has gone through.
	"guide.py:state",
	"guide.py:whatsapp_linked",
	# The connector's own door: it takes a bearer token, never a browser session.
	"mcp/__init__.py:serve",
	"mcp/admin.py:state",
	"whatsapp/api.py:node_health",
	# Signed with the instance's own key and secret, never a browser session.
	"whatsapp/api.py:status",
	"whatsapp/doctype/ai_assist_whatsapp_team_member/ai_assist_whatsapp_team_member.py:status_for",
	# The number this site already holds for a person, and who could be added.
	"whatsapp/doctype/ai_assist_whatsapp_team_member/ai_assist_whatsapp_team_member.py:details_for",
	"whatsapp/doctype/ai_assist_whatsapp_team_member/ai_assist_whatsapp_team_member.py:people_to_add",
}


def answers_to_get():
	"""Every whitelisted method in the app that a GET request can reach."""
	found = set()
	for root, dirs, files in os.walk(APP):
		dirs[:] = [d for d in dirs if d not in ("tests", "node_modules", "public", "__pycache__")]
		for file in files:
			if not file.endswith(".py"):
				continue
			path = os.path.join(root, file)
			with open(path) as f:
				tree = ast.parse(f.read())
			for node in ast.walk(tree):
				if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
					continue
				for decorator in node.decorator_list:
					if "whitelist" not in ast.unparse(decorator):
						continue
					methods = None
					if isinstance(decorator, ast.Call):
						for keyword in decorator.keywords:
							if keyword.arg == "methods":
								methods = ast.literal_eval(keyword.value)
					if methods is None or "GET" in methods:
						found.add(f"{os.path.relpath(path, APP)}:{node.name}")
	return found


class TestWhatALinkCanReach(unittest.TestCase):
	def test_only_methods_that_read_answer_to_a_link(self):
		found = answers_to_get()
		self.assertEqual(
			found - ONLY_READS,
			set(),
			"these answer to a GET: give them methods=['POST'], or list them above if they only read",
		)
		self.assertEqual(ONLY_READS - found, set(), "listed as reachable by a link, but no longer there")

	def test_a_link_cannot_stage_apply_undo_or_drop_a_change(self):
		for method in (builder.propose, builder.apply, builder.revert, builder.discard):
			self.assertEqual(allowed(method), ["POST"], method.__name__)

	def test_a_link_cannot_ask_the_assistant_anything(self):
		# A question is acted on with the reader's own rights, and spends their credits.
		for method in (api.desk_chat, api.quick_query, api.vision_extract):
			self.assertEqual(allowed(method), ["POST"], method.__name__)

	def test_a_link_cannot_run_the_connector_check_as_somebody(self):
		self.assertEqual(allowed(probe.run), ["POST"])
