# ai_assist/engine/nlu.py
#
# Deterministic intent matching — no model, no API call, no tokens.
#
# The job: map "how much does Kushal owe us", "outstanding from customers",
# "who hasn't paid" and "receivables please" onto the same registry entry. The
# previous matcher counted how many words appeared in a query's label, which
# needed two hits to fire — so "how many customers do we have?" scored 1 and
# matched nothing at all.
#
# The approach is ordinary information retrieval: normalise and stem the words,
# expand them through a domain lexicon so "owe" reaches "receivable", then score
# each query by IDF-weighted overlap against its label plus a set of real sample
# phrasings. Rare words ("birthday") count for far more than common ones
# ("report"), which is what stops everything collapsing onto one popular entry.

import math
import re

# ── normalisation ────────────────────────────────────────────────────────────

STOPWORDS = {
	"a", "about", "all", "am", "an", "and", "any", "are", "as", "at", "be", "been",
	"by", "can", "could", "did", "do", "does", "for", "from", "get", "give", "got",
	"has", "have", "how", "i", "if", "in", "is", "it", "its", "know", "let", "like", "me", "much", "my", "of", "on", "or", "our", "out", "please", "pls",
	"see", "should", "show", "so", "some", "tell", "that", "the", "their", "them",
	"there", "these", "they", "this", "to", "us", "want", "was", "we", "were",
	"what", "when", "where", "which", "who", "will", "with", "would", "you", "your",
}

# Deliberately NOT stopwords, because they carry intent here: many, total, top,
# open, due, late, today, month, pending, now.


def _stem(w):
	"""Crude, predictable suffix stripping.

	Consistency matters more than linguistic correctness: the same rule runs
	over both the query documents and the user's message, so "boxe" is a fine
	stem as long as "boxes" always reaches it. An earlier version stripped
	"es" wholesale, which took "quotes" to "quot" while "quotation" stayed put
	— the synonym that was supposed to join them never fired.
	"""
	if w.endswith("ies") and len(w) > 4:
		return w[:-3] + "y"
	if w.endswith("ing") and len(w) > 5:
		return w[:-3]
	if w.endswith("ed") and len(w) > 4:
		return w[:-2]
	if w.endswith("s") and not w.endswith("ss") and len(w) > 3:
		return w[:-1]
	return w


# ── domain lexicon ───────────────────────────────────────────────────────────
# Each group collapses to its first member. This is where "grammar" actually
# gets handled: people say owe / owing / unpaid / pending, and mean receivable.

SYNONYM_GROUPS = [
	("receivable", "owe", "owing", "owed", "unpaid", "outstanding", "due", "debtor", "collect", "collection"),
	("payable", "creditor", "payout"),
	("customer", "client", "buyer", "account", "custom"),
	("supplier", "vendor", "seller", "purchaser"),
	("sale", "sell", "sold", "revenue", "turnover", "income", "billing"),
	("purchase", "buy", "bought", "buying", "procurement", "spend", "spending"),
	("stock", "inventory", "quantity", "qty", "onhand", "warehouse", "availability", "available"),
	("invoice", "bill", "billed"),
	("payment", "paid", "pay", "remittance", "settle"),
	("employee", "staff", "worker", "people", "headcount", "personnel", "team"),
	("overdue", "late", "delayed", "past", "expired", "arrear"),
	("profit", "loss", "pnl", "margin", "earning", "bottomline"),
	("bank", "cash", "fund", "liquidity", "treasury"),
	("order", "po", "so"),
	("quotation", "quote", "estimate", "proposal"),
	("delivery", "deliver", "dispatch", "shipment", "shipped"),
	("count", "many", "number", "total", "how"),
	("top", "best", "highest", "biggest", "largest", "most"),
	("low", "least", "lowest", "minimum", "short", "shortage", "reorder",
	 "finish", "finishing", "exhaust", "depleted", "empty", "runout", "over"),
	("pending", "open", "awaiting", "unprocessed", "incomplete"),
	("today", "todays", "daily"),
	("month", "monthly", "mtd"),
	("item", "product", "sku", "good", "article"),
	("leave", "holiday", "absence", "timeoff", "vacation"),
	("attendance", "present", "checkin", "punch"),
	("salary", "payroll", "wage", "compensation"),
	("tax", "gst", "vat", "duty"),
	("ledger", "gl", "entry", "transaction", "posting"),
	("project", "job", "assignment"),
	("task", "todo", "activity"),
	("production", "manufacturing", "workorder", "wo"),
	("bom", "recipe", "formula"),
	("quality", "inspection", "qc"),
	("aging", "ageing", "bucket"),
	("territory", "region", "area", "zone"),
	("birthday", "bday", "born", "anniversary"),
	("department", "dept", "division"),
	("expense", "claim", "reimbursement"),
	("creditnote", "return", "refund"),
	("trial", "trialbalance"),
	("summary", "overview", "dashboard", "snapshot", "report"),
]

CANON = {}
for group in SYNONYM_GROUPS:
	head = _stem(group[0])
	for word in group:
		CANON[_stem(word)] = head


def tokens(text):
	"""Text -> the canonical, stemmed, stopword-free token set we score on."""
	raw = re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split()
	out = set()
	for w in raw:
		if w in STOPWORDS or len(w) < 2:
			continue
		s = _stem(w)
		out.add(CANON.get(s, s))
	return out


# ── the index ────────────────────────────────────────────────────────────────

_INDEX = None


def _build_index(queries, samples):
	"""One document per query: its label, id, department and sample phrasings."""
	docs, labels = {}, {}
	for qid, q in queries.items():
		lab = tokens(" ".join([q.get("label", ""), qid.replace("_", " ")]))
		rest = tokens(" ".join([q.get("department", ""), " ".join(samples.get(qid, []))]))
		labels[qid] = lab
		docs[qid] = lab | rest

	# IDF: a token in every document tells us nothing; a rare one is decisive.
	n = max(len(docs), 1)
	df = {}
	for toks in docs.values():
		for t in toks:
			df[t] = df.get(t, 0) + 1
	idf = {t: math.log((n + 1) / (c + 0.5)) for t, c in df.items()}
	avgdl = (sum(len(d) for d in docs.values()) / n) if n else 1.0
	return {"docs": docs, "labels": labels, "idf": idf, "avgdl": avgdl or 1.0}


def index(queries=None, samples=None, rebuild=False):
	global _INDEX
	if _INDEX is None or rebuild:
		from ai_assist.engine import quick_queries as qq
		from ai_assist.engine.nlu_samples import SAMPLES
		_INDEX = _build_index(queries or qq.QUERIES, samples or SAMPLES)
	return _INDEX


# ── matching ─────────────────────────────────────────────────────────────────

LABEL_BOOST = 1.9

MIN_SCORE = 0.42      # below this we genuinely do not know
MIN_MARGIN = 0.08     # top must beat runner-up by this, else it is ambiguous


def rank(message, limit=3):
    """Score every query against the message with BM25.

    BM25 rather than plain overlap because document length matters here: an
    intent with three sample phrasings should not beat a well-described one
    just because a single hit covers more of its tiny vocabulary. `b` controls
    how hard length is normalised; k1 is fixed since our term frequencies are
    all 1 (documents are token sets).
    """
    idx = index()
    want = tokens(message)
    if not want:
        return []
    idf, docs, labels = idx["idf"], idx["docs"], idx["labels"]
    avgdl = idx["avgdl"]
    k1, b = 1.2, 0.5

    want_weight = sum(idf.get(t, 1.0) for t in want) or 1.0
    scored = []
    for qid, doc in docs.items():
        hit = want & doc
        if not hit:
            continue
        dl = len(doc) or 1
        norm = k1 * (1 - b + b * (dl / avgdl))
        lab = labels.get(qid, set())
        # LABEL_BOOST: "Profit & Loss" naming the intent is far stronger
        # evidence than the same word buried in one of its sample phrasings.
        got = sum(
            idf.get(t, 1.0) * (LABEL_BOOST if t in lab else 1.0) * (k1 + 1) / (1 + norm)
            for t in hit
        )
        # Breadth bonus: explaining three words of the question is stronger
        # evidence than one heavily-weighted hit on the intent's name.
        got *= 1.0 + 0.18 * (len(hit) - 1)
        scored.append((qid, got / want_weight))
    scored.sort(key=lambda x: -x[1])
    return scored[:limit]


def match(message):
	"""Resolve a message to an intent.

	Returns {"id", "score", "confident", "alternatives"}. `confident` is only
	true when the best match clears MIN_SCORE *and* beats the runner-up by
	MIN_MARGIN — an ambiguous question should be asked about, not guessed at.
	"""
	scored = rank(message, limit=3)
	if not scored:
		return {"id": None, "score": 0.0, "confident": False, "alternatives": []}
	top_id, top_score = scored[0]
	runner = scored[1][1] if len(scored) > 1 else 0.0
	confident = top_score >= MIN_SCORE and (top_score - runner) >= MIN_MARGIN
	return {
		"id": top_id,
		"score": round(top_score, 3),
		"confident": confident,
		"alternatives": [q for q, _ in scored[1:]],
	}


def match_free_text(message):
	"""Back-compatible entry point: a query id, or None."""
	m = match(message)
	return m["id"] if m["confident"] else None
