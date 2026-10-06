import frappe
from frappe.model.document import Document
from frappe.utils import flt

from ai_assist.whatsapp.wa_gateway.doctype.ai_model_rate.ai_model_rate import rate_for


class AIUsageEvent(Document):
	def before_insert(self):
		"""Price the event at write time, from the rate in force now.

		Cost is stored, not derived on read. Model rates change, and a bill
		already issued must not move when a provider reprices — recomputing at
		invoice time would silently rewrite history.
		"""
		self.cost = 0.0
		self.rated = 0
		rate = rate_for(self.model)
		if not rate:
			return
		self.cost = (
			flt(self.input_tokens) * flt(rate.input_rate_per_million)
			+ flt(self.output_tokens) * flt(rate.output_rate_per_million)
		) / 1_000_000.0
		self.currency = rate.currency
		self.rated = 1
