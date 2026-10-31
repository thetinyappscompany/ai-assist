/* AI Assist — Desk widget.
 * One floating assistant on every Desk page:
 *  - round launcher fixed bottom-right, plus the sparkle next to the notification bell
 *    and the sidebar item where the layout has them; Alt+A toggles, Esc minimises
 *  - two tabs, each its own conversation: Chat (the Analyst agent: instant answer
 *    first, the model when that can't) and CoWork (the Operator agent: drafts you approve)
 *  - compact window above the launcher, docked to the right edge, or dragged anywhere
 *    (persisted); conversations survive a reload of this browser tab
 *  - the agent can answer AND navigate the Desk (list/form/report with filters)
 * Backend: ai_assist.api.desk_chat (Frappe session auth; frappe.call handles CSRF). */
(function () {
	"use strict";
	if (window.__ai_assist_widget) return;
	window.__ai_assist_widget = true;

	var LS_KEY = "ai_assist_widget_state"; // window: open, dock, position, tab
	var SS_KEY = "ai_assist_widget_chats"; // conversations: this browser tab only
	var MAX_LOG = 60;
	var DOCK_PUSH_MIN = 1100; // below this width a docked window covers the page instead of pushing it
	var HIDE_LAUNCHER_ON = ["point-of-sale"]; // full-screen pages with their own bottom-right buttons
	// Frappe's own bottom-right tenants; the launcher steps left of them while they show.
	var CORNER_NEIGHBOURS = [".user-onboarding .onb-panel"];

	var TABS = {
		chat: {
			agent: "analyst",
			label: "Chat",
			greeting: "Ask anything about your business in plain words. I'll answer, and open the right list or report.",
			placeholder: "Ask a question…",
			hint: "Reads and opens pages only. Nothing is changed.",
			// Worded to land on instant answers: free, sub-second, and they work
			// even when no model is reachable.
			suggestions: ["Today's activity", "Business overview", "Outstanding receivables", "Low stock items"],
		},
		cowork: {
			agent: "operator",
			label: "CoWork",
			greeting: "Tell me what to create, or upload a bill. I'll make a draft for you to check before anything is submitted.",
			placeholder: "Create a payment for…",
			hint: "Creates drafts only. You approve every submission.",
			suggestions: ["Record a customer payment", "Create a sales invoice", "Raise a material request"],
			upload: true,
		},
	};
	var TAB_IDS = ["chat", "cowork"];

	function svg(d, size, width) {
		return '<svg viewBox="0 0 24 24" width="' + (size || 16) + '" height="' + (size || 16) +
			'" fill="none" stroke="currentColor" stroke-width="' + (width || 1.8) +
			'" stroke-linecap="round" stroke-linejoin="round">' + d + "</svg>";
	}
	var SPARKLE = '<path d="M12 3l1.7 4.3L18 9l-4.3 1.7L12 15l-1.7-4.3L6 9l4.3-1.7L12 3z"/><path d="M18.5 14.5l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9.9-2.1z"/>';
	var AI_ICON = svg(SPARKLE, 18, 1.7);
	var ICONS = {
		sparkle: svg(SPARKLE, 22, 1.7),
		down: svg('<path d="M6 9l6 6 6-6"/>', 22, 2),
		newchat: svg('<path d="M4 5h16v11H8l-4 3.5V5Z"/><path d="M12 8v5M9.5 10.5h5"/>'),
		dock: svg('<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>'),
		undock: svg('<rect x="3" y="4" width="18" height="16" rx="2"/><rect x="11" y="11" width="7" height="6" rx="1"/>'),
		full: svg('<path d="M14 4h6v6M20 4l-8 8"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>'),
		min: svg('<path d="M5 12h14"/>', 16, 2),
		attach: svg('<path d="M21 12.5l-8.5 8.5a5.5 5.5 0 0 1-7.8-7.8l8.8-8.8a3.7 3.7 0 0 1 5.2 5.2l-8.8 8.8a1.8 1.8 0 0 1-2.6-2.6l8.1-8.1"/>'),
		mic: svg('<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>'),
		send: svg('<path d="M5 12h13M12 6l6 6-6 6"/>', 16, 2),
		nav: svg('<path d="M5 12h13M12 6l6 6-6 6"/>', 12, 2),
	};

	/* ── styles ─────────────────────────────────────────────────────────── */
	var css = document.createElement("style");
	css.textContent = [
		":root{--aiassist-accent:#6352dc;--aiassist-accent-soft:rgba(99,82,220,.1)}",
		"[data-theme=dark]{--aiassist-accent:#7b6aef;--aiassist-accent-soft:rgba(123,106,239,.18)}",
		".aiassist-fab{display:flex;align-items:center;justify-content:center;cursor:pointer;color:var(--text-muted,#6b7280)}",
		".aiassist-fab:hover{color:var(--text-color,#111)}",
		".aiassist-navbar-btn{background:none;border:none;padding:4px;margin-right:2px}",
		".aiassist-launcher{position:fixed;right:var(--aiassist-right,20px);bottom:20px;z-index:1035;width:48px;height:48px;border-radius:50%;border:none;padding:0;" +
			"background:var(--aiassist-accent);color:#fff;box-shadow:0 6px 20px rgba(0,0,0,.2);display:flex;align-items:center;justify-content:center;" +
			"cursor:pointer;transition:transform .15s ease,box-shadow .15s ease}",
		".aiassist-launcher:hover{transform:scale(1.06);box-shadow:0 8px 24px rgba(0,0,0,.24)}",
		".aiassist-launcher:focus-visible{outline:2px solid var(--aiassist-accent);outline-offset:3px}",
		".aiassist-launcher.aiassist-hidden{display:none}",
		".aiassist-unread{position:relative}",
		".aiassist-launcher.aiassist-unread::after{content:'';position:absolute;top:1px;right:1px;width:12px;height:12px;border-radius:50%;background:#e24b4a;border:2px solid var(--card-bg,#fff)}",
		".aiassist-panel{position:fixed;z-index:1035;right:var(--aiassist-right,20px);bottom:80px;width:380px;height:600px;max-height:calc(100vh - 100px);display:flex;flex-direction:column;" +
			"background:var(--card-bg,var(--bg-color,#fff));color:var(--text-color,#111);border:1px solid var(--border-color,#e5e7eb);" +
			"border-radius:12px;box-shadow:0 12px 40px rgba(0,0,0,.18);overflow:hidden;font-size:13px}",
		".aiassist-panel.aiassist-dock-right{top:0;right:0;bottom:0;left:auto;width:400px;height:100vh;max-height:100vh;border-radius:0;border-top:none;border-bottom:none;border-right:none}",
		".aiassist-panel.aiassist-dock-left{top:0;left:0;bottom:0;right:auto;width:400px;height:100vh;max-height:100vh;border-radius:0;border-top:none;border-bottom:none;border-left:none}",
		"body.aiassist-push-right{padding-right:400px}",
		".aiassist-head{display:flex;align-items:center;gap:6px;padding:8px 10px;border-bottom:1px solid var(--border-color,#e5e7eb);cursor:grab;user-select:none}",
		".aiassist-head:active{cursor:grabbing}",
		".aiassist-logo{width:24px;height:24px;border-radius:7px;background:var(--aiassist-accent);color:#fff;display:flex;align-items:center;justify-content:center;flex:none}",
		".aiassist-logo svg{width:15px;height:15px}",
		".aiassist-tabs{display:flex;background:var(--control-bg,#f3f4f6);border-radius:8px;padding:2px;margin-left:2px}",
		".aiassist-tabs button{border:none;background:none;padding:4px 12px;font-size:12px;border-radius:6px;color:var(--text-muted,#6b7280);cursor:pointer}",
		".aiassist-tabs button.aiassist-on{background:var(--card-bg,#fff);color:var(--text-color,#111);font-weight:600;box-shadow:0 0 0 1px var(--border-color,#e5e7eb)}",
		".aiassist-tabs button.aiassist-unread::after{content:'';display:inline-block;width:6px;height:6px;border-radius:50%;background:#e24b4a;margin-left:5px;vertical-align:middle}",
		".aiassist-spacer{flex:1}",
		".aiassist-head .aiassist-ib{background:none;border:none;color:var(--text-muted,#6b7280);cursor:pointer;padding:4px;border-radius:6px;display:flex}",
		".aiassist-head .aiassist-ib:hover{background:var(--control-bg,#f3f4f6);color:var(--text-color,#111)}",
		".aiassist-body{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:10px}",
		".aiassist-msg{max-width:88%;padding:8px 11px;border-radius:10px;line-height:1.45;word-wrap:break-word;white-space:pre-wrap}",
		".aiassist-msg.u{align-self:flex-end;background:var(--aiassist-accent);color:#fff;border-bottom-right-radius:4px}",
		".aiassist-msg.b{align-self:flex-start;background:var(--control-bg,#f3f4f6);border-bottom-left-radius:4px}",
		".aiassist-msg.b a{color:var(--aiassist-accent);text-decoration:none}",
		".aiassist-msg.b code{background:rgba(127,127,127,.15);padding:1px 4px;border-radius:4px;font-size:12px}",
		".aiassist-msg.b.aiassist-has-table{max-width:94%;white-space:normal}",
		".aiassist-msg .aiassist-text{white-space:pre-wrap}",
		".aiassist-table{width:100%;border-collapse:collapse;margin-top:8px;font-size:12px;white-space:nowrap}",
		".aiassist-table th{font-weight:500;color:var(--text-muted,#6b7280);text-align:left;padding:3px 6px 3px 0}",
		".aiassist-table td{padding:4px 6px 4px 0;border-top:1px solid var(--border-color,#e5e7eb);max-width:170px;overflow:hidden;text-overflow:ellipsis}",
		".aiassist-table .aiassist-num{text-align:right}",
		".aiassist-more{font-size:11.5px;color:var(--text-muted,#6b7280);margin-top:6px}",
		".aiassist-chips{display:flex;flex-wrap:wrap;gap:6px}",
		".aiassist-chip{font-size:12px;padding:4px 10px;border-radius:999px;border:1px solid var(--aiassist-accent);color:var(--aiassist-accent);background:var(--aiassist-accent-soft);cursor:pointer}",
		".aiassist-chip:hover{background:var(--aiassist-accent);color:#fff}",
		".aiassist-nav-chip{align-self:flex-start;font-size:11.5px;color:var(--text-muted,#6b7280);display:flex;gap:6px;align-items:center}",
		".aiassist-typing{align-self:flex-start;display:flex;gap:4px;padding:10px 12px}",
		".aiassist-typing span{width:6px;height:6px;border-radius:50%;background:var(--text-muted,#9ca3af);animation:aiassist-b 1.2s infinite}",
		".aiassist-typing span:nth-child(2){animation-delay:.15s}.aiassist-typing span:nth-child(3){animation-delay:.3s}",
		"@keyframes aiassist-b{0%,60%,100%{opacity:.3}30%{opacity:1}}",
		".aiassist-draft{display:flex;gap:8px;align-items:center;padding:8px 12px;border-top:1px solid var(--border-color,#e5e7eb);background:var(--control-bg,#f9fafb);font-size:12px}",
		".aiassist-draft b{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
		".aiassist-draft button{font-size:12px;border-radius:6px;padding:4px 12px;cursor:pointer;border:1px solid var(--border-color,#d1d5db);background:transparent;color:var(--text-color,#111)}",
		".aiassist-draft button.primary{background:var(--aiassist-accent);border-color:var(--aiassist-accent);color:#fff}",
		".aiassist-foot{display:flex;gap:6px;align-items:flex-end;padding:10px 12px;border-top:1px solid var(--border-color,#e5e7eb)}",
		".aiassist-foot textarea{flex:1;resize:none;border:1px solid var(--border-color,#d1d5db);background:var(--control-bg,#fff);color:var(--text-color,#111);" +
			"border-radius:8px;padding:8px 10px;font-size:13px;font-family:inherit;max-height:96px;outline:none}",
		".aiassist-foot textarea:focus{border-color:var(--aiassist-accent)}",
		".aiassist-tool{border:none;background:none;color:var(--text-muted,#6b7280);cursor:pointer;display:flex;align-items:center;padding:0 2px;height:36px}",
		".aiassist-tool:hover{color:var(--text-color,#111)}",
		".aiassist-tool.aiassist-listening{color:#e24b4a;animation:aiassist-b 1.2s infinite}",
		".aiassist-send{border:none;background:var(--aiassist-accent);color:#fff;border-radius:8px;width:36px;height:36px;flex:none;display:flex;align-items:center;justify-content:center;cursor:pointer}",
		".aiassist-send:disabled{opacity:.4;cursor:default}",
		".aiassist-hint{font-size:11px;color:var(--text-muted,#9ca3af);text-align:center;padding:0 12px 8px}",
		"@media (max-width:640px){" +
			".aiassist-panel,.aiassist-panel.aiassist-dock-right,.aiassist-panel.aiassist-dock-left{inset:0 !important;width:100% !important;height:100% !important;max-height:none;border-radius:0;border:none}" +
			".aiassist-launcher{right:14px;bottom:14px}.aiassist-launcher.aiassist-open{display:none}" +
			"body.aiassist-push-right{padding-right:0}}",
		"@media print{.aiassist-launcher,.aiassist-panel{display:none !important}body.aiassist-push-right{padding-right:0}}",
	].join("\n");
	document.head.appendChild(css);

	function saveState(s) { try { localStorage.setItem(LS_KEY, JSON.stringify(s)); } catch (e) {} }
	function loadState() { try { return JSON.parse(localStorage.getItem(LS_KEY) || "{}"); } catch (e) { return {}; } }
	function patchState(p) { var s = loadState(); for (var k in p) s[k] = p[k]; saveState(s); }

	function esc(t) {
		return String(t == null ? "" : t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
	}

	function md(t) {
		var s = esc(t);
		s = s.replace(/^#{1,4}\s*(.+)$/gm, "<b>$1</b>");   /* markdown headings → bold lines */
		s = s.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
		s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
		s = s.replace(/\[([^\]]+)\]\(([^)]+)\)/g, function (m, txt, url) {
			if (/^\/(app|desk)\//.test(url)) return '<a href="' + url + '" data-aiassist-route="1">' + txt + "</a>";
			if (/^https?:\/\//.test(url)) return '<a href="' + url + '" target="_blank" rel="noopener">' + txt + "</a>";
			return txt;
		});
		return s;
	}

	function routeTo(href) {
		if (href.indexOf("?") !== -1 || !(window.frappe && frappe.set_route)) {
			// Query-string links (filtered lists) keep their filters via full navigation.
			location.href = href;
			return;
		}
		frappe.set_route(href.replace(/^\/(app|desk)\//, "").split("/"));
	}

	/* ── agents (fetched once, only to say why one is missing) ──────────── */
	var agentsNotice = "";

	function fetchAgents() {
		frappe.call({
			method: "ai_assist.api.list_agents",
			callback: function (r) {
				var m = r.message || {};
				// Short list + a reason = the site is not enrolled, or we are
				// unreachable. Carry the reason so the hint can say so.
				agentsNotice = m.degraded ? (m.reason || "") : "";
				renderChrome();
			},
		});
	}

	/* ── conversations: one per tab, kept for this browser tab ───────────── */
	var chats = {};

	function loadChats() {
		var saved = {};
		try { saved = JSON.parse(sessionStorage.getItem(SS_KEY) || "{}"); } catch (e) {}
		TAB_IDS.forEach(function (id) {
			var s = saved[id] || {};
			chats[id] = { history: s.history || [], state: s.state || null, log: s.log || [], busy: false };
		});
	}

	function saveChats() {
		var out = {};
		TAB_IDS.forEach(function (id) {
			var c = chats[id];
			out[id] = { history: c.history, state: c.state, log: c.log.slice(-MAX_LOG) };
		});
		try { sessionStorage.setItem(SS_KEY, JSON.stringify(out)); } catch (e) {}
	}

	function slimResult(res) {
		// Only what the window shows: three columns, five rows, and the full count.
		if (!res || !res.columns || !res.columns.length || !res.rows || !res.rows.length) return null;
		var cols = res.columns.slice(0, 3);
		return {
			columns: cols,
			rows: res.rows.slice(0, 5).map(function (r) { return cols.map(function (c) { return r[c]; }); }),
			total: res.total_count || res.rows.length,
		};
	}

	/* ── the window ─────────────────────────────────────────────────────── */
	var panel, launcher, ta, sendBtn, attachBtn, micBtn, fileInp, bodies = {};
	var activeTab = "chat";

	function buildPanel() {
		panel = document.createElement("div");
		panel.className = "aiassist-panel";
		panel.style.display = "none";
		panel.setAttribute("role", "dialog");
		panel.setAttribute("aria-label", "AI Assist");
		panel.innerHTML =
			'<div class="aiassist-head">' +
			'<span class="aiassist-logo" title="AI Assist">' + AI_ICON + "</span>" +
			'<div class="aiassist-tabs" role="tablist">' +
			TAB_IDS.map(function (id) {
				return '<button role="tab" data-tab="' + id + '">' + TABS[id].label + "</button>";
			}).join("") +
			"</div>" +
			'<span class="aiassist-spacer"></span>' +
			'<button class="aiassist-ib" data-act="new" title="New chat" aria-label="New chat">' + ICONS.newchat + "</button>" +
			'<button class="aiassist-ib" data-act="dock" title="Dock to side" aria-label="Dock to side">' + ICONS.dock + "</button>" +
			'<a class="aiassist-ib" data-act="full" href="/assist#chat" target="_blank" rel="noopener" title="Open full page" aria-label="Open full page">' + ICONS.full + "</a>" +
			'<button class="aiassist-ib" data-act="min" title="Minimise (Esc)" aria-label="Minimise">' + ICONS.min + "</button>" +
			"</div>" +
			TAB_IDS.map(function (id) {
				return '<div class="aiassist-body" role="tabpanel" data-tab="' + id + '" style="display:none"></div>';
			}).join("") +
			'<div class="aiassist-draft" style="display:none"></div>' +
			'<div class="aiassist-foot">' +
			'<input type="file" class="aiassist-file" accept="image/*,application/pdf" style="display:none">' +
			'<button class="aiassist-tool" data-act="attach" title="Upload an invoice or receipt" aria-label="Upload a bill">' + ICONS.attach + "</button>" +
			'<button class="aiassist-tool" data-act="mic" title="Speak your question" aria-label="Voice input">' + ICONS.mic + "</button>" +
			'<textarea rows="1"></textarea>' +
			'<button class="aiassist-send" aria-label="Send">' + ICONS.send + "</button>" +
			"</div>" +
			'<div class="aiassist-hint"></div>';
		document.body.appendChild(panel);

		ta = panel.querySelector("textarea");
		sendBtn = panel.querySelector(".aiassist-send");
		attachBtn = panel.querySelector('[data-act="attach"]');
		micBtn = panel.querySelector('[data-act="mic"]');
		fileInp = panel.querySelector(".aiassist-file");
		TAB_IDS.forEach(function (id) { bodies[id] = panel.querySelector('.aiassist-body[data-tab="' + id + '"]'); });

		panel.querySelectorAll(".aiassist-tabs button").forEach(function (b) {
			b.addEventListener("click", function () { setTab(b.getAttribute("data-tab")); });
		});
		panel.querySelector('[data-act="new"]').addEventListener("click", newChat);
		panel.querySelector('[data-act="dock"]').addEventListener("click", function () {
			applyDock(panel.classList.contains("aiassist-dock-right") ? null : "right");
			patchState({ dock: currentDock(), left: null, top: null });
		});
		panel.querySelector('[data-act="min"]').addEventListener("click", function () { togglePanel(false); });
		sendBtn.addEventListener("click", send);
		attachBtn.addEventListener("click", function () { fileInp.click(); });
		fileInp.addEventListener("change", uploadFile);
		micBtn.addEventListener("click", toggleVoice);
		ta.addEventListener("keydown", function (e) {
			if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); }
		});
		ta.addEventListener("input", autosize);
		panel.addEventListener("keydown", function (e) {
			if (e.key === "Escape") { e.stopPropagation(); togglePanel(false); }
		});
		panel.addEventListener("click", function (e) {
			var a = e.target.closest && e.target.closest("a[data-aiassist-route]");
			if (a) { e.preventDefault(); routeTo(a.getAttribute("href")); return; }
			var chip = e.target.closest && e.target.closest(".aiassist-chip");
			if (chip) sendText(activeTab, chip.textContent);
		});
		setupDrag();
	}

	function autosize() {
		ta.style.height = "auto";
		ta.style.height = Math.min(ta.scrollHeight, 96) + "px";
	}

	/* ── rendering ──────────────────────────────────────────────────────── */
	function scrollDown(tab) { bodies[tab].scrollTop = bodies[tab].scrollHeight; }

	function append(tab, el) { bodies[tab].appendChild(el); scrollDown(tab); return el; }

	function div(cls, html) {
		var el = document.createElement("div");
		el.className = cls;
		el.innerHTML = html;
		return el;
	}

	function tableHtml(res) {
		var html = '<table class="aiassist-table"><tr>' +
			res.columns.map(function (c) { return "<th>" + esc(c) + "</th>"; }).join("") + "</tr>";
		res.rows.forEach(function (row) {
			html += "<tr>" + row.map(function (v) {
				var num = /^[-₹$€£\d.,%\s]+$/.test(String(v)) && /\d/.test(String(v));
				return '<td class="' + (num ? "aiassist-num" : "") + '" title="' + esc(v) + '">' + esc(v) + "</td>";
			}).join("") + "</tr>";
		});
		html += "</table>";
		var more = res.total - res.rows.length;
		if (more > 0) html += '<div class="aiassist-more">+ ' + more + " more in the full list</div>";
		return html;
	}

	function renderEntry(tab, e) {
		if (e.t === "u") return append(tab, div("aiassist-msg u", esc(e.text)));
		if (e.t === "nav") return append(tab, div("aiassist-nav-chip", ICONS.nav + " Opened " + esc(e.label)));
		if (e.result) {
			return append(tab, div("aiassist-msg b aiassist-has-table",
				'<div class="aiassist-text">' + md(e.text) + "</div>" + tableHtml(e.result)));
		}
		return append(tab, div("aiassist-msg b", md(e.text)));
	}

	function renderTab(tab) {
		var body = bodies[tab];
		body.innerHTML = "";
		append(tab, div("aiassist-msg b", md(TABS[tab].greeting)));
		var c = chats[tab];
		if (!c.log.length) {
			append(tab, div("aiassist-chips", TABS[tab].suggestions.map(function (s) {
				return '<button class="aiassist-chip">' + esc(s) + "</button>";
			}).join("")));
		}
		c.log.forEach(function (e) { renderEntry(tab, e); });
		if (c.busy) c.typing = append(tab, div("aiassist-typing", "<span></span><span></span><span></span>"));
	}

	function addEntry(tab, entry) {
		var c = chats[tab];
		if (!c.log.length) {
			var chips = bodies[tab].querySelector(".aiassist-chips");
			if (chips) chips.remove();
		}
		c.log.push(entry);
		if (c.log.length > MAX_LOG) c.log.splice(0, c.log.length - MAX_LOG);
		renderEntry(tab, entry);
		saveChats();
	}

	function renderDraftBar() {
		var bar = panel.querySelector(".aiassist-draft");
		var st = chats[activeTab].state;
		var d = st && st.phase === "drafted" && st.draft;
		if (!d) { bar.style.display = "none"; bar.innerHTML = ""; return; }
		bar.style.display = "flex";
		bar.innerHTML =
			"<b>Draft: " + esc(d.docname) + "</b>" +
			'<button class="primary" data-act="submit">Submit</button>' +
			'<button data-act="discard">Discard</button>';
		bar.querySelectorAll("button").forEach(function (b) {
			b.addEventListener("click", function () { sendText(activeTab, b.getAttribute("data-act")); });
		});
	}

	function renderChrome() {
		if (!panel) return;
		var tab = TABS[activeTab];
		panel.querySelectorAll(".aiassist-tabs button").forEach(function (b) {
			var on = b.getAttribute("data-tab") === activeTab;
			b.classList.toggle("aiassist-on", on);
			b.setAttribute("aria-selected", on ? "true" : "false");
		});
		TAB_IDS.forEach(function (id) { bodies[id].style.display = id === activeTab ? "flex" : "none"; });
		ta.placeholder = tab.placeholder;
		attachBtn.style.display = tab.upload ? "" : "none";
		sendBtn.disabled = chats[activeTab].busy;
		panel.querySelector(".aiassist-hint").textContent = agentsNotice || tab.hint;
		panel.querySelector('[data-act="full"]').href = "/assist#" + activeTab;
		var docked = panel.classList.contains("aiassist-dock-right");
		var dockBtn = panel.querySelector('[data-act="dock"]');
		dockBtn.innerHTML = docked ? ICONS.undock : ICONS.dock;
		dockBtn.title = docked ? "Back to a small window" : "Dock to side";
		renderDraftBar();
	}

	function setTab(tab) {
		if (!TABS[tab]) return;
		activeTab = tab;
		var b = panel.querySelector('.aiassist-tabs button[data-tab="' + tab + '"]');
		if (b) b.classList.remove("aiassist-unread");
		renderChrome();
		scrollDown(tab);
		patchState({ tab: tab });
		if (isOpen()) ta.focus();
	}

	function newChat() {
		var c = chats[activeTab];
		if (c.busy) return;
		c.history = []; c.state = null; c.log = [];
		saveChats();
		renderTab(activeTab);
		renderChrome();
		ta.focus();
	}

	/* ── talking to the agent ───────────────────────────────────────────── */
	function runActions(tab, actions) {
		(actions || []).forEach(function (a) {
			try {
				if (a.type === "list" && a.doctype) {
					if (window.frappe && frappe.set_route) {
						frappe.route_options = a.filters || {};
						frappe.set_route("List", a.doctype);
					}
					addEntry(tab, { t: "nav", label: a.doctype + " list" });
				} else if (a.type === "form" && a.doctype && a.name) {
					frappe.set_route("Form", a.doctype, a.name);
					addEntry(tab, { t: "nav", label: a.doctype + " " + a.name });
				} else if (a.type === "new" && a.doctype) {
					frappe.new_doc(a.doctype);
					addEntry(tab, { t: "nav", label: "new " + a.doctype });
				} else if ((a.type === "query-report" || a.type === "report") && (a.report || a.doctype)) {
					frappe.route_options = a.filters || {};
					frappe.set_route("query-report", a.report || a.doctype);
					addEntry(tab, { t: "nav", label: a.report || a.doctype });
				}
			} catch (e) { /* navigation is best-effort */ }
		});
	}

	function markUnread(tab) {
		if (!isOpen()) launcher.classList.add("aiassist-unread");
		else if (tab !== activeTab) {
			var b = panel.querySelector('.aiassist-tabs button[data-tab="' + tab + '"]');
			if (b) b.classList.add("aiassist-unread");
		}
	}

	function send() {
		var txt = ta.value.trim();
		if (!txt || chats[activeTab].busy) return;
		ta.value = "";
		autosize();
		sendText(activeTab, txt);
	}

	function startBusy(tab) {
		var c = chats[tab];
		c.busy = true;
		c.typing = append(tab, div("aiassist-typing", "<span></span><span></span><span></span>"));
		if (tab === activeTab) sendBtn.disabled = true;
	}

	function endBusy(tab) {
		var c = chats[tab];
		c.busy = false;
		if (c.typing) { c.typing.remove(); c.typing = null; }
		if (tab === activeTab) sendBtn.disabled = false;
	}

	function sendText(tab, txt) {
		var c = chats[tab];
		if (c.busy) return;
		addEntry(tab, { t: "u", text: txt });
		startBusy(tab);
		frappe.call({
			method: "ai_assist.api.desk_chat",
			args: { message: txt, history: c.history, agent: TABS[tab].agent, state: c.state },
			callback: function (r) {
				var m = r.message || {};
				endBusy(tab);
				c.history = m.history || c.history;
				c.state = m.state || null;
				addEntry(tab, { t: "b", text: m.reply || m.error || "…", result: slimResult(m.result) });
				runActions(tab, m.actions);
				if (tab === activeTab) renderDraftBar();
				saveChats();
				markUnread(tab);
			},
			error: function () {
				endBusy(tab);
				addEntry(tab, { t: "b", text: "Something went wrong. Try again." });
			},
		});
	}

	function uploadFile() {
		var f = fileInp.files && fileInp.files[0];
		fileInp.value = "";
		if (!f) return;
		var tab = activeTab;
		if (chats[tab].busy) return;
		if (f.size > 14 * 1024 * 1024) { addEntry(tab, { t: "b", text: "That file is too large. Keep it under 14 MB." }); return; }
		var rd = new FileReader();
		rd.onload = function () {
			addEntry(tab, { t: "u", text: "Uploaded: " + f.name });
			startBusy(tab);
			frappe.call({
				method: "ai_assist.api.vision_extract",
				args: { image: rd.result },
				callback: function (r) {
					endBusy(tab);
					var m = r.message || {};
					if (m.message) sendText(tab, m.message);
					else addEntry(tab, { t: "b", text: m.error || "Couldn't read that document." });
				},
				error: function () { endBusy(tab); addEntry(tab, { t: "b", text: "Couldn't read that document." }); },
			});
		};
		rd.readAsDataURL(f);
	}

	/* ── voice: the browser's own speech recognition, as on /assist ────── */
	var rec = null;

	function toggleVoice() {
		var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
		if (!SR) {
			panel.querySelector(".aiassist-hint").textContent = "Voice input needs Chrome or Edge.";
			return;
		}
		if (rec) { rec.stop(); return; }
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
		rec.onend = function () { rec = null; micBtn.classList.remove("aiassist-listening"); ta.focus(); };
		rec.onerror = rec.onend;
		micBtn.classList.add("aiassist-listening");
		rec.start();
	}

	/* ── placement: small window, docked, or dragged ────────────────────── */
	function currentDock() {
		return panel.classList.contains("aiassist-dock-right") ? "right"
			: panel.classList.contains("aiassist-dock-left") ? "left" : null;
	}

	function applyDock(dock, left, top) {
		panel.classList.remove("aiassist-dock-left", "aiassist-dock-right");
		panel.style.left = panel.style.top = panel.style.right = panel.style.bottom = "";
		panel.style.width = panel.style.height = "";
		if (dock === "left") panel.classList.add("aiassist-dock-left");
		else if (dock === "right") panel.classList.add("aiassist-dock-right");
		else if (left && top) {
			panel.style.left = left; panel.style.top = top;
			panel.style.right = "auto"; panel.style.bottom = "auto";
		}
		syncLayout();
		renderChrome();
	}

	function syncLayout() {
		// Docked right on a wide screen pushes the page over instead of covering
		// its right edge, where Frappe keeps Save and the page actions.
		var open = isOpen();
		var dock = currentDock();
		document.body.classList.toggle("aiassist-push-right", open && dock === "right" && innerWidth >= DOCK_PUSH_MIN);
		if (!launcher) return;
		launcher.classList.toggle("aiassist-open", open);
		launcher.classList.toggle("aiassist-hidden", (open && !!dock) || (!open && hideLauncherHere()));
		// Only swap the icon when it changes: this runs from the MutationObserver,
		// and rewriting the launcher's children would wake it again forever.
		var icon = open ? "down" : "sparkle";
		if (launcher.getAttribute("data-icon") !== icon) {
			launcher.setAttribute("data-icon", icon);
			launcher.innerHTML = ICONS[icon];
		}
		launcher.setAttribute("aria-label", open ? "Close AI Assist" : "Open AI Assist");
		launcher.title = (open ? "Close AI Assist" : "AI Assist") + " (Alt+A)";
		var right = cornerRight() + "px";
		if (document.documentElement.style.getPropertyValue("--aiassist-right") !== right) {
			document.documentElement.style.setProperty("--aiassist-right", right);
		}
	}

	function cornerRight() {
		// How far from the right edge the launcher (and the small window above it)
		// must sit to clear whatever Frappe has pinned in the same corner.
		var right = 20;
		CORNER_NEIGHBOURS.forEach(function (sel) {
			var el = document.querySelector(sel);
			if (!el || !el.getClientRects().length) return;
			var r = el.getBoundingClientRect();
			if (r.bottom < innerHeight - 90 || r.right < innerWidth - 90) return;
			right = Math.max(right, Math.round(innerWidth - r.left + 12));
		});
		// On a narrow screen there is no room beside it; share the corner instead.
		return right + 60 > innerWidth ? 20 : right;
	}

	function setupDrag() {
		var head = panel.querySelector(".aiassist-head");
		var drag = null;
		head.addEventListener("pointerdown", function (e) {
			if (e.target.closest("button") || e.target.closest("a") || innerWidth <= 640) return;
			var r = panel.getBoundingClientRect();
			drag = { dx: e.clientX - r.left, dy: e.clientY - r.top, moved: false };
			head.setPointerCapture(e.pointerId);
		});
		head.addEventListener("pointermove", function (e) {
			if (!drag) return;
			if (!drag.moved) {
				// Leaving a dock restores the small window under the pointer.
				drag.moved = true;
				if (currentDock()) {
					panel.classList.remove("aiassist-dock-left", "aiassist-dock-right");
					drag.dx = Math.min(drag.dx, 340);
					syncLayout();
					renderChrome();
				}
			}
			var x = Math.max(0, Math.min(e.clientX - drag.dx, innerWidth - 60));
			var y = Math.max(0, Math.min(e.clientY - drag.dy, innerHeight - 60));
			panel.style.left = x + "px"; panel.style.top = y + "px";
			panel.style.right = "auto"; panel.style.bottom = "auto";
		});
		head.addEventListener("pointerup", function (e) {
			if (!drag) return;
			var moved = drag.moved;
			drag = null;
			if (!moved) return;
			var dock = e.clientX < 90 ? "left" : e.clientX > innerWidth - 90 ? "right" : null;
			applyDock(dock, panel.style.left, panel.style.top);
			patchState({ dock: dock, left: dock ? null : panel.style.left, top: dock ? null : panel.style.top });
		});
	}

	/* ── open / close ───────────────────────────────────────────────────── */
	function isOpen() { return !!panel && panel.style.display !== "none"; }

	function togglePanel(show) {
		var open = show !== undefined ? show : !isOpen();
		panel.style.display = open ? "flex" : "none";
		if (open) {
			launcher.classList.remove("aiassist-unread");
			var b = panel.querySelector('.aiassist-tabs button[data-tab="' + activeTab + '"]');
			if (b) b.classList.remove("aiassist-unread");
			renderChrome();
			scrollDown(activeTab);
			ta.focus();
		} else if (rec) {
			rec.stop();
		}
		syncLayout();
		patchState({ open: open });
	}

	/* ── launchers ──────────────────────────────────────────────────────── */
	function hideLauncherHere() {
		try {
			var route = (window.frappe && frappe.get_route && frappe.get_route()) || [];
			return HIDE_LAUNCHER_ON.indexOf(String(route[0] || "").toLowerCase()) !== -1;
		} catch (e) { return false; }
	}

	function makeLauncher(cls, title) {
		var b = document.createElement("button");
		b.className = "aiassist-fab " + cls;
		b.title = title || "AI Assist";
		b.innerHTML = AI_ICON;
		b.addEventListener("click", function (e) { e.preventDefault(); togglePanel(); });
		return b;
	}

	function buildFloatingLauncher() {
		launcher = document.createElement("button");
		launcher.className = "aiassist-launcher";
		launcher.addEventListener("click", function (e) { e.preventDefault(); togglePanel(); });
		document.body.appendChild(launcher);
	}

	function injectDesktopNavbar() {
		var bell = document.querySelector(".desktop-navbar .desktop-notifications");
		if (!bell || document.getElementById("aiassist-navbar-launcher")) return;
		var b = makeLauncher("aiassist-navbar-btn", "AI Assist (Alt+A)");
		b.id = "aiassist-navbar-launcher";
		bell.parentElement.insertBefore(b, bell);
	}

	function injectSidebar() {
		var sections = document.querySelector(".standard-items-sections");
		if (!sections || document.getElementById("aiassist-sidebar-launcher")) return;
		var item = document.createElement("div");
		item.className = "sidebar-item-container";
		item.id = "aiassist-sidebar-launcher";
		item.setAttribute("title", "AI Assist");
		item.innerHTML =
			'<div class="standard-sidebar-item">' +
			'<a class="item-anchor" href="#">' +
			'<span class="sidebar-item-icon text-ink-gray-7" style="display:inline-flex">' + AI_ICON + "</span>" +
			'<span class="sidebar-item-label">Assist</span>' +
			"</a></div>";
		item.querySelector("a").addEventListener("click", function (e) { e.preventDefault(); togglePanel(); });
		var notif = sections.querySelector(".sidebar-notification");
		var container = notif && notif.closest(".sidebar-item-container");
		if (container && container.nextSibling) sections.insertBefore(item, container.nextSibling);
		else sections.appendChild(item);
	}

	function injectAll() { injectDesktopNavbar(); injectSidebar(); syncLayout(); }

	function bindShortcut() {
		var toggle = function () { togglePanel(); };
		// Registered with Frappe so Alt+A is listed under Shift+/ and Frappe's own
		// Alt+letter menu shortcuts skip the letter.
		if (window.frappe && frappe.ui && frappe.ui.keys && frappe.ui.keys.add_shortcut) {
			frappe.ui.keys.add_shortcut({
				shortcut: "alt+a",
				action: toggle,
				description: window.__ ? __("Open or close AI Assist") : "Open or close AI Assist",
				ignore_inputs: true,
			});
			return;
		}
		document.addEventListener("keydown", function (e) {
			if (e.altKey && !e.ctrlKey && !e.metaKey && e.code === "KeyA") { e.preventDefault(); toggle(); }
		});
	}

	function start() {
		loadChats();
		buildPanel();
		buildFloatingLauncher();
		var st = loadState();
		if (TABS[st.tab]) activeTab = st.tab;
		TAB_IDS.forEach(renderTab);
		applyDock(st.dock, st.left, st.top);
		fetchAgents();
		bindShortcut();
		injectAll();
		new MutationObserver(function () { injectAll(); }).observe(document.body, { childList: true, subtree: true });
		window.addEventListener("resize", syncLayout);
		if (st.open) togglePanel(true);
	}

	if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
	else start();
})();
