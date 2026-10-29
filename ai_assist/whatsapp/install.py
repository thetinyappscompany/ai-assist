"""Records the app names but does not ship as a DocType fixture.

Seeded from BOTH after_install and after_migrate, for the reason this pattern
exists everywhere else: a patch runs once and frappe marks every registered
patch as executed on a fresh install, so a patch alone leaves new sites
without the rows and existing sites depend on it having run. Re-asserting on
every migrate is what makes it hold.

Rates are seeded ONLY when absent. They are prices — once an operator edits
one, overwriting it on the next deploy would silently change what customers
are charged.
"""

import frappe

# Indicative list-prices per 1M tokens, USD. Seeded so a fresh gateway does not
# record every call as unrated; they are a starting point, not a source of
# truth, and an operator is expected to correct them.
DEFAULT_MODEL_RATES = [
	("claude-opus-5", "anthropic", 15.0, 75.0),
	("claude-sonnet-5", "anthropic", 3.0, 15.0),
	("claude-haiku-4-5-20251001", "anthropic", 0.8, 4.0),
	("gpt-4o", "openai", 2.5, 10.0),
	("gpt-4o-mini", "openai", 0.15, 0.6),
	("llama-3.3-70b-versatile", "groq", 0.59, 0.79),
	("deepseek-chat", "deepseek", 0.27, 1.1),
	("mistral-small-latest", "mistral", 0.2, 0.6),
]


def after_install():
	ensure_model_rates()


def after_migrate():
	ensure_model_rates()


def ensure_model_rates():
	for model, provider, inp, out in DEFAULT_MODEL_RATES:
		if frappe.db.exists("AI Model Rate", model):
			continue
		frappe.get_doc(
			{
				"doctype": "AI Model Rate",
				"model": model,
				"provider": provider,
				"enabled": 1,
				"currency": "USD",
				"input_rate_per_million": inp,
				"output_rate_per_million": out,
			}
		).insert(ignore_permissions=True)
	frappe.db.commit()
