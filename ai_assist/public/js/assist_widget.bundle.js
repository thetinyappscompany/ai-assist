/* AI Assist — Desk widget.
 * One floating assistant on every Desk page:
 *  - Orbi, the bot launcher, fixed bottom-right (blinks, squints on hover, scans while an
 *    answer is on its way, shows a count and a one-line preview when one lands), plus a
 *    small Orbi next to the notification bell and in the sidebar where the layout has
 *    them; Alt+A toggles, Esc minimises
 *  - three tabs, each its own conversation: Chat (the Analyst agent: instant answer
 *    first, the model when that can't), CoWork (the Operator agent: drafts you approve)
 *    and Builder (the Builder agent: changes to the ERP itself, staged for approval)
 *  - compact window above the launcher, docked to the right edge, or dragged anywhere
 *    (persisted); conversations survive a reload of this browser tab
 *  - the agent can answer AND navigate the Desk (list/form/report with filters)
 *  - CoWork can type on the screen (assist_live.bundle.js): the form opens and fills in
 *    front of the person, unsaved, and a correction ("make it 12") goes to that form
 * Backend: ai_assist.api.desk_chat (Frappe session auth; frappe.call handles CSRF). */
(function () {
	"use strict";
	if (window.__ai_assist_widget) return;
	window.__ai_assist_widget = true;

	var LS_KEY = "ai_assist_widget_state"; // window: open, dock, position, tab
	var SS_KEY = "ai_assist_widget_chats"; // conversations: this browser tab only
	var NUDGE_KEY = "ai_assist_widget_nudged"; // the day the launcher last said hello
	var MAX_LOG = 60;
	var GUIDE_ROUTE = "ai-assist-guide"; // the welcome guide, a Desk page
	var GUIDE_TAB = "guide"; // a bubble marked with this opens the guide, not a tab
	var DOCK_PUSH_MIN = 1100; // below this width a docked window covers the page instead of pushing it
	var HIDE_LAUNCHER_ON = ["point-of-sale"]; // full-screen pages with their own bottom-right buttons
	// Frappe's own bottom-right tenants; the launcher steps left of them while they show.
	var CORNER_NEIGHBOURS = [".user-onboarding .onb-panel"];

	var TABS = {
		chat: {
			agent: "analyst",
			label: "Chat",
			sub: "Ask & look up",
			icon: "chat",
			ask: "how can I help?",
			greeting:
				"Ask about sales, stock or money owed. I'll answer and open the right report.",
			placeholder: "Ask about sales, stock, customers…",
			hint: "Read-only. Nothing is changed.",
			hintIcon: "lock",
			// Worded to land on ready-made answers: a small flat price, sub-second, and they work
			// even when no model is reachable.
			suggestions: [
				{ text: "Today's activity", icon: "activity" },
				{ text: "Business overview", icon: "chart" },
				{ text: "Outstanding receivables", icon: "receipt" },
				{ text: "Low stock items", icon: "box" },
			],
		},
		cowork: {
			agent: "operator",
			label: "CoWork",
			sub: "Create drafts",
			icon: "cowork",
			ask: "what should I draft?",
			greeting:
				"Tell me what to create, or upload a bill. I'll make a draft for you to check before anything is submitted.",
			placeholder: "Create a payment for…",
			hint: "Drafts only. You approve every submit.",
			// Shown instead while forms are typed on screen.
			liveHint: "I type it on your screen. You check it and save.",
			hintIcon: "shield",
			suggestions: [
				{ text: "Record a customer payment", icon: "wallet" },
				{ text: "Create a sales invoice", icon: "receipt" },
				{ text: "Raise a material request", icon: "box" },
			],
			upload: true,
		},
		builder: {
			agent: "builder",
			label: "Builder",
			sub: "Change the ERP",
			icon: "builder",
			ask: "what should I change?",
			greeting:
				"Tell me how your business needs ERPNext to work. I'll ask what I need, show you the plan, and stage the change for you to approve.",
			placeholder: "Add an approval, a field, a report…",
			hint: "Nothing goes live until you apply it.",
			hintIcon: "shield",
			suggestions: [
				{ text: "Require my approval on big orders", icon: "shield" },
				{ text: "Add a field to Sales Invoice", icon: "receipt" },
				{ text: "Email me overdue invoices weekly", icon: "activity" },
			],
		},
	};
	var TAB_IDS = ["chat", "cowork", "builder"];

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
	var FILE =
		'<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>';
	// Orbi in one colour, for the navbar and sidebar where every other icon is a line drawing.
	var ORBI_GLYPH = svg(
		'<path d="M12 5.5v-2"/><circle cx="12" cy="13.5" r="7.5"/><rect x="7.5" y="11" width="9" height="5" rx="2.5"/>' +
			'<path d="M3 13.5h1.5M19.5 13.5H21"/>',
		18,
		1.7
	);
	var ICONS = {
		chevron: svg('<path d="M6 9l6 6 6-6"/>', 22, 2.2),
		newchat: svg('<path d="M4 5h16v11H8l-4 3.5V5Z"/><path d="M12 8v5M9.5 10.5h5"/>', 17),
		more: '<svg viewBox="0 0 24 24" width="17" height="17" fill="currentColor" aria-hidden="true"><circle cx="5" cy="12" r="1.6"/><circle cx="12" cy="12" r="1.6"/><circle cx="19" cy="12" r="1.6"/></svg>',
		dock: svg('<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>'),
		undock: svg(
			'<rect x="3" y="4" width="18" height="16" rx="2"/><rect x="11" y="11" width="7" height="6" rx="1"/>'
		),
		full: svg(
			'<path d="M14 4h6v6M20 4l-8 8"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>'
		),
		min: svg('<path d="M5 12h14"/>', 17, 2),
		chat: svg(
			'<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/><path d="M8 9h8M8 13h5"/>',
			18
		),
		cowork: svg(
			'<path d="M13 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h4"/><path d="M13 3v6h6"/><path d="M13 3l6 6v2"/>' +
				'<path d="M18.4 13.6a1.9 1.9 0 0 1 2.7 2.7L16 21.4l-3.5.9.9-3.5z"/>',
			18
		),
		// sliders: the ERP's own settings, moved
		builder: svg(
			'<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h10M18 18h2"/>' +
				'<circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="16" cy="18" r="2"/>',
			18
		),
		activity: svg('<path d="M3 12h4l3-8 4 16 3-8h4"/>', 16, 2),
		chart: svg('<path d="M3 21h18"/><path d="M6 17v-6M11 17V5M16 17v-9"/>', 16, 2),
		receipt: svg(
			'<path d="M5 3h14v18l-3-2-2 2-2-2-2 2-2-2-3 2z"/><path d="M9 8h6M9 12h6"/>',
			16,
			2
		),
		box: svg(
			'<path d="M21 8l-9-5-9 5 9 5 9-5z"/><path d="M3 8v8l9 5 9-5V8"/><path d="M12 13v8"/>',
			16,
			2
		),
		wallet: svg(
			'<rect x="3" y="6" width="18" height="14" rx="2"/><path d="M3 10h18"/><path d="M16 15h2"/>',
			16,
			2
		),
		go: svg('<path d="M9 6l6 6-6 6"/>', 14, 2),
		attach: svg(
			'<path d="M21 12.5l-8.5 8.5a5.5 5.5 0 0 1-7.8-7.8l8.8-8.8a3.7 3.7 0 0 1 5.2 5.2l-8.8 8.8a1.8 1.8 0 0 1-2.6-2.6l8.1-8.1"/>',
			17
		),
		mic: svg(
			'<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
			17
		),
		send: svg('<path d="M12 19V5M6 11l6-6 6 6"/>', 17, 2.2),
		nav: svg('<path d="M5 12h14M13 6l6 6-6 6"/>', 13, 2),
		back: svg('<path d="M9 14L4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/>', 12, 2),
		external: svg(
			'<path d="M14 4h6v6M20 4l-8 8"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
			12,
			2
		),
		copy: svg(
			'<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a1 1 0 0 1 1-1h9"/>',
			15
		),
		check: svg('<path d="M5 12.5l4.5 4.5L19 7.5"/>', 15, 2.2),
		tick: svg('<path d="M5 12.5l4.5 4.5L19 7.5"/>', 13, 2.6),
		file: svg(FILE, 16),
		doc: svg(FILE + '<path d="M9 13h6M9 17h4"/>', 16),
		info: svg('<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>', 13, 2),
		lock: svg(
			'<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
			13,
			2
		),
		shield: svg(
			'<path d="M12 3l8 3v6c0 4.5-3.4 8.3-8 9-4.6-.7-8-4.5-8-9V6z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
			13,
			2
		),
		x: svg('<path d="M6 6l12 12M18 6L6 18"/>', 14, 2),
		// a lightning bolt: something quick
		bolt: svg('<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>', 17),
	};
	var HINT_ICONS = {
		lock: [ICONS.lock, "#1a7f58"],
		shield: [ICONS.shield, "#b25f0c"],
		info: [ICONS.info, ""],
	};

	/* Orbi: one drawing for every size. The launcher swaps faces with classes —
	 * eyes at rest, a squint on hover, a scanning bar while it works. */
	function orbi(size, ground) {
		return (
			'<svg class="aiassist-orbi" viewBox="0 0 120 120" width="' +
			size +
			'" height="' +
			size +
			'" aria-hidden="true">' +
			'<g class="aiassist-bob">' +
			'<line x1="60" y1="25" x2="60" y2="13" stroke="#4b3cc4" stroke-width="5" stroke-linecap="round"/>' +
			'<circle class="aiassist-tip" cx="60" cy="11" r="6" fill="#3fd8b0"/>' +
			'<circle cx="19" cy="64" r="9" fill="#4b3cc4"/><circle cx="101" cy="64" r="9" fill="#4b3cc4"/>' +
			'<circle cx="60" cy="64" r="40" fill="#6352dc"/>' +
			'<ellipse cx="43" cy="40" rx="11" ry="6" fill="#fff" opacity=".22" transform="rotate(-30 43 40)"/>' +
			'<rect x="27" y="50" width="66" height="30" rx="15" fill="#1c1838"/>' +
			'<g class="aiassist-eyes"><circle cx="46" cy="65" r="7" fill="#6ff3d1"/><circle cx="74" cy="65" r="7" fill="#6ff3d1"/></g>' +
			'<path class="aiassist-happy" d="M39 68Q46 59 53 68M67 68Q74 59 81 68" stroke="#6ff3d1" stroke-width="5" fill="none" stroke-linecap="round"/>' +
			'<rect class="aiassist-scan" x="36" y="60" width="26" height="10" rx="5" fill="#6ff3d1"/>' +
			'<path d="M53 90Q60 95 67 90" stroke="#1c1838" stroke-opacity=".45" stroke-width="3" fill="none" stroke-linecap="round"/>' +
			"</g>" +
			(ground
				? '<ellipse cx="60" cy="114" rx="24" ry="3.5" fill="#1c1838" opacity=".12"/>'
				: "") +
			"</svg>"
		);
	}

	/* ── styles ─────────────────────────────────────────────────────────── */
	var css = document.createElement("style");
	css.textContent = [
		":root{--aiassist-accent:#6352dc;--aiassist-accent-strong:#4b3cc4;--aiassist-accent-soft:rgba(99,82,220,.1);--aiassist-accent-line:rgba(99,82,220,.28)}",
		"[data-theme=dark]{--aiassist-accent:#7b6aef;--aiassist-accent-strong:#a99eff;--aiassist-accent-soft:rgba(123,106,239,.18);--aiassist-accent-line:rgba(123,106,239,.45)}",
		"@keyframes aiassist-b{0%,60%,100%{opacity:.3}30%{opacity:1}}",
		"@keyframes aiassist-blink{0%,92%,100%{transform:scaleY(1)}95%{transform:scaleY(.1)}}",
		"@keyframes aiassist-bob{0%,100%{transform:translateY(0)}50%{transform:translateY(-3px)}}",
		"@keyframes aiassist-glow{0%,100%{opacity:1}50%{opacity:.4}}",
		"@keyframes aiassist-scan{0%,100%{transform:translateX(0)}50%{transform:translateX(16px)}}",
		/* Orbi */
		".aiassist-orbi{display:block;overflow:visible;flex:none}",
		".aiassist-orbi .aiassist-happy,.aiassist-orbi .aiassist-scan{display:none}",
		".aiassist-eyes{transform-box:fill-box;transform-origin:center}",
		".aiassist-launcher .aiassist-eyes,.aiassist-hero .aiassist-eyes,.aiassist-logo .aiassist-eyes{animation:aiassist-blink 4.5s infinite}",
		".aiassist-launcher .aiassist-bob,.aiassist-hero .aiassist-bob{animation:aiassist-bob 3.2s ease-in-out infinite}",
		".aiassist-launcher .aiassist-tip,.aiassist-hero .aiassist-tip{animation:aiassist-glow 2s ease-in-out infinite}",
		".aiassist-scan{animation:aiassist-scan 1.6s ease-in-out infinite}",
		".aiassist-launcher:hover .aiassist-eyes{display:none}",
		".aiassist-launcher:hover .aiassist-happy{display:inline}",
		".aiassist-launcher.aiassist-working .aiassist-eyes,.aiassist-launcher.aiassist-working .aiassist-happy{display:none}",
		".aiassist-launcher.aiassist-working .aiassist-scan{display:inline}",
		".aiassist-launcher.aiassist-nudging .aiassist-orbi{transform:rotate(-10deg)}",
		/* navbar and sidebar launchers */
		".aiassist-fab{display:flex;align-items:center;justify-content:center;cursor:pointer;color:var(--text-muted,#6b7280)}",
		".aiassist-fab:hover{color:var(--text-color,#111)}",
		".aiassist-navbar-btn{background:none;border:none;padding:4px;margin-right:2px}",
		/* floating launcher */
		".aiassist-launcher{position:fixed;right:var(--aiassist-right,20px);bottom:16px;z-index:1035;width:60px;height:60px;border:none;padding:0;background:none;" +
			"display:flex;align-items:center;justify-content:center;cursor:pointer;-webkit-tap-highlight-color:transparent}",
		".aiassist-launcher:focus-visible{outline:2px solid var(--aiassist-accent);outline-offset:3px;border-radius:50%}",
		".aiassist-launcher.aiassist-hidden{display:none}",
		".aiassist-bot{display:flex;filter:drop-shadow(0 4px 8px rgba(40,30,120,.28));transition:transform .15s ease}",
		".aiassist-launcher:hover .aiassist-bot{transform:scale(1.06)}",
		".aiassist-shut{display:none;width:52px;height:52px;border-radius:50%;background:var(--aiassist-accent);color:#fff;align-items:center;justify-content:center;box-shadow:0 6px 16px rgba(60,40,180,.3)}",
		".aiassist-launcher.aiassist-open .aiassist-bot,.aiassist-launcher.aiassist-open .aiassist-label{display:none}",
		".aiassist-launcher.aiassist-open .aiassist-shut{display:flex}",
		".aiassist-label{position:absolute;right:100%;top:50%;margin-right:8px;transform:translateY(-50%);display:flex;align-items:center;gap:6px;white-space:nowrap;" +
			"background:var(--card-bg,#fff);color:var(--text-color,#111);border-radius:999px;padding:6px 8px 6px 12px;font-size:12px;font-weight:500;" +
			"box-shadow:0 2px 8px rgba(20,20,40,.12),0 0 0 1px var(--border-color,#ececf2);opacity:0;pointer-events:none;transition:opacity .15s ease}",
		".aiassist-launcher:hover .aiassist-label,.aiassist-launcher:focus-visible .aiassist-label{opacity:1}",
		".aiassist-kbd{font-size:10.5px;line-height:1;border:1px solid var(--border-color,#d6d6e0);border-bottom-width:2px;border-radius:4px;padding:2px 4px;color:var(--text-muted,#3d4050)}",
		".aiassist-launcher.aiassist-unread::after{content:attr(data-count);position:absolute;top:0;right:0;min-width:20px;height:20px;padding:0 5px;box-sizing:border-box;" +
			"border-radius:10px;background:#e5484d;color:#fff;font-size:11px;font-weight:700;line-height:16px;text-align:center;border:2px solid var(--card-bg,#fff)}",
		/* the speech bubble above the launcher: a once-a-day hello, or an answer that landed while closed */
		".aiassist-bubble{position:fixed;right:var(--aiassist-right,20px);bottom:88px;z-index:1035;width:240px;display:flex;align-items:flex-start;gap:4px;" +
			"background:var(--card-bg,#fff);color:var(--text-color,#111);border-radius:14px 14px 4px 14px;padding:10px 6px 10px 12px;" +
			"box-shadow:0 6px 20px rgba(20,20,40,.14),0 0 0 1px var(--border-color,#ececf2);font-size:12.5px;line-height:1.4}",
		".aiassist-bubble[hidden]{display:none}",
		".aiassist-bubble-go{flex:1;min-width:0;border:none;background:none;padding:0;text-align:left;color:inherit;cursor:pointer;font:inherit}",
		".aiassist-bubble-go b{display:flex;align-items:center;gap:6px;font-size:12px;font-weight:600;margin-bottom:2px}",
		".aiassist-bubble-go b i{width:7px;height:7px;border-radius:50%;background:#e5484d;flex:none}",
		".aiassist-bubble-go span{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;color:var(--text-muted,#5b5f6e)}",
		".aiassist-bubble.aiassist-plain .aiassist-bubble-go span{color:var(--text-color,#111)}",
		".aiassist-bubble-x{width:24px;height:24px;flex:none;border:none;background:none;border-radius:6px;color:var(--text-muted,#5b5f6e);display:flex;align-items:center;justify-content:center;padding:0;cursor:pointer}",
		".aiassist-bubble-x:hover{background:var(--control-bg,#f3f4f6)}",
		/* the window */
		".aiassist-panel{position:fixed;z-index:1035;right:var(--aiassist-right,20px);bottom:88px;width:400px;height:620px;max-height:calc(100vh - 108px);display:flex;flex-direction:column;" +
			"background:var(--card-bg,var(--bg-color,#fff));color:var(--text-color,#111);border:1px solid var(--border-color,#e5e7eb);" +
			"border-radius:16px;box-shadow:0 12px 40px rgba(0,0,0,.18);overflow:hidden;font-size:13px}",
		".aiassist-panel.aiassist-dock-right{top:0;right:0;bottom:0;left:auto;width:400px;height:100vh;max-height:100vh;border-radius:0;border-top:none;border-bottom:none;border-right:none}",
		".aiassist-panel.aiassist-dock-left{top:0;left:0;bottom:0;right:auto;width:400px;height:100vh;max-height:100vh;border-radius:0;border-top:none;border-bottom:none;border-left:none}",
		"body.aiassist-push-right{padding-right:400px}",
		".aiassist-panel button{font-family:inherit}",
		".aiassist-head{display:flex;align-items:center;gap:10px;padding:10px 10px 10px 14px;cursor:grab;user-select:none}",
		".aiassist-head:active{cursor:grabbing}",
		".aiassist-logo{display:flex;flex:none}",
		".aiassist-who{flex:1;min-width:0}",
		".aiassist-name{font-size:14px;font-weight:600;line-height:1.2}",
		".aiassist-status{display:flex;align-items:center;gap:6px;font-size:12px;color:var(--text-muted,#5b5f6e);margin-top:2px;white-space:nowrap;overflow:hidden}",
		".aiassist-status i{width:7px;height:7px;border-radius:50%;background:#1f9d6b;flex:none}",
		".aiassist-status.aiassist-limited i{background:#d98a0b}",
		".aiassist-head .aiassist-ib{width:32px;height:32px;border:none;background:none;border-radius:8px;display:flex;align-items:center;justify-content:center;" +
			"color:var(--text-muted,#6b7280);cursor:pointer;padding:0;flex:none}",
		".aiassist-head .aiassist-ib:hover,.aiassist-head .aiassist-ib[aria-expanded=true]{background:var(--control-bg,#f3f4f6);color:var(--text-color,#111)}",
		".aiassist-menu-wrap{position:relative}",
		".aiassist-menu{position:absolute;right:0;top:36px;z-index:2;min-width:200px;background:var(--card-bg,#fff);border:1px solid var(--border-color,#e5e7eb);" +
			"border-radius:10px;box-shadow:0 8px 24px rgba(0,0,0,.14);padding:4px;cursor:default}",
		".aiassist-menu[hidden]{display:none}",
		".aiassist-menu button,.aiassist-menu a{display:flex;align-items:center;gap:8px;width:100%;border:none;background:none;padding:8px 10px;border-radius:7px;" +
			"font-size:13px;color:var(--text-color,#111);text-decoration:none;cursor:pointer;text-align:left}",
		".aiassist-menu button:hover,.aiassist-menu a:hover{background:var(--control-bg,#f3f4f6);color:var(--text-color,#111);text-decoration:none}",
		".aiassist-modes{padding:0 12px 12px;border-bottom:1px solid var(--border-color,#efeff4)}",
		".aiassist-tabs{display:grid;grid-template-columns:repeat(var(--aiassist-tabs,2),minmax(0,1fr));gap:4px;background:var(--control-bg,#f3f3f7);border-radius:12px;padding:4px}",
		".aiassist-tabs button{border:none;background:none;border-radius:9px;padding:7px 10px;display:flex;align-items:center;gap:9px;text-align:left;cursor:pointer;color:var(--text-muted,#5b5f6e)}",
		".aiassist-tabs button.aiassist-on{background:var(--card-bg,#fff);color:var(--text-color,#111);box-shadow:0 1px 2px rgba(20,20,40,.08),0 0 0 1px var(--border-color,#e6e6ee)}",
		".aiassist-tabs button.aiassist-on svg{color:var(--aiassist-accent)}",
		".aiassist-tabs b{display:block;font-size:13px;font-weight:600;line-height:1.25}",
		".aiassist-tabs small{display:block;font-size:11.5px;line-height:1.25;color:var(--text-muted,#5b5f6e)}",
		// Three tabs, for somebody who may build: each has a third of the row, so
		// its two lines are kept to one line each instead of breaking mid-phrase.
		".aiassist-tabs.aiassist-three button{padding:7px 6px;gap:6px}",
		".aiassist-tabs.aiassist-three button>span{min-width:0}",
		".aiassist-tabs.aiassist-three b,.aiassist-tabs.aiassist-three small{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}",
		".aiassist-tabs.aiassist-three small{font-size:10.5px;letter-spacing:-.1px}",
		".aiassist-tabs button.aiassist-unread b::after{content:'';display:inline-block;width:6px;height:6px;border-radius:50%;background:#e5484d;margin-left:5px;vertical-align:middle}",
		".aiassist-body{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:12px}",
		/* empty conversation */
		".aiassist-welcome{margin:auto 0;display:flex;flex-direction:column;align-items:center;gap:22px;padding:6px 6px 0}",
		".aiassist-hero{display:flex;flex-direction:column;align-items:center;gap:10px;text-align:center}",
		".aiassist-hero h3{margin:0;font-size:18px;font-weight:600;letter-spacing:-.01em;color:var(--text-color,#111)}",
		".aiassist-hero p{margin:0;font-size:13px;line-height:1.45;color:var(--text-muted,#5b5f6e);max-width:290px}",
		".aiassist-suggest{width:100%;border:1px solid var(--border-color,#e6e6ee);border-radius:12px;overflow:hidden}",
		".aiassist-sg{display:flex;align-items:center;gap:10px;width:100%;border:none;background:none;padding:11px 12px;text-align:left;font-size:13.5px;color:var(--text-color,#111);cursor:pointer}",
		".aiassist-sg + .aiassist-sg{border-top:1px solid var(--border-color,#efeff4)}",
		".aiassist-sg:hover{background:var(--aiassist-accent-soft)}",
		".aiassist-sg-icon{display:flex;color:var(--aiassist-accent)}",
		".aiassist-sg-go{display:flex;margin-left:auto;color:var(--text-muted,#9497a5)}",
		/* messages */
		".aiassist-msg{line-height:1.45;word-wrap:break-word;white-space:pre-wrap}",
		".aiassist-msg.u{align-self:flex-end;max-width:82%;padding:9px 12px;background:var(--aiassist-accent);color:#fff;border-radius:14px 14px 4px 14px}",
		".aiassist-msg.b a{color:var(--aiassist-accent-strong);text-decoration:none}",
		".aiassist-msg.b code{background:rgba(127,127,127,.15);padding:1px 4px;border-radius:4px;font-size:12px}",
		".aiassist-row{display:flex;gap:8px;align-items:flex-start}",
		".aiassist-row > .aiassist-orbi{margin-top:1px}",
		".aiassist-col{flex:1;min-width:0;display:flex;flex-direction:column;gap:8px}",
		".aiassist-tablebox{border:1px solid var(--border-color,#e6e6ee);border-radius:10px;padding:2px 10px 4px;overflow-x:auto}",
		".aiassist-table{width:100%;border-collapse:collapse;font-size:12px;white-space:nowrap}",
		".aiassist-table th{font-weight:500;color:var(--text-muted,#6b7280);text-align:left;padding:6px 8px 6px 0}",
		".aiassist-table td{padding:6px 8px 6px 0;border-top:1px solid var(--border-color,#efeff4);max-width:170px;overflow:hidden;text-overflow:ellipsis}",
		".aiassist-table .aiassist-num{text-align:right}",
		".aiassist-more{font-size:11.5px;color:var(--text-muted,#6b7280);padding:5px 0 2px}",
		".aiassist-acts{display:flex;align-items:center;gap:2px}",
		".aiassist-cost{font-size:11px;line-height:1.4;color:var(--text-muted,#6b7280);margin-top:3px}",
		".aiassist-cost a{color:inherit;text-decoration:underline}",
		".aiassist-cost .aiassist-low{color:#b45309}",
		".aiassist-openlist{border:1px solid var(--aiassist-accent-line);background:var(--aiassist-accent-soft);color:var(--aiassist-accent-strong);border-radius:8px;" +
			"padding:6px 10px;font-size:12px;font-weight:600;display:flex;align-items:center;gap:6px;cursor:pointer}",
		".aiassist-staged{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:0 0 8px}",
		".aiassist-staged[hidden]{display:none}",
		".aiassist-staged-file{display:flex;align-items:center;gap:6px;max-width:100%;padding:5px 6px 5px 10px;border-radius:9px;background:var(--control-bg,#f3f4f6);font-size:12px;font-weight:600}",
		".aiassist-staged-file span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:190px}",
		".aiassist-staged-x{border:none;background:none;width:22px;height:22px;border-radius:6px;cursor:pointer;color:var(--text-muted,#6b7280);font-size:15px;line-height:1;padding:0}",
		".aiassist-staged-x:hover{background:var(--border-color,#e6e6ee);color:var(--text-color,#111)}",
		".aiassist-staged-say{flex-basis:100%;font-size:11.5px;color:var(--text-muted,#6b7280)}",
		".aiassist-picks{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 2px}",
		".aiassist-pick{border:1px solid var(--aiassist-accent-line);background:var(--aiassist-accent-soft);color:var(--aiassist-accent-strong);border-radius:999px;" +
			"padding:6px 12px;font-size:12px;font-weight:600;cursor:pointer}",
		".aiassist-pick:hover{filter:brightness(.97)}",
		".aiassist-pick:focus-visible{outline:2px solid var(--aiassist-accent-strong);outline-offset:2px}",
		".aiassist-mini{margin-left:auto;width:28px;height:28px;border:none;background:none;border-radius:7px;color:var(--text-muted,#6b7280);display:flex;align-items:center;justify-content:center;padding:0;cursor:pointer}",
		".aiassist-mini:hover{background:var(--control-bg,#f3f4f6);color:var(--text-color,#111)}",
		".aiassist-nav{display:flex;align-items:center;gap:8px;margin-left:32px;padding:6px 6px 6px 10px;min-height:36px;box-sizing:border-box;background:var(--control-bg,#f6f6f9);border-radius:10px;font-size:12px}",
		".aiassist-nav span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
		".aiassist-nav b{font-weight:600}",
		".aiassist-back{border:none;background:var(--card-bg,#fff);border-radius:6px;padding:4px 8px;font-size:12px;font-weight:500;color:var(--aiassist-accent-strong);" +
			"display:flex;align-items:center;gap:4px;cursor:pointer;box-shadow:0 0 0 1px var(--border-color,#e6e6ee)}",
		".aiassist-file{align-self:flex-end;max-width:82%;display:flex;align-items:center;gap:10px;border:1px solid var(--border-color,#e6e6ee);border-radius:12px;padding:8px 12px 8px 8px}",
		".aiassist-file-icon{width:32px;height:32px;border-radius:8px;background:rgba(229,72,77,.12);color:#c2313a;display:flex;align-items:center;justify-content:center;flex:none}",
		".aiassist-file > span:last-child{min-width:0}",
		".aiassist-file b{display:block;font-size:12.5px;font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
		".aiassist-file small{font-size:11px;color:var(--text-muted,#6b7280)}",
		".aiassist-typing{display:flex;gap:4px;padding:8px 2px}",
		".aiassist-typing span{width:6px;height:6px;border-radius:50%;background:var(--text-muted,#9ca3af);animation:aiassist-b 1.2s infinite}",
		".aiassist-typing span:nth-child(2){animation-delay:.15s}.aiassist-typing span:nth-child(3){animation-delay:.3s}",
		/* a CoWork draft waiting for a decision */
		".aiassist-draft{margin:0 12px 4px;border:1px solid var(--aiassist-accent-line);border-radius:14px;overflow:hidden;box-shadow:0 2px 8px rgba(40,30,120,.06);font-size:12px}",
		".aiassist-draft[hidden]{display:none}",
		".aiassist-draft-head{display:flex;align-items:center;gap:8px;padding:9px 12px;background:var(--aiassist-accent-soft);color:var(--aiassist-accent-strong)}",
		".aiassist-draft-head b{font-size:13px;font-weight:600;color:var(--text-color,#111);white-space:nowrap}",
		".aiassist-dn{flex:1;min-width:0;color:var(--text-muted,#6b7280);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
		".aiassist-badge{font-size:11px;font-weight:600;color:#7a4a00;background:#fff1d1;border-radius:999px;padding:2px 8px;flex:none}",
		".aiassist-steps{display:flex;align-items:center;gap:6px;padding:9px 12px 0;font-size:11px;color:var(--text-muted,#6b7280)}",
		".aiassist-steps i{flex:1;height:2px;border-radius:1px;background:var(--border-color,#e6e6ee)}",
		".aiassist-steps i.aiassist-done{background:#bfe6d5}",
		".aiassist-step-done{display:flex;align-items:center;gap:4px;color:#1a7f58;font-weight:600}",
		".aiassist-step-now{display:flex;align-items:center;gap:5px;color:var(--aiassist-accent-strong);font-weight:600}",
		".aiassist-step-now::before{content:'';width:8px;height:8px;border-radius:50%;background:var(--aiassist-accent);box-shadow:0 0 0 3px var(--aiassist-accent-soft)}",
		".aiassist-step-next{display:flex;align-items:center;gap:5px}",
		".aiassist-step-next::before{content:'';width:7px;height:7px;border-radius:50%;border:1.5px solid currentColor}",
		".aiassist-draft-note{display:flex;gap:6px;align-items:flex-start;margin:9px 12px 0;padding:7px 9px;background:var(--control-bg,#f6f6f9);border-radius:8px;font-size:11.5px;line-height:1.4}",
		".aiassist-draft-note svg{flex:none;margin-top:1px}",
		".aiassist-draft-acts{display:flex;align-items:center;gap:6px;padding:9px 12px 10px}",
		".aiassist-draft-acts button{font-size:12.5px;border-radius:8px;padding:6px 12px;cursor:pointer;border:1px solid var(--border-color,#d1d5db);" +
			"background:var(--card-bg,#fff);color:var(--text-color,#111);font-weight:500}",
		".aiassist-draft-acts .aiassist-review{border:none;background:none;padding:6px 2px;margin-right:auto;color:var(--aiassist-accent-strong);display:flex;align-items:center;gap:4px}",
		".aiassist-draft-acts .primary{background:var(--aiassist-accent);border-color:var(--aiassist-accent);color:#fff;font-weight:600}",
		/* composer */
		".aiassist-foot{padding:8px 12px 10px;position:relative}",
		// The shortcuts list, opened above the box it types into.
		".aiassist-sc{position:absolute;left:12px;right:12px;bottom:calc(100% - 2px);max-height:min(360px,56vh);display:flex;flex-direction:column;" +
			"background:var(--card-bg,#fff);border:1px solid var(--border-color,#e6e6ee);border-radius:14px;box-shadow:0 12px 32px rgba(20,20,40,.2);z-index:6;overflow:hidden}",
		".aiassist-sc[hidden]{display:none}",
		".aiassist-sc-head{display:flex;align-items:center;gap:6px;padding:8px 8px 6px;border-bottom:1px solid var(--border-color,#eee)}",
		".aiassist-sc-head input{flex:1;min-width:0;border:1px solid var(--border-color,#e6e6ee);border-radius:9px;padding:6px 9px;font-size:13px;background:var(--control-bg,#f6f6fa);color:var(--text-color,#111);outline:none}",
		".aiassist-sc-head input:focus{border-color:var(--aiassist-accent)}",
		".aiassist-sc-list{overflow-y:auto;padding:2px 6px 6px;flex:1;min-height:0}",
		".aiassist-sc-title{font-size:10.5px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--text-muted,#6b7280);padding:9px 6px 3px}",
		".aiassist-sc-row{display:flex;align-items:center;gap:4px;border-radius:9px}",
		".aiassist-sc-row.aiassist-on,.aiassist-sc-row:hover{background:var(--control-bg,#f3f3f7)}",
		".aiassist-sc-use{flex:1;min-width:0;text-align:left;border:none;background:none;padding:6px;cursor:pointer;color:var(--text-color,#111);font-size:13px;line-height:1.3;display:flex;flex-direction:column;gap:1px}",
		".aiassist-sc-use b{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:100%}",
		".aiassist-sc-use small{color:var(--text-muted,#6b7280);font-size:11.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:100%}",
		".aiassist-sc-how{flex:none;font-size:10.5px;color:var(--text-muted,#6b7280);padding:0 4px;white-space:nowrap}",
		".aiassist-sc-del{flex:none;border:none;background:none;width:24px;height:24px;border-radius:6px;cursor:pointer;color:var(--text-muted,#6b7280);font-size:15px;line-height:1;padding:0}",
		".aiassist-sc-del:hover{background:var(--border-color,#e6e6ee);color:#b42318}",
		".aiassist-sc-empty{padding:14px 8px;font-size:12.5px;color:var(--text-muted,#6b7280);text-align:center}",
		".aiassist-sc-foot{border-top:1px solid var(--border-color,#eee);padding:7px 8px;display:flex;flex-wrap:wrap;align-items:center;gap:6px;font-size:12px;color:var(--text-muted,#6b7280)}",
		".aiassist-sc-foot input[type=text]{flex:1;min-width:110px;border:1px solid var(--border-color,#e6e6ee);border-radius:8px;padding:5px 8px;font-size:12.5px;background:var(--card-bg,#fff);color:var(--text-color,#111)}",
		".aiassist-sc-foot label{display:flex;align-items:center;gap:4px;margin:0;font-weight:400;cursor:pointer}",
		".aiassist-sc-foot label input{margin:0}",
		".aiassist-sc-save{border:none;border-radius:8px;background:var(--aiassist-accent);color:#fff;font-size:12px;font-weight:600;padding:6px 10px;cursor:pointer}",
		".aiassist-sc-save:disabled{opacity:.6;cursor:default}",
		".aiassist-sc-link{border:none;background:none;color:var(--aiassist-accent-strong);font-size:12px;font-weight:600;cursor:pointer;padding:0;text-align:left}",
		".aiassist-sc-said{flex-basis:100%;color:#b42318}",
		".aiassist-sg-mine .aiassist-sg-icon{color:var(--aiassist-accent-strong)}",
		".aiassist-box{border:1.5px solid var(--border-color,#d9d6ee);border-radius:14px;padding:10px 8px 6px 12px;display:flex;flex-direction:column;gap:4px;background:var(--card-bg,#fff)}",
		".aiassist-box:focus-within{border-color:var(--aiassist-accent)}",
		".aiassist-box textarea{border:none;outline:none;box-shadow:none;resize:none;background:transparent;color:var(--text-color,#111);font-size:13.5px;font-family:inherit;" +
			"padding:0;margin:0;line-height:1.45;min-height:20px;max-height:96px}",
		".aiassist-tools{display:flex;align-items:center;gap:2px}",
		".aiassist-tool{width:32px;height:32px;border:none;background:none;border-radius:8px;color:var(--text-muted,#6b7280);display:flex;align-items:center;justify-content:center;padding:0;cursor:pointer}",
		".aiassist-tool:hover{background:var(--control-bg,#f3f4f6);color:var(--text-color,#111)}",
		".aiassist-tool.aiassist-listening{color:#e24b4a;animation:aiassist-b 1.2s infinite}",
		".aiassist-send{margin-left:auto;border:none;background:var(--aiassist-accent);color:#fff;border-radius:10px;width:32px;height:32px;flex:none;display:flex;align-items:center;justify-content:center;cursor:pointer;padding:0}",
		".aiassist-send:disabled{opacity:.4;cursor:default}",
		".aiassist-hint{display:flex;align-items:center;justify-content:center;gap:6px;margin-top:8px;font-size:11.5px;color:var(--text-muted,#5b5f6e);text-align:center}",
		".aiassist-hint-icon{display:flex;flex:none}",
		"@media (prefers-reduced-motion:reduce){.aiassist-bob,.aiassist-eyes,.aiassist-tip,.aiassist-scan,.aiassist-typing span{animation:none !important}" +
			".aiassist-bot,.aiassist-label{transition:none}}",
		"@media (max-width:640px){" +
			".aiassist-panel,.aiassist-panel.aiassist-dock-right,.aiassist-panel.aiassist-dock-left{inset:0 !important;width:100% !important;height:100% !important;max-height:none;border-radius:0;border:none}" +
			".aiassist-launcher{right:14px;bottom:12px}.aiassist-launcher.aiassist-open{display:none}" +
			".aiassist-bubble{right:14px;bottom:80px}" +
			"body.aiassist-push-right{padding-right:0}}",
		"@media print{.aiassist-launcher,.aiassist-panel,.aiassist-bubble{display:none !important}body.aiassist-push-right{padding-right:0}}",
	].join("\n");
	document.head.appendChild(css);

	function saveState(s) {
		try {
			localStorage.setItem(LS_KEY, JSON.stringify(s));
		} catch (e) {
			// Storage is full or switched off: the panel's state is not remembered.
		}
	}
	function loadState() {
		try {
			return JSON.parse(localStorage.getItem(LS_KEY) || "{}");
		} catch (e) {
			return {};
		}
	}
	function patchState(p) {
		var s = loadState();
		for (var k in p) s[k] = p[k];
		saveState(s);
	}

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
		s = s.replace(/\[([^\]]+)\]\(([^)]+)\)/g, function (m, txt, url) {
			if (/^\/(app|desk)\//.test(url))
				return '<a href="' + url + '" data-aiassist-route="1">' + txt + "</a>";
			if (/^https?:\/\//.test(url))
				return '<a href="' + url + '" target="_blank" rel="noopener">' + txt + "</a>";
			return txt;
		});
		return s;
	}

	function plainText(t) {
		return String(t == null ? "" : t)
			.replace(/^#{1,4}\s*/gm, "")
			.replace(/\*\*(.+?)\*\*/g, "$1")
			.replace(/`([^`]+)`/g, "$1")
			.replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
			.trim();
	}

	function firstName() {
		try {
			var u = (window.frappe && frappe.boot && frappe.boot.user) || {};
			var n = u.first_name || (frappe.session && frappe.session.user_fullname) || "";
			return String(n).trim().split(/\s+/)[0];
		} catch (e) {
			return "";
		}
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
				agentsNotice = m.degraded ? m.reason || "" : "";
				renderChrome();
			},
		});
	}

	/* ── conversations: one per tab, kept for this browser tab ───────────── */
	var chats = {};

	// The draft whose form we have already opened. Creating a draft should put
	// you in front of it, but only once: re-rendering the card, or flipping
	// between the Chat and CoWork tabs, must not drag you back to a form you
	// deliberately navigated away from.
	var openedDraft = null;

	function draftKey(d) {
		return d ? d.doctype + "/" + d.docname : null;
	}

	function openDraftForm(d) {
		if (!d || !window.frappe || !frappe.set_route) return;
		// Already looking at it. Re-routing would reload the form and throw away
		// anything the person had started typing into it.
		var r = frappe.get_route ? frappe.get_route() : null;
		if (r && r[0] === "Form" && r[1] === d.doctype && r[2] === d.docname) return;
		frappe.set_route("Form", d.doctype, d.docname);
	}

	// Whose conversations these are. A browser tab outlives a sign-out, and the
	// next person to sign in on it must not find the last person's questions,
	// answers and figures waiting, or have them sent along with their own.
	function asking() {
		return (window.frappe && frappe.session && frappe.session.user) || "";
	}

	function loadChats() {
		var saved = {};
		try {
			saved = JSON.parse(sessionStorage.getItem(SS_KEY) || "{}") || {};
		} catch (e) {
			// Unreadable or blocked storage: start with empty conversations.
		}
		if (saved.for !== asking()) {
			saved = {};
			try {
				sessionStorage.removeItem(SS_KEY);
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
			// Restored from sessionStorage, so it has been seen before. Without
			// this, every Desk reload would navigate you to an old draft.
			var st = chats[id].state;
			if (st && st.phase === "drafted" && st.draft) openedDraft = draftKey(st.draft);
		});
	}

	function saveChats() {
		var out = { for: asking() };
		TAB_IDS.forEach(function (id) {
			var c = chats[id];
			out[id] = { history: c.history, state: c.state, log: c.log.slice(-MAX_LOG) };
		});
		try {
			sessionStorage.setItem(SS_KEY, JSON.stringify(out));
		} catch (e) {
			// Storage is full or switched off: the conversations stay in memory only.
		}
	}

	function slimResult(res) {
		// Only what the window shows: three columns, five rows, and the full count.
		if (!res || !res.columns || !res.columns.length || !res.rows || !res.rows.length)
			return null;
		var cols = res.columns.slice(0, 3);
		return {
			columns: cols,
			rows: res.rows.slice(0, 5).map(function (r) {
				return cols.map(function (c) {
					return r[c];
				});
			}),
			total: res.total_count || res.rows.length,
		};
	}

	function slimAction(a) {
		// Enough to open the same list or report again from the answer.
		return a
			? {
					type: a.type,
					doctype: a.doctype,
					name: a.name,
					report: a.report,
					filters: a.filters,
			  }
			: null;
	}

	function actionLabel(a) {
		if (a.type === "list") return a.doctype + " list";
		if (a.type === "form") return a.doctype + " " + a.name;
		if (a.type === "new") return "new " + a.doctype;
		return a.report || a.doctype;
	}

	/* ── the window ─────────────────────────────────────────────────────── */
	var panel,
		launcher,
		bubble,
		ta,
		sendBtn,
		attachBtn,
		micBtn,
		fileInp,
		bodies = {};
	var scBtn, scBox;
	// What ai_assist.shortcuts.listing said: theirs, the company's, and the
	// ready-made ones. Asked for once, the first time the window is opened.
	var shortcuts = null,
		shortcutsAsked = false,
		shortcutsProblem = "";
	var activeTab = "chat";
	// A file they attached and have not sent yet, for each tab. Nothing is read
	// until they send: reading is what costs, and they may have something to
	// say about it first.
	var staged = {};
	var unreadCount = 0,
		bubbleTimer = null;

	function buildPanel() {
		panel = document.createElement("div");
		panel.className = "aiassist-panel";
		panel.style.display = "none";
		panel.setAttribute("role", "dialog");
		panel.setAttribute("aria-label", "AI Assist");
		panel.innerHTML =
			'<div class="aiassist-head">' +
			'<span class="aiassist-logo">' +
			orbi(36) +
			"</span>" +
			'<div class="aiassist-who"><div class="aiassist-name">AI Assist</div>' +
			'<div class="aiassist-status"><i></i><span></span></div></div>' +
			'<button type="button" class="aiassist-ib" data-act="new" title="New chat" aria-label="New chat">' +
			ICONS.newchat +
			"</button>" +
			'<div class="aiassist-menu-wrap">' +
			'<button type="button" class="aiassist-ib" data-act="more" title="More" aria-label="More options" aria-haspopup="menu" aria-expanded="false">' +
			ICONS.more +
			"</button>" +
			'<div class="aiassist-menu" role="menu" hidden>' +
			'<button type="button" role="menuitem" data-act="dock"></button>' +
			'<button type="button" role="menuitem" data-act="live" aria-pressed="false"></button>' +
			'<a role="menuitem" data-act="full" href="/assist#chat" target="_blank" rel="noopener">' +
			ICONS.full +
			"Open full page</a>" +
			// Where to go for more, from the place people already are.
			'<a role="menuitem" data-act="guide" href="/app/ai-assist-guide" data-aiassist-route="1">' +
			ICONS.info +
			"What it can do</a>" +
			'<a role="menuitem" data-act="account" href="/app/ai-assist-account" data-aiassist-route="1" hidden>' +
			ICONS.wallet +
			"Account &amp; credits</a>" +
			'<a role="menuitem" data-act="setup" href="/app/ai-assist-setup" data-aiassist-route="1" hidden>' +
			ICONS.shield +
			"Setup &amp; status</a>" +
			"</div></div>" +
			'<button type="button" class="aiassist-ib" data-act="min" title="Minimise (Esc)" aria-label="Minimise">' +
			ICONS.min +
			"</button>" +
			"</div>" +
			'<div class="aiassist-modes"><div class="aiassist-tabs" role="tablist" aria-label="Mode">' +
			TAB_IDS.map(function (id) {
				var t = TABS[id];
				return (
					'<button type="button" role="tab" data-tab="' +
					id +
					'">' +
					ICONS[t.icon] +
					"<span><b>" +
					esc(t.label) +
					"</b><small>" +
					esc(t.sub) +
					"</small></span></button>"
				);
			}).join("") +
			"</div></div>" +
			TAB_IDS.map(function (id) {
				return (
					'<div class="aiassist-body" role="tabpanel" data-tab="' +
					id +
					'" style="display:none"></div>'
				);
			}).join("") +
			'<div class="aiassist-draft" hidden></div>' +
			'<div class="aiassist-foot">' +
			'<div class="aiassist-sc" role="dialog" aria-label="Shortcuts" hidden>' +
			'<div class="aiassist-sc-head"><input type="search" placeholder="Find a shortcut" aria-label="Find a shortcut" autocomplete="off">' +
			'<button type="button" class="aiassist-sc-del" data-act="sc-close" aria-label="Close shortcuts" title="Close (Esc)">&times;</button></div>' +
			'<div class="aiassist-sc-list" role="listbox" aria-label="Shortcuts"></div>' +
			'<div class="aiassist-sc-foot"></div>' +
			"</div>" +
			'<div class="aiassist-staged" hidden></div>' +
			'<div class="aiassist-box">' +
			'<textarea rows="1"></textarea>' +
			'<div class="aiassist-tools">' +
			'<input type="file" class="aiassist-file-input" accept="image/*,application/pdf" hidden>' +
			'<button type="button" class="aiassist-tool" data-act="shortcuts" title="Shortcuts (or type / in an empty box)" aria-label="Shortcuts" aria-haspopup="dialog" aria-expanded="false">' +
			ICONS.bolt +
			"</button>" +
			'<button type="button" class="aiassist-tool" data-act="attach" title="Upload a bill or receipt" aria-label="Upload a bill or receipt">' +
			ICONS.attach +
			"</button>" +
			'<button type="button" class="aiassist-tool" data-act="mic" title="Speak your question" aria-label="Voice input">' +
			ICONS.mic +
			"</button>" +
			'<button type="button" class="aiassist-send" aria-label="Send">' +
			ICONS.send +
			"</button>" +
			"</div></div>" +
			'<div class="aiassist-hint"><span class="aiassist-hint-icon"></span><span class="aiassist-hint-text"></span></div>' +
			"</div>";
		document.body.appendChild(panel);

		ta = panel.querySelector("textarea");
		sendBtn = panel.querySelector(".aiassist-send");
		attachBtn = panel.querySelector('[data-act="attach"]');
		micBtn = panel.querySelector('[data-act="mic"]');
		scBtn = panel.querySelector('[data-act="shortcuts"]');
		scBox = panel.querySelector(".aiassist-sc");
		fileInp = panel.querySelector(".aiassist-file-input");
		TAB_IDS.forEach(function (id) {
			bodies[id] = panel.querySelector('.aiassist-body[data-tab="' + id + '"]');
		});

		panel.querySelectorAll(".aiassist-tabs button").forEach(function (b) {
			b.addEventListener("click", function () {
				setTab(b.getAttribute("data-tab"));
			});
		});
		panel.querySelector('[data-act="new"]').addEventListener("click", newChat);
		panel.querySelector('[data-act="more"]').addEventListener("click", function () {
			toggleMenu();
		});
		panel.querySelector('[data-act="dock"]').addEventListener("click", function () {
			toggleMenu(false);
			applyDock(panel.classList.contains("aiassist-dock-right") ? null : "right");
			patchState({ dock: currentDock(), left: null, top: null });
		});
		panel.querySelector('[data-act="live"]').addEventListener("click", function () {
			toggleMenu(false);
			patchState({ live: !liveOn() });
			if (!liveOn() && liveKit()) liveKit().stop();
			renderChrome();
		});
		panel.querySelector('[data-act="full"]').addEventListener("click", function () {
			toggleMenu(false);
		});
		panel.querySelector('[data-act="min"]').addEventListener("click", function () {
			togglePanel(false);
		});
		sendBtn.addEventListener("click", send);
		attachBtn.addEventListener("click", function () {
			fileInp.click();
		});
		fileInp.addEventListener("change", uploadFile);
		micBtn.addEventListener("click", toggleVoice);
		ta.addEventListener("keydown", function (e) {
			// Enter that finishes a word in an input method (Hindi, Gujarati and
			// others are typed this way) is not the person sending.
			if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229) {
				e.preventDefault();
				send();
				return;
			}
			// "/" in an empty box asks for the shortcuts, as it does in most
			// places people type. Anywhere else it is only a slash.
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
		ta.addEventListener("input", autosize);
		scBtn.addEventListener("click", function () {
			toggleShortcuts();
		});
		bindShortcuts();
		panel.addEventListener("keydown", function (e) {
			if (e.key !== "Escape") return;
			e.stopPropagation();
			if (shortcutsOpen()) {
				toggleShortcuts(false);
				ta.focus();
			} else if (menuOpen()) {
				toggleMenu(false);
				panel.querySelector('[data-act="more"]').focus();
			} else togglePanel(false);
		});
		panel.addEventListener("click", function (e) {
			var a = e.target.closest && e.target.closest("a[data-aiassist-route]");
			if (a) {
				e.preventDefault();
				toggleMenu(false);
				routeTo(a.getAttribute("href"));
				return;
			}
			var sg = e.target.closest && e.target.closest(".aiassist-sg");
			if (!sg) return;
			// One of their own, shown beside the ready-made ones.
			var mine = sg.getAttribute("data-shortcut");
			if (mine) {
				var found = savedShortcuts().filter(function (row) {
					return row.name === mine;
				})[0];
				if (found) useShortcut(found);
				return;
			}
			sendText(activeTab, sg.getAttribute("data-text"));
		});
		document.addEventListener("pointerdown", function (e) {
			if (menuOpen() && !e.target.closest(".aiassist-menu-wrap")) toggleMenu(false);
			if (
				shortcutsOpen() &&
				!e.target.closest(".aiassist-sc") &&
				!e.target.closest('[data-act="shortcuts"]')
			)
				toggleShortcuts(false);
		});
		setupDrag();
	}

	function menuOpen() {
		return !panel.querySelector(".aiassist-menu").hidden;
	}

	function toggleMenu(show) {
		var menu = panel.querySelector(".aiassist-menu");
		var open = show !== undefined ? show : menu.hidden;
		menu.hidden = !open;
		panel
			.querySelector('[data-act="more"]')
			.setAttribute("aria-expanded", open ? "true" : "false");
	}

	function autosize() {
		ta.style.height = "auto";
		ta.style.height = Math.min(ta.scrollHeight, 96) + "px";
	}

	function setHint(text, icon) {
		var h = HINT_ICONS[icon] || HINT_ICONS.info;
		var i = panel.querySelector(".aiassist-hint-icon");
		i.innerHTML = h[0];
		i.style.color = h[1];
		panel.querySelector(".aiassist-hint-text").textContent = text;
	}

	/* ── rendering ──────────────────────────────────────────────────────── */
	function scrollDown(tab) {
		bodies[tab].scrollTop = bodies[tab].scrollHeight;
	}

	function append(tab, el) {
		bodies[tab].appendChild(el);
		scrollDown(tab);
		return el;
	}

	function div(cls, html) {
		var el = document.createElement("div");
		el.className = cls;
		el.innerHTML = html;
		return el;
	}

	function button(cls, html, label, onClick) {
		var b = document.createElement("button");
		b.type = "button";
		b.className = cls;
		b.innerHTML = html;
		if (label) {
			b.setAttribute("aria-label", label);
			b.title = label;
		}
		b.addEventListener("click", onClick);
		return b;
	}

	function tableHtml(res) {
		var html =
			'<table class="aiassist-table"><tr>' +
			res.columns
				.map(function (c) {
					return "<th>" + esc(c) + "</th>";
				})
				.join("") +
			"</tr>";
		res.rows.forEach(function (row) {
			html +=
				"<tr>" +
				row
					.map(function (v) {
						var num = /^[-₹$€£\d.,%\s]+$/.test(String(v)) && /\d/.test(String(v));
						return (
							'<td class="' +
							(num ? "aiassist-num" : "") +
							'" title="' +
							esc(v) +
							'">' +
							esc(v) +
							"</td>"
						);
					})
					.join("") +
				"</tr>";
		});
		html += "</table>";
		var more = res.total - res.rows.length;
		if (more > 0)
			html += '<div class="aiassist-more">+ ' + more + " more in the full list</div>";
		return html;
	}

	function welcomeHtml(tab) {
		var t = TABS[tab];
		var name = firstName();
		return (
			'<div class="aiassist-welcome">' +
			'<div class="aiassist-hero">' +
			orbi(76, true) +
			"<h3>Hi" +
			(name ? " " + esc(name) : "") +
			", " +
			esc(t.ask) +
			"</h3>" +
			"<p>" +
			esc(t.greeting) +
			"</p></div>" +
			'<div class="aiassist-suggest">' +
			welcomeShortcuts(tab) +
			t.suggestions
				.map(function (s) {
					return (
						'<button type="button" class="aiassist-sg" data-text="' +
						esc(s.text) +
						'">' +
						'<span class="aiassist-sg-icon">' +
						ICONS[s.icon] +
						"</span>" +
						esc(s.text) +
						'<span class="aiassist-sg-go">' +
						ICONS.go +
						"</span></button>"
					);
				})
				.join("") +
			"</div></div>"
		);
	}

	function copyAnswer(btn, e) {
		var text = plainText(e.text);
		if (e.result) {
			text +=
				"\n\n" +
				[e.result.columns]
					.concat(e.result.rows)
					.map(function (r) {
						return r.join("\t");
					})
					.join("\n");
		}
		if (!(navigator.clipboard && navigator.clipboard.writeText)) return;
		navigator.clipboard.writeText(text).then(
			function () {
				btn.innerHTML = ICONS.check;
				setTimeout(function () {
					btn.innerHTML = ICONS.copy;
				}, 1200);
			},
			function () {}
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
				'<a class="aiassist-low" href="/app/ai-assist-account" data-aiassist-route="1">running low, top up</a>'
			);
		return parts.length ? '<div class="aiassist-cost">' + parts.join(" · ") + "</div>" : "";
	}

	function botRow(tab, e) {
		var row = div("aiassist-row", orbi(24));
		var col = div("aiassist-col", '<div class="aiassist-msg b">' + md(e.text) + "</div>");
		if (e.result) col.appendChild(div("aiassist-tablebox", tableHtml(e.result)));
		// What can be done with a document that was just read: pressed, not typed.
		if (e.pick && e.pick.upload && (e.pick.choices || []).length) {
			var picks = div("aiassist-picks", "");
			e.pick.choices.forEach(function (choice) {
				picks.appendChild(
					button("aiassist-pick", esc(choice.label), "", function () {
						pickUpload(tab, e.pick.upload, choice);
					})
				);
			});
			col.appendChild(picks);
		}
		if (!e.err) {
			var acts = div("aiassist-acts", "");
			// The answer already opened its list; this brings it back after the
			// person has wandered off, and only when the preview is cut short.
			if (e.open && e.result && e.result.total > e.result.rows.length) {
				acts.appendChild(
					button(
						"aiassist-openlist",
						"Open full list" + ICONS.external,
						"",
						function () {
							runActions(tab, [e.open]);
						}
					)
				);
			}
			var copy = button("aiassist-mini", ICONS.copy, "Copy answer", function () {
				copyAnswer(copy, e);
			});
			acts.appendChild(copy);
			col.appendChild(acts);
		}
		if (e.cost) col.insertAdjacentHTML("beforeend", costHtml(e.cost));
		row.appendChild(col);
		return row;
	}

	function renderEntry(tab, e, live) {
		if (e.t === "u") return append(tab, div("aiassist-msg u", esc(e.text)));
		if (e.t === "file") {
			return append(
				tab,
				div(
					"aiassist-file",
					'<span class="aiassist-file-icon">' +
						ICONS.file +
						"</span>" +
						"<span><b>" +
						esc(e.name) +
						"</b><small>" +
						(e.pdf ? "PDF" : "Image") +
						"</small></span>"
				)
			);
		}
		if (e.t === "nav") {
			var nav = div(
				"aiassist-nav",
				ICONS.nav +
					"<span>" +
					(e.typed ? "Typed on screen: " : "Opened ") +
					"<b>" +
					esc(e.label) +
					"</b></span>"
			);
			// Back only on the page the agent just opened: after a reload, or once the
			// talk moves on, the browser's history no longer lines up with it.
			if (live && !e.typed) {
				dropBack(tab);
				var back = button("aiassist-back", ICONS.back + "Back", "", function () {
					back.remove();
					history.back();
				});
				nav.appendChild(back);
			}
			return append(tab, nav);
		}
		return append(tab, botRow(tab, e));
	}

	function dropBack(tab) {
		bodies[tab].querySelectorAll(".aiassist-back").forEach(function (b) {
			b.remove();
		});
	}

	function typingRow() {
		return div(
			"aiassist-row",
			orbi(24) + '<div class="aiassist-typing"><span></span><span></span><span></span></div>'
		);
	}

	function renderTab(tab) {
		var body = bodies[tab];
		var c = chats[tab];
		body.innerHTML = c.log.length ? "" : welcomeHtml(tab);
		c.log.forEach(function (e) {
			renderEntry(tab, e, false);
		});
		if (c.busy) c.typing = append(tab, typingRow());
	}

	function addEntry(tab, entry) {
		var c = chats[tab];
		if (!c.log.length) {
			var welcome = bodies[tab].querySelector(".aiassist-welcome");
			if (welcome) welcome.remove();
		}
		c.log.push(entry);
		if (c.log.length > MAX_LOG) c.log.splice(0, c.log.length - MAX_LOG);
		renderEntry(tab, entry, true);
		saveChats();
	}

	function renderDraftCard() {
		var card = panel.querySelector(".aiassist-draft");
		var st = chats[activeTab].state;
		var d = st && st.phase === "drafted" && st.draft;
		if (!d) {
			card.hidden = true;
			card.innerHTML = "";
			return;
		}
		// What may be done with it next is the server's to say: "yes" for a
		// draft that can be submitted from here, "approval" for one that goes
		// through a workflow, "no" for a record that is simply saved.
		var how = d.submit || "yes";
		var steps =
			how === "no"
				? ""
				: '<div class="aiassist-steps"><span class="aiassist-step-done">' +
				  ICONS.tick +
				  "Drafted</span>" +
				  '<i class="aiassist-done"></i><span class="aiassist-step-now">You review</span><i></i>' +
				  '<span class="aiassist-step-next">' +
				  (how === "approval" ? "Approval" : "Submitted") +
				  "</span></div>";
		var note =
			how === "no"
				? "It is saved. Open it to check what was filled in."
				: how === "approval"
				? "This goes through an approval workflow. Open it and use its action button."
				: "Submitting makes it final. You can still cancel it later from the form.";
		card.hidden = false;
		card.innerHTML =
			'<div class="aiassist-draft-head">' +
			ICONS.doc +
			"<b>" +
			esc(d.doctype) +
			"</b>" +
			'<span class="aiassist-dn">' +
			esc(d.docname) +
			"</span>" +
			'<span class="aiassist-badge">' +
			(how === "no" ? "Saved" : "Draft") +
			"</span></div>" +
			steps +
			'<div class="aiassist-draft-note">' +
			ICONS.info +
			"<span>" +
			note +
			"</span></div>" +
			'<div class="aiassist-draft-acts">' +
			'<button type="button" class="aiassist-review" data-act="review">Review in form' +
			ICONS.external +
			"</button>" +
			'<button type="button" data-act="discard">' +
			(how === "no" ? "Delete" : "Discard") +
			"</button>" +
			(how === "yes"
				? '<button type="button" class="primary" data-act="submit">Submit</button>'
				: "") +
			"</div>";
		card.querySelector('[data-act="review"]').addEventListener("click", function () {
			openDraftForm(d);
		});
		card.querySelectorAll('[data-act="discard"],[data-act="submit"]').forEach(function (b) {
			b.addEventListener("click", function () {
				sendText(activeTab, b.getAttribute("data-act"));
			});
		});

		// A draft we have not shown yet: take them to it. The card stays on
		// screen through the route change, so Submit and Discard are still
		// under their hand while they read the form.
		if (openedDraft !== draftKey(d)) {
			openedDraft = draftKey(d);
			openDraftForm(d);
		}
	}

	function renderChrome() {
		if (!panel) return;
		var tab = TABS[activeTab];
		panel.querySelectorAll(".aiassist-tabs button").forEach(function (b) {
			var on = b.getAttribute("data-tab") === activeTab;
			b.classList.toggle("aiassist-on", on);
			b.setAttribute("aria-selected", on ? "true" : "false");
		});
		TAB_IDS.forEach(function (id) {
			bodies[id].style.display = id === activeTab ? "flex" : "none";
		});
		var said = staged[activeTab] ? "Say what to do with it, then send…" : tab.placeholder;
		ta.placeholder = said;
		ta.setAttribute("aria-label", said.replace(/…$/, ""));
		renderStaged();
		attachBtn.style.display = tab.upload ? "" : "none";
		scBtn.style.display = shortcutsFor(activeTab) ? "" : "none";
		if (shortcutsOpen()) {
			if (shortcutsFor(activeTab)) renderShortcuts();
			else toggleShortcuts(false);
		}
		sendBtn.disabled = chats[activeTab].busy;
		var typing = tab.liveHint && liveOn() && liveKit();
		setHint(
			agentsNotice || (typing ? tab.liveHint : tab.hint),
			agentsNotice ? "info" : tab.hintIcon
		);
		var status = panel.querySelector(".aiassist-status");
		status.classList.toggle("aiassist-limited", !!agentsNotice);
		status.querySelector("span").textContent = agentsNotice
			? "Limited right now"
			: "Live on your company data";
		panel.querySelector('[data-act="full"]').href = "/assist#" + activeTab;
		var docked = panel.classList.contains("aiassist-dock-right");
		panel.querySelector('[data-act="dock"]').innerHTML = docked
			? ICONS.undock + "Back to a small window"
			: ICONS.dock + "Dock to side";
		var liveBtn = panel.querySelector('[data-act="live"]');
		liveBtn.hidden = !liveKit();
		liveBtn.setAttribute("aria-pressed", liveOn() ? "true" : "false");
		liveBtn.innerHTML =
			ICONS.nav + (liveOn() ? "Type on my screen: on" : "Type on my screen: off");
		renderDraftCard();
	}

	// Builder changes how the ERP itself works, and only somebody who runs the
	// site may do that. Offered to everybody, a clerk could spend turns, and
	// credits, describing a change that would then be refused.
	function mayBuild() {
		return !!((window.frappe && frappe.boot && frappe.boot.ai_assist_guide) || {}).can_build;
	}

	function offered(tab) {
		return !!TABS[tab] && (tab !== "builder" || mayBuild());
	}

	function showOfferedTabs() {
		// The account and the setup page are for whoever runs the site.
		var runs = !!((window.frappe && frappe.boot && frappe.boot.ai_assist_guide) || {}).admin;
		["account", "setup"].forEach(function (act) {
			panel.querySelector('.aiassist-menu [data-act="' + act + '"]').hidden = !runs;
		});
		var shown = 0;
		panel.querySelectorAll(".aiassist-tabs button").forEach(function (b) {
			var ok = offered(b.getAttribute("data-tab"));
			b.hidden = !ok;
			if (ok) shown += 1;
		});
		// As many columns as there are tabs, so two are not squeezed for three.
		var strip = panel.querySelector(".aiassist-tabs");
		strip.style.setProperty("--aiassist-tabs", String(shown || 1));
		strip.classList.toggle("aiassist-three", shown >= 3);
	}

	function setTab(tab) {
		if (!offered(tab)) return;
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
		c.history = [];
		c.state = null;
		c.log = [];
		// A bill read in the conversation that has just ended belongs to it.
		// Kept, it would be attached to whatever this one drafts next.
		c.upload = null;
		saveChats();
		renderTab(activeTab);
		renderChrome();
		ta.focus();
	}

	/* ── typing on the screen ───────────────────────────────────────────── */
	function liveKit() {
		return window.__ai_assist_live || null;
	}

	// On unless the person turned it off: a form filled in front of you is the
	// quicker way to the same draft, and nothing about it is saved.
	function liveOn() {
		return loadState().live !== false;
	}

	// What is on screen, for an agent that may type there. Null says "no screen".
	function screenFor(tab) {
		if (!TABS[tab].liveHint || !liveOn() || !liveKit()) return null;
		return liveKit().capture();
	}

	// A bill typed onto a new form has no document to be attached to until the
	// person saves it. This waits for that save, of that form and no other, and
	// then asks for the file to be attached. The server decides whether it is.
	var billsWaiting = {};
	var savesWatched = {};

	function attachOnSave(doctype, local, upload) {
		billsWaiting[local] = upload;
		if (savesWatched[doctype]) return;
		savesWatched[doctype] = true;
		frappe.ui.form.on(doctype, {
			after_save: function (frm) {
				var named = frappe.model.new_names || {};
				Object.keys(billsWaiting).forEach(function (was) {
					if (named[was] !== frm.doc.name) return;
					var held = billsWaiting[was];
					delete billsWaiting[was];
					frappe.call({
						method: "ai_assist.api.attach_upload",
						args: { upload: held, doctype: frm.doctype, name: frm.doc.name },
						callback: function (r) {
							var attached = (r.message || {}).attached;
							if (!attached) return;
							frappe.show_alert(
								{
									message: __("The bill you uploaded is attached: {0}", [
										frappe.utils.escape_html(attached),
									]),
									indicator: "green",
								},
								7
							);
							if (frm.sidebar && frm.sidebar.reload_docinfo)
								frm.sidebar.reload_docinfo();
						},
					});
				});
			},
		});
	}

	function typeOnScreen(tab, plan, upload) {
		var steps = (plan && plan.steps) || [];
		if (!steps.length || !liveKit()) return;
		var first = steps[0];
		addEntry(tab, {
			t: "nav",
			typed: true,
			label: first.op === "new" ? "New " + first.doctype : (first.on || {}).doctype || "",
		});
		var typed = liveKit().play(plan);
		if (!upload || first.op !== "new" || !typed || !typed.then) return;
		// From here the file belongs to the form being typed, and is attached
		// when that form is saved. It is not also waiting for the next draft.
		if (chats[tab].upload === upload) chats[tab].upload = null;
		typed.then(function (out) {
			var frm = window.cur_frm;
			if (!out || out.problem || !frm || frm.doctype !== first.doctype || !frm.is_new())
				return;
			attachOnSave(frm.doctype, frm.doc.name, upload);
		});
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
				} else if (a.type === "form" && a.doctype && a.name) {
					frappe.set_route("Form", a.doctype, a.name);
				} else if (a.type === "new" && a.doctype) {
					frappe.new_doc(a.doctype);
				} else if (
					(a.type === "query-report" || a.type === "report") &&
					(a.report || a.doctype)
				) {
					frappe.route_options = a.filters || {};
					frappe.set_route("query-report", a.report || a.doctype);
				} else {
					return;
				}
				addEntry(tab, { t: "nav", label: actionLabel(a) });
			} catch (e) {
				/* navigation is best-effort */
			}
		});
	}

	function markUnread(tab, text) {
		if (!isOpen()) {
			unreadCount += 1;
			launcher.setAttribute("data-count", unreadCount);
			launcher.classList.add("aiassist-unread");
			showBubble(tab, "Your answer is ready", plainText(text).split("\n")[0].slice(0, 160));
		} else if (tab !== activeTab) {
			var b = panel.querySelector('.aiassist-tabs button[data-tab="' + tab + '"]');
			if (b) b.classList.add("aiassist-unread");
		}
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
		return ((shortcuts || {}).saved || []).filter(function (row) {
			return !usedIn || row.used_in === usedIn;
		});
	}

	function loadShortcuts(again) {
		if (shortcutsAsked && !again) return;
		shortcutsAsked = true;
		frappe.call({
			method: "ai_assist.shortcuts.listing",
			callback: function (r) {
				shortcuts = r.message || {};
				shortcutsProblem = "";
				shortcutsChanged();
			},
			error: function () {
				shortcutsProblem = "Shortcuts could not be loaded just now.";
				// Asked again the next time the list is opened.
				shortcutsAsked = false;
				if (shortcutsOpen()) renderShortcuts();
			},
		});
	}

	// Their own shortcuts are also offered on an empty tab and beside a waiting
	// file, so both are drawn again when the list changes.
	function shortcutsChanged() {
		TAB_IDS.forEach(function (id) {
			if (!chats[id].log.length && !chats[id].busy) renderTab(id);
		});
		renderStaged();
		if (shortcutsOpen()) {
			renderShortcuts();
			// The button that was pressed has just been drawn over. Left
			// nowhere, the keyboard would stop working on the list.
			scBox.querySelector(".aiassist-sc-head input").focus();
		}
	}

	// Up to three of their own, above the ready-made suggestions.
	function welcomeShortcuts(tab) {
		return savedShortcuts(USED_IN[tab])
			.slice(0, 3)
			.map(function (row) {
				return (
					'<button type="button" class="aiassist-sg aiassist-sg-mine" data-shortcut="' +
					esc(row.name) +
					'" title="' +
					esc(row.prompt) +
					'"><span class="aiassist-sg-icon">' +
					ICONS.bolt +
					"</span>" +
					esc(row.label) +
					'<span class="aiassist-sg-go">' +
					ICONS.go +
					"</span></button>"
				);
			})
			.join("");
	}

	function toggleShortcuts(show) {
		if (!scBox) return;
		var open = show !== undefined ? show : scBox.hidden;
		if (open && !shortcutsFor(activeTab)) open = false;
		scBox.hidden = !open;
		scBtn.setAttribute("aria-expanded", open ? "true" : "false");
		if (!open) return;
		toggleMenu(false);
		loadShortcuts();
		var find = scBox.querySelector(".aiassist-sc-head input");
		find.value = "";
		scSaving = false;
		renderShortcuts();
		find.focus();
	}

	// One blank to fill in: [customer], [amount].
	var BLANK = /\[[^\[\]\n]{1,40}\]/g;

	// Put a request in the box for them to finish, with its first blank selected.
	function typeIntoBox(text) {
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
		toggleShortcuts(false);
		var st = staged[activeTab];
		// Something to fill in, or a file waiting to be said something about:
		// it goes in the box. With neither, picking it is asking it.
		if (row.blanks || st || /[\s:]$/.test(row.prompt)) {
			if (st) {
				st.prompt = null;
				st.typed = row.prompt;
			}
			return typeIntoBox(row.prompt);
		}
		if (chats[activeTab].busy) return typeIntoBox(row.prompt);
		ta.value = "";
		autosize();
		sendText(activeTab, row.prompt);
	}

	// A ready-made answer: run as it is, for the flat price of one.
	function runQuick(tab, q) {
		var c = chats[tab];
		if (c.busy) return;
		toggleShortcuts(false);
		dropBack(tab);
		addEntry(tab, { t: "u", text: q.label });
		startBusy(tab);
		frappe.call({
			method: "ai_assist.api.quick_query",
			args: { query_id: q.id },
			callback: function (r) {
				var m = r.message || {};
				endBusy(tab);
				if (!m.success) {
					addEntry(tab, {
						t: "b",
						text: m.error || "Couldn't run that just now.",
						err: true,
					});
					return;
				}
				var res = m.result || {};
				var lines = ["**" + (res.title || q.label) + "**"];
				if (res.summary) lines.push(String(res.summary));
				(res.kpis || []).forEach(function (k) {
					if (k && k.label)
						lines.push(k.label + ": " + (k.value == null ? "" : k.value));
				});
				var table = slimResult(res);
				if (!table && lines.length === 1) lines.push("Nothing to show for that.");
				if (typeof res.link === "string" && /^\/(app|desk)\//.test(res.link))
					lines.push("[Open in ERPNext](" + res.link.replace(/[()\s]/g, "") + ")");
				addEntry(tab, {
					t: "b",
					text: lines.join("\n"),
					result: table,
					cost: costOf(m),
				});
				saveChats();
				markUnread(tab, q.label);
			},
			error: function () {
				endBusy(tab);
				addEntry(tab, { t: "b", text: "Something went wrong. Try again.", err: true });
			},
			always: function () {
				if (chats[tab].busy) endBusy(tab);
			},
		});
	}

	// Everything the list can show on this tab, as sections of rows.
	function shortcutSections() {
		var tab = activeTab,
			data = shortcuts || {},
			out = [];
		var withFile = !!staged[tab];
		if (withFile) {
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
			(data.departments || []).forEach(function (d) {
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
			(data.tasks || []).forEach(function (t) {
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

	function shortcutRow(item, canShare) {
		var row = item.row;
		var label = row ? row.label : item.label;
		var prompt = row ? row.prompt : item.prompt || "";
		var how =
			item.kind === "quick"
				? "runs now"
				: row && !row.blanks && !staged[activeTab] && !/[\s:]$/.test(row.prompt)
				? "asks now"
				: "you finish it";
		var line = div("aiassist-sc-row", "");
		line.setAttribute("role", "option");
		var use = button(
			"aiassist-sc-use",
			"<b>" +
				esc(label) +
				"</b>" +
				(prompt && prompt !== label ? "<small>" + esc(prompt) + "</small>" : ""),
			"",
			function () {
				pickShortcut(item);
			}
		);
		use.title = prompt || label;
		line.appendChild(use);
		line.appendChild(div("aiassist-sc-how", how));
		if (row && (row.mine || (row.shared && canShare))) {
			line.appendChild(
				button("aiassist-sc-del", "&times;", "Remove this shortcut", function () {
					removeShortcut(row);
				})
			);
		}
		line._item = item;
		return line;
	}

	function pickShortcut(item) {
		if (item.kind === "saved") return useShortcut(item.row);
		if (item.kind === "quick") return runQuick(activeTab, item.q);
		toggleShortcuts(false);
		var st = staged[activeTab];
		if (st) {
			st.prompt = item.upload || null;
			st.typed = item.prompt;
		}
		typeIntoBox(item.prompt);
	}

	var scSaving = false;

	function renderShortcuts() {
		var list = scBox.querySelector(".aiassist-sc-list");
		var find = scBox.querySelector(".aiassist-sc-head input");
		var want = find.value.trim().toLowerCase();
		var canShare = !!(shortcuts || {}).can_share;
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
			list.appendChild(div("aiassist-sc-title", esc(section.title)));
			rows.forEach(function (item) {
				list.appendChild(shortcutRow(item, canShare));
				shown += 1;
			});
		});
		if (!shown) {
			list.appendChild(
				div(
					"aiassist-sc-empty",
					esc(
						shortcutsProblem ||
							(!shortcuts
								? "Loading…"
								: want
								? "Nothing matches that."
								: "No shortcuts yet. Type a request in the box, then save it here.")
					)
				)
			);
		} else if ((shortcuts || {}).catalog_error && activeTab === "chat" && !want) {
			list.appendChild(div("aiassist-sc-empty", esc(shortcuts.catalog_error)));
		}
		var first = list.querySelector(".aiassist-sc-row");
		if (first) first.classList.add("aiassist-on");
		// While a name is being typed for a new one, the form is left alone:
		// drawn again it would lose the name and take the cursor from the search.
		if (!scSaving) renderShortcutFoot();
	}

	// Where what is in the box is saved as a shortcut of their own.
	function renderShortcutFoot() {
		var foot = scBox.querySelector(".aiassist-sc-foot");
		var typed = ta.value.trim();
		var limits = (shortcuts || {}).limits || {};
		foot.innerHTML = "";
		if (!typed) {
			foot.appendChild(
				div("", "To keep one of your own, type it in the box and open this again.")
			);
			return;
		}
		if (!scSaving) {
			foot.appendChild(
				button(
					"aiassist-sc-link",
					ICONS.bolt + " Save what is in the box as a shortcut",
					"",
					function () {
						scSaving = true;
						renderShortcutFoot();
					}
				)
			);
			return;
		}
		var name = document.createElement("input");
		name.type = "text";
		name.maxLength = limits.label || 40;
		name.placeholder = "Name it";
		name.setAttribute("aria-label", "Name of the shortcut");
		name.value = typed.replace(/\s+/g, " ").slice(0, limits.label || 40);
		foot.appendChild(name);
		var everyone = null;
		if ((shortcuts || {}).can_share) {
			var lab = document.createElement("label");
			everyone = document.createElement("input");
			everyone.type = "checkbox";
			lab.appendChild(everyone);
			lab.appendChild(document.createTextNode("For everyone"));
			lab.title = "Show it to everybody who uses AI Assist on this site";
			foot.appendChild(lab);
		}
		var said = div("aiassist-sc-said", "");
		var save = button("aiassist-sc-save", "Save", "", function () {
			save.disabled = true;
			said.textContent = "";
			frappe.call({
				method: "ai_assist.shortcuts.save",
				type: "POST",
				args: {
					label: name.value,
					prompt: typed,
					used_in: staged[activeTab] ? "With a file" : USED_IN[activeTab],
					shared: everyone && everyone.checked ? 1 : 0,
				},
				callback: function (r) {
					var m = r.message || {};
					if (!m.saved) return;
					shortcuts = shortcuts || {};
					shortcuts.saved = m.saved;
					scSaving = false;
					shortcutsChanged();
					if (window.frappe && frappe.show_alert)
						frappe.show_alert({ message: "Shortcut saved.", indicator: "green" }, 3);
				},
				error: function () {
					said.textContent = "That could not be saved. Check the message above.";
				},
				always: function () {
					save.disabled = false;
				},
			});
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

	function removeShortcut(row) {
		frappe.call({
			method: "ai_assist.shortcuts.remove",
			type: "POST",
			args: { name: row.name },
			callback: function (r) {
				var m = r.message || {};
				if (!m.saved) return;
				shortcuts = shortcuts || {};
				shortcuts.saved = m.saved;
				shortcutsChanged();
			},
		});
	}

	// The list is used from the keyboard: type to narrow it, arrows to move,
	// Enter to pick.
	function bindShortcuts() {
		var find = scBox.querySelector(".aiassist-sc-head input");
		var list = scBox.querySelector(".aiassist-sc-list");
		scBox.querySelector('[data-act="sc-close"]').addEventListener("click", function () {
			toggleShortcuts(false);
			ta.focus();
		});
		find.addEventListener("input", renderShortcuts);
		find.addEventListener("keydown", function (e) {
			var rows = Array.prototype.slice.call(list.querySelectorAll(".aiassist-sc-row"));
			var at = rows.indexOf(list.querySelector(".aiassist-sc-row.aiassist-on"));
			if (e.key === "ArrowDown" || e.key === "ArrowUp") {
				e.preventDefault();
				if (!rows.length) return;
				var to = (at + (e.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length;
				if (rows[at]) rows[at].classList.remove("aiassist-on");
				rows[to].classList.add("aiassist-on");
				if (rows[to].scrollIntoView) rows[to].scrollIntoView({ block: "nearest" });
			} else if (e.key === "Enter" && !e.isComposing) {
				e.preventDefault();
				if (rows[at]) pickShortcut(rows[at]._item);
			}
		});
	}

	function send() {
		var txt = ta.value.trim();
		if (chats[activeTab].busy) return;
		// A file is waiting: it goes now, with what they typed about it. Sent
		// with nothing typed, it is read and they are offered what can be done.
		if (staged[activeTab]) {
			ta.value = "";
			autosize();
			return sendUpload(activeTab, txt);
		}
		if (!txt) return;
		ta.value = "";
		autosize();
		sendText(activeTab, txt);
	}

	function startBusy(tab) {
		var c = chats[tab];
		c.busy = true;
		c.typing = append(tab, typingRow());
		if (tab === activeTab) sendBtn.disabled = true;
		syncWorking();
	}

	function endBusy(tab) {
		var c = chats[tab];
		c.busy = false;
		if (c.typing) {
			c.typing.remove();
			c.typing = null;
		}
		if (tab === activeTab) sendBtn.disabled = false;
		syncWorking();
	}

	// `quiet` is for a request made by pressing a choice: what they pressed is
	// already shown as what they said, so the request itself is not shown again.
	function sendText(tab, txt, quiet) {
		var c = chats[tab];
		if (c.busy) return;
		// A new instruction while it is still typing is an interruption: stop,
		// then say what the form looks like now, so the correction lands on it.
		if (liveKit() && liveKit().busy()) liveKit().stop();
		var args = { message: txt, history: c.history, agent: TABS[tab].agent, state: c.state };
		var screen = screenFor(tab);
		if (screen) args.screen = JSON.stringify(screen);
		// A bill they uploaded and that is still waiting for its document.
		if (c.upload) args.upload = c.upload;
		dropBack(tab);
		if (!quiet) addEntry(tab, { t: "u", text: txt });
		startBusy(tab);
		frappe.call({
			method: "ai_assist.api.desk_chat",
			args: args,
			callback: function (r) {
				var m = r.message || {};
				endBusy(tab);
				c.history = m.history || c.history;
				c.state = m.state || null;
				var open = (m.actions || []).filter(function (a) {
					return a.type !== "new";
				})[0];
				var left = ((m.screen || {}).skipped || []).join(" ");
				addEntry(tab, {
					t: "b",
					text: (m.reply || m.error || "…") + (left ? "\n\nLeft out: " + left : ""),
					result: slimResult(m.result),
					open: slimAction(open),
					err: !m.reply,
					cost: costOf(m),
				});
				runActions(tab, m.actions);
				typeOnScreen(tab, m.screen, c.upload);
				// On a draft now, so there is nothing left waiting.
				if (m.attached) c.upload = null;
				if (tab === activeTab) renderDraftCard();
				saveChats();
				markUnread(tab, m.reply || m.error);
			},
			error: function () {
				endBusy(tab);
				addEntry(tab, { t: "b", text: "Something went wrong. Try again.", err: true });
			},
			// Some failures the Desk handles itself and tells nobody else. Without
			// this the box would stay locked until the page was reloaded.
			always: function () {
				if (chats[tab].busy) endBusy(tab);
			},
		});
	}

	// A reply that came from this site alone: a document read and its choices
	// offered, a matched bill typed or drafted, or what the document says.
	function showHandled(tab, m) {
		var c = chats[tab];
		c.state = m.state || null;
		var open = (m.actions || []).filter(function (a) {
			return a.type !== "new";
		})[0];
		var entry = { t: "b", text: m.reply, open: slimAction(open) };
		if (m.upload && (m.choices || []).length)
			entry.pick = { upload: m.upload, choices: m.choices };
		addEntry(tab, entry);
		runActions(tab, m.actions);
		typeOnScreen(tab, m.screen, m.upload);
		if (tab === activeTab) renderDraftCard();
		saveChats();
		markUnread(tab, m.reply);
	}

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
		var can = window.frappe && frappe.boot && frappe.boot.user && frappe.boot.user.can_create;
		if (!can || !can.length) return UPLOAD_PROMPTS;
		return UPLOAD_PROMPTS.filter(function (p) {
			return !p.doctype || can.indexOf(p.doctype) !== -1;
		});
	}

	function renderStaged() {
		var bar = panel.querySelector(".aiassist-staged");
		var st = staged[activeTab];
		bar.innerHTML = "";
		bar.hidden = !st;
		if (!st) return;
		var file = div("aiassist-staged-file", ICONS.file + "<span>" + esc(st.name) + "</span>");
		file.appendChild(
			button("aiassist-staged-x", "&times;", "Remove this file", function () {
				// What was put in the box for this file goes with it. Left
				// behind, "Create a Purchase Invoice from this bill" would be
				// sent about a bill that is no longer there.
				if (st.typed && ta.value === st.typed) {
					ta.value = "";
					autosize();
				}
				delete staged[activeTab];
				renderChrome();
				ta.focus();
			})
		);
		bar.appendChild(file);
		bar.appendChild(
			div(
				"aiassist-staged-say",
				"Not read yet. Say what to do with it, or start from one of these:"
			)
		);
		uploadPrompts().forEach(function (prompt) {
			bar.appendChild(
				button("aiassist-pick", esc(prompt.label), prompt.text, function () {
					// Put in the box, not sent: they may want to add to it.
					st.prompt = prompt;
					st.typed = prompt.text;
					ta.value = prompt.text;
					autosize();
					ta.focus();
					ta.setSelectionRange(ta.value.length, ta.value.length);
				})
			);
		});
		// And the requests they keep for a file of their own.
		savedShortcuts("With a file").forEach(function (row) {
			bar.appendChild(
				button("aiassist-pick", ICONS.bolt + esc(row.label), row.prompt, function () {
					st.prompt = null;
					st.typed = row.prompt;
					typeIntoBox(row.prompt);
				})
			);
		});
	}

	function uploadFile() {
		var f = fileInp.files && fileInp.files[0];
		fileInp.value = "";
		if (!f) return;
		var tab = activeTab;
		if (chats[tab].busy) return;
		if (f.size > 14 * 1024 * 1024) {
			addEntry(tab, {
				t: "b",
				text: "That file is too large. Keep it under 14 MB.",
				err: true,
			});
			return;
		}
		var rd = new FileReader();
		rd.onload = function () {
			staged[tab] = { name: f.name, pdf: f.type === "application/pdf", data: rd.result };
			if (tab === activeTab) {
				renderChrome();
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
		if (tab === activeTab) renderChrome();
		if (liveKit() && liveKit().busy()) liveKit().stop();
		dropBack(tab);
		addEntry(tab, { t: "file", name: st.name, pdf: st.pdf });
		if (txt) addEntry(tab, { t: "u", text: txt });
		startBusy(tab);
		var args = { image: st.data, agent: TABS[tab].agent, filename: st.name };
		if (txt) args.instruction = txt;
		// A ready-made request they left as it was.
		if (st.prompt && st.prompt.text === txt) args.choice = st.prompt.id;
		var screen = screenFor(tab);
		if (screen) args.screen = JSON.stringify(screen);
		frappe.call({
			method: "ai_assist.api.vision_extract",
			args: args,
			callback: function (r) {
				endBusy(tab);
				var m = r.message || {};
				c.upload = m.upload || null;
				// More than this site can do alone: the assistant is asked, in
				// their name. What they typed already stands as what they said.
				if (m.message) return sendText(tab, m.message, true);
				if (!m.reply) {
					addEntry(tab, {
						t: "b",
						text: m.error || "Couldn't read that document.",
						err: true,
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
			error: function () {
				endBusy(tab);
				addEntry(tab, { t: "b", text: "Couldn't read that document.", err: true });
				putBack(tab, st, txt);
			},
			always: function () {
				if (chats[tab].busy) endBusy(tab);
			},
		});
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
		renderChrome();
	}

	// One of the choices offered for an uploaded document was pressed.
	function pickUpload(tab, upload, choice) {
		var c = chats[tab];
		if (c.busy) return;
		if (liveKit() && liveKit().busy()) liveKit().stop();
		var args = { upload: upload, choice: choice.id, agent: TABS[tab].agent };
		var screen = screenFor(tab);
		if (screen) args.screen = JSON.stringify(screen);
		dropBack(tab);
		addEntry(tab, { t: "u", text: choice.label });
		startBusy(tab);
		frappe.call({
			method: "ai_assist.api.use_upload",
			args: args,
			callback: function (r) {
				endBusy(tab);
				var m = r.message || {};
				c.upload = m.upload || null;
				// More than this site can do alone: the assistant is asked, in
				// their name, and what they pressed stands as what they said.
				if (m.message) return sendText(tab, m.message, true);
				if (!m.reply) {
					addEntry(tab, { t: "b", text: "Something went wrong. Try again.", err: true });
					return;
				}
				c.history = (c.history || []).concat([
					{ role: "user", content: choice.label },
					{ role: "assistant", content: m.reply },
				]);
				showHandled(tab, m);
			},
			error: function () {
				endBusy(tab);
				addEntry(tab, { t: "b", text: "Something went wrong. Try again.", err: true });
			},
			always: function () {
				if (chats[tab].busy) endBusy(tab);
			},
		});
	}

	/* ── voice: the browser's own speech recognition, as on /assist ────── */
	var rec = null;

	function toggleVoice() {
		var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
		if (!SR) {
			setHint("Voice input needs Chrome or Edge.", "info");
			return;
		}
		if (rec) {
			rec.stop();
			return;
		}
		var base = ta.value.trim() ? ta.value.trim() + " " : "";
		var heard = false;
		var spokenOn = activeTab;
		rec = new SR();
		rec.lang = "en-IN";
		rec.interimResults = true;
		rec.onresult = function (e) {
			var t = "";
			for (var i = 0; i < e.results.length; i++) t += e.results[i][0].transcript;
			ta.value = base + t;
			heard = heard || !!t.trim();
			autosize();
		};
		// The words land in the box for a look before sending; a misheard
		// amount should not become a draft on its own. Typing on screen is the
		// exception: what was heard becomes an unsaved form the person is
		// watching, so there it is sent as soon as they stop speaking.
		rec.onend = function () {
			rec = null;
			micBtn.classList.remove("aiassist-listening");
			ta.focus();
			// Not with a file waiting: that is read only when they send it.
			if (heard && spokenOn === activeTab && screenFor(activeTab) && !staged[activeTab])
				send();
		};
		rec.onerror = function () {
			heard = false;
			rec.onend();
		};
		micBtn.classList.add("aiassist-listening");
		rec.start();
	}

	/* ── placement: small window, docked, or dragged ────────────────────── */
	function currentDock() {
		return panel.classList.contains("aiassist-dock-right")
			? "right"
			: panel.classList.contains("aiassist-dock-left")
			? "left"
			: null;
	}

	function applyDock(dock, left, top) {
		panel.classList.remove("aiassist-dock-left", "aiassist-dock-right");
		panel.style.left = panel.style.top = panel.style.right = panel.style.bottom = "";
		panel.style.width = panel.style.height = "";
		if (dock === "left") panel.classList.add("aiassist-dock-left");
		else if (dock === "right") panel.classList.add("aiassist-dock-right");
		else if (left && top) {
			panel.style.left = left;
			panel.style.top = top;
			panel.style.right = "auto";
			panel.style.bottom = "auto";
		}
		syncLayout();
		renderChrome();
	}

	function syncLayout() {
		// Docked right on a wide screen pushes the page over instead of covering
		// its right edge, where Frappe keeps Save and the page actions.
		var open = isOpen();
		var dock = currentDock();
		document.body.classList.toggle(
			"aiassist-push-right",
			open && dock === "right" && innerWidth >= DOCK_PUSH_MIN
		);
		if (!launcher) return;
		// Classes and attributes only: this runs from the MutationObserver, which
		// watches children, so rewriting the launcher's insides would wake it forever.
		launcher.classList.toggle("aiassist-open", open);
		var hidden = (open && !!dock) || (!open && hideLauncherHere());
		launcher.classList.toggle("aiassist-hidden", hidden);
		if ((open || hidden) && !bubble.hidden) hideBubble();
		launcher.setAttribute("aria-label", open ? "Close AI Assist" : "Open AI Assist");
		launcher.title = (open ? "Close AI Assist" : "AI Assist") + " (Alt+A)";
		var right = cornerRight() + "px";
		if (document.documentElement.style.getPropertyValue("--aiassist-right") !== right) {
			document.documentElement.style.setProperty("--aiassist-right", right);
		}
	}

	function syncWorking() {
		// Closed mid-answer: Orbi's eye scans until the answer lands.
		if (!launcher) return;
		var busy = TAB_IDS.some(function (id) {
			return chats[id].busy;
		});
		launcher.classList.toggle("aiassist-working", busy && !isOpen());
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
			if (
				e.target.closest("button") ||
				e.target.closest("a") ||
				e.target.closest(".aiassist-menu") ||
				innerWidth <= 640
			)
				return;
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
					drag.dx = Math.min(drag.dx, 360);
					syncLayout();
					renderChrome();
				}
			}
			var x = Math.max(0, Math.min(e.clientX - drag.dx, innerWidth - 60));
			var y = Math.max(0, Math.min(e.clientY - drag.dy, innerHeight - 60));
			panel.style.left = x + "px";
			panel.style.top = y + "px";
			panel.style.right = "auto";
			panel.style.bottom = "auto";
		});
		head.addEventListener("pointerup", function (e) {
			if (!drag) return;
			var moved = drag.moved;
			drag = null;
			if (!moved) return;
			var dock = e.clientX < 90 ? "left" : e.clientX > innerWidth - 90 ? "right" : null;
			applyDock(dock, panel.style.left, panel.style.top);
			patchState({
				dock: dock,
				left: dock ? null : panel.style.left,
				top: dock ? null : panel.style.top,
			});
		});
	}

	/* ── open / close ───────────────────────────────────────────────────── */
	function isOpen() {
		return !!panel && panel.style.display !== "none";
	}

	function togglePanel(show) {
		var open = show !== undefined ? show : !isOpen();
		panel.style.display = open ? "flex" : "none";
		if (open) {
			unreadCount = 0;
			launcher.classList.remove("aiassist-unread");
			hideBubble();
			// Someone who has opened it today needs no hello.
			try {
				localStorage.setItem(NUDGE_KEY, new Date().toDateString());
			} catch (e) {
				// Could not be remembered (storage full or off). Worst case, one more
				// hello today.
			}
			var b = panel.querySelector('.aiassist-tabs button[data-tab="' + activeTab + '"]');
			if (b) b.classList.remove("aiassist-unread");
			renderChrome();
			scrollDown(activeTab);
			ta.focus();
			loadShortcuts();
			// "Not connected" was true when the page loaded. If it has been
			// connected since, say so without a reload.
			if (agentsNotice) fetchAgents();
		} else {
			toggleMenu(false);
			toggleShortcuts(false);
			if (rec) rec.stop();
		}
		syncLayout();
		syncWorking();
		patchState({ open: open });
	}

	/* ── the bubble above the launcher ──────────────────────────────────── */
	function showBubble(tab, title, text) {
		if (isOpen() || launcher.classList.contains("aiassist-hidden")) return;
		bubble.querySelector(".aiassist-bubble-go").innerHTML =
			(title ? "<b><i></i>" + esc(title) + "</b>" : "") + "<span>" + esc(text) + "</span>";
		bubble.classList.toggle("aiassist-plain", !title);
		bubble.setAttribute("data-tab", tab);
		bubble.hidden = false;
		clearTimeout(bubbleTimer);
		bubbleTimer = setTimeout(hideBubble, title ? 20000 : 12000);
	}

	function hideBubble() {
		clearTimeout(bubbleTimer);
		bubble.hidden = true;
		launcher.classList.remove("aiassist-nudging");
	}

	function isTyping() {
		var el = document.activeElement;
		return !!el && (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable);
	}

	function scheduleNudge(delay, tries) {
		// One hello a day at most, only to someone who hasn't opened it yet,
		// and never in the middle of typing into a form.
		setTimeout(function () {
			var today = new Date().toDateString();
			try {
				if (localStorage.getItem(NUDGE_KEY) === today) return;
			} catch (e) {
				return;
			}
			if (
				isOpen() ||
				chats.chat.log.length ||
				launcher.classList.contains("aiassist-hidden")
			)
				return;
			if (isTyping()) {
				if (tries > 0) scheduleNudge(15000, tries - 1);
				return;
			}
			try {
				localStorage.setItem(NUDGE_KEY, today);
			} catch (e) {
				// Could not be remembered (storage full or off). Worst case, one more
				// hello today.
			}
			showBubble("chat", "", "Need numbers? Ask me about today's sales.");
			launcher.classList.add("aiassist-nudging");
		}, delay);
	}

	/* ── the welcome guide ──────────────────────────────────────────────── */
	// Somewhere a person chose to be: a record, a list, a report. They are not
	// taken away from it; the guide is offered from the launcher instead.
	function busyElsewhere() {
		try {
			var view = String((frappe.get_route() || [])[0] || "").toLowerCase();
			return (
				[
					"form",
					"list",
					"report",
					"query-report",
					"print",
					"tree",
					"point-of-sale",
				].indexOf(view) !== -1 || view === GUIDE_ROUTE
			);
		} catch (e) {
			return true;
		}
	}

	function offerGuide() {
		try {
			localStorage.setItem(NUDGE_KEY, new Date().toDateString());
		} catch (e) {
			// Could not be remembered. Worst case, one more hello today.
		}
		showBubble(
			GUIDE_TAB,
			"AI Assist is here",
			"Ask your ERP here and on WhatsApp. Tap for the tour."
		);
		launcher.classList.add("aiassist-nudging");
		// Offered once. Declining it is an answer too.
		frappe.call({ method: "ai_assist.guide.seen" });
	}

	// The guide opens itself once for each person: whoever runs the site is
	// taken to it right after the app is installed, everyone else is offered it.
	function welcome() {
		var g = window.frappe && frappe.boot && frappe.boot.ai_assist_guide;
		if (!g || g.seen) return false;
		setTimeout(
			function () {
				if (g.seen) return;
				g.seen = true;
				if (busyElsewhere()) {
					if ((frappe.get_route() || [])[0] !== GUIDE_ROUTE) offerGuide();
				} else if (g.admin) frappe.set_route(GUIDE_ROUTE);
				else offerGuide();
			},
			g.admin ? 900 : 5000
		);
		return true;
	}

	// For pages of this app: open the assistant with a question typed in, not
	// sent. The person presses Enter, so a click never spends anything.
	window.aiAssist = {
		ask: function (text, tab) {
			var b = panel.querySelector('.aiassist-tabs button[data-tab="' + tab + '"]');
			if (TABS[tab] && b && !b.hidden) setTab(tab);
			togglePanel(true);
			if (text) {
				ta.value = String(text);
				autosize();
			}
			ta.focus();
		},
	};

	/* ── launchers ──────────────────────────────────────────────────────── */
	function hideLauncherHere() {
		try {
			var route = (window.frappe && frappe.get_route && frappe.get_route()) || [];
			return HIDE_LAUNCHER_ON.indexOf(String(route[0] || "").toLowerCase()) !== -1;
		} catch (e) {
			return false;
		}
	}

	function makeLauncher(cls, title) {
		var b = document.createElement("button");
		b.className = "aiassist-fab " + cls;
		b.title = title || "AI Assist";
		b.innerHTML = ORBI_GLYPH;
		b.addEventListener("click", function (e) {
			e.preventDefault();
			togglePanel();
		});
		return b;
	}

	function buildFloatingLauncher() {
		launcher = document.createElement("button");
		launcher.type = "button";
		launcher.className = "aiassist-launcher";
		launcher.innerHTML =
			'<span class="aiassist-label">Ask AI <span class="aiassist-kbd">Alt A</span></span>' +
			'<span class="aiassist-bot">' +
			orbi(60) +
			"</span>" +
			'<span class="aiassist-shut">' +
			ICONS.chevron +
			"</span>";
		launcher.addEventListener("click", function (e) {
			e.preventDefault();
			togglePanel();
		});
		document.body.appendChild(launcher);

		bubble = document.createElement("div");
		bubble.className = "aiassist-bubble";
		bubble.hidden = true;
		bubble.setAttribute("role", "status");
		bubble.innerHTML =
			'<button type="button" class="aiassist-bubble-go"></button>' +
			'<button type="button" class="aiassist-bubble-x" aria-label="Dismiss" title="Dismiss">' +
			ICONS.x +
			"</button>";
		bubble.querySelector(".aiassist-bubble-go").addEventListener("click", function () {
			var tab = bubble.getAttribute("data-tab");
			hideBubble();
			if (tab === GUIDE_TAB) {
				frappe.set_route(GUIDE_ROUTE);
				return;
			}
			if (TABS[tab]) setTab(tab);
			togglePanel(true);
		});
		bubble.querySelector(".aiassist-bubble-x").addEventListener("click", hideBubble);
		document.body.appendChild(bubble);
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
			'<span class="sidebar-item-icon text-ink-gray-7" style="display:inline-flex">' +
			ORBI_GLYPH +
			"</span>" +
			'<span class="sidebar-item-label">Assist</span>' +
			"</a></div>";
		item.querySelector("a").addEventListener("click", function (e) {
			e.preventDefault();
			togglePanel();
		});
		var notif = sections.querySelector(".sidebar-notification");
		var container = notif && notif.closest(".sidebar-item-container");
		if (container && container.nextSibling) sections.insertBefore(item, container.nextSibling);
		else sections.appendChild(item);
	}

	function injectAll() {
		injectDesktopNavbar();
		injectSidebar();
		syncLayout();
	}

	function bindShortcut() {
		var toggle = function () {
			togglePanel();
		};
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
			if (e.altKey && !e.ctrlKey && !e.metaKey && e.code === "KeyA") {
				e.preventDefault();
				toggle();
			}
		});
	}

	function start() {
		loadChats();
		buildPanel();
		buildFloatingLauncher();
		var st = loadState();
		if (offered(st.tab)) activeTab = st.tab;
		showOfferedTabs();
		TAB_IDS.forEach(renderTab);
		applyDock(st.dock, st.left, st.top);
		fetchAgents();
		bindShortcut();
		injectAll();
		new MutationObserver(function () {
			injectAll();
		}).observe(document.body, { childList: true, subtree: true });
		window.addEventListener("resize", syncLayout);
		if (st.open) togglePanel(true);
		if (!welcome()) scheduleNudge(30000, 4);
	}

	if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
	else start();
})();
