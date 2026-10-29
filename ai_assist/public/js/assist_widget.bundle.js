/* AI Assist — Desk widget.
 * A floating AI assistant inside the ERPNext Desk:
 *  - launcher next to the notification bell (desktop navbar) and below Notification
 *    (workspace sidebar)
 *  - draggable panel; dock it to the left/right edge or float it anywhere (persisted)
 *  - the "+" button spawns ADDITIONAL independent chat windows (own agent + history),
 *    cascaded beside the current one — run Collections and Operator side by side
 *  - the agent can answer AND navigate the Desk (list/form/report with filters)
 * Backend: ai_assist.api.desk_chat (Frappe session auth; frappe.call handles CSRF). */
(function () {
	"use strict";
	if (window.__ai_assist_widget) return;
	window.__ai_assist_widget = true;

	var LS_KEY = "ai_assist_widget_state";

	var AI_ICON =
		'<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l1.7 4.3L18 9l-4.3 1.7L12 15l-1.7-4.3L6 9l4.3-1.7L12 3z"/><path d="M18.5 14.5l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9.9-2.1z"/></svg>';

	/* ── styles ─────────────────────────────────────────────────────────── */
	var css = document.createElement("style");
	css.textContent = [
		".aiassist-fab{display:flex;align-items:center;justify-content:center;cursor:pointer;color:var(--text-muted,#6b7280)}",
		".aiassist-fab:hover{color:var(--text-color,#111)}",
		".aiassist-navbar-btn{background:none;border:none;padding:4px;margin-right:2px}",
		".aiassist-panel{position:fixed;z-index:1050;width:380px;height:560px;max-height:85vh;display:flex;flex-direction:column;" +
			"background:var(--card-bg,var(--bg-color,#fff));color:var(--text-color,#111);border:1px solid var(--border-color,#e5e7eb);" +
			"border-radius:12px;box-shadow:0 12px 40px rgba(0,0,0,.18);overflow:hidden;font-size:13px}",
		".aiassist-panel.aiassist-dock-right{top:0;right:0;bottom:0;left:auto;height:100vh;max-height:100vh;border-radius:0;border-top:none;border-bottom:none;border-right:none}",
		".aiassist-panel.aiassist-dock-left{top:0;left:0;bottom:0;right:auto;height:100vh;max-height:100vh;border-radius:0;border-top:none;border-bottom:none;border-left:none}",
		".aiassist-head{display:flex;align-items:center;gap:8px;padding:10px 12px;border-bottom:1px solid var(--border-color,#e5e7eb);cursor:grab;user-select:none}",
		".aiassist-head:active{cursor:grabbing}",
		".aiassist-head .aiassist-title{font-weight:600;font-size:13px;flex:1}",
		".aiassist-head select.aiassist-agent{font-size:11.5px;color:var(--text-color,#111);background:var(--control-bg,#f3f4f6);padding:3px 6px;border-radius:8px;border:1px solid var(--border-color,#e5e7eb);cursor:pointer;max-width:130px;outline:none}",
		".aiassist-attach{border:none;background:none;color:var(--text-muted,#6b7280);cursor:pointer;display:flex;align-items:center;padding:0 2px}",
		".aiassist-attach:hover{color:var(--text-color,#111)}",
		".aiassist-head button{background:none;border:none;color:var(--text-muted,#6b7280);cursor:pointer;padding:4px;border-radius:6px}",
		".aiassist-head button:hover{background:var(--control-bg,#f3f4f6);color:var(--text-color,#111)}",
		".aiassist-body{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:10px}",
		".aiassist-msg{max-width:88%;padding:8px 11px;border-radius:10px;line-height:1.45;word-wrap:break-word;white-space:pre-wrap}",
		".aiassist-msg.u{align-self:flex-end;background:var(--primary,#171717);color:#fff;border-bottom-right-radius:4px}",
		".aiassist-msg.b{align-self:flex-start;background:var(--control-bg,#f3f4f6);border-bottom-left-radius:4px}",
		".aiassist-msg.b a{color:var(--primary,#2490ef);text-decoration:none}",
		".aiassist-msg.b code{background:rgba(127,127,127,.15);padding:1px 4px;border-radius:4px;font-size:12px}",
		".aiassist-nav-chip{align-self:flex-start;font-size:11.5px;color:var(--text-muted,#6b7280);display:flex;gap:6px;align-items:center}",
		".aiassist-typing{align-self:flex-start;display:flex;gap:4px;padding:10px 12px}",
		".aiassist-typing span{width:6px;height:6px;border-radius:50%;background:var(--text-muted,#9ca3af);animation:aiassist-b 1.2s infinite}",
		".aiassist-typing span:nth-child(2){animation-delay:.15s}.aiassist-typing span:nth-child(3){animation-delay:.3s}",
		"@keyframes aiassist-b{0%,60%,100%{opacity:.3}30%{opacity:1}}",
		".aiassist-draft{display:flex;gap:8px;align-items:center;padding:8px 12px;border-top:1px solid var(--border-color,#e5e7eb);background:var(--control-bg,#f9fafb);font-size:12px}",
		".aiassist-draft b{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
		".aiassist-draft button{font-size:12px;border-radius:6px;padding:4px 12px;cursor:pointer;border:1px solid var(--border-color,#d1d5db);background:transparent;color:var(--text-color,#111)}",
		".aiassist-draft button.primary{background:var(--primary,#171717);border-color:var(--primary,#171717);color:#fff}",
		".aiassist-foot{display:flex;gap:8px;padding:10px 12px;border-top:1px solid var(--border-color,#e5e7eb)}",
		".aiassist-foot textarea{flex:1;resize:none;border:1px solid var(--border-color,#d1d5db);background:var(--control-bg,#fff);color:var(--text-color,#111);" +
			"border-radius:8px;padding:8px 10px;font-size:13px;font-family:inherit;max-height:96px;outline:none}",
		".aiassist-foot textarea:focus{border-color:var(--primary,#2490ef)}",
		".aiassist-send{border:none;background:var(--primary,#171717);color:#fff;border-radius:8px;width:36px;display:flex;align-items:center;justify-content:center;cursor:pointer}",
		".aiassist-send:disabled{opacity:.4;cursor:default}",
		".aiassist-hint{font-size:11px;color:var(--text-muted,#9ca3af);text-align:center;padding:0 12px 8px}",
	].join("\n");
	document.head.appendChild(css);

	function saveState(s) { try { localStorage.setItem(LS_KEY, JSON.stringify(s)); } catch (e) {} }
	function loadState() { try { return JSON.parse(localStorage.getItem(LS_KEY) || "{}"); } catch (e) { return {}; } }

	function md(t) {
		var s = String(t || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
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

	/* ── shared agent list (fetched once for every window) ──────────────── */
	var agents = [];
	var agentsLoaded = false;
	var agentsNotice = "";
	var agentWaiters = [];

	function agentById(id) {
		for (var i = 0; i < agents.length; i++) if (agents[i].agent_id === id) return agents[i];
		return null;
	}

	function whenAgents(fn) {
		if (agentsLoaded) fn();
		else agentWaiters.push(fn);
	}

	function fetchAgents() {
		frappe.call({
			method: "ai_assist.api.list_agents",
			callback: function (r) {
				var m = r.message || {};
				agents = m.agents || [];
				// Short list + a reason = the site is not enrolled, or we are
				// unreachable. Carry the reason so the picker can say so.
				agentsNotice = m.degraded ? (m.reason || "") : "";
				agentsLoaded = true;
				agentWaiters.forEach(function (fn) { try { fn(); } catch (e) {} });
				agentWaiters = [];
			},
		});
	}

	/* ── chat windows ───────────────────────────────────────────────────── */
	var zTop = 1050;
	var windows = [];
	var primary = null;

	function createWindow(opts) {
		opts = opts || {};
		var isPrimary = !!opts.primary;
		var chat = { history: [], state: null, busy: false, agent: opts.agent || "analyst" };
		var panel = document.createElement("div");
		panel.className = "aiassist-panel";
		panel.style.display = "none";
		panel.innerHTML =
			'<div class="aiassist-head">' +
			'<span style="display:flex;color:var(--primary,#2490ef)">' + AI_ICON + "</span>" +
			'<span class="aiassist-title">AI Assist</span>' +
			'<select class="aiassist-agent" title="Choose agent"></select>' +
			'<button class="aiassist-clear" title="New chat window"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 5v14M5 12h14"/></svg></button>' +
			'<button class="aiassist-close" title="Close"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 6l12 12M18 6L6 18"/></svg></button>' +
			"</div>" +
			'<div class="aiassist-body"></div>' +
			'<div class="aiassist-draft" style="display:none"></div>' +
			'<div class="aiassist-foot">' +
			'<input type="file" class="aiassist-file" accept="image/*,application/pdf" style="display:none">' +
			'<button class="aiassist-attach" title="Upload an invoice or receipt">' +
			'<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M21 12.5l-8.5 8.5a5.5 5.5 0 0 1-7.8-7.8l8.8-8.8a3.7 3.7 0 0 1 5.2 5.2l-8.8 8.8a1.8 1.8 0 0 1-2.6-2.6l8.1-8.1"/></svg>' +
			'</button>' +
			'<textarea rows="1" placeholder="Ask, or say “show outstanding invoices”…"></textarea>' +
			'<button class="aiassist-send">' +
			'<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M5 12h13M12 6l6 6-6 6"/></svg>' +
			"</button></div>" +
			'<div class="aiassist-hint">Reads &amp; navigation only. Nothing is changed without you.</div>';
		document.body.appendChild(panel);

		var head = panel.querySelector(".aiassist-head");
		var ta = panel.querySelector("textarea");
		var sel = panel.querySelector("select.aiassist-agent");

		function addMsg(role, text) {
			var body = panel.querySelector(".aiassist-body");
			var el = document.createElement("div");
			el.className = "aiassist-msg " + (role === "u" ? "u" : "b");
			el.innerHTML = role === "u" ? md(text).replace(/<[^>]+>/g, "") : md(text);
			body.appendChild(el);
			body.scrollTop = body.scrollHeight;
			return el;
		}

		function addTyping() {
			var body = panel.querySelector(".aiassist-body");
			var el = document.createElement("div");
			el.className = "aiassist-typing";
			el.innerHTML = "<span></span><span></span><span></span>";
			body.appendChild(el); body.scrollTop = body.scrollHeight;
			return el;
		}

		function addNavChip(label) {
			var body = panel.querySelector(".aiassist-body");
			var el = document.createElement("div");
			el.className = "aiassist-nav-chip";
			el.innerHTML =
				'<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12h13M12 6l6 6-6 6"/></svg> Opened ' +
				md(label).replace(/<[^>]+>/g, "");
			body.appendChild(el); body.scrollTop = body.scrollHeight;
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

		function renderDraftBar() {
			var bar = panel.querySelector(".aiassist-draft");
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

		function renderHint() {
			var a = agentById(chat.agent);
			var hint;
			if (agentsNotice) hint = agentsNotice;
			else if (a && a.allow_drafts) hint = "Creates drafts only. You approve every submission.";
			else hint = "Reads & navigation only. Nothing is changed without you.";
			panel.querySelector(".aiassist-hint").textContent = hint;
		}

		function greet() {
			var a = agentById(chat.agent);
			if (a) addMsg("b", "**" + a.label + "** here. " + (a.description || "How can I help?"));
			else addMsg("b", "Hi, ask me about your data, or say **show outstanding invoices** and I'll take you there.");
		}

		function fillAgentSelect() {
			sel.innerHTML = agents
				.map(function (a) { return '<option value="' + a.agent_id + '">' + a.label + "</option>"; })
				.join("");
			if (!agentById(chat.agent) && agents.length) chat.agent = agents[0].agent_id;
			sel.value = chat.agent;
			renderHint();
		}

		function send() {
			var txt = ta.value.trim();
			if (!txt) return;
			ta.value = "";
			sendText(txt);
		}

		function sendText(txt) {
			if (chat.busy) return;
			chat.busy = true;
			panel.querySelector(".aiassist-send").disabled = true;
			addMsg("u", txt);
			var typing = addTyping();
			frappe.call({
				method: "ai_assist.api.desk_chat",
				args: { message: txt, history: chat.history, agent: chat.agent, state: chat.state },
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
					addMsg("b", "Something went wrong. Try again.");
				},
				always: function () {
					chat.busy = false;
					panel.querySelector(".aiassist-send").disabled = false;
				},
			});
		}

		panel.querySelector(".aiassist-close").addEventListener("click", function () {
			if (isPrimary) togglePanel(false);
			else w.destroy();
		});
		panel.querySelector(".aiassist-clear").addEventListener("click", function () {
			// "+" spawns a NEW independent window (same agent), cascaded beside this one.
			spawnWindow(chat.agent, panel);
		});
		panel.querySelector(".aiassist-send").addEventListener("click", send);
		sel.addEventListener("change", function () {
			chat.agent = sel.value;
			chat.history = []; chat.state = null;
			if (isPrimary) { var st = loadState(); st.agent = chat.agent; saveState(st); }
			panel.querySelector(".aiassist-body").innerHTML = "";
			renderDraftBar(); renderHint();
			greet();
		});
		var fileInp = panel.querySelector(".aiassist-file");
		panel.querySelector(".aiassist-attach").addEventListener("click", function () { fileInp.click(); });
		fileInp.addEventListener("change", function () {
			var f = fileInp.files && fileInp.files[0];
			fileInp.value = "";
			if (!f) return;
			if (f.size > 14 * 1024 * 1024) { addMsg("b", "File too large. Please keep it under ~14MB."); return; }
			var rd = new FileReader();
			rd.onload = function () {
				addMsg("u", "Uploaded: " + f.name);
				var typing = addTyping();
				chat.busy = true;
				frappe.call({
					method: "ai_assist.api.vision_extract",
					args: { image: rd.result },
					callback: function (r) {
						typing.remove(); chat.busy = false;
						var m = r.message || {};
						if (m.message) { sendText(m.message); }
						else addMsg("b", m.error || "Couldn't read that document.");
					},
					error: function () { typing.remove(); chat.busy = false; addMsg("b", "Couldn't read that document."); },
				});
			};
			rd.readAsDataURL(f);
		});
		ta.addEventListener("keydown", function (e) {
			if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); }
		});
		panel.addEventListener("click", function (e) {
			var a = e.target.closest && e.target.closest("a[data-aiassist-route]");
			if (a) { e.preventDefault(); routeTo(a.getAttribute("href")); }
		});
		// Clicking any window raises it above its siblings.
		panel.addEventListener("pointerdown", function () { panel.style.zIndex = ++zTop; }, true);

		/* drag + dock */
		var drag = null;
		head.addEventListener("pointerdown", function (e) {
			if (e.target.closest("button") || e.target.closest("select")) return;
			var r = panel.getBoundingClientRect();
			drag = { dx: e.clientX - r.left, dy: e.clientY - r.top };
			panel.classList.remove("aiassist-dock-left", "aiassist-dock-right");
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
			if (isPrimary) saveState({ open: true, dock: dock, left: panel.style.left, top: panel.style.top, agent: chat.agent });
		});

		function applyDock(dock, left, top) {
			panel.classList.remove("aiassist-dock-left", "aiassist-dock-right");
			panel.style.left = panel.style.top = panel.style.right = panel.style.bottom = "";
			if (dock === "left") panel.classList.add("aiassist-dock-left");
			else if (dock === "right") panel.classList.add("aiassist-dock-right");
			else if (left && top) { panel.style.left = left; panel.style.top = top; }
			else { panel.style.right = "24px"; panel.style.bottom = "24px"; }
		}

		var w = {
			panel: panel,
			chat: chat,
			isPrimary: isPrimary,
			alive: true,
			applyDock: applyDock,
			show: function () {
				panel.style.display = "flex";
				panel.style.zIndex = ++zTop;
				if (!panel.querySelector(".aiassist-body").children.length) greet();
				ta.focus();
			},
			hide: function () { panel.style.display = "none"; },
			destroy: function () {
				w.alive = false;
				panel.remove();
				var i = windows.indexOf(w);
				if (i !== -1) windows.splice(i, 1);
			},
		};
		windows.push(w);

		whenAgents(fillAgentSelect);

		if (isPrimary) {
			var st = loadState();
			if (st.agent) chat.agent = st.agent;
			applyDock(st.dock, st.left, st.top);
		} else {
			if (opts.left && opts.top) { panel.style.left = opts.left; panel.style.top = opts.top; }
			else { panel.style.right = (opts.right || 24) + "px"; panel.style.bottom = (opts.bottom || 24) + "px"; }
			w.show();
		}
		return w;
	}

	function spawnWindow(agent, fromPanel) {
		// Place the new window beside the one that spawned it; cascade when space runs out.
		var r = fromPanel ? fromPanel.getBoundingClientRect() : null;
		var opts = { agent: agent };
		if (r) {
			var left = r.left - 396;                       // to the left of the spawner
			if (left < 8) left = Math.min(r.right + 16, innerWidth - 388); // else to the right
			var top = Math.min(Math.max(r.top + 28 * (windows.length - 1) % 120, 8), innerHeight - 300);
			opts.left = Math.max(8, left) + "px";
			opts.top = top + "px";
		}
		return createWindow(opts);
	}

	function togglePanel(show) {
		if (!primary) primary = createWindow({ primary: true });
		var open = show !== undefined ? show : primary.panel.style.display === "none";
		if (open) primary.show(); else primary.hide();
		var st = loadState(); st.open = open; saveState(st);
	}

	/* ── launchers ──────────────────────────────────────────────────────── */
	function makeLauncher(cls, title) {
		var b = document.createElement("button");
		b.className = "aiassist-fab " + cls;
		b.title = title || "AI Assist";
		b.innerHTML = AI_ICON;
		b.addEventListener("click", function (e) { e.preventDefault(); togglePanel(); });
		return b;
	}

	function injectDesktopNavbar() {
		var bell = document.querySelector(".desktop-navbar .desktop-notifications");
		if (!bell || document.getElementById("aiassist-navbar-launcher")) return;
		var b = makeLauncher("aiassist-navbar-btn", "AI Assist");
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

	function injectAll() { injectDesktopNavbar(); injectSidebar(); }

	function start() {
		primary = createWindow({ primary: true });
		fetchAgents();
		injectAll();
		new MutationObserver(function () { injectAll(); }).observe(document.body, { childList: true, subtree: true });
		var st = loadState();
		if (st.open) togglePanel(true);
	}

	if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
	else start();
})();
