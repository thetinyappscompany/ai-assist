import frappe
from frappe.model.document import Document


class AIModelRate(Document):
	pass


def rate_for(model):
	"""Rates for a model id, or None if we have never priced it.

	Deliberately returns None rather than guessing at zero: a usage event
	priced at 0 because nobody added a rate is indistinguishable from one that
	genuinely cost nothing, and it would quietly under-bill forever.
	`AI Usage Event` records the tokens either way and flags the gap.
	"""
	if not model:
		return None
	row = frappe.db.get_value(
		"AI Model Rate",
		{"model": model, "enabled": 1},
		["input_rate_per_million", "output_rate_per_million", "currency"],
		as_dict=True,
	)
	return row or None
