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
		from ai_assist import sealed

		# A key being saved right now is on the document before it is in the
		# database, and it counts.
		arriving = self.get("control_token")
		if arriving and not self.is_dummy_password(arriving):
			return True
		return bool(sealed.read(self.doctype, self.name, "control_token"))
