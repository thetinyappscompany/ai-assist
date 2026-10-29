import frappe
from frappe.model.document import Document


class AIAssistSettings(Document):
	def validate(self):
		self.model_managed = 1 if self._supplier_managed() else 0

	def _supplier_managed(self):
		"""Does this site get its model from us rather than bring its own key?

		Answered from the key alone. A site holding a control token is a site
		whose provider, model and credentials are decided on the licence server
		and pushed down, so offering someone a box to type a key into would be
		offering them a setting that is overwritten on the next pull.
		"""
		try:
			return bool(self.get_password("control_token", raise_exception=False))
		except Exception:
			return False
