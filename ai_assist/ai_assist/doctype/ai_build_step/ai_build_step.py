# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class AIBuildStep(Document):
	"""One write in a change set. Inert until the set is applied."""

	pass
