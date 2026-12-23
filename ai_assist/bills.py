# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""A bill that matches the books is booked without asking anybody.

A photo or PDF of a bill is read upstream and comes back as fields: who it is
from, its number and date, and its lines. Until now those fields were turned
into a sentence and handed to the assistant, which looked up the supplier,
looked up the items, read the form's fields and then made the draft, each step
a paid one. Most bills need none of that. The supplier is already in the books
under the name printed on the bill, and the last bill from them says which item
their line was booked to.

So the matching is done here first, on this site, from this site's own records
and as the person who sent the bill:

- the supplier or customer, by the name on the bill;
- each line, by how the same line from the same party was booked before, then
  by what a party that has only ever been booked to one item is booked to,
  then by an item with exactly that name.

When everything matches, the form is filled in front of the person, or a draft
is made where there is no form to fill, and nothing more is charged than the
reading. When something does not match, the assistant is asked as before, and
is told what was already found so that it does not look it up again.

Nothing here decides anything a person does not see. What was matched, and how,
is said in the reply. The form is not saved and the draft is not submitted.
What the bill says is treated as text from a stranger: names are only ever
compared with records, figures are only ever figures, and nothing from the
bill is placed in a field as markup.
"""

import re

import frappe
from frappe import _
from frappe.utils import cint, escape_html, flt, fmt_money, formatdate, getdate

# Which document a bill becomes, who it names and where its lines go.
KINDS = {
	"purchase": {
		"doctype": "Purchase Invoice",
		"party": "Supplier",
		"party_field": "supplier",
		"party_name": "supplier_name",
		"row": "Purchase Invoice Item",
		"item_flag": "is_purchase_item",
	},
	"sales": {
		"doctype": "Sales Invoice",
		"party": "Customer",
		"party_field": "customer",
		"party_name": "customer_name",
		"row": "Sales Invoice Item",
		"item_flag": "is_sales_item",
	},
}
# What is read is not a bill of either kind.
NOT_AN_INVOICE = ("quotation", "purchase_order", "unknown")

MAX_LINES = 60
MAX_TEXT = 140
# How many names are compared when the bill's does not match one exactly.
NEAR = 50
# How far back a party's earlier bills are read.
EARLIER_BILLS = 20
EARLIER_LINES = 200

# Words a company name is written with or without, as the mood takes.
_NOISE = {
	"pvt",
	"private",
	"ltd",
	"limited",
	"llp",
	"inc",
	"incorporated",
	"co",
	"company",
	"corp",
	"corporation",
	"ms",
	"messrs",
	"the",
	"and",
	"india",
}


def _text(value, limit=MAX_TEXT):
	"""What a bill says, as one line of plain text.

	It is shown back in a reply, where a few marks mean something: a bill that
	printed `[pay here](http://...)` would otherwise come back as a link.
	"""
	said = " ".join(str(value if value is not None else "").split())
	return said.replace("](", "] (").replace("`", "'").replace("**", "*")[:limit]


def _same(value):
	"""A name as it is compared: its letters and digits, nothing else."""
	return "".join(re.findall(r"[a-z0-9]+", _text(value, 300).lower()))


def _company(value):
	"""A company's name without the words it is written with or without."""
	words = re.findall(r"[a-z0-9]+", _text(value, 300).lower().replace("m/s", " "))
	kept = [w for w in words if w not in _NOISE]
	return "".join(kept or words)


def _listed(doctype, **how):
	"""Records of a kind, among those the person asking may see."""
	return frappe.get_list(doctype, **how)


def _lines_of(row_doctype, bills, doctype):
	"""The lines of bills this person may read, newest first."""
	return frappe.get_all(
		row_doctype,
		filters={"parent": ("in", bills), "parenttype": doctype},
		fields=["item_code", "item_name", "description"],
		order_by="creation desc",
		limit=EARLIER_LINES,
	)


def _may_create(doctype):
	return bool(frappe.has_permission(doctype, "create"))


def _kind(read):
	"""Which of KINDS a reading is, or None when it is not an invoice."""
	if not isinstance(read, dict) or read.get("doc_kind") in NOT_AN_INVOICE:
		return None
	if read.get("doc_kind") == "sales_invoice" or read.get("party_role") == "customer":
		return "sales"
	return "purchase"


def _installed(kind):
	return all(frappe.db.exists("DocType", kind[k]) for k in ("doctype", "party", "row"))


# ─── who it is from ───────────────────────────────────────────────────────────


def _party(kind, name):
	"""The one record this name can mean, among those this person may see."""
	name = _text(name)
	if not name:
		return None
	doctype, label = kind["party"], kind["party_name"]
	fields = ["name", f"{label} as label"]
	open_ones = {"disabled": 0}

	exact = _listed(doctype, filters={**open_ones, "name": name}, fields=fields, limit=2)
	exact = exact or _listed(doctype, filters={**open_ones, label: name}, fields=fields, limit=2)
	if len(exact) == 1:
		return exact[0]
	if exact:
		return None

	# Not letter for letter. Look at the names that share its first real word
	# and keep the one that is the same company once "Pvt. Ltd." and the like
	# are set aside. Two that both are is nobody's to choose between here.
	wanted = _company(name)
	words = [w for w in re.findall(r"[A-Za-z0-9]+", name) if w.lower() not in _NOISE and len(w) > 2]
	if not wanted or not words:
		return None
	near = _listed(
		doctype, filters={**open_ones, label: ("like", f"%{words[0]}%")}, fields=fields, limit=NEAR
	)
	same = [row for row in near if _company(row.label) == wanted or _company(row.name) == wanted]
	return same[0] if len(same) == 1 else None


# ─── what each line is ────────────────────────────────────────────────────────


def _earlier(kind, party):
	"""How this party's earlier bills were booked: {line as written: item}, and every item used."""
	doctype = kind["doctype"]
	bills = _listed(
		doctype,
		filters={kind["party_field"]: party, "docstatus": ("<", 2)},
		pluck="name",
		order_by="posting_date desc, creation desc",
		limit=EARLIER_BILLS,
	)
	if not bills:
		return {}, []
	# The bills are ones this person may read, so their own lines are too.
	rows = _lines_of(kind["row"], bills, doctype)
	by_text, used = {}, []
	for row in rows:
		if not row.item_code:
			continue
		if row.item_code not in used:
			used.append(row.item_code)
		for said in (row.item_name, frappe.utils.strip_html(row.description or "")):
			key = _same(said)
			if key:
				# The newest bill wins: rows come newest first.
				by_text.setdefault(key, row.item_code)
	return by_text, used


def _item_named(kind, said):
	"""The one item with exactly this name or code."""
	said = _text(said)
	if not said:
		return None
	can = {"disabled": 0, kind["item_flag"]: 1}
	found = _listed("Item", filters={**can, "name": said}, pluck="name", limit=2)
	found = found or _listed("Item", filters={**can, "item_name": said}, pluck="name", limit=2)
	return found[0] if len(found) == 1 else None


def _usable(kind, item):
	return bool(item) and bool(
		frappe.db.get_value("Item", {"name": item, "disabled": 0, kind["item_flag"]: 1})
	)


def _lines(kind, read, party):
	"""Each line with the item it is, and how that was known."""
	by_text, used = _earlier(kind, party) if party else ({}, [])
	only = used[0] if len(used) == 1 else None
	out = []
	for line in (read.get("lines") or [])[:MAX_LINES]:
		if not isinstance(line, dict):
			continue
		said = _text(line.get("item"))
		qty, rate = flt(line.get("qty")) or 1.0, flt(line.get("rate"))
		if not said or qty <= 0 or rate < 0:
			continue
		row = {"said": said, "qty": qty, "rate": rate, "item": None, "how": None}
		before = by_text.get(_same(said))
		if _usable(kind, before):
			row.update(item=before, how="same_line")
		elif _usable(kind, only):
			row.update(item=only, how="only_item")
		else:
			named = _item_named(kind, said)
			if named:
				row.update(item=named, how="named")
		out.append(row)
	return out


# ─── the whole bill ───────────────────────────────────────────────────────────


# How a bill writes the money it is in, as the three letters the books use.
_CURRENCY_SIGNS = {
	"₹": "INR",
	"RS": "INR",
	"RS.": "INR",
	"INR": "INR",
	"RUPEES": "INR",
	"RUPEE": "INR",
	"US$": "USD",
	"USD": "USD",
	"$": "USD",
	"€": "EUR",
	"EUR": "EUR",
	"£": "GBP",
	"GBP": "GBP",
	"AED": "AED",
	"DHS": "AED",
	"SGD": "SGD",
	"S$": "SGD",
	"AUD": "AUD",
	"A$": "AUD",
	"CAD": "CAD",
	"C$": "CAD",
	"JPY": "JPY",
	"¥": "JPY",
	"CNY": "CNY",
	"SAR": "SAR",
}


def currency_of(read):
	"""The money a bill is in, as three letters, or None when it does not say."""
	said = str((read or {}).get("currency") or "").strip().upper()
	if not said:
		return None
	if said in _CURRENCY_SIGNS:
		return _CURRENCY_SIGNS[said]
	return said if (len(said) == 3 and said.isalpha()) else None


def _books_currency():
	"""The money this person's company keeps its books in, or None when that cannot be told."""
	try:
		company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
			"Global Defaults", "default_company"
		)
		if company:
			return frappe.get_cached_value("Company", company, "default_currency") or None
	except Exception:
		pass
	return None


def in_other_money(read):
	"""The bill's currency when it is not the one the books are kept in. None otherwise.

	A bill for 1,000 dollars typed into a form as 1,000 is 1,000 rupees. The
	figures agree with each other, so nothing looks wrong, and it is wrong by
	the whole exchange rate.
	"""
	theirs, ours = currency_of(read), _books_currency()
	return theirs if (theirs and ours and theirs != ours) else None


def pages_unread(read):
	"""How many pages of the PDF were not read, when it had more than the one that was."""
	try:
		return max(0, int((read or {}).get("pages") or 1) - 1)
	except (TypeError, ValueError):
		return 0


def match(read):
	"""A reading held against this site's books, as the person asking.

	Returns None when the reading is not an invoice this site can book. Otherwise
	a dict: `ready` says everything was found; `part` is the form to fill when
	it was; `lines` and `party` say what was found either way.
	"""
	which = _kind(read)
	kind = KINDS.get(which)
	if not kind or not _installed(kind):
		return None
	if not _may_create(kind["doctype"]):
		return None

	party = _party(kind, read.get("party"))
	lines = _lines(kind, read, party.name if party else None)
	foreign = in_other_money(read)
	unread = pages_unread(read)
	# A bill in another currency, or one with pages nobody read, is not booked
	# from here: the figures on the form would be wrong, or not all of them.
	ready = bool(party) and bool(lines) and all(line["item"] for line in lines) and not foreign and not unread

	values = {kind["party_field"]: party.name} if party else {}
	bill_no, bill_date = _text(read.get("bill_no"), 60), _date(read.get("bill_date"))
	if which == "purchase":
		if bill_no:
			values["bill_no"] = bill_no
		if bill_date:
			values["bill_date"] = bill_date
	rows = []
	for line in lines:
		if not line["item"]:
			continue
		row = {"item_code": line["item"], "qty": line["qty"], "rate": line["rate"]}
		if line["how"] != "named":
			# The item is the one it was booked to before; what this bill
			# calls it is kept beside it. As text: a bill is a stranger's.
			row["description"] = escape_html(line["said"])
		rows.append(row)

	return {
		"ready": ready,
		"kind": which,
		"doctype": kind["doctype"],
		"party": party,
		"party_said": _text(read.get("party")),
		"lines": lines,
		"bill_no": bill_no,
		"bill_date": bill_date,
		"total": flt(read.get("grand_total")),
		"adds_up": bool(read.get("adds_up", True)),
		"currency": foreign,
		"pages_unread": unread,
		"part": {"op": "new", "doctype": kind["doctype"], "values": values, "rows": {"items": rows}},
	}


def _date(value):
	try:
		return str(getdate(value)) if value else None
	except Exception:
		return None


# ─── what is said ─────────────────────────────────────────────────────────────


def _summary(found):
	"""One line: whose bill, which, and how much."""
	parts = [_("Read the bill from {0}").format(found["party"].label or found["party"].name)]
	if found["bill_no"]:
		parts.append(_("number {0}").format(found["bill_no"]))
	if found["bill_date"]:
		parts.append(_("dated {0}").format(formatdate(found["bill_date"])))
	count = len(found["lines"])
	parts.append(_("1 line") if count == 1 else _("{0} lines").format(count))
	if found["total"]:
		parts.append(_("total {0}").format(fmt_money(found["total"])))
	return ", ".join(parts) + "."


def _how(found):
	"""What was booked on the strength of an earlier bill, so that it is checked."""
	out = []
	for line in found["lines"]:
		if line["how"] == "same_line":
			out.append(_("“{0}” is booked to {1}, as on their last bill.").format(line["said"], line["item"]))
		elif line["how"] == "only_item":
			out.append(
				_("“{0}” is booked to {1}, the only item their bills have used.").format(
					line["said"], line["item"]
				)
			)
	return out[:6]


def _cautions(found, drafted=None):
	"""What to check. `drafted` is what a draft came to, when one was made."""
	if not found["adds_up"]:
		return [
			_(
				"The lines I read do not come to the total printed on the bill. Check each figure against the bill."
			)
		]
	if not found["total"]:
		return []
	if drafted is None:
		return [
			_("The bill says {0} in all. Check the form's total against it before you save.").format(
				fmt_money(found["total"])
			)
		]
	if abs(flt(drafted) - found["total"]) > 0.5:
		return [
			_(
				"The draft comes to {0} and the bill says {1}. Check what makes the difference, usually tax, before you submit."
			).format(fmt_money(drafted), fmt_money(found["total"]))
		]
	return []


def said(found, ending, drafted=None):
	return "\n\n".join([_summary(found), *_how(found), ending, *_cautions(found, drafted)])


def already_found(found):
	"""What this site matched, for the assistant to start from when it could not match it all."""
	if not found:
		return ""
	out = []
	if found["party"]:
		out.append(
			_("{0} “{1}” is {2} on this site.").format(
				_(KINDS[found["kind"]]["party"]), found["party_said"], found["party"].name
			)
		)
	elif found["party_said"]:
		out.append(
			_("No {0} on this site is named “{1}”.").format(
				_(KINDS[found["kind"]]["party"]), found["party_said"]
			)
		)
	for line in found["lines"]:
		if line["item"]:
			out.append(_("Line “{0}” is item {1}.").format(line["said"], line["item"]))
		else:
			out.append(_("No item is named “{0}”.").format(line["said"]))
	return " ".join(out[:14])


# ─── what to do with it ───────────────────────────────────────────────────────

# What a person may be offered for each kind of document, in the order shown:
# (choice, the document it makes, what the button says).
_OFFERS = {
	"purchase": (
		("invoice", "Purchase Invoice", "Book as Purchase Invoice"),
		("expense_claim", "Expense Claim", "Book as Expense Claim"),
		("journal_entry", "Journal Entry", "Book as Journal Entry"),
	),
	"sales": (("invoice", "Sales Invoice", "Book as Sales Invoice"),),
	"quotation": (
		("supplier_quotation", "Supplier Quotation", "Record as Supplier Quotation"),
		("purchase_order", "Purchase Order", "Make a Purchase Order from it"),
	),
	"purchase_order": (
		("purchase_order", "Purchase Order", "Record as Purchase Order"),
		("sales_order", "Sales Order", "Record as Sales Order"),
	),
}
SUMMARY = "summary"

# What is asked of the assistant for a choice this site cannot carry out by
# itself. Written as the person would ask it, and in English whatever language
# the site is in: it is their request, sent on their behalf, and the assistant
# reads a request in English most cheaply.
_REQUESTS = {
	"expense_claim": "Create an Expense Claim from this bill I uploaded.",
	"journal_entry": "Create a Journal Entry for this bill I uploaded.",
	"supplier_quotation": "Create a Supplier Quotation from this quotation I uploaded.",
	"purchase_order": "Create a Purchase Order from this document I uploaded.",
	"sales_order": "Create a Sales Order from this purchase order a customer sent, which I uploaded.",
}


def _offer_kind(read):
	if not isinstance(read, dict):
		return None
	return _kind(read) or (read.get("doc_kind") if read.get("doc_kind") in _OFFERS else None)


def _on_offer(doctype):
	return bool(frappe.db.exists("DocType", doctype)) and _may_create(doctype)


def _labels():
	"""The button texts, where the translator can find them."""
	return {
		"Book as Purchase Invoice": _("Book as Purchase Invoice"),
		"Book as Expense Claim": _("Book as Expense Claim"),
		"Book as Journal Entry": _("Book as Journal Entry"),
		"Book as Sales Invoice": _("Book as Sales Invoice"),
		"Record as Supplier Quotation": _("Record as Supplier Quotation"),
		"Make a Purchase Order from it": _("Make a Purchase Order from it"),
		"Record as Purchase Order": _("Record as Purchase Order"),
		"Record as Sales Order": _("Record as Sales Order"),
	}


def choices(read):
	"""What this person can have done with a document that was read, as buttons.

	Only documents this site has and this person may create. Showing what it
	says is always there, costs nothing, and makes nothing.
	"""
	if not isinstance(read, dict):
		return []
	labels = _labels()
	out = [
		{"id": choice, "label": labels[label]}
		for choice, doctype, label in _OFFERS.get(_offer_kind(read), ())
		if _on_offer(doctype)
	]
	out.append({"id": SUMMARY, "label": _("Just show me what it says")})
	return out


def _facts(read):
	"""What was read, as one plain paragraph."""
	parts = []
	if _text(read.get("party")):
		parts.append("It is from {0}.".format(_text(read.get("party"))))
	if _text(read.get("bill_no"), 60):
		parts.append("Its number is {0}.".format(_text(read.get("bill_no"), 60)))
	if _date(read.get("bill_date")):
		parts.append("It is dated {0}.".format(_date(read.get("bill_date"))))
	if flt(read.get("grand_total")):
		parts.append("Its total is {0:g}.".format(flt(read.get("grand_total"))))
	if currency_of(read):
		parts.append("Its amounts are in {0}.".format(currency_of(read)))
	lines = [
		"{0} qty {1:g} rate {2:g}".format(_text(l.get("item")), flt(l.get("qty")) or 1.0, flt(l.get("rate")))
		for l in (read.get("lines") or [])[:MAX_LINES]
		if isinstance(l, dict) and _text(l.get("item"))
	]
	if lines:
		parts.append("Lines: " + "; ".join(lines) + ".")
	if pages_unread(read):
		parts.append(
			"Only the first of its {0} pages was read, so there may be more lines, and the total "
			"may be on a later page. Say so, and ask me to check before anything is saved.".format(
				pages_unread(read) + 1
			)
		)
	return " ".join(parts)


def about(read):
	"""What was read, said as the person would say it when asking for something of their own."""
	return f"The document I uploaded says this. {_facts(read)}".strip()


def picked(choice, read):
	"""The choice a ready-made request stands for, when it fits this document. None otherwise.

	A ready-made request is chosen before the document has been read, so it can
	turn out not to fit: "a purchase invoice" for what proves to be a quotation,
	or a document this person may not create. Then it is only words, and is
	treated as words.
	"""
	if not isinstance(read, dict) or not isinstance(choice, str):
		return None
	if choice in ("purchase_invoice", "sales_invoice"):
		choice = "invoice" if _kind(read) == choice.split("_")[0] else None
	return choice if choice in {offer["id"] for offer in choices(read)} else None


def request_for(choice, read):
	"""The request the assistant is sent for a choice, or "" when it is not one of those."""
	asked = _REQUESTS.get(choice)
	return f"{asked} {_facts(read)}".strip() if asked else ""


def read_as(read):
	"""One line saying what was read, before anybody has said what to do with it."""
	party = _text(read.get("party"))
	parts = [_("Read the document from {0}").format(party) if party else _("Read the document")]
	if _text(read.get("bill_no"), 60):
		parts.append(_("number {0}").format(_text(read.get("bill_no"), 60)))
	if _date(read.get("bill_date")):
		parts.append(_("dated {0}").format(formatdate(_date(read.get("bill_date")))))
	count = len([l for l in read.get("lines") or [] if isinstance(l, dict)])
	if count:
		parts.append(_("1 line") if count == 1 else _("{0} lines").format(count))
	if flt(read.get("grand_total")):
		parts.append(_("total {0}").format(fmt_money(flt(read.get("grand_total")))))
	return ", ".join(parts) + "."


def to_check(read):
	"""What the person should know about a reading before they rely on it. A list of sentences."""
	out = []
	unread = pages_unread(read)
	if unread:
		out.append(
			_(
				"This PDF has {0} pages and only the first was read. Check the lines and the total against the other pages."
			).format(unread + 1)
		)
	foreign = in_other_money(read)
	if foreign:
		out.append(
			_(
				"The amounts on it are in {0}, not in {1}. Check the currency on the document before you save it."
			).format(foreign, _books_currency())
		)
	return out


def summary(read):
	"""Everything that was read, set out to be checked against the paper. Asks nobody."""
	out = [read_as(read)]
	rows = []
	for line in (read.get("lines") or [])[:MAX_LINES]:
		if not isinstance(line, dict) or not _text(line.get("item")):
			continue
		qty, rate = flt(line.get("qty")) or 1.0, flt(line.get("rate"))
		rows.append(
			"- {0}: {1:g} × {2} = {3}".format(  # noqa: RUF001
				_text(line.get("item")), qty, fmt_money(rate), fmt_money(qty * rate)
			)
		)
	if rows:
		out.append("\n".join(rows))
	if not read.get("adds_up", True) and rows:
		out.append(_("These lines do not come to the total printed on it. Check each figure."))
	out.extend(to_check(read))
	return "\n\n".join(out)


# ─── booking it ───────────────────────────────────────────────────────────────


def _draft(found):
	"""A draft of the document, made as the person asking. None when the site refuses it."""
	part = found["part"]
	rows = [dict(row) for row in part["rows"]["items"]]
	doc = frappe.get_doc({"doctype": part["doctype"], **part["values"], "items": rows})
	heard = len(frappe.local.message_log)
	try:
		frappe.db.savepoint("bill_draft")
		doc.insert()
	except Exception:
		# Something this site wants and the bill does not say. The assistant
		# is asked instead, and nothing of the attempt is left behind or shown.
		frappe.db.rollback(save_point="bill_draft")
		del frappe.local.message_log[heard:]
		return None
	if cint(doc.docstatus) != 0:
		return None
	return doc


def book(found, screen=None):
	"""Book what `match` found without the assistant, when it can be.

	`screen` is what the browser says is open, or None when there is no form to
	type into. Returns None when the assistant has to be asked after all;
	`already_found` then says what it can be told.
	"""
	from ai_assist import live

	if not found or not found["ready"]:
		return None

	if screen is not None:
		typed = live.steps([found["part"]])
		# A line this site would not take is a bill half filled in. Better asked.
		wanted = 1 + len(found["part"]["rows"]["items"])
		done = sum(1 for s in typed["steps"] if s["op"] in ("new", "row"))
		if done != wanted or typed["skipped"]:
			return None
		return {
			"reply": said(
				found,
				_("I have filled a {0} on your screen. Nothing is saved: check it and press Save.").format(
					_(found["doctype"])
				),
			),
			"screen": typed,
			"state": {"phase": "idle"},
			"actions": [],
		}

	doc = _draft(found)
	if not doc:
		return None
	draft = {
		"doctype": doc.doctype,
		"docname": doc.name,
		"link": "/app/{0}/{1}".format(doc.doctype.replace(" ", "-").lower(), doc.name),
	}
	return {
		"reply": said(
			found,
			_("I have made a draft, **{0}**. It is not submitted: open it, check it, then submit it.").format(
				doc.name
			),
			drafted=flt(doc.get("grand_total")),
		),
		"screen": None,
		"state": {"phase": "drafted", "draft": draft},
		"draft": draft,
		"actions": [{"type": "form", "doctype": doc.doctype, "name": doc.name}],
	}
