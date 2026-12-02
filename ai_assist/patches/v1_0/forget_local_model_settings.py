# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Forget the provider, model and key this site used to hold.

A site once called a model itself, so AI Assist Settings had a provider, a
model and an API key for each of three slots. Nothing has read them since the
answering moved off this site, but a value that was typed in back then is still
sitting in the table, and a key nobody uses is still a key somebody can read.

The fields left the form in the same release. This removes what they stored:
the plain values from the singles table, and the encrypted keys from the
password store, where a field's value outlives the field.
"""

import frappe

DOCTYPE = "AI Assist Settings"
PLAIN = ("provider", "model", "fallback_provider", "fallback_model",
         "vision_provider", "vision_model")
KEYS = ("api_key", "fallback_api_key", "vision_api_key")


def execute():
	frappe.db.delete("Singles", {"doctype": DOCTYPE, "field": ("in", PLAIN + KEYS)})
	frappe.db.delete("__Auth", {"doctype": DOCTYPE, "name": DOCTYPE,
	                            "fieldname": ("in", KEYS)})
	frappe.clear_document_cache(DOCTYPE, DOCTYPE)
