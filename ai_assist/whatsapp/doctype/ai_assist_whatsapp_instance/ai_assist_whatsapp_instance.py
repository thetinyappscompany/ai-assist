# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

import re

import frappe
from frappe.model.document import Document


def slugify(text):
	"""Label -> a safe instance id: lowercase, hyphens, no repeats."""
	s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
	return re.sub(r"-{2,}", "-", s)[:40]


class AIAssistWhatsAppInstance(Document):
	def autoname(self):
		"""The id is derived, never typed. Operators name the tenant; we keep the
		identifier URL-safe and unique because it ends up in API paths."""
		base = slugify(self.instance_id) or slugify(self.label) or "wa"
		candidate, n = base, 1
		while frappe.db.exists("AI Assist WhatsApp Instance", candidate):
			n += 1
			candidate = f"{base}-{n}"
		self.instance_id = candidate
		self.name = candidate

	def before_insert(self):
		# Credentials are generated here, never supplied by the client, so an
		# instance can't be created with a guessable key.
		if not self.api_key:
			self.api_key = "wa_" + frappe.generate_hash(length=24)
		if not self.get("api_secret"):
			self.api_secret = frappe.generate_hash(length=32)
		if not self.get("webhook_secret"):
			self.webhook_secret = frappe.generate_hash(length=32)

	def regenerate_credentials(self):
		self.api_key = "wa_" + frappe.generate_hash(length=24)
		self.api_secret = frappe.generate_hash(length=32)
		self.save(ignore_permissions=True)
		return self.api_key
