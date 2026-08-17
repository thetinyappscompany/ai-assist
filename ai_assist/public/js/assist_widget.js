/* ERPERA Assist — Desk widget.
 * A floating AI assistant inside the ERPNext Desk:
 *  - launcher next to the notification bell (desktop navbar) and below Notification
 *    (workspace sidebar)
 *  - draggable panel; dock it to the left/right edge or float it anywhere (persisted)
 *  - the agent can answer AND navigate the Desk (list/form/report with filters)
 * Backend: ai_assist.api.desk_chat (Frappe session auth; frappe.call handles CSRF). */
(function () {
	"use strict";
	if (window.__erpera_widget) return;
	window.__erpera_widget = true;

	var LS_KEY = "erpera_widget_state";
	var chat = { history: [], state: null, busy: false };

	var AI_ICON =
		'<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l1.7 4.3L18 9l-4.3 1.7L12 15l-1.7-4.3L6 9l4.3-1.7L12 3z"/><path d="M18.5 14.5l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9.9-2.1z"/></svg>';

	/* ── styles ─────────────────────────────────────────────────────────── */
	var css = document.createElement("style");
	css.textContent = [
		".erpera-fab{display:flex;align-items:center;justify-content:center;cursor:pointer;color:var(--text-muted,#6b7280)}",
		".erpera-fab:hover{color:var(--text-color,#111)}",
		".erpera-navbar-btn{background:none;border:none;padding:4px;margin-right:2px}",
		"#erpera-panel{position:fixed;z-index:1050;width:380px;height:560px;max-height:85vh;display:flex;flex-direction:column;" +
			"background:var(--card-bg,var(--bg-color,#fff));color:var(--text-color,#111);border:1px solid var(--border-color,#e5e7eb);" +
			"border-radius:12px;box-shadow:0 12px 40px rgba(0,0,0,.18);overflow:hidden;font-size:13px}",
		"#erpera-panel.erpera-dock-right{top:0;right:0;bottom:0;left:auto;height:100vh;max-height:100vh;border-radius:0;border-top:none;border-bottom:none;border-right:none}",
		"#erpera-panel.erpera-dock-left{top:0;left:0;bottom:0;right:auto;height:100vh;max-height:100vh;border-radius:0;border-top:none;border-bottom:none;border-left:none}",
		".erpera-head{display:flex;align-items:center;gap:8px;padding:10px 12px;border-bottom:1px solid var(--border-color,#e5e7eb);cursor:grab;user-select:none}",
		".erpera-head:active{cursor:grabbing}",
		".erpera-head .erpera-title{font-weight:600;font-size:13px;flex:1}",
		".erpera-head .erpera-agent{font-size:11px;color:var(--text-muted,#6b7280);background:var(--control-bg,#f3f4f6);padding:2px 8px;border-radius:10px}",
		".erpera-head button{background:none;border:none;color:var(--text-muted,#6b7280);cursor:pointer;padding:4px;border-radius:6px}",
		".erpera-head button:hover{background:var(--control-bg,#f3f4f6);color:var(--text-color,#111)}",
		".erpera-body{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:10px}",
		".erpera-msg{max-width:88%;padding:8px 11px;border-radius:10px;line-height:1.45;word-wrap:break-word;white-space:pre-wrap}",
		".erpera-msg.u{align-self:flex-end;background:var(--primary,#171717);color:#fff;border-bottom-right-radius:4px}",
		".erpera-msg.b{align-self:flex-start;background:var(--control-bg,#f3f4f6);border-bottom-left-radius:4px}",
		".erpera-msg.b a{color:var(--primary,#2490ef);text-decoration:none}",
		".erpera-msg.b code{background:rgba(127,127,127,.15);padding:1px 4px;border-radius:4px;font-size:12px}",
		".erpera-nav-chip{align-self:flex-start;font-size:11.5px;color:var(--text-muted,#6b7280);display:flex;gap:6px;align-items:center}",
		".erpera-typing{align-self:flex-start;display:flex;gap:4px;padding:10px 12px}",
		".erpera-typing span{width:6px;height:6px;border-radius:50%;background:var(--text-muted,#9ca3af);animation:erpera-b 1.2s infinite}",
		".erpera-typing span:nth-child(2){animation-delay:.15s}.erpera-typing span:nth-child(3){animation-delay:.3s}",
		"@keyframes erpera-b{0%,60%,100%{opacity:.3}30%{opacity:1}}",
		".erpera-draft{display:flex;gap:8px;align-items:center;padding:8px 12px;border-top:1px solid var(--border-color,#e5e7eb);background:var(--control-bg,#f9fafb);font-size:12px}",
		".erpera-draft b{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
		".erpera-draft button{font-size:12px;border-radius:6px;padding:4px 12px;cursor:pointer;border:1px solid var(--border-color,#d1d5db);background:transparent;color:var(--text-color,#111)}",
		".erpera-draft button.primary{background:var(--primary,#171717);border-color:var(--primary,#171717);color:#fff}",
		".erpera-foot{display:flex;gap:8px;padding:10px 12px;border-top:1px solid var(--border-color,#e5e7eb)}",
		".erpera-foot textarea{flex:1;resize:none;border:1px solid var(--border-color,#d1d5db);background:var(--control-bg,#fff);color:var(--text-color,#111);" +
			"border-radius:8px;padding:8px 10px;font-size:13px;font-family:inherit;max-height:96px;outline:none}",
		".erpera-foot textarea:focus{border-color:var(--primary,#2490ef)}",
		".erpera-send{border:none;background:var(--primary,#171717);color:#fff;border-radius:8px;width:36px;display:flex;align-items:center;justify-content:center;cursor:pointer}",
		".erpera-send:disabled{opacity:.4;cursor:default}",
		".erpera-hint{font-size:11px;color:var(--text-muted,#9ca3af);text-align:center;padding:0 12px 8px}",
	].join("\n");
	document.head.appendChild(css);

	/* ── panel ──────────────────────────────────────────────────────────── */
	var panel = null;

	function saveState(s) { try { localStorage.setItem(LS_KEY, JSON.stringify(s)); } catch (e) {} }
	function loadState() { try { return JSON.parse(localStorage.getItem(LS_KEY) || "{}"); } catch (e) { return {}; } }

	function md(t) {
		var s = String(t || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
		s = s.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
		s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
		s = s.replace(/\[([^\]]+)\]\(([^)]+)\)/g, function (m, txt, url) {
			if (/^\/(app|desk)\//.test(url)) return '<a href="' + url + '" data-erpera-route="1">' + txt + "</a>";
			if (/^https?:\/\//.test(url)) return '<a href="' + url + '" target="_blank" rel="noopener">' + txt + "</a>";
			return txt;
		});
		return s;
	}

	function ensurePanel() {
		if (panel) return panel;
		panel = document.createElement("div");
		panel.id = "erpera-panel";
		panel.style.display = "none";
		panel.innerHTML =
			'<div class="erpera-head">' +
			'<span style="display:flex;color:var(--primary,#2490ef)">' + AI_ICON + "</span>" +
			'<span class="erpera-title">ERPERA Assist</span>' +
			'<span class="erpera-agent">Analyst</span>' +
			'<button class="erpera-clear" title="New chat"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 5v14M5 12h14"/></svg></button>' +
			'<button class="erpera-close" title="Close"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 6l12 12M18 6L6 18"/></svg></button>' +
			"</div>" +
			'<div class="erpera-body"></div>' +
			'<div class="erpera-draft" style="display:none"></div>' +
			'<div class="erpera-foot">' +
			'<textarea rows="1" placeholder="Ask, or say “show outstanding invoices”…"></textarea>' +
			'<button class="erpera-send">' +
			'<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M5 12h13M12 6l6 6-6 6"/></svg>' +
			"</button></div>" +
			'<div class="erpera-hint">Reads &amp; navigation only — nothing is changed without you.</div>';
		document.body.appendChild(panel);

		var head = panel.querySelector(".erpera-head");
		var ta = panel.querySelector("textarea");
		panel.querySelector(".erpera-close").addEventListener("click", function () { togglePanel(false); });
		panel.querySelector(".erpera-clear").addEventListener("click", function () {
			chat.history = []; chat.state = null;
			panel.querySelector(".erpera-body").innerHTML = "";
			renderDraftBar();
			addMsg("b", "Fresh chat. What do you need?");
		});
		panel.querySelector(".erpera-send").addEventListener("click", send);
		ta.addEventListener("keydown", function (e) {
			if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); }
		});
		panel.addEventListener("click", function (e) {
			var a = e.target.closest && e.target.closest("a[data-erpera-route]");
			if (a) { e.preventDefault(); routeTo(a.getAttribute("href")); }
		});

		/* drag + dock */
		var drag = null;
		head.addEventListener("pointerdown", function (e) {
			if (e.target.closest("button")) return;
			var r = panel.getBoundingClientRect();
			drag = { dx: e.clientX - r.left, dy: e.clientY - r.top };
			panel.classList.remove("erpera-dock-left", "erpera-dock-right");
			panel.style.width = "380px"; panel.style.height = "560px";
			head.setPointerCapture(e.pointerId);
		});
		head.addEventListener("pointermove", function (e) {
			if (!drag) return;
			var x = Math.max(0, Math.min(e.clientX - drag.dx, innerWidth - 60));
			var y = Math.max(0, Math.min(e.clientY - drag.dy, innerHeight - 60));
			panel.style.left = x + "px"; panel.style.top = y + "px";
			panel.style.right = "auto"; panel.style.bottom = "auto";
		});
		head.addEventListener("pointerup", function (e) {
			if (!drag) return;
			drag = null;
			var dock = e.clientX < 90 ? "left" : e.clientX > innerWidth - 90 ? "right" : null;
			applyDock(dock, panel.style.left, panel.style.top);
			saveState({ open: true, dock: dock, left: panel.style.left, top: panel.style.top });
		});

		var st = loadState();
		applyDock(st.dock, st.left, st.top);
		return panel;
	}

	function applyDock(dock, left, top) {
		panel.classList.remove("erpera-dock-left", "erpera-dock-right");
		panel.style.left = panel.style.top = panel.style.right = panel.style.bottom = "";
		if (dock === "left") panel.classList.add("erpera-dock-left");
		else if (dock === "right") panel.classList.add("erpera-dock-right");
		else if (left && top) { panel.style.left = left; panel.style.top = top; }
		else { panel.style.right = "24px"; panel.style.bottom = "24px"; }
	}

	function togglePanel(show) {
		ensurePanel();
		var open = show !== undefined ? show : panel.style.display === "none";
		panel.style.display = open ? "flex" : "none";
		var st = loadState(); st.open = open; saveState(st);
		if (open) {
			if (!panel.querySelector(".erpera-body").children.length)
				addMsg("b", "Hi — ask me about your data, or say **show outstanding invoices** and I'll take you there.");
			panel.querySelector("textarea").focus();
		}
	}

	function addMsg(role, text) {
		var body = panel.querySelector(".erpera-body");
		var el = document.createElement("div");
		el.className = "erpera-msg " + (role === "u" ? "u" : "b");
		el.innerHTML = role === "u" ? md(text).replace(/<[^>]+>/g, "") : md(text);
		body.appendChild(el);
		body.scrollTop = body.scrollHeight;
		return el;
	}

	function addTyping() {
		var body = panel.querySelector(".erpera-body");
		var el = document.createElement("div");
		el.className = "erpera-typing";
		el.innerHTML = "<span></span><span></span><span></span>";
		body.appendChild(el); body.scrollTop = body.scrollHeight;
		return el;
	}

	function addNavChip(label) {
		var body = panel.querySelector(".erpera-body");
		var el = document.createElement("div");
		el.className = "erpera-nav-chip";
		el.innerHTML =
			'<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12h13M12 6l6 6-6 6"/></svg> Opened ' +
			md(label).replace(/<[^>]+>/g, "");
		body.appendChild(el); body.scrollTop = body.scrollHeight;
	}

	/* ── navigation actions ─────────────────────────────────────────────── */
	function routeTo(href) {
		if (window.frappe && frappe.set_route) {
			var p = href.replace(/^\/(app|desk)\//, "").split("?")[0].split("/");
			frappe.set_route(p);
		} else location.href = href;
	}

	function runActions(actions) {
		(actions || []).forEach(function (a) {
			try {
				if (a.type === "list" && a.doctype) {
					if (window.frappe && frappe.set_route) {
						frappe.route_options = a.filters || {};
						frappe.set_route("List", a.doctype);
					}
					addNavChip(a.doctype + " list");
				} else if (a.type === "form" && a.doctype && a.name) {
					frappe.set_route("Form", a.doctype, a.name);
					addNavChip(a.doctype + " " + a.name);
				} else if (a.type === "new" && a.doctype) {
					frappe.new_doc(a.doctype);
					addNavChip("new " + a.doctype);
				} else if ((a.type === "query-report" || a.type === "report") && (a.report || a.doctype)) {
					frappe.route_options = a.filters || {};
					frappe.set_route("query-report", a.report || a.doctype);
					addNavChip(a.report || a.doctype);
				}
			} catch (e) { /* navigation is best-effort */ }
		});
	}

	/* ── draft bar (approval gate) ──────────────────────────────────────── */
	function renderDraftBar() {
		var bar = panel.querySelector(".erpera-draft");
		var d = chat.state && chat.state.phase === "drafted" && chat.state.draft;
		if (!d) { bar.style.display = "none"; bar.innerHTML = ""; return; }
		bar.style.display = "flex";
		bar.innerHTML =
			"<b>Draft: " + d.docname + "</b>" +
			'<button class="primary" data-act="submit">Submit</button>' +
			'<button data-act="discard">Discard</button>';
		bar.querySelectorAll("button").forEach(function (b) {
			b.addEventListener("click", function () { sendText(b.getAttribute("data-act")); });
		});
	}

	/* ── send ───────────────────────────────────────────────────────────── */
	function send() {
		var ta = panel.querySelector("textarea");
		var txt = ta.value.trim();
		if (!txt) return;
		ta.value = "";
		sendText(txt);
	}

	function sendText(txt) {
		if (chat.busy) return;
		chat.busy = true;
		panel.querySelector(".erpera-send").disabled = true;
		addMsg("u", txt);
		var typing = addTyping();
		frappe.call({
			method: "ai_assist.api.desk_chat",
			args: { message: txt, history: chat.history, agent: "analyst", state: chat.state },
			callback: function (r) {
				typing.remove();
				var m = r.message || {};
				chat.history = m.history || chat.history;
				chat.state = m.state || null;
				addMsg("b", m.reply || m.error || "…");
				runActions(m.actions);
				renderDraftBar();
			},
			error: function () {
				typing.remove();
				addMsg("b", "Something went wrong — try again.");
			},
			always: function () {
				chat.busy = false;
				panel.querySelector(".erpera-send").disabled = false;
			},
		});
	}

	/* ── launchers ──────────────────────────────────────────────────────── */
	function makeLauncher(cls, title) {
		var b = document.createElement("button");
		b.className = "erpera-fab " + cls;
		b.title = title || "ERPERA Assist";
		b.innerHTML = AI_ICON;
		b.addEventListener("click", function (e) { e.preventDefault(); togglePanel(); });
		return b;
	}

	function injectDesktopNavbar() {
		var bell = document.querySelector(".desktop-navbar .desktop-notifications");
		if (!bell || document.getElementById("erpera-navbar-launcher")) return;
		var b = makeLauncher("erpera-navbar-btn", "ERPERA Assist");
		b.id = "erpera-navbar-launcher";
		bell.parentElement.insertBefore(b, bell);
	}

	function injectSidebar() {
		var sections = document.querySelector(".standard-items-sections");
		if (!sections || document.getElementById("erpera-sidebar-launcher")) return;
		var item = document.createElement("div");
		item.className = "sidebar-item-container";
		item.id = "erpera-sidebar-launcher";
		item.setAttribute("title", "ERPERA Assist");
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

	function injectAll() { injectDesktopNavbar(); injectSidebar(); }

	function start() {
		ensurePanel();
		injectAll();
		new MutationObserver(function () { injectAll(); }).observe(document.body, { childList: true, subtree: true });
		var st = loadState();
		if (st.open) togglePanel(true);
	}

	if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
	else start();
})();
