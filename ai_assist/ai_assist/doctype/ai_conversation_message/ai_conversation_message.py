# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class AIConversationMessage(Document):
	"""One turn in a Copilot thread.

	Kept as a child table rather than its own doctype: a thread is always read
	whole, never queried across users, and a child row costs no extra lookup.
	"""

	pass
