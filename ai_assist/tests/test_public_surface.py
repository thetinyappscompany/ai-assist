# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""This repository is public, so nothing that decides an answer may live in it.

The split is the product: the customer installs this app and can read every
line of it, and the control plane holds what took the longest to get right:
which model answers, what it is told, which tools it is given, how a question
becomes a query, and what any of that costs. This app asks, runs what comes
back under the asking user's permissions, and shows the result.

That is easy to state and easy to erode. A prompt gets pasted in to try
something, a provider name lands in an error message, a model id ends up in a
default. Each is one line and none of them fails a functional test. So this
file reads the tree and fails on the line itself.

Nothing here touches the database or the network.
"""

import os
import re
import unittest

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(APP)

TEXT = (
	".py",
	".js",
	".json",
	".html",
	".css",
	".md",
	".txt",
	".toml",
	".yml",
	".yaml",
	".go",
	".mod",
	".sh",
	".cfg",
	".ini",
	".vue",
	".ts",
)
SKIP_DIRS = {".git", "node_modules", "__pycache__", "dist", "venv", ".venv"}

# How a built program begins on Linux and on a Mac, either byte order.
PROGRAMS = {
	b"\x7fELF",
	b"\xfe\xed\xfa\xce",
	b"\xfe\xed\xfa\xcf",
	b"\xce\xfa\xed\xfe",
	b"\xcf\xfa\xed\xfe",
	b"\xca\xfe\xba\xbe",
}
# Nothing written by hand for this app comes near this size.
LARGEST_FILE = 5 * 1024 * 1024

# Who we buy models and speech from. A name here tells a competitor the
# shortlist, and tells a customer what to go and buy direct.
VENDORS = re.compile(
	r"\b(groq|deepseek|mistral|qwen|llama|whisper|openrouter|together\.ai|"
	r"sarvam|ai4bharat|indicconformer|nous)\b"
	r"|api\.(anthropic|openai)\.com|generativelanguage\.googleapis"
	r"|\b(claude-(opus|sonnet|haiku|fable)|gpt-[0-9o]|gemini-[0-9]|o[134]-(mini|preview))",
	re.I,
)

# The opening of an instruction to a model. A sentence written TO a model is a
# prompt wherever it sits, and prompts are written upstream.
PROMPTS = re.compile(
	r"You are (AI Assist|an AI|a helpful|an? (expert|assistant))"
	r"|\bHOW YOU WORK\b|\bYOUR SPECIALTY\b|\bSPECIALTY:"
	r"|[\"']role[\"']\s*:\s*[\"']system[\"']"
)

# What a pasted credential looks like.
SECRETS = re.compile(
	r"gsk_[A-Za-z0-9]{20,}|sk-(ant-)?[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{30,}"
	r"|rzp_(live|test)_[A-Za-z0-9]{8,}|gh[pousr]_[A-Za-z0-9]{30,}"
	r"|xox[abp]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY"
)

# What we pay, and how a price is built from it.
MONEY = re.compile(r"per_million|markup_percent|input_rate|output_rate", re.I)

# Modules that held the brain when it lived here. Their names coming back is
# the clearest sign of it coming back.
MUST_NOT_EXIST = (
	"ai_assist/ai/providers.py",
	"ai_assist/ai/tools.py",
	"ai_assist/ai/relay.py",
	"ai_assist/ai/prompts.py",
	"ai_assist/engine",
	"ai_assist/whatsapp/ai.py",
	"ai_assist/whatsapp/billing.py",
)


def _files():
	me = os.path.abspath(__file__)
	for root, dirs, names in os.walk(REPO):
		dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
		for name in names:
			path = os.path.join(root, name)
			if path == me or not name.endswith(TEXT):
				continue
			# A lockfile is a list of other people's package names.
			if name in ("go.sum", "yarn.lock", "package-lock.json"):
				continue
			yield path


def _hits(pattern):
	found = []
	for path in _files():
		try:
			with open(path, encoding="utf-8", errors="ignore") as f:
				for n, line in enumerate(f, 1):
					if pattern.search(line):
						found.append(f"{os.path.relpath(path, REPO)}:{n}: {line.strip()[:120]}")
		except OSError:
			continue
	return found


class TestNothingOfTheBrainIsHere(unittest.TestCase):
	def test_the_tree_was_actually_read(self):
		# A scan that finds nothing because it looked at nothing passes forever.
		paths = list(_files())
		self.assertGreater(len(paths), 40)
		self.assertTrue(any(p.endswith(os.path.join("ai", "brain.py")) for p in paths))

	def test_no_compiled_program_is_committed(self):
		# Everything a customer installs from here can be read. A built program
		# cannot: nobody can say what it does, and it ships to every site. The
		# WhatsApp node is the supplier's, built and checked in its repository.
		found = []
		for root, dirs, names in os.walk(REPO):
			dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
			for name in names:
				path = os.path.join(root, name)
				try:
					size = os.path.getsize(path)
					with open(path, "rb") as f:
						start = f.read(4)
				except OSError:
					continue
				if start in PROGRAMS or start[:2] == b"MZ" or size > LARGEST_FILE:
					found.append(os.path.relpath(path, REPO))
		self.assertEqual(found, [])

	def test_no_model_vendor_is_named(self):
		self.assertEqual(_hits(VENDORS), [], "which model answers is decided, and named, upstream only")

	def test_no_prompt_is_written_here(self):
		self.assertEqual(_hits(PROMPTS), [], "an instruction to a model belongs on the control plane")

	def test_no_credential_is_committed(self):
		self.assertEqual(_hits(SECRETS), [])

	def test_no_cost_price_is_worked_out_here(self):
		self.assertEqual(_hits(MONEY), [], "this site is told credits, never what an answer cost to produce")

	def test_the_old_brain_modules_stay_gone(self):
		back = [p for p in MUST_NOT_EXIST if os.path.exists(os.path.join(REPO, p))]
		self.assertEqual(back, [])


class TestTheClientOnlyAsks(unittest.TestCase):
	"""The one module that talks upstream sends a question, not a recipe."""

	def setUp(self):
		with open(os.path.join(APP, "ai", "brain.py"), encoding="utf-8") as f:
			self.source = f.read()

	def test_a_turn_carries_no_tool_list_and_no_system_prompt(self):
		start = self.source.index("def ask(")
		end = self.source.index("\ndef ", start + 1)
		body = self.source[start:end]
		for key in ('"tools"', '"system"', '"model"', '"provider"', '"max_tokens"'):
			self.assertNotIn(key, body, f"{key} is decided upstream, not sent from here")

	def test_the_only_rights_it_can_send_take_rights_away(self):
		# A flag that could grant something would be a flag a customer could set.
		flags = set(re.findall(r'"((?:allow|deny|grant)_[a-z_]+)"\s*:', self.source))
		flags.discard("allow_instant")  # asks for the free path; grants nothing
		self.assertTrue(flags, "expected the deny flags to be found")
		self.assertTrue(all(f.startswith("deny_") for f in flags), flags)

	def test_there_is_no_local_fallback(self):
		with open(os.path.join(APP, "ai", "agent.py"), encoding="utf-8") as f:
			agent = f.read()
		self.assertNotIn("requests", agent)
		self.assertIn("brain.ask(", agent)
