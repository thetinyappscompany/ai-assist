/* AI Assist — full page (/assist). Pairs with assist_page.bundle.css and www/assist/index.html.
 * Three tabs, each its own conversation with its own agent:
 *  - Chat (the Analyst): plain questions, plus the side panel's quick queries, which run
 *    straight away and come back as a full table to sort, filter, export or open in ERPNext
 *  - CoWork (the Operator): plain requests and uploaded bills become drafts; nothing is
 *    submitted until the person says so
 * Conversations are kept for this browser tab; favourites, open departments, the company
 * and the theme are kept for this browser.
 * Backend: ai_assist.api.boot / quick_query / desk_chat / vision_extract / list_agents. */
(function () {
	"use strict";
	var PREFS_KEY = "ai_assist_page"; // tab, company, favourites, open departments
	var THEME_KEY = "ai_assist_theme"; // also read by the page head, before first paint
	var CHATS_KEY = "ai_assist_page_chats"; // conversations: this browser tab only
	var MAX_LOG = 40;
	var MAX_FAVS = 8;
	var MAX_KEPT_ROWS = 200; // per result, in the saved conversation
	var FILTER_FROM = 8; // rows before a result offers a filter box
	var NARROW = "(max-width: 900px)";
	var TABS = {
		chat: {
			agent: "analyst",
			title: "What would you like to know?",
			greeting:
				"Ask about your business in plain words, or pick a quick query from the side panel. I'll answer with the figures and the records behind them.",
			placeholder: "Ask a question…",
			hint: "Reads only. Nothing in ERPNext is changed.",
			// Worded to land on instant answers: sub-second, and they work even
			// when no model is reachable.
			suggestions: [
				"Today's activity",
				"Business overview",
				"Outstanding receivables",
				"Low stock items",
			],
		},
		cowork: {
			agent: "operator",
			title: "What should we create?",
			greeting:
				"Tell me what to record, or upload a bill. I'll prepare a draft for you to check before anything is submitted.",
			placeholder: "Create a payment for…",
			hint: "Creates drafts only. You approve every submission.",
			suggestions: [
				"Record a customer payment",
				"Create a sales invoice",
				"Raise a material request",
			],
			upload: true,
		},
		builder: {
			agent: "builder",
			title: "What should we change?",
			greeting:
				"Tell me how your business needs ERPNext to work. I'll ask what I need, show you the plan, and stage the change for you to approve. Nothing goes live until you apply it.",
			placeholder: "Add an approval, a field, a report…",
			hint: "Stages changes. You apply them.",
			suggestions: [
				"Require my approval on big orders",
				"Add a field to Sales Invoice",
				"Email me overdue invoices weekly",
			],
		},
	};
	var TAB_IDS = ["chat", "cowork", "builder"];
	var CSRF = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";

	function svg(d, size, width) {
		return (
			'<svg viewBox="0 0 24 24" width="' +
			(size || 16) +
			'" height="' +
			(size || 16) +
			'" fill="none" stroke="currentColor" stroke-width="' +
			(width || 1.8) +
			'" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
			d +
			"</svg>"
		);
	}
	var SPARKLE =
		'<path d="M12 3l1.7 4.3L18 9l-4.3 1.7L12 15l-1.7-4.3L6 9l4.3-1.7L12 3z"/><path d="M18.5 14.5l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9.9-2.1z"/>';
	var ICONS = {
		sparkle: svg(SPARKLE, 17, 1.8),
		bot: svg(SPARKLE, 15, 1.9),
		bigsparkle: svg(SPARKLE, 22, 1.7),
		menu: svg('<path d="M4 6h16M4 12h16M4 18h16"/>', 18),
		plus: svg('<path d="M4 5h16v11H8l-4 3.5V5Z"/><path d="M12 8v5M9.5 10.5h5"/>'),
		moon: svg('<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>', 17),
		sun: svg(
			'<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
			17
		),
		settings: svg(
			'<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
			17
		),
		back: svg('<path d="M19 12H5M11 6l-6 6 6 6"/>', 15),
		attach: svg(
			'<path d="M21 12.5l-8.5 8.5a5.5 5.5 0 0 1-7.8-7.8l8.8-8.8a3.7 3.7 0 0 1 5.2 5.2l-8.8 8.8a1.8 1.8 0 0 1-2.6-2.6l8.1-8.1"/>',
			17
		),
		mic: svg(
			'<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
			17
		),
		send: svg('<path d="M5 12h13M12 6l6 6-6 6"/>', 16, 2),
		search: svg('<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>', 15),
		star: svg(
			'<path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z"/>',
			14
		),
		chev: svg('<path d="M9 6l6 6-6 6"/>', 14, 2),
		sort: svg('<path d="M12 19V5M6 11l6-6 6 6"/>', 12, 2),
		external: svg(
			'<path d="M14 4h6v6M20 4l-8 8"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
			13
		),
		download: svg('<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>', 13),
		bolt: svg('<path d="M13 3L5 13h6l-1 8 8-10h-6l1-8z"/>', 13),
		boltbig: svg('<path d="M13 3L5 13h6l-1 8 8-10h-6l1-8z"/>', 17),
		file: svg(
			'<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M12 18v-6M9.5 14.5L12 12l2.5 2.5"/>',
			17
		),
	};

	// Each department keeps one icon wherever it shows: its side-panel group, its
	// result cards, and the chips that lead to it. Colour is the open tab's.
	var DEPT_ICONS = {
		dashboard:
			'<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
		accounts: '<path d="M6 3h12M6 8h12M6 13l8.5 8M6 13h3M9 13c6.7 0 6.7-10 0-10"/>',
		sales: '<path d="M3 17l6-6 4 4 8-8"/><path d="M14 7h7v7"/>',
		purchase:
			'<circle cx="9" cy="20" r="1.5"/><circle cx="18" cy="20" r="1.5"/><path d="M2 3h3l2.7 12.4a2 2 0 0 0 2 1.6h7.7a2 2 0 0 0 2-1.6L21 7H6"/>',
		inventory: '<path d="M21 8l-9-5-9 5v8l9 5 9-5V8z"/><path d="M3 8l9 5 9-5M12 13v8"/>',
		hr: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0M16 4.5a3.5 3.5 0 0 1 0 7M18 14a6 6 0 0 1 3.5 6"/>',
		manufacturing:
			'<path d="M3 21V10l6 4v-4l6 4V6l6 3v12H3z"/><path d="M7 17h2M11 17h2M15 17h2"/>',
		projects:
			'<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/>',
	};
	var PAIR = ["lavender", "mint"]; // the page's two pastels, for things shown side by side

	function deptIcon(dept, size) {
		return svg(DEPT_ICONS[dept] || SPARKLE, size || 15);
	}

	/* ── small helpers ──────────────────────────────────────────────────── */
	function esc(t) {
		return String(t == null ? "" : t)
			.replace(/&/g, "&amp;")
			.replace(/</g, "&lt;")
			.replace(/>/g, "&gt;")
			.replace(/"/g, "&quot;");
	}

	function md(t) {
		var s = esc(t);
		s = s.replace(/^#{1,4}\s*(.+)$/gm, "<b>$1</b>"); /* markdown headings → bold lines */
		s = s.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
		s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
		s = s.replace(/^\s*[-*]\s+/gm, "• ");
		s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, function (m, txt, url) {
			// Desk links open beside the conversation rather than replacing it.
			if (/^\/(app|desk)(\/|$)/.test(url) || /^https?:\/\//.test(url)) {
				return '<a href="' + url + '" target="_blank" rel="noopener">' + txt + "</a>";
			}
			return txt;
		});
		return s;
	}

	function el(tag, cls, html) {
		var e = document.createElement(tag);
		if (cls) e.className = cls;
		if (html != null) e.innerHTML = html;
		return e;
	}

	function slug(doctype) {
		return "/app/" + String(doctype).toLowerCase().replace(/ /g, "-");
	}

	function queryString(filters) {
		var parts = [];
		Object.keys(filters || {}).forEach(function (k) {
			var v = filters[k];
			parts.push(
				encodeURIComponent(k) +
					"=" +
					encodeURIComponent(typeof v === "object" ? JSON.stringify(v) : v)
			);
		});
		return parts.length ? "?" + parts.join("&") : "";
	}

	// The agent's navigation, as links: on this page a jump would end the conversation.
	function actionLink(a) {
		if (!a) return null;
		if (a.type === "list" && a.doctype)
			return { href: slug(a.doctype) + queryString(a.filters), label: a.doctype + " list" };
		if (a.type === "form" && a.doctype && a.name)
			return {
				href: slug(a.doctype) + "/" + encodeURIComponent(a.name),
				label: a.doctype + " " + a.name,
			};
		if (a.type === "new" && a.doctype)
			return { href: slug(a.doctype) + "/new", label: "New " + a.doctype };
		if ((a.type === "query-report" || a.type === "report") && (a.report || a.doctype)) {
			return {
				href:
					"/app/query-report/" +
					encodeURIComponent(a.report || a.doctype) +
					queryString(a.filters),
				label: a.report || a.doctype,
			};
		}
		return null;
	}

	function localHref(href) {
		return typeof href === "string" && /^\/(?!\/)/.test(href) ? href : "";
	}

	/* ── preferences (this browser) ─────────────────────────────────────── */
	function loadPrefs() {
		try {
			return JSON.parse(localStorage.getItem(PREFS_KEY) || "{}") || {};
		} catch (e) {
			return {};
		}
	}
	function patchPrefs(p) {
		var s = loadPrefs();
		for (var k in p) s[k] = p[k];
		try {
			localStorage.setItem(PREFS_KEY, JSON.stringify(s));
		} catch (e) {
			// Storage is full or switched off: the preference is not remembered.
		}
	}

	/* ── server ─────────────────────────────────────────────────────────── */
	function serverMessage(j) {
		try {
			var msgs = JSON.parse(j._server_messages || "[]");
			if (msgs.length) return el("div", null, JSON.parse(msgs[0]).message || "").textContent;
		} catch (e) {
			// Not the JSON we expected: fall through to no message.
		}
		return "";
	}

	function call(method, args) {
		return fetch("/api/method/" + method, {
			method: "POST",
			credentials: "same-origin",
			headers: {
				"Content-Type": "application/json",
				Accept: "application/json",
				"X-Frappe-CSRF-Token": CSRF,
			},
			body: JSON.stringify(args || {}),
		}).then(
			function (r) {
				return r
					.json()
					.catch(function () {
						return {};
					})
					.then(function (j) {
						if (r.ok) return j.message;
						if (
							r.status === 401 ||
							/SessionExpired|CSRFTokenError|AuthenticationError/.test(
								j.exc_type || ""
							)
						) {
							location.href =
								"/login?redirect-to=" +
								encodeURIComponent("/assist" + location.hash);
						}
						throw new Error(
							serverMessage(j) ||
								"Something went wrong (" + r.status + "). Try again."
						);
					});
			},
			function () {
				throw new Error("Couldn't reach the server. Check your connection and try again.");
			}
		);
	}

	/* ── conversations: one per tab, kept for this browser tab ───────────── */
	var chats = {};

	// Whose conversations these are. A browser tab outlives a sign-out, and the
	// next person to sign in on it must not find the last person's questions,
	// answers and figures waiting, or have them sent along with their own.
	var ASKING = (document.querySelector('meta[name="aa-user"]') || {}).content || "";

	function loadChats() {
		var saved = {};
		try {
			saved = JSON.parse(sessionStorage.getItem(CHATS_KEY) || "{}") || {};
		} catch (e) {
			// Unreadable or blocked storage: start with empty conversations.
		}
		if (saved.for !== ASKING) {
			saved = {};
			try {
				sessionStorage.removeItem(CHATS_KEY);
			} catch (e2) {
				// Nothing to clear, or storage is switched off.
			}
		}
		TAB_IDS.forEach(function (id) {
			var s = saved[id] || {};
			chats[id] = {
				history: s.history || [],
				state: s.state || null,
				log: s.log || [],
				busy: false,
			};
		});
	}

	function saveChats() {
		var out = { for: ASKING };
		TAB_IDS.forEach(function (id) {
			var c = chats[id];
			out[id] = { history: c.history, state: c.state, log: c.log.slice(-MAX_LOG) };
		});
		try {
			sessionStorage.setItem(CHATS_KEY, JSON.stringify(out));
		} catch (e) {
			// Full: keep the newest few entries rather than nothing.
			TAB_IDS.forEach(function (id) {
				out[id].log = out[id].log.slice(-6);
			});
			try {
				sessionStorage.setItem(CHATS_KEY, JSON.stringify(out));
			} catch (e2) {
				// Still does not fit, or storage is off: the conversations stay in
				// memory only.
			}
		}
	}

	function keepResult(res) {
		if (!res || typeof res !== "object") return null;
		var out = {};
		["title", "summary", "kpis", "columns", "link", "total_count"].forEach(function (k) {
			out[k] = res[k];
		});
		out.rows = (res.rows || []).slice(0, MAX_KEPT_ROWS);
		if (!out.total_count) out.total_count = (res.rows || []).length;
		return out;
	}

	/* ── page state ─────────────────────────────────────────────────────── */
	var B = null; // what ai_assist.api.boot said
	var activeTab = "chat";
	// A file they attached and have not sent yet, for each tab. Nothing is read
	// until they send: reading is what costs, and they may have something to
	// say about it first.
	var staged = {};
	var stagedBar;
	// The shortcuts list above the box, and whether a new one is being named.
	var scBox,
		scBtn,
		scSaving = false;
	// Requests they can start from, as text put in the box for them to add to.
	// Sent unchanged, one of these is carried out like the button of that name.
	var UPLOAD_PROMPTS = [
		{
			id: "purchase_invoice",
			label: "Purchase Invoice",
			text: "Create a Purchase Invoice from this bill",
			doctype: "Purchase Invoice",
		},
		{
			id: "expense_claim",
			label: "Expense Claim",
			text: "Create an Expense Claim from this bill",
			doctype: "Expense Claim",
		},
		{
			id: "journal_entry",
			label: "Journal Entry",
			text: "Create a Journal Entry for this bill",
			doctype: "Journal Entry",
		},
		{ id: "summary", label: "What does it say?", text: "Just show me what it says" },
	];

	// The ready-made requests this person can actually make. An Expense Claim
	// is only a thing where the HR app is installed, and offered without it
	// the bill was read, and paid for, to be told so.
	function uploadPrompts() {
		var can = (B || {}).can_create;
		if (!can) return UPLOAD_PROMPTS;
		return UPLOAD_PROMPTS.filter(function (p) {
			return !p.doctype || can.indexOf(p.doctype) !== -1;
		});
	}
	var agentsNotice = "";
	var app,
		side,
		sideBody,
		sideList,
		threads = {},
		form,
		ta,
		sendBtn,
		attachBtn,
		micBtn,
		fileInp,
		draftBar,
		hint;
	var hintTimer = null;

	function company() {
		var c = loadPrefs().company;
		if (B && B.companies.indexOf(c) !== -1) return c;
		return (B && B.company) || "";
	}

	function labelFor(id) {
		return (B && B.labels && B.labels[id]) || String(id).replace(/_/g, " ");
	}

	function deptOf(queryId) {
		return (B && B.query_departments && B.query_departments[queryId]) || "";
	}

	// An instant answer arrives without its query id; its title is the query's label.
	function deptOfTitle(title) {
		var t = String(title || "").toLowerCase();
		for (var id in (B && B.labels) || {})
			if (B.labels[id].toLowerCase() === t) return deptOf(id);
		return "";
	}

	function followUps(res) {
		return ((res && res.followUps) || []).slice(0, 4).map(function (id) {
			return { id: id, label: labelFor(id), dept: deptOf(id) };
		});
	}

	/* ── result card: KPIs, then the whole table ─────────────────────────── */
	function toNum(v) {
		if (typeof v === "number") return v;
		var s = String(v == null ? "" : v).replace(/[₹$€£,\s%]/g, "");
		return /^-?\d+(\.\d+)?$/.test(s) ? parseFloat(s) : NaN;
	}

	function sortKey(v, numeric) {
		if (numeric) {
			var n = toNum(v);
			return isNaN(n) ? -Infinity : n;
		}
		var s = String(v == null ? "" : v).trim();
		var d = s.match(/^(\d{2})[-/.](\d{2})[-/.](\d{4})$/); // day-first dates sort by year
		if (d) return d[3] + "-" + d[2] + "-" + d[1];
		return s.toLowerCase();
	}

	function toCsv(columns, rows) {
		function cell(v) {
			var s = String(v == null ? "" : v);
			return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
		}
		return [columns.map(cell).join(",")]
			.concat(
				rows.map(function (r) {
					return columns
						.map(function (c) {
							return cell(r[c]);
						})
						.join(",");
				})
			)
			.join("\r\n");
	}

	function download(name, text) {
		var blob = new Blob(["﻿" + text], { type: "text/csv;charset=utf-8" }); // BOM: Excel reads ₹ right
		var a = el("a");
		a.href = URL.createObjectURL(blob);
		a.download = name;
		document.body.appendChild(a);
		a.click();
		setTimeout(function () {
			URL.revokeObjectURL(a.href);
			a.remove();
		}, 0);
	}

	function resultCard(res, withSummary, dept) {
		var card = el("div", "aa-card");
		var cols = res.columns || [];
		var rows = res.rows || [];
		var link = localHref(res.link);
		var head = el(
			"div",
			"aa-card-head",
			'<span class="aa-card-ic">' +
				deptIcon(dept, 18) +
				"</span>" +
				'<div class="aa-card-title"><h2>' +
				esc(res.title || "Result") +
				"</h2>" +
				(withSummary && res.summary ? "<p>" + esc(res.summary) + "</p>" : "") +
				"</div>"
		);
		var actions = el("div", "aa-card-actions");
		if (rows.length && cols.length) {
			var csv = el("button", "aa-btn", ICONS.download + "CSV");
			csv.type = "button";
			csv.title = "Download these rows as CSV";
			actions.appendChild(csv);
		}
		if (link) {
			var open = el("a", "aa-btn", "Open in ERPNext " + ICONS.external);
			open.href = link;
			open.target = "_blank";
			open.rel = "noopener";
			actions.appendChild(open);
		}
		head.appendChild(actions);
		card.appendChild(head);

		var kpis = (res.kpis || []).filter(function (k) {
			return k && k.label;
		});
		if (kpis.length) {
			// Neighbouring tiles alternate the two pastels so they never blend.
			card.appendChild(
				el(
					"div",
					"aa-kpis",
					kpis
						.map(function (k, i) {
							var dot = /^#[0-9a-f]{3,8}$/i.test(k.color || "")
								? '<i style="background:' + k.color + '"></i>'
								: "";
							return (
								'<div class="aa-kpi aa-hue-' +
								PAIR[i % 2] +
								'"><span>' +
								dot +
								esc(k.label) +
								"</span><b>" +
								esc(k.value) +
								"</b></div>"
							);
						})
						.join("")
				)
			);
		}

		if (!rows.length || !cols.length) {
			if (!kpis.length)
				card.appendChild(el("div", "aa-card-empty", "Nothing to show for this one."));
			return card;
		}

		var numeric = cols.map(function (c) {
			var seen = 0;
			for (var i = 0; i < rows.length; i++) {
				var v = rows[i][c];
				if (v === null || v === undefined || v === "") continue;
				if (isNaN(toNum(v))) return false;
				seen++;
			}
			return seen > 0;
		});
		var view = { col: -1, dir: 1, text: "" };
		var tools = null,
			count = null;
		if (rows.length > FILTER_FROM) {
			tools = el(
				"div",
				"aa-tools",
				'<input type="search" placeholder="Filter these rows" aria-label="Filter rows"><span></span>'
			);
			count = tools.querySelector("span");
			card.appendChild(tools);
		}
		var wrap = el("div", "aa-table-wrap");
		var table = el("table", "aa-table");
		table.innerHTML =
			"<thead><tr>" +
			cols
				.map(function (c, i) {
					return (
						'<th scope="col"' +
						(numeric[i] ? ' class="aa-num"' : "") +
						'><button type="button" data-col="' +
						i +
						'">' +
						esc(c) +
						'<span class="aa-sort">' +
						ICONS.sort +
						"</span></button></th>"
					);
				})
				.join("") +
			"</tr></thead><tbody></tbody>";
		wrap.appendChild(table);
		card.appendChild(wrap);
		var tbody = table.tBodies[0];

		function visible() {
			var q = view.text.toLowerCase();
			var out = !q
				? rows.slice()
				: rows.filter(function (r) {
						return cols.some(function (c) {
							return (
								String(r[c] == null ? "" : r[c])
									.toLowerCase()
									.indexOf(q) !== -1
							);
						});
				  });
			if (view.col >= 0) {
				var c = cols[view.col],
					n = numeric[view.col];
				out.sort(function (a, b) {
					var x = sortKey(a[c], n),
						y = sortKey(b[c], n);
					return (x < y ? -1 : x > y ? 1 : 0) * view.dir;
				});
			}
			return out;
		}

		function draw() {
			var list = visible();
			tbody.innerHTML =
				list
					.map(function (r) {
						return (
							"<tr>" +
							cols
								.map(function (c, i) {
									var v = r[c] == null ? "" : r[c];
									return (
										"<td" +
										(numeric[i] ? ' class="aa-num"' : "") +
										' title="' +
										esc(v) +
										'">' +
										esc(v) +
										"</td>"
									);
								})
								.join("") +
							"</tr>"
						);
					})
					.join("") || '<tr><td colspan="' + cols.length + '">No rows match.</td></tr>';
			table.querySelectorAll("th").forEach(function (th, i) {
				if (i === view.col)
					th.setAttribute("aria-sort", view.dir > 0 ? "ascending" : "descending");
				else th.removeAttribute("aria-sort");
			});
			if (count)
				count.textContent =
					list.length === rows.length
						? rows.length + " rows"
						: list.length + " of " + rows.length + " rows";
			return list;
		}

		table.querySelector("thead").addEventListener("click", function (e) {
			var b = e.target.closest("button[data-col]");
			if (!b) return;
			var i = +b.getAttribute("data-col");
			// First click sorts the way people usually want: big numbers first, words A–Z.
			if (view.col === i) view.dir = -view.dir;
			else {
				view.col = i;
				view.dir = numeric[i] ? -1 : 1;
			}
			draw();
		});
		if (tools) {
			tools.querySelector("input").addEventListener("input", function (e) {
				view.text = e.target.value.trim();
				draw();
			});
		}
		var csvBtn = actions.querySelector("button");
		if (csvBtn) {
			csvBtn.addEventListener("click", function () {
				var name =
					String(res.title || "ai-assist")
						.toLowerCase()
						.replace(/[^a-z0-9]+/g, "-")
						.replace(/^-|-$/g, "") || "ai-assist";
				download(name + ".csv", toCsv(cols, visible()));
			});
		}
		draw();

		var more = (res.total_count || rows.length) - rows.length;
		if (more > 0) {
			card.appendChild(
				el(
					"div",
					"aa-card-foot",
					"Showing " +
						rows.length +
						" of " +
						res.total_count +
						"." +
						(link
							? ' <a href="' +
							  esc(link) +
							  '" target="_blank" rel="noopener">See all in ERPNext</a>'
							: "")
				)
			);
		}
		return card;
	}

	/* ── the conversation ───────────────────────────────────────────────── */
	function emptyState(tab) {
		var t = TABS[tab];
		return el(
			"div",
			"aa-empty",
			'<div class="aa-empty-mark">' +
				ICONS.bigsparkle +
				"</div>" +
				"<h1>" +
				esc(t.title) +
				"</h1><p>" +
				esc(t.greeting) +
				"</p>" +
				'<div class="aa-chips">' +
				savedShortcuts(USED_IN[tab])
					.slice(0, 3)
					.map(function (row, i) {
						return (
							'<button type="button" class="aa-chip aa-chip-mine aa-hue-' +
							PAIR[i % 2] +
							'" data-shortcut="' +
							esc(row.name) +
							'" title="' +
							esc(row.prompt) +
							'">' +
							ICONS.bolt +
							esc(row.label) +
							"</button>"
						);
					})
					.join("") +
				t.suggestions
					.map(function (s, i) {
						return (
							'<button type="button" class="aa-chip aa-hue-' +
							PAIR[i % 2] +
							'" data-say="' +
							esc(s) +
							'">' +
							esc(s) +
							"</button>"
						);
					})
					.join("") +
				"</div>"
		);
	}

	/* ── what an answer took ────────────────────────────────────────────── */
	// Kept with the answer it belongs to. Everybody is sent what their own
	// answer took. What is left, and that it is running low, is sent only to
	// the people who can buy more: the server decides who that is.
	function costOf(m) {
		var spent = Number((m || {}).credits_spent || 0);
		var left = (m || {}).credits_left;
		if (!(spent > 0) && left == null) return null;
		var cost = {};
		if (spent > 0) cost.spent = spent;
		if (left != null) cost.left = Number(left);
		if ((m || {}).credits_low) cost.low = true;
		return cost;
	}

	function credits(n) {
		n = Number(n) || 0;
		var shown = Math.abs(n) < 10 ? Math.round(n * 10) / 10 : Math.round(n);
		return shown.toLocaleString("en-IN");
	}

	function costHtml(cost) {
		if (!cost) return "";
		var parts = [];
		if (cost.spent)
			parts.push(credits(cost.spent) + (cost.spent === 1 ? " credit" : " credits"));
		if (cost.left != null) parts.push(credits(cost.left) + " left");
		if (cost.low)
			parts.push(
				'<a class="aa-low" href="/app/ai-assist-account" target="_blank" rel="noopener">running low, top up</a>'
			);
		return parts.length ? parts.join(" · ") : "";
	}

	function entryEl(e) {
		if (e.t === "u")
			return el("div", "aa-row u", '<div class="aa-msg">' + esc(e.text) + "</div>");
		if (e.t === "q") {
			return el(
				"div",
				"aa-row u",
				'<div class="aa-msg aa-q" title="Quick query">' +
					(e.dept ? deptIcon(e.dept, 14) : ICONS.bolt) +
					esc(e.label) +
					"</div>"
			);
		}
		var row = el(
			"div",
			"aa-row b" + (e.error ? " aa-error" : ""),
			'<span class="aa-bot" aria-hidden="true">' + ICONS.bot + "</span>"
		);
		var msg = el("div", "aa-msg");
		if (e.text) msg.appendChild(el("div", "aa-text", md(e.text)));
		if (e.result) msg.appendChild(resultCard(e.result, !e.text, e.dept));
		if (e.links && e.links.length) {
			msg.appendChild(
				el(
					"div",
					"aa-chips aa-links",
					e.links
						.map(function (l) {
							var href = localHref(l.href);
							return href
								? '<a class="aa-chip aa-hue-mint" href="' +
										esc(href) +
										'" target="_blank" rel="noopener">Open ' +
										esc(l.label) +
										" " +
										ICONS.external +
										"</a>"
								: "";
						})
						.join("")
				)
			);
		}
		// What can be done with a document that was just read: pressed, not typed.
		if (e.pick && e.pick.upload && (e.pick.choices || []).length) {
			msg.appendChild(
				el(
					"div",
					"aa-chips aa-pick",
					e.pick.choices
						.map(function (choice) {
							return (
								'<button type="button" class="aa-chip" data-pick="' +
								esc(choice.id) +
								'" data-upload="' +
								esc(e.pick.upload) +
								'" data-label="' +
								esc(choice.label) +
								'">' +
								esc(choice.label) +
								"</button>"
							);
						})
						.join("")
				)
			);
		}
		if (e.follow && e.follow.length) {
			msg.appendChild(
				el(
					"div",
					"aa-chips aa-follow",
					"<span>Related</span>" +
						e.follow
							.map(function (f) {
								return (
									'<button type="button" class="aa-chip" data-q="' +
									esc(f.id) +
									'" data-label="' +
									esc(f.label) +
									'">' +
									(f.dept ? deptIcon(f.dept, 13) : "") +
									esc(f.label) +
									"</button>"
								);
							})
							.join("")
				)
			);
		}
		if (e.cost) {
			var took = costHtml(e.cost);
			if (took) msg.appendChild(el("div", "aa-cost", took));
		}
		row.appendChild(msg);
		return row;
	}

	function renderThread(tab) {
		var box = threads[tab],
			c = chats[tab];
		box.innerHTML = "";
		if (!c.log.length) box.appendChild(emptyState(tab));
		c.log.forEach(function (e) {
			box.appendChild(entryEl(e));
		});
		if (c.busy)
			c.typing = box.appendChild(
				el("div", "aa-typing", "<span></span><span></span><span></span>")
			);
		box.scrollTop = box.scrollHeight;
	}

	function reveal(tab, node) {
		var box = threads[tab];
		// A tall answer is read from its top; a short one sits at the bottom.
		var top = Math.min(node.offsetTop - 16, box.scrollHeight - box.clientHeight);
		var still = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
		if (box.scrollTo) box.scrollTo({ top: top, behavior: still ? "auto" : "smooth" });
		else box.scrollTop = top;
	}

	function addEntry(tab, entry) {
		var c = chats[tab],
			box = threads[tab];
		if (!c.log.length) box.innerHTML = "";
		c.log.push(entry);
		if (c.log.length > MAX_LOG) {
			c.log.splice(0, c.log.length - MAX_LOG);
			box.removeChild(box.firstChild);
		}
		var node = entryEl(entry);
		if (c.typing && c.typing.parentNode === box) box.insertBefore(node, c.typing);
		else box.appendChild(node);
		if (entry.t === "b") reveal(tab, node);
		else box.scrollTop = box.scrollHeight;
		saveChats();
	}

	function startBusy(tab) {
		var c = chats[tab];
		c.busy = true;
		c.typing = threads[tab].appendChild(
			el("div", "aa-typing", "<span></span><span></span><span></span>")
		);
		threads[tab].scrollTop = threads[tab].scrollHeight;
		if (tab === activeTab) sendBtn.disabled = true;
	}

	function endBusy(tab) {
		var c = chats[tab];
		c.busy = false;
		if (c.typing) {
			c.typing.remove();
			c.typing = null;
		}
		if (tab === activeTab) sendBtn.disabled = false;
	}

	function markUnread(tab) {
		if (tab === activeTab) return;
		var b = app.querySelector('.aa-tabs button[data-tab="' + tab + '"]');
		if (b) b.classList.add("aa-unread");
	}

	function flashHint(text) {
		hint.textContent = text;
		clearTimeout(hintTimer);
		hintTimer = setTimeout(renderHint, 3500);
	}

	function renderHint() {
		hint.textContent = agentsNotice || TABS[activeTab].hint;
	}

	function renderDraft() {
		var st = chats[activeTab].state;
		var d = st && st.phase === "drafted" && st.draft;
		if (!d) {
			draftBar.hidden = true;
			draftBar.innerHTML = "";
			return;
		}
		var href = localHref(d.link) || slug(d.doctype) + "/" + encodeURIComponent(d.docname);
		// What may be done with it next is the server's to say: "yes" for a
		// draft that can be submitted from here, "approval" for one that goes
		// through a workflow, "no" for a record that is simply saved.
		var how = d.submit || "yes";
		draftBar.hidden = false;
		draftBar.innerHTML =
			'<span class="aa-draft-text">' +
			(how === "no" ? "Saved: <b>" : "Draft ready: <b>") +
			esc(d.docname) +
			"</b> · " +
			esc(d.doctype) +
			(how === "approval" ? " · needs approval, open it to send it on" : "") +
			"</span>" +
			'<a class="aa-btn" href="' +
			esc(href) +
			'" target="_blank" rel="noopener">Open ' +
			ICONS.external +
			"</a>" +
			'<button class="aa-btn" type="button" data-say="discard">' +
			(how === "no" ? "Delete" : "Discard") +
			"</button>" +
			(how === "yes"
				? '<button class="aa-btn aa-primary" type="button" data-say="submit">Submit</button>'
				: "");
	}

	/* ── asking ─────────────────────────────────────────────────────────── */
	// `quiet` is for a request made by pressing a choice: what they pressed is
	// already shown as what they said, so the request itself is not shown again.
	function sendText(tab, txt, quiet) {
		var c = chats[tab];
		if (c.busy) return;
		if (!quiet) addEntry(tab, { t: "u", text: txt });
		startBusy(tab);
		var args = {
			message: txt,
			history: c.history,
			agent: TABS[tab].agent,
			state: c.state,
		};
		// A bill they uploaded and that is still waiting for its document.
		if (c.upload) args.upload = c.upload;
		call("ai_assist.api.desk_chat", args).then(
			function (m) {
				m = m || {};
				endBusy(tab);
				c.history = m.history || c.history;
				c.state = m.state || null;
				// On a draft now, so there is nothing left waiting.
				if (m.attached) c.upload = null;
				var res = m.result && m.result.columns ? keepResult(m.result) : null;
				addEntry(tab, {
					t: "b",
					text: m.reply || m.error || "…",
					result: res,
					dept: res ? deptOfTitle(res.title) : "",
					links: (m.actions || []).map(actionLink).filter(Boolean),
					follow: res ? followUps(m.result) : [],
					cost: costOf(m),
				});
				if (tab === activeTab) renderDraft();
				markUnread(tab);
			},
			function (err) {
				endBusy(tab);
				addEntry(tab, { t: "b", text: err.message, error: true });
			}
		);
	}

	function runQuery(id, label) {
		if (activeTab !== "chat") setTab("chat");
		if (chats.chat.busy) {
			flashHint("Still answering the last question. One moment.");
			return;
		}
		closePanel();
		var dept = deptOf(id);
		addEntry("chat", { t: "q", id: id, label: label, dept: dept });
		startBusy("chat");
		call("ai_assist.api.quick_query", { query_id: id, company: company() }).then(
			function (m) {
				m = m || {};
				endBusy("chat");
				if (!m.success) {
					addEntry("chat", {
						t: "b",
						text: m.error || "Couldn't run that query.",
						error: true,
					});
					return;
				}
				var res = m.result || {};
				if (!res.title) res.title = label;
				addEntry("chat", {
					t: "b",
					text: "",
					result: keepResult(res),
					follow: followUps(res),
					dept: dept,
					cost: costOf(m),
				});
			},
			function (err) {
				endBusy("chat");
				addEntry("chat", { t: "b", text: err.message, error: true });
			}
		);
	}

	function send() {
		var txt = ta.value.trim();
		if (!txt && !staged[activeTab]) return;
		if (chats[activeTab].busy) {
			flashHint("Still answering the last question. One moment.");
			return;
		}
		// A file is waiting: it goes now, with what they typed about it. Sent
		// with nothing typed, it is read and they are offered what can be done.
		if (staged[activeTab]) {
			ta.value = "";
			autosize();
			return sendUpload(activeTab, txt);
		}
		ta.value = "";
		autosize();
		sendText(activeTab, txt);
	}

	// A reply that came from this site alone: a document read and its choices
	// offered, a matched bill drafted, or what the document says.
	function showHandled(tab, m) {
		var c = chats[tab];
		c.state = m.state || null;
		var entry = {
			t: "b",
			text: m.reply,
			links: (m.actions || []).map(actionLink).filter(Boolean),
		};
		if (m.upload && (m.choices || []).length)
			entry.pick = { upload: m.upload, choices: m.choices };
		addEntry(tab, entry);
		if (tab === activeTab) renderDraft();
		markUnread(tab);
	}

	// One of the choices offered for an uploaded document was pressed.
	function pickUpload(tab, upload, choice) {
		var c = chats[tab];
		if (c.busy) return;
		addEntry(tab, { t: "u", text: choice.label });
		startBusy(tab);
		call("ai_assist.api.use_upload", {
			upload: upload,
			choice: choice.id,
			agent: TABS[tab].agent,
		}).then(
			function (m) {
				endBusy(tab);
				m = m || {};
				c.upload = m.upload || null;
				// More than this site can do alone: the assistant is asked, in
				// their name, and what they pressed stands as what they said.
				if (m.message) return sendText(tab, m.message, true);
				if (!m.reply) {
					addEntry(tab, {
						t: "b",
						text: "Something went wrong. Try again.",
						error: true,
					});
					return;
				}
				c.history = (c.history || []).concat([
					{ role: "user", content: choice.label },
					{ role: "assistant", content: m.reply },
				]);
				showHandled(tab, m);
			},
			function (err) {
				endBusy(tab);
				addEntry(tab, {
					t: "b",
					text: err.message || "Something went wrong.",
					error: true,
				});
			}
		);
	}

	function renderStaged() {
		var st = staged[activeTab];
		ta.placeholder = st ? "Say what to do with it, then send…" : TABS[activeTab].placeholder;
		stagedBar.hidden = !st;
		stagedBar.innerHTML = !st
			? ""
			: '<span class="aa-staged-file">' +
			  esc(st.name) +
			  '<button type="button" data-unstage="1" aria-label="Remove this file" title="Remove this file">&times;</button></span>' +
			  '<span class="aa-staged-say">Not read yet. Say what to do with it, or start from one of these:</span>' +
			  '<span class="aa-chips">' +
			  uploadPrompts()
					.map(function (prompt) {
						return (
							'<button type="button" class="aa-chip" data-prefill="' +
							esc(prompt.id) +
							'" title="' +
							esc(prompt.text) +
							'">' +
							esc(prompt.label) +
							"</button>"
						);
					})
					.join("") +
			  // And the requests they keep for a file of their own.
			  savedShortcuts("With a file")
					.map(function (row) {
						return (
							'<button type="button" class="aa-chip aa-chip-mine" data-shortcut="' +
							esc(row.name) +
							'" title="' +
							esc(row.prompt) +
							'">' +
							ICONS.bolt +
							esc(row.label) +
							"</button>"
						);
					})
					.join("") +
			  "</span>";
	}

	// A ready-made request is put in the box, not sent: they may want to add to it.
	function prefill(id) {
		var st = staged[activeTab];
		var prompt = UPLOAD_PROMPTS.filter(function (p) {
			return p.id === id;
		})[0];
		if (!st || !prompt) return;
		st.prompt = prompt;
		st.typed = prompt.text;
		ta.value = prompt.text;
		autosize();
		ta.focus();
		ta.setSelectionRange(ta.value.length, ta.value.length);
	}

	function uploadFile() {
		var f = fileInp.files && fileInp.files[0];
		fileInp.value = "";
		if (!f) return;
		var tab = activeTab;
		if (chats[tab].busy) {
			flashHint("Still answering the last question. One moment.");
			return;
		}
		if (f.size > 14 * 1024 * 1024) {
			addEntry(tab, {
				t: "b",
				text: "That file is too large. Keep it under 14 MB.",
				error: true,
			});
			return;
		}
		var rd = new FileReader();
		rd.onload = function () {
			staged[tab] = { name: f.name, data: rd.result };
			if (tab === activeTab) {
				renderStaged();
				ta.focus();
			}
		};
		rd.readAsDataURL(f);
	}

	// The waiting file is sent, with whatever they typed about it.
	function sendUpload(tab, txt) {
		var st = staged[tab];
		var c = chats[tab];
		if (!st || c.busy) return;
		delete staged[tab];
		if (tab === activeTab) renderStaged();
		addEntry(tab, { t: "u", text: "Uploaded: " + st.name + (txt ? "\n" + txt : "") });
		startBusy(tab);
		var args = { image: st.data, agent: TABS[tab].agent, filename: st.name };
		if (txt) args.instruction = txt;
		// A ready-made request they left as it was.
		if (st.prompt && st.prompt.text === txt) args.choice = st.prompt.id;
		call("ai_assist.api.vision_extract", args).then(
			function (m) {
				endBusy(tab);
				m = m || {};
				c.upload = m.upload || null;
				// More than this site can do alone: the assistant is asked, in
				// their name. What they typed already stands as what they said.
				if (m.message) return sendText(tab, m.message, true);
				if (!m.reply) {
					addEntry(tab, {
						t: "b",
						text: m.error || "Couldn't read that document.",
						error: true,
					});
					putBack(tab, st, txt);
					return;
				}
				c.history = (c.history || []).concat([
					{
						role: "user",
						content: "Uploaded a document: " + st.name + (txt ? ". " + txt : ""),
					},
					{ role: "assistant", content: m.reply },
				]);
				showHandled(tab, m);
			},
			function (err) {
				endBusy(tab);
				addEntry(tab, {
					t: "b",
					text: err.message || "Couldn't read that document.",
					error: true,
				});
				putBack(tab, st, txt);
			}
		);
	}

	// The file was not read. It goes back to waiting, with what they had typed,
	// so that trying again is one press and not finding the file a second time.
	function putBack(tab, st, txt) {
		if (staged[tab]) return;
		staged[tab] = st;
		if (tab !== activeTab) return;
		if (txt && !ta.value.trim()) {
			ta.value = txt;
			autosize();
		}
		renderStaged();
	}

	/* ── voice: the browser's own speech recognition ────────────────────── */
	var rec = null;

	function toggleVoice() {
		var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
		if (!SR) {
			flashHint("Voice input needs Chrome or Edge.");
			return;
		}
		if (rec) {
			rec.stop();
			return;
		}
		var base = ta.value.trim() ? ta.value.trim() + " " : "";
		rec = new SR();
		rec.lang = "en-IN";
		rec.interimResults = true;
		rec.onresult = function (e) {
			var t = "";
			for (var i = 0; i < e.results.length; i++) t += e.results[i][0].transcript;
			ta.value = base + t;
			autosize();
		};
		// The words land in the box for a look before sending; a misheard
		// amount should not become a draft on its own.
		rec.onend = function () {
			rec = null;
			micBtn.classList.remove("aa-listening");
			ta.focus();
		};
		rec.onerror = rec.onend;
		micBtn.classList.add("aa-listening");
		rec.start();
	}

	function autosize() {
		ta.style.height = "auto";
		ta.style.height = Math.min(ta.scrollHeight, 180) + "px";
	}

	/* ── side panel ─────────────────────────────────────────────────────── */
	function favs() {
		return (loadPrefs().favs || []).filter(function (id) {
			return B && B.labels[id];
		});
	}

	function itemHtml(id, label, extra) {
		var on = favs().indexOf(id) !== -1;
		return (
			'<li class="aa-item"><button type="button" class="aa-item-run" data-q="' +
			esc(id) +
			'" data-label="' +
			esc(label) +
			'" title="' +
			esc(label) +
			'"><span>' +
			esc(label) +
			"</span>" +
			(extra ? "<small>" + esc(extra) + "</small>" : "") +
			"</button>" +
			'<button type="button" class="aa-star' +
			(on ? " aa-on" : "") +
			'" data-star="' +
			esc(id) +
			'" aria-pressed="' +
			on +
			'" aria-label="' +
			(on ? "Remove from" : "Add to") +
			" favourites: " +
			esc(label) +
			'" title="' +
			(on ? "Remove from favourites" : "Add to favourites") +
			'">' +
			ICONS.star +
			"</button></li>"
		);
	}

	function renderQueryList(text) {
		if (!sideList) return;
		var q = (text || "").trim().toLowerCase();
		var depts = B.departments || [];
		if (q) {
			var hits = [];
			depts.forEach(function (d) {
				d.queries.forEach(function (x) {
					if (x.label.toLowerCase().indexOf(q) !== -1) hits.push([x, d.label]);
				});
			});
			sideList.innerHTML = hits.length
				? '<ul class="aa-items aa-flat">' +
				  hits
						.map(function (h) {
							return itemHtml(h[0].id, h[0].label, h[1]);
						})
						.join("") +
				  "</ul>"
				: '<div class="aa-side-note">No quick query matches. Press Enter to ask it as a question.</div>';
			return;
		}
		var open = loadPrefs().open || null;
		var html = "";
		var f = favs();
		if (f.length) {
			html +=
				'<div class="aa-group"><div class="aa-static-title"><span class="aa-dept-ic">' +
				ICONS.star +
				'</span>Favourites</div><ul class="aa-items aa-flat">' +
				f
					.map(function (id) {
						return itemHtml(id, labelFor(id));
					})
					.join("") +
				"</ul></div>";
		}
		depts.forEach(function (d, i) {
			var isOpen = open ? !!open[d.id] : i < 2;
			html +=
				'<div class="aa-group"><button type="button" class="aa-group-title" data-dept="' +
				esc(d.id) +
				'" aria-expanded="' +
				isOpen +
				'"><span class="aa-dept-ic">' +
				deptIcon(d.id) +
				"</span>" +
				esc(d.label) +
				'<span class="aa-count">' +
				d.queries.length +
				'</span><span class="aa-chev">' +
				ICONS.chev +
				"</span></button>" +
				'<ul class="aa-items"' +
				(isOpen ? "" : " hidden") +
				">" +
				d.queries
					.map(function (x) {
						return itemHtml(x.id, x.label);
					})
					.join("") +
				"</ul></div>";
		});
		if (!depts.length && !B.catalog_error)
			html +=
				'<div class="aa-side-note">No quick queries are switched on for you. Ask in the box instead.</div>';
		sideList.innerHTML = html;
	}

	function renderSide() {
		sideList = null;
		if (!B) return;
		var foot = side.querySelector(".aa-side-foot");
		if (foot) foot.remove();
		if (activeTab === "chat") {
			var html = "";
			if (B.companies.length > 1) {
				html +=
					'<label class="aa-field"><span>Company</span><select data-company>' +
					B.companies
						.map(function (c) {
							return (
								"<option" +
								(c === company() ? " selected" : "") +
								">" +
								esc(c) +
								"</option>"
							);
						})
						.join("") +
					"</select></label>";
			}
			if (B.catalog_error) {
				html +=
					'<div class="aa-side-note aa-error">' +
					esc(B.catalog_error) +
					"</div>" +
					'<div class="aa-side-note">Typed questions still work.</div>';
			} else {
				html +=
					'<div class="aa-search">' +
					ICONS.search +
					'<input type="search" placeholder="Find a quick query" aria-label="Find a quick query"><kbd>/</kbd></div>';
			}
			html += shortcutGroupHtml("Chat");
			html += "<div data-list></div>";
			sideBody.innerHTML = html;
			sideList = sideBody.querySelector("[data-list]");
			renderQueryList("");
			if (B.is_manager) {
				side.appendChild(
					el(
						"div",
						"aa-side-foot",
						'<a href="/app/ai-assist-settings" target="_blank" rel="noopener">Choose departments in AI Assist Settings</a>'
					)
				);
			}
			return;
		}
		var groups = [],
			byGroup = {};
		(B.tasks || []).forEach(function (t) {
			if (!byGroup[t.department]) {
				byGroup[t.department] = [];
				groups.push(t.department);
			}
			byGroup[t.department].push(t);
		});
		sideBody.innerHTML =
			'<button type="button" class="aa-upload-card" data-act="attach"><span class="aa-ic">' +
			ICONS.file +
			"</span>" +
			"<span><b>Read a bill</b><span>Upload a photo or PDF and get a draft to check</span></span></button>" +
			shortcutGroupHtml("CoWork") +
			groups
				.map(function (g) {
					return (
						'<div class="aa-group"><div class="aa-static-title"><span class="aa-dept-ic">' +
						deptIcon(g, 13) +
						"</span>" +
						esc(byGroup[g][0].group || "Other") +
						'</div><ul class="aa-items aa-flat">' +
						byGroup[g]
							.map(function (t) {
								return (
									'<li class="aa-item"><button type="button" class="aa-item-run" data-task="' +
									esc(t.id) +
									'" title="' +
									esc(t.prompt.trim()) +
									'…"><span>' +
									esc(t.label) +
									"</span></button></li>"
								);
							})
							.join("") +
						"</ul></div>"
					);
				})
				.join("") +
			(groups.length
				? ""
				: '<div class="aa-side-note">Describe what to create in the box.</div>');
	}

	function toggleFav(id) {
		var f = favs(),
			at = f.indexOf(id);
		if (at !== -1) f.splice(at, 1);
		else if (f.length >= MAX_FAVS) {
			flashHint("Up to " + MAX_FAVS + " favourites. Remove one first.");
			return;
		} else f.push(id);
		patchPrefs({ favs: f });
		var input = sideBody.querySelector(".aa-search input");
		renderQueryList(input ? input.value : "");
	}

	function toggleDept(btn) {
		var id = btn.getAttribute("data-dept");
		var isOpen = btn.getAttribute("aria-expanded") !== "true";
		btn.setAttribute("aria-expanded", String(isOpen));
		btn.nextElementSibling.hidden = !isOpen;
		var open = {};
		sideList.querySelectorAll("[data-dept]").forEach(function (b) {
			if (b.getAttribute("aria-expanded") === "true") open[b.getAttribute("data-dept")] = 1;
		});
		patchPrefs({ open: open });
	}

	function useTask(id) {
		var t = (B.tasks || []).filter(function (x) {
			return x.id === id;
		})[0];
		if (!t) return;
		closePanel();
		ta.value = t.prompt;
		autosize();
		ta.focus();
		ta.setSelectionRange(ta.value.length, ta.value.length);
	}

	function isNarrow() {
		return window.matchMedia && matchMedia(NARROW).matches;
	}
	function openPanel() {
		app.classList.add("aa-panel-open");
		app.querySelector(".aa-scrim").hidden = false;
	}
	function closePanel() {
		app.classList.remove("aa-panel-open");
		app.querySelector(".aa-scrim").hidden = true;
	}

	/* ── shortcuts ──────────────────────────────────────────────────────── */
	// What a person asks often, one press away: their own, the company's, and
	// the ready-made answers and entries. Their own are saved from whatever is
	// in the box.
	var USED_IN = { chat: "Chat", cowork: "CoWork" };

	// Whether this tab has shortcuts at all. Builder is a conversation.
	function shortcutsFor(tab) {
		return !!USED_IN[tab];
	}

	function shortcutsOpen() {
		return !!scBox && !scBox.hidden;
	}

	function savedShortcuts(usedIn) {
		return ((B || {}).shortcuts || []).filter(function (row) {
			return !usedIn || row.used_in === usedIn;
		});
	}

	function shortcutNamed(name) {
		return savedShortcuts().filter(function (row) {
			return row.name === name;
		})[0];
	}

	// Their own are also offered on an empty tab, in the side panel and beside
	// a waiting file, so all three are drawn again when the list changes.
	function shortcutsChanged(saved) {
		if (!B) return;
		B.shortcuts = saved || [];
		TAB_IDS.forEach(function (id) {
			if (!chats[id].log.length && !chats[id].busy) renderThread(id);
		});
		renderStaged();
		renderSide();
		if (shortcutsOpen()) {
			renderShortcuts();
			// The button that was pressed has just been drawn over. Left
			// nowhere, the keyboard would stop working on the list.
			scBox.querySelector(".aa-sc-head input").focus();
		}
	}

	function toggleShortcuts(show) {
		if (!scBox) return;
		var open = show !== undefined ? show : scBox.hidden;
		if (open && !shortcutsFor(activeTab)) open = false;
		scBox.hidden = !open;
		scBtn.setAttribute("aria-expanded", open ? "true" : "false");
		if (!open) return;
		scSaving = false;
		var find = scBox.querySelector(".aa-sc-head input");
		find.value = "";
		renderShortcuts();
		find.focus();
	}

	// One blank to fill in: [customer], [amount].
	var BLANK = /\[[^\[\]\n]{1,40}\]/g;

	// Put a request in the box for them to finish, with its first blank selected.
	function typeIntoBox(text) {
		closePanel();
		ta.value = text;
		autosize();
		ta.focus();
		BLANK.lastIndex = 0;
		var first = BLANK.exec(text);
		if (first) ta.setSelectionRange(first.index, first.index + first[0].length);
		else ta.setSelectionRange(text.length, text.length);
	}

	// Select the blank after (or before) where they are. False when there is none.
	function nextBlank(step) {
		var text = ta.value,
			found = [],
			m;
		BLANK.lastIndex = 0;
		while ((m = BLANK.exec(text))) found.push([m.index, m.index + m[0].length]);
		if (!found.length) return false;
		var at = step > 0 ? ta.selectionEnd : ta.selectionStart;
		var next =
			step > 0
				? found.filter(function (b) {
						return b[0] >= at;
				  })[0]
				: found
						.filter(function (b) {
							return b[1] <= at;
						})
						.pop();
		if (!next) return false;
		ta.setSelectionRange(next[0], next[1]);
		return true;
	}

	// One of their own, or one of the company's.
	function useShortcut(row) {
		if (!row) return;
		toggleShortcuts(false);
		var st = staged[activeTab];
		// Something to fill in, or a file waiting to be said something about:
		// it goes in the box. With neither, picking it is asking it.
		if (row.blanks || st || /[\s:]$/.test(row.prompt) || !shortcutsFor(activeTab)) {
			if (st) {
				st.prompt = null;
				st.typed = row.prompt;
			}
			return typeIntoBox(row.prompt);
		}
		var tab = row.used_in === "CoWork" ? "cowork" : "chat";
		if (tab !== activeTab) setTab(tab);
		if (chats[tab].busy) {
			flashHint("Still answering the last question. One moment.");
			return typeIntoBox(row.prompt);
		}
		closePanel();
		ta.value = "";
		autosize();
		sendText(tab, row.prompt);
	}

	function removeShortcut(name) {
		call("ai_assist.shortcuts.remove", { name: name }).then(
			function (m) {
				if (m && m.saved) shortcutsChanged(m.saved);
			},
			function (err) {
				flashHint(err.message);
			}
		);
	}

	// Their own, as a group at the top of the side panel.
	function shortcutGroupHtml(usedIn) {
		var rows = savedShortcuts(usedIn);
		if (!rows.length) {
			return (
				'<div class="aa-side-note aa-sc-tip">' +
				ICONS.bolt +
				" Keep what you ask often: type it in the box, then press the bolt beside it.</div>"
			);
		}
		return (
			'<div class="aa-group"><div class="aa-static-title"><span class="aa-dept-ic">' +
			ICONS.bolt +
			'</span>Your shortcuts</div><ul class="aa-items aa-flat">' +
			rows
				.map(function (row) {
					var mayRemove = row.mine || (row.shared && B.can_share);
					return (
						'<li class="aa-item"><button type="button" class="aa-item-run" data-shortcut="' +
						esc(row.name) +
						'" title="' +
						esc(row.prompt) +
						'"><span>' +
						esc(row.label) +
						"</span>" +
						(row.shared ? "<small>everyone</small>" : "") +
						"</button>" +
						(mayRemove
							? '<button type="button" class="aa-star aa-sc-x" data-unshortcut="' +
							  esc(row.name) +
							  '" aria-label="Remove this shortcut: ' +
							  esc(row.label) +
							  '" title="Remove this shortcut">&times;</button>'
							: "") +
						"</li>"
					);
				})
				.join("") +
			"</ul></div>"
		);
	}

	// Everything the list can show on this tab, as sections of rows.
	function shortcutSections() {
		var tab = activeTab,
			out = [];
		if (staged[tab]) {
			out.push({
				title: "For this file",
				rows: savedShortcuts("With a file")
					.map(function (row) {
						return { kind: "saved", row: row };
					})
					.concat(
						uploadPrompts().map(function (p) {
							return { kind: "upload", label: p.label, prompt: p.text, upload: p };
						})
					),
			});
		}
		var mine = savedShortcuts(USED_IN[tab]);
		out.push({
			title: "Yours",
			rows: mine
				.filter(function (row) {
					return !row.shared;
				})
				.map(function (row) {
					return { kind: "saved", row: row };
				}),
		});
		out.push({
			title: "For everyone here",
			rows: mine
				.filter(function (row) {
					return row.shared;
				})
				.map(function (row) {
					return { kind: "saved", row: row };
				}),
		});
		if (tab === "chat") {
			((B || {}).departments || []).forEach(function (d) {
				out.push({
					title: d.label,
					rows: (d.queries || []).map(function (q) {
						return { kind: "quick", label: q.label, q: q };
					}),
				});
			});
		} else if (tab === "cowork") {
			var groups = {},
				order = [];
			((B || {}).tasks || []).forEach(function (t) {
				var g = t.group || "Other";
				if (!groups[g]) {
					groups[g] = [];
					order.push(g);
				}
				groups[g].push({ kind: "entry", label: t.label, prompt: t.prompt });
			});
			order.forEach(function (g) {
				out.push({ title: g, rows: groups[g] });
			});
		}
		return out;
	}

	function shortcutRow(item) {
		var row = item.row;
		var label = row ? row.label : item.label;
		var prompt = row ? row.prompt : item.prompt || "";
		var how =
			item.kind === "quick"
				? "runs now"
				: row && !row.blanks && !staged[activeTab] && !/[\s:]$/.test(row.prompt)
				? "asks now"
				: "you finish it";
		var line = el("div", "aa-sc-row");
		line.setAttribute("role", "option");
		var use = el(
			"button",
			"aa-sc-use",
			"<b>" +
				esc(label) +
				"</b>" +
				(prompt && prompt !== label ? "<small>" + esc(prompt) + "</small>" : "")
		);
		use.type = "button";
		use.title = prompt || label;
		use.addEventListener("click", function () {
			pickShortcut(item);
		});
		line.appendChild(use);
		line.appendChild(el("span", "aa-sc-how", how));
		if (row && (row.mine || (row.shared && (B || {}).can_share))) {
			var del = el("button", "aa-sc-del", "&times;");
			del.type = "button";
			del.title = "Remove this shortcut";
			del.setAttribute("aria-label", "Remove this shortcut");
			del.addEventListener("click", function () {
				removeShortcut(row.name);
			});
			line.appendChild(del);
		}
		line._item = item;
		return line;
	}

	function pickShortcut(item) {
		if (item.kind === "saved") return useShortcut(item.row);
		toggleShortcuts(false);
		if (item.kind === "quick") return runQuery(item.q.id, item.q.label);
		var st = staged[activeTab];
		if (st) {
			st.prompt = item.upload || null;
			st.typed = item.prompt;
		}
		typeIntoBox(item.prompt);
	}

	function renderShortcuts() {
		var list = scBox.querySelector(".aa-sc-list");
		var want = scBox.querySelector(".aa-sc-head input").value.trim().toLowerCase();
		list.innerHTML = "";
		var shown = 0;
		shortcutSections().forEach(function (section) {
			var rows = section.rows.filter(function (item) {
				if (!want) return true;
				var row = item.row || item;
				return (
					String(row.label || "")
						.toLowerCase()
						.indexOf(want) !== -1 ||
					String(row.prompt || "")
						.toLowerCase()
						.indexOf(want) !== -1
				);
			});
			if (!rows.length) return;
			list.appendChild(el("div", "aa-sc-title", esc(section.title)));
			rows.forEach(function (item) {
				list.appendChild(shortcutRow(item));
				shown += 1;
			});
		});
		if (!shown) {
			list.appendChild(
				el(
					"div",
					"aa-sc-empty",
					esc(
						!B
							? "Loading…"
							: want
							? "Nothing matches that."
							: "No shortcuts yet. Type a request in the box, then save it here."
					)
				)
			);
		}
		var first = list.querySelector(".aa-sc-row");
		if (first) first.classList.add("aa-on");
		// While a name is being typed for a new one, the form is left alone:
		// drawn again it would lose the name and take the cursor from the search.
		if (!scSaving) renderShortcutFoot();
	}

	// Where what is in the box is saved as a shortcut of their own.
	function renderShortcutFoot() {
		var foot = scBox.querySelector(".aa-sc-foot");
		var typed = ta.value.trim();
		var limits = (B || {}).shortcut_limits || {};
		foot.innerHTML = "";
		if (!typed) {
			foot.appendChild(
				el("span", "", "To keep one of your own, type it in the box and open this again.")
			);
			return;
		}
		if (!scSaving) {
			var start = el(
				"button",
				"aa-sc-link",
				ICONS.bolt + " Save what is in the box as a shortcut"
			);
			start.type = "button";
			start.addEventListener("click", function () {
				scSaving = true;
				renderShortcutFoot();
			});
			foot.appendChild(start);
			return;
		}
		var name = el("input");
		name.type = "text";
		name.maxLength = limits.label || 40;
		name.placeholder = "Name it";
		name.setAttribute("aria-label", "Name of the shortcut");
		name.value = typed.replace(/\s+/g, " ").slice(0, limits.label || 40);
		foot.appendChild(name);
		var everyone = null;
		if ((B || {}).can_share) {
			var lab = el("label");
			everyone = el("input");
			everyone.type = "checkbox";
			lab.appendChild(everyone);
			lab.appendChild(document.createTextNode("For everyone"));
			lab.title = "Show it to everybody who uses AI Assist on this site";
			foot.appendChild(lab);
		}
		var said = el("span", "aa-sc-said");
		var save = el("button", "aa-sc-save", "Save");
		save.type = "button";
		save.addEventListener("click", function () {
			save.disabled = true;
			said.textContent = "";
			call("ai_assist.shortcuts.save", {
				label: name.value,
				prompt: typed,
				used_in: staged[activeTab] ? "With a file" : USED_IN[activeTab],
				shared: everyone && everyone.checked ? 1 : 0,
			}).then(
				function (m) {
					save.disabled = false;
					if (!m || !m.saved) return;
					scSaving = false;
					shortcutsChanged(m.saved);
					flashHint("Shortcut saved.");
				},
				function (err) {
					save.disabled = false;
					said.textContent = err.message;
				}
			);
		});
		foot.appendChild(save);
		foot.appendChild(said);
		name.addEventListener("keydown", function (e) {
			if (e.key === "Enter" && !e.isComposing) {
				e.preventDefault();
				save.click();
			}
		});
		name.focus();
		name.select();
	}

	// The list is used from the keyboard: type to narrow it, arrows to move,
	// Enter to pick, Escape to close.
	function bindShortcuts() {
		var find = scBox.querySelector(".aa-sc-head input");
		var list = scBox.querySelector(".aa-sc-list");
		scBox.querySelector("[data-sc-close]").addEventListener("click", function () {
			toggleShortcuts(false);
			ta.focus();
		});
		find.addEventListener("input", renderShortcuts);
		scBox.addEventListener("keydown", function (e) {
			if (e.key !== "Escape") return;
			e.preventDefault();
			e.stopPropagation();
			toggleShortcuts(false);
			ta.focus();
		});
		find.addEventListener("keydown", function (e) {
			var rows = Array.prototype.slice.call(list.querySelectorAll(".aa-sc-row"));
			var at = rows.indexOf(list.querySelector(".aa-sc-row.aa-on"));
			if (e.key === "ArrowDown" || e.key === "ArrowUp") {
				e.preventDefault();
				if (!rows.length) return;
				var to = (at + (e.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length;
				if (rows[at]) rows[at].classList.remove("aa-on");
				rows[to].classList.add("aa-on");
				if (rows[to].scrollIntoView) rows[to].scrollIntoView({ block: "nearest" });
			} else if (e.key === "Enter" && !e.isComposing) {
				e.preventDefault();
				if (rows[at]) pickShortcut(rows[at]._item);
			}
		});
		document.addEventListener("pointerdown", function (e) {
			if (
				shortcutsOpen() &&
				!e.target.closest(".aa-sc") &&
				!e.target.closest('[data-act="shortcuts"]')
			)
				toggleShortcuts(false);
		});
	}

	/* ── tabs, theme, chrome ────────────────────────────────────────────── */
	function setTab(tab) {
		if (!TABS[tab] || !threads[tab]) return;
		activeTab = tab;
		app.setAttribute("data-active", tab); // the CSS tints bubbles and the composer by it
		app.querySelectorAll(".aa-tabs button").forEach(function (b) {
			var on = b.getAttribute("data-tab") === tab;
			b.setAttribute("aria-selected", on ? "true" : "false");
			if (on) b.classList.remove("aa-unread");
		});
		TAB_IDS.forEach(function (id) {
			threads[id].hidden = id !== tab;
		});
		renderStaged();
		attachBtn.hidden = !TABS[tab].upload;
		if (scBtn) scBtn.hidden = !shortcutsFor(tab);
		toggleShortcuts(false);
		sendBtn.disabled = chats[tab].busy;
		renderHint();
		renderDraft();
		renderSide();
		threads[tab].scrollTop = threads[tab].scrollHeight;
		patchPrefs({ tab: tab });
		if (location.hash !== "#" + tab && window.history && history.replaceState)
			history.replaceState(null, "", "#" + tab);
		document.title =
			({ cowork: "CoWork", builder: "Builder" }[tab] || "Chat") + " · AI Assist";
	}

	function newChat() {
		var c = chats[activeTab];
		if (c.busy) {
			flashHint("Still answering the last question. One moment.");
			return;
		}
		c.history = [];
		c.state = null;
		c.log = [];
		// A bill read in the conversation that has just ended belongs to it.
		// Kept, it would be attached to whatever this one drafts next.
		c.upload = null;
		saveChats();
		renderThread(activeTab);
		renderDraft();
		ta.focus();
	}

	function theme() {
		return document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
	}

	function renderThemeButton() {
		var b = app.querySelector('[data-act="theme"]');
		var dark = theme() === "dark";
		b.innerHTML = dark ? ICONS.sun : ICONS.moon;
		b.title = dark ? "Light theme" : "Dark theme";
		b.setAttribute("aria-label", dark ? "Switch to light theme" : "Switch to dark theme");
	}

	function toggleTheme() {
		var next = theme() === "dark" ? "light" : "dark";
		document.documentElement.setAttribute("data-theme", next);
		try {
			localStorage.setItem(THEME_KEY, next);
		} catch (e) {
			// Storage is full or switched off: the theme still changes, it is just
			// not remembered.
		}
		renderThemeButton();
	}

	function renderUser() {
		var av = app.querySelector(".aa-avatar");
		var u = B.user || {};
		av.title = u.full_name || "";
		if (u.image && localHref(u.image)) {
			av.style.backgroundImage = 'url("' + encodeURI(u.image) + '")';
		} else {
			av.textContent = String(u.full_name || "?")
				.split(/\s+/)
				.slice(0, 2)
				.map(function (w) {
					return w.charAt(0);
				})
				.join("")
				.toUpperCase();
		}
		app.querySelector('[data-act="settings"]').hidden = !B.is_manager;
	}

	function tabFromHash() {
		var h = location.hash.replace("#", "");
		return TABS[h] ? h : null;
	}

	/* ── wiring ─────────────────────────────────────────────────────────── */
	function bind() {
		app.addEventListener("click", function (e) {
			var t = e.target.closest(
				"[data-tab],[data-act],[data-say],[data-q],[data-star],[data-dept],[data-task],[data-pick],[data-unstage],[data-prefill],[data-shortcut],[data-unshortcut]"
			);
			if (!t) return;
			if (t.hasAttribute("data-tab")) return setTab(t.getAttribute("data-tab"));
			if (t.hasAttribute("data-unshortcut"))
				return removeShortcut(t.getAttribute("data-unshortcut"));
			if (t.hasAttribute("data-shortcut"))
				return useShortcut(shortcutNamed(t.getAttribute("data-shortcut")));
			if (t.hasAttribute("data-unstage")) {
				// What was put in the box for this file goes with it. Left
				// behind, "Create a Purchase Invoice from this bill" would be
				// sent about a bill that is no longer there.
				var gone = staged[activeTab];
				if (gone && gone.typed && ta.value === gone.typed) {
					ta.value = "";
					autosize();
				}
				delete staged[activeTab];
				renderStaged();
				return ta.focus();
			}
			if (t.hasAttribute("data-prefill")) return prefill(t.getAttribute("data-prefill"));
			if (t.hasAttribute("data-pick")) {
				if (chats[activeTab].busy)
					return flashHint("Still answering the last question. One moment.");
				return pickUpload(activeTab, t.getAttribute("data-upload"), {
					id: t.getAttribute("data-pick"),
					label: t.getAttribute("data-label"),
				});
			}
			if (t.hasAttribute("data-star")) return toggleFav(t.getAttribute("data-star"));
			if (t.hasAttribute("data-q"))
				return runQuery(
					t.getAttribute("data-q"),
					t.getAttribute("data-label") || labelFor(t.getAttribute("data-q"))
				);
			if (t.hasAttribute("data-dept")) return toggleDept(t);
			if (t.hasAttribute("data-task")) return useTask(t.getAttribute("data-task"));
			if (t.hasAttribute("data-say")) {
				if (chats[activeTab].busy)
					return flashHint("Still answering the last question. One moment.");
				return sendText(activeTab, t.getAttribute("data-say"));
			}
			var act = t.getAttribute("data-act");
			if (act === "new") newChat();
			else if (act === "theme") toggleTheme();
			else if (act === "attach") {
				closePanel();
				fileInp.click();
			} else if (act === "mic") toggleVoice();
			else if (act === "shortcuts") toggleShortcuts();
			else if (act === "panel")
				(app.classList.contains("aa-panel-open") ? closePanel : openPanel)();
			else if (act === "close-panel") closePanel();
		});

		side.addEventListener("change", function (e) {
			if (e.target.matches("[data-company]")) patchPrefs({ company: e.target.value });
		});
		side.addEventListener("input", function (e) {
			if (e.target.matches(".aa-search input")) renderQueryList(e.target.value);
		});
		side.addEventListener("keydown", function (e) {
			if (!e.target.matches(".aa-search input")) return;
			if (e.key === "Escape" && e.target.value) {
				e.preventDefault();
				e.target.value = "";
				renderQueryList("");
				return;
			}
			if (e.key !== "Enter") return;
			e.preventDefault();
			var first = sideList && sideList.querySelector("[data-q]");
			if (first) runQuery(first.getAttribute("data-q"), first.getAttribute("data-label"));
			else if (e.target.value.trim() && !chats.chat.busy) {
				sendText("chat", e.target.value.trim());
				closePanel();
			} else return;
			e.target.value = "";
			renderQueryList("");
		});

		form.addEventListener("submit", function (e) {
			e.preventDefault();
			send();
		});
		ta.addEventListener("input", autosize);
		ta.addEventListener("keydown", function (e) {
			// Enter that finishes a word in an input method (Hindi, Gujarati and
			// others are typed this way) is not the person sending.
			if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229) {
				e.preventDefault();
				send();
				return;
			}
			// "/" in an empty box asks for the shortcuts. Anywhere else it is
			// only a slash.
			if (e.key === "/" && !ta.value && !e.ctrlKey && !e.metaKey && !e.altKey) {
				if (!shortcutsFor(activeTab)) return;
				e.preventDefault();
				toggleShortcuts(true);
				return;
			}
			// Tab goes to the next blank of a shortcut, while there is one.
			if (e.key === "Tab" && !e.ctrlKey && !e.metaKey && !e.altKey) {
				if (nextBlank(e.shiftKey ? -1 : 1)) e.preventDefault();
			}
		});
		bindShortcuts();
		fileInp.addEventListener("change", uploadFile);

		document.addEventListener("keydown", function (e) {
			if (e.key === "Escape" && shortcutsOpen()) {
				toggleShortcuts(false);
				return ta.focus();
			}
			if (e.key === "Escape" && app.classList.contains("aa-panel-open")) return closePanel();
			var typing = /^(INPUT|TEXTAREA|SELECT)$/.test((e.target && e.target.tagName) || "");
			if (e.key === "/" && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
				if (activeTab !== "chat") setTab("chat");
				var input = sideBody.querySelector(".aa-search input");
				if (!input) return;
				e.preventDefault();
				if (isNarrow()) openPanel();
				input.focus();
			}
		});
		window.addEventListener("hashchange", function () {
			var h = tabFromHash();
			if (h && h !== activeTab) setTab(h);
		});
		window.addEventListener("resize", function () {
			if (!isNarrow()) closePanel();
		});
	}

	function start() {
		app = document.querySelector(".aa-app");
		if (!app) return;
		side = app.querySelector(".aa-side");
		sideBody = side.querySelector(".aa-side-body");
		TAB_IDS.forEach(function (id) {
			threads[id] = app.querySelector('[data-thread="' + id + '"]');
		});
		// A tab this script knows and the page does not would otherwise stop the
		// whole page on its first line: it did, when Builder arrived here before
		// it arrived in the template. A tab with nowhere to draw is left out.
		TAB_IDS = TAB_IDS.filter(function (id) {
			return threads[id];
		});
		form = app.querySelector(".aa-composer");
		// The composer gets a wrapper to hang the shortcuts list from, so the
		// list opens above the box it types into.
		var wrap = el("div", "aa-compose");
		form.parentNode.insertBefore(wrap, form);
		wrap.appendChild(form);
		scBox = el(
			"div",
			"aa-sc",
			'<div class="aa-sc-head"><input type="search" placeholder="Find a shortcut" aria-label="Find a shortcut" autocomplete="off">' +
				'<button type="button" class="aa-sc-del" data-sc-close="1" aria-label="Close shortcuts" title="Close (Esc)">&times;</button></div>' +
				'<div class="aa-sc-list" role="listbox" aria-label="Shortcuts"></div>' +
				'<div class="aa-sc-foot"></div>'
		);
		scBox.setAttribute("role", "dialog");
		scBox.setAttribute("aria-label", "Shortcuts");
		scBox.hidden = true;
		wrap.insertBefore(scBox, form);
		scBtn = form.querySelector('[data-act="shortcuts"]');
		stagedBar = el("div", "aa-staged");
		stagedBar.hidden = true;
		wrap.parentNode.insertBefore(stagedBar, wrap);
		ta = form.querySelector("textarea");
		sendBtn = form.querySelector(".aa-send");
		attachBtn = form.querySelector('[data-act="attach"]');
		micBtn = form.querySelector('[data-act="mic"]');
		fileInp = form.querySelector('input[type="file"]');
		draftBar = app.querySelector(".aa-draft");
		hint = app.querySelector(".aa-hint");
		app.querySelectorAll("[data-icon]").forEach(function (n) {
			var icon = ICONS[n.getAttribute("data-icon")];
			if (icon) n.insertAdjacentHTML("afterbegin", icon);
		});
		if (!(window.SpeechRecognition || window.webkitSpeechRecognition)) micBtn.hidden = true;
		renderThemeButton();

		loadChats();
		TAB_IDS.forEach(renderThread);
		bind();
		var wanted = tabFromHash() || loadPrefs().tab;
		setTab(threads[wanted] ? wanted : "chat"); // a remembered tab this page may no longer have
		if (!isNarrow()) ta.focus(); // on a phone this would throw the keyboard over the page

		call("ai_assist.api.boot").then(
			function (m) {
				B = m || {};
				B.labels = B.labels || {};
				B.companies = B.companies || [];
				// Builder changes how the ERP works, so its tab is only drawn for
				// someone this site would let apply a change. Everyone else would be
				// offered a conversation that ends in a refusal.
				var builderTab = app.querySelector('.aa-tabs [data-tab="builder"]');
				if (builderTab) builderTab.hidden = !B.can_build;
				if (!B.can_build && activeTab === "builder") setTab("chat");
				renderUser();
				renderSide();
				// Their own shortcuts are offered on an empty tab as well.
				TAB_IDS.forEach(function (id) {
					if (!chats[id].log.length && !chats[id].busy) renderThread(id);
				});
				renderStaged();
			},
			function (err) {
				sideBody.innerHTML =
					'<div class="aa-side-note aa-error">' + esc(err.message) + "</div>";
			}
		);
		call("ai_assist.api.list_agents").then(
			function (m) {
				// A short list and a reason means this site is not enrolled, or we are unreachable.
				agentsNotice = m && m.degraded ? m.reason || "" : "";
				renderHint();
			},
			function () {}
		);
	}

	if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
	else start();
})();
