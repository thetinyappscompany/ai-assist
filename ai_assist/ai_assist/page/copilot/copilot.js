// Copilot: the Desk landing page as a conversation rather than a grid of icons.
//
// The floating widget keeps its thread in the browser and loses it on reload.
// This page keeps threads in AI Conversation, so the left column is a real
// history and a question asked on one machine is there on the next.
//
// Plain DOM on purpose. The page is a list, a transcript and a textarea; a
// build step and a framework would cost more than they save, and this file has
// to stay readable to whoever adds the next agent.
//
// One deliberate difference from the widget: an action that came back with a
// reply is offered as a chip, not followed. The widget floats over the page you
// are already on, so navigating is free. Here, navigating closes the
// conversation you are reading.

frappe.pages["copilot"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Copilot"),
		single_column: true,
	});
	wrapper.copilot = new Copilot(page);
	page.set_primary_action(__("New chat"), () => wrapper.copilot.newChat(), "add");
	page.add_menu_item(__("Conversation history"), () =>
		frappe.set_route("List", "AI Conversation")
	);
	page.add_menu_item(__("Delete all my conversations"), () => wrapper.copilot.clearAll());
	page.add_menu_item(__("AI Assist Settings"), () =>
		frappe.set_route("Form", "AI Assist Settings")
	);
};

frappe.pages["copilot"].on_page_show = function (wrapper) {
	wrapper.copilot && wrapper.copilot.onShow();
	cp_take_over();
};

/* Copilot carries its own module rail, so the Desk sidebar beside it would be
   a second navigation column showing a different thing: whichever workspace
   you last opened. Hide it here and give it straight back on the way out.

   A class on <body> rather than an inline style, so leaving the page restores
   whatever the sidebar's own width and collapsed state were. Nothing about the
   sidebar is written to; it is only covered while this page is on screen. */
function cp_take_over() {
	document.body.classList.add("ai-copilot-page");
	if (cp_take_over.watching) return;
	cp_take_over.watching = true;
	frappe.router.on("change", () => {
		// Not a route-name check: as the home page this route is [""], not
		// ["copilot"], and matching on the name removed the class the instant
		// it was added. Whether Copilot is the page on screen is the actual
		// question, and the page itself answers it.
		const el = document.querySelector(".ai-copilot");
		if (!el || el.offsetParent === null) {
			document.body.classList.remove("ai-copilot-page");
		}
	});
}

const CP_ICON = {
	spark: '<svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="M12 2l1.6 5.1L19 8.7l-4.3 3.1 1.6 5.2L12 13.9 7.7 17l1.6-5.2L5 8.7l5.4-1.6L12 2z"/><path d="M19 15l.7 2.2 2.3.7-2.3.7L19 21l-.7-2.4-2.3-.7 2.3-.7L19 15z" opacity=".65"/></svg>',
	chat: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M21 11.5a8.4 8.4 0 0 1-9 8.4 9 9 0 0 1-3.4-.6L3 21l1.8-4.6A8.4 8.4 0 0 1 3.6 11 8.4 8.4 0 0 1 12 3a8.4 8.4 0 0 1 9 8.5z"/></svg>',
	search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>',
	plus: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M12 5v14M5 12h14"/></svg>',
	send: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M5 12h13M13 6l6 6-6 6"/></svg>',
	clip: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M21 11l-8.5 8.5a5 5 0 0 1-7-7L13 4a3.5 3.5 0 0 1 5 5l-8.5 8.5a2 2 0 0 1-3-3L14 7"/></svg>',
	dots: '<svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor"><circle cx="5" cy="12" r="1.7"/><circle cx="12" cy="12" r="1.7"/><circle cx="19" cy="12" r="1.7"/></svg>',
};

class Copilot {
	constructor(page) {
		this.page = page;
		this.conversations = [];
		this.agents = [];
		this.active = null;        // {name, title, agent}
		this.messages = [];
		this.busy = false;
		this.build();
		this.loadAgents();
		this.loadConversations({ openFirst: false });
		this.loadShortcuts();
	}

	onShow() {
		// Cheap enough to re-read; a thread may have been renamed in a list view.
		this.loadConversations({ openFirst: false });
	}

	// ── shell ──────────────────────────────────────────────────────────

	build() {
		const $body = $(this.page.main).empty();
		this.$root = $(`
			<div class="ai-copilot">
				<nav class="cp-rail" aria-label="${__("Modules")}"></nav>
				<aside class="cp-side">
					<div class="cp-list"></div>
				</aside>
				<section class="cp-main">
					<header class="cp-head">
						<div class="cp-spark">${CP_ICON.spark}</div>
						<div class="cp-head-text">
							<div class="cp-head-title">${__("Ask Copilot")}</div>
							<div class="cp-head-sub">${__("Your AI business partner")}</div>
						</div>
					</header>
					<div class="cp-thread"></div>
					<div class="cp-composer">
						<div class="cp-box">
							<textarea rows="1" placeholder="${__("Ask anything about your business...")}"></textarea>
							<div class="cp-tools">
								<button class="cp-icon-btn cp-attach" title="${__("Attach a document")}">${CP_ICON.clip}</button>
								<span class="cp-grow"></span>
								<span class="cp-agent">${CP_ICON.spark}<select class="cp-agent-select"></select></span>
								<button class="cp-send" disabled>${CP_ICON.send}</button>
							</div>
						</div>
						<div class="cp-foot">${__("Copilot uses AI and can make mistakes. Check important details.")}</div>
					</div>
				</section>
			</div>
		`).appendTo($body);

		cp_take_over();
		this.$rail = this.$root.find(".cp-rail");
		try {
			this.buildRail();
		} catch (e) {
			// The rail is a way out of this page, not the page. A module list
			// that cannot be built must not take the conversation with it.
			this.$rail.addClass("hidden");
			console.error("Copilot: module rail unavailable", e);
		}
		this.$list = this.$root.find(".cp-list");
		this.$thread = this.$root.find(".cp-thread");
		this.$input = this.$root.find("textarea");
		this.$send = this.$root.find(".cp-send");
		this.$agent = this.$root.find(".cp-agent-select");
		this.$file = $('<input type="file" accept="image/*,application/pdf" hidden>').appendTo(this.$root);

		this.$send.on("click", () => this.send());
		this.$input.on("keydown", (e) => {
			if (e.key === "Enter" && !e.shiftKey) {
				e.preventDefault();
				this.send();
			}
		});
		this.$input.on("input", () => this.autoGrow());
		this.$agent.on("change", () => {
			if (this.active) this.active.agent = this.$agent.val();
		});
		this.$root.find(".cp-attach").on("click", () => this.$file.trigger("click"));
		this.$file.on("change", (e) => this.readFile(e.target.files && e.target.files[0]));

		this.renderWelcome();
	}

	/* The module rail.
	
	   Built here rather than left to the Desk sidebar because that sidebar
	   shows whichever workspace you arrived from, which on a landing page is
	   whatever you happened to touch last. Copilot is where a session starts,
	   so the one thing beside it should be the way out to every module.
	
	   Icons only, with the name on hover. A third column of labels next to a
	   conversation list and a transcript is three lists competing, and the
	   point of this page is the one in the middle. */
	buildRail() {
		const here = (frappe.get_route() || [])[0];
		const groups = [
			[{
				label: __("Copilot"),
				icon: "message",
				active: here === "copilot",
				go: () => this.newChat(),
			}],
			this.railModules(),
			[
				{ label: __("AI Assist Settings"), icon: "setting",
				  go: () => frappe.set_route("Form", "AI Assist Settings") },
				{ label: __("Account & Credits"), icon: "wallet",
				  go: () => frappe.set_route("ai-assist-account") },
			],
		].filter((g) => g.length);

		this.$rail.empty();
		const $body = $('<div class="cp-rail-body"></div>').appendTo(this.$rail);
		$body.append(
			`<div class="cp-rail-mark" title="${frappe.utils.escape_html(
				frappe.boot.sitename || "Frappe"
			)}">${CP_ICON.spark}</div>`
		);

		groups.forEach((group, i) => {
			if (i) $body.append('<div class="cp-rail-rule"></div>');
			const $g = $('<div class="cp-rail-group"></div>').appendTo($body);
			group.forEach((item) => {
				const label = frappe.utils.escape_html(item.label);
				$(`<button class="cp-rail-btn${item.active ? " active" : ""}" data-label="${
					label
				}" aria-label="${label}">${
					frappe.utils.icon(item.icon || "list", "md")
				}<span class="cp-rail-label">${label}</span></button>`)
					.appendTo($g)
					.on("click", item.go);
			});
		});

		this.$toggle = $('<button class="cp-rail-btn cp-rail-toggle"></button>')
			.appendTo(this.$rail)
			.on("click", () => this.setRail(!this.railOpen, true));

		// The state lives in user settings, not the browser: this app stores
		// nothing client-side, and a preference kept server-side follows the
		// person to the next machine.
		this.setRail(false, false);
		frappe.model.user_settings
			.get("AI Conversation")
			.then((v) => this.setRail(!!(v && v.copilot_rail_open), false))
			.catch(() => {});
	}

	setRail(open, remember) {
		this.railOpen = !!open;
		this.$root.toggleClass("rail-open", this.railOpen);
		const label = this.railOpen ? __("Collapse") : __("Expand");
		this.$toggle
			.attr("data-label", label)
			.attr("aria-label", label)
			.html(
				frappe.utils.icon(this.railOpen ? "chevron-left" : "chevron-right", "md") +
					`<span class="cp-rail-label">${frappe.utils.escape_html(label)}</span>`
			);
		if (remember) {
			frappe.model.user_settings
				.save("AI Conversation", "copilot_rail_open", this.railOpen)
				.catch(() => {});
		}
	}

	/* How many module icons the rail shows before the rest move behind one
	   button. A real site here has 37 top-level workspaces; a column of 37
	   icons scrolls past the fold and stops being navigation. */
	static RAIL_LIMIT = 12;

	railModules() {
		const all = this.modules();
		const limit = Copilot.RAIL_LIMIT;
		if (all.length <= limit + 1) return all;
		return all.slice(0, limit).concat([{
			label: __("All modules"),
			icon: "grid",
			go: () => this.allModules(all),
		}]);
	}

	/* Every module, with its name, in one searchable list. The rail is for the
	   handful a person uses daily; this is for the rest. */
	allModules(list) {
		const d = new frappe.ui.Dialog({ title: __("All modules") });
		const $body = $(d.body).empty().addClass("cp-modules");
		const $search = $(
			`<input type="text" class="form-control" placeholder="${__("Search modules")}">`
		).appendTo($body);
		const $grid = $('<div class="cp-modules-grid"></div>').appendTo($body);

		list.forEach((m) => {
			$(`<button class="cp-module">${frappe.utils.icon(m.icon || "list", "md")}<span>${
				frappe.utils.escape_html(m.label)
			}</span></button>`)
				.appendTo($grid)
				.on("click", () => {
					d.hide();
					m.go();
				});
		});

		$search.on("input", () => {
			const q = ($search.val() || "").toLowerCase();
			$grid.find(".cp-module").each(function () {
				$(this).toggle($(this).text().toLowerCase().includes(q));
			});
		});

		d.show();
		setTimeout(() => $search.trigger("focus"), 120);
	}

	/* The site's own modules, not a list this app decided on.

	   frappe.boot.workspaces is already filtered by the user's blocked
	   modules and active domains, so a user who cannot see Accounting does
	   not get an icon for it. Children are left out: a rail of 40 icons is
	   not navigation. */
	modules() {
		// boot.workspaces is {pages: [...]}, not a list. Both shapes are read
		// so this survives a boot that hands back either.
		const boot = frappe.boot.workspaces;
		const pages = Array.isArray(boot) ? boot : (boot && boot.pages) || [];
		const all = pages.filter((w) => w.public && !w.is_hidden && !w.parent_page);
		return all.map((w) => {
			const title = w.title || w.name;
			return {
				label: __(title),
				icon: w.icon,
				go: () => frappe.set_route(frappe.router.slug(w.name)),
			};
		});
	}

	autoGrow() {
		const el = this.$input[0];
		el.style.height = "auto";
		el.style.height = Math.min(el.scrollHeight, 160) + "px";
		this.$send.prop("disabled", this.busy || !el.value.trim());
	}

	// ── data ───────────────────────────────────────────────────────────

	loadAgents() {
		frappe.call({
			method: "ai_assist.api.list_agents",
			callback: (r) => {
				const res = (r && r.message) || {};
				this.agents = res.agents || [];
				this.$agent.html(
					this.agents
						.map((a) => `<option value="${frappe.utils.escape_html(a.agent_id)}">${frappe.utils.escape_html(a.label || a.agent_id)}</option>`)
						.join("")
				);
				if (res.degraded && res.reason) {
					this.$root.find(".cp-head-sub").text(res.reason);
				}
			},
		});
	}

	loadShortcuts() {
		frappe.call({
			method: "ai_assist.copilot.shortcuts",
			callback: (r) => {
				this.shortcuts = ((r && r.message) || {}).shortcuts || [];
				if (!this.active) this.renderWelcome();
			},
		});
	}

	loadConversations({ openFirst } = {}) {
		frappe.call({
			method: "ai_assist.copilot.conversations",
			callback: (r) => {
				this.conversations = ((r && r.message) || {}).conversations || [];
				this.renderList();
				if (openFirst && this.conversations.length) this.open(this.conversations[0].name);
			},
		});
	}

	open(name) {
		frappe.call({
			method: "ai_assist.copilot.conversation",
			args: { name },
			callback: (r) => {
				const res = (r && r.message) || {};
				if (!res.conversation) return;
				this.active = res.conversation;
				this.messages = res.messages || [];
				if (this.active.agent) this.$agent.val(this.active.agent);
				this.renderList();
				this.renderThread();
			},
		});
	}

	clearAll() {
		frappe.confirm(
			__("Delete every one of your conversations? This cannot be undone."),
			() => {
				frappe.call({
					method: "ai_assist.copilot.clear_all",
					callback: (r) => {
						const n = ((r && r.message) || {}).deleted || 0;
						frappe.show_alert({
							message: __("{0} conversations deleted", [n]),
							indicator: "green",
						});
						this.newChat();
						this.loadConversations({ openFirst: false });
					},
				});
			}
		);
	}

	newChat() {
		this.active = null;
		this.messages = [];
		this.renderList();
		this.renderWelcome();
		this.$input.val("").trigger("input").trigger("focus");
	}

	send(preset) {
		const text = (preset || this.$input.val() || "").trim();
		if (!text || this.busy) return;

		this.busy = true;
		this.$send.prop("disabled", true);
		this.$input.val("");
		this.autoGrow();

		this.pushTurn({ role: "user", content: text });
		const $typing = this.addTyping();

		frappe.call({
			method: "ai_assist.copilot.send",
			args: {
				message: text,
				conversation: this.active ? this.active.name : null,
				agent: this.$agent.val() || "analyst",
			},
			callback: (r) => {
				$typing.remove();
				const res = (r && r.message) || {};
				if (!res.success) {
					this.pushTurn({ role: "assistant", content: __("That did not go through. Try again.") });
					return;
				}
				this.active = res.conversation;
				this.pushTurn({
					role: "assistant",
					content: res.reply || "",
					actions: res.actions || [],
				});
				this.loadConversations({ openFirst: false });
			},
			error: () => {
				$typing.remove();
				this.pushTurn({
					role: "assistant",
					content: __("Copilot could not be reached. Your question was not saved, so you can send it again."),
				});
			},
			always: () => {
				this.busy = false;
				this.autoGrow();
			},
		});
	}

	readFile(file) {
		if (!file) return;
		const reader = new FileReader();
		reader.onload = () => {
			this.busy = true;
			const $typing = this.addTyping();
			frappe.call({
				method: "ai_assist.api.vision_extract",
				args: { image: reader.result },
				callback: (r) => {
					$typing.remove();
					const res = (r && r.message) || {};
					this.pushTurn({
						role: "assistant",
						content: res.text || res.reply || __("Nothing readable came back from that file."),
					});
				},
				error: () => {
					$typing.remove();
					this.pushTurn({ role: "assistant", content: __("Could not read that document.") });
				},
				always: () => {
					this.busy = false;
					this.autoGrow();
				},
			});
		};
		reader.readAsDataURL(file);
		this.$file.val("");
	}

	// ── rendering ──────────────────────────────────────────────────────

	renderList() {
		const rows = this.conversations;
		this.$list.empty();

		if (!rows.length) {
			this.$list.append(`<div class="cp-empty">${__("No conversations yet.")}</div>`);
			return;
		}

		let lastGroup = null;
		rows.forEach((c) => {
			const group = this.dayGroup(c.last_message_on);
			if (group !== lastGroup) {
				this.$list.append(`<div class="cp-day">${frappe.utils.escape_html(group)}</div>`);
				lastGroup = group;
			}
			const active = this.active && this.active.name === c.name;
			const $item = $(`
				<div class="cp-item ${active ? "is-active" : ""}" role="button" tabindex="0">
					<span class="cp-item-icon">${CP_ICON.chat}</span>
					<span>
						<div class="cp-item-title">${frappe.utils.escape_html(c.title || __("New chat"))}</div>
						<div class="cp-item-sub">${frappe.utils.escape_html(this.agentLabel(c.agent))} &middot; ${frappe.utils.escape_html(this.stamp(c.last_message_on))}</div>
					</span>
					<button class="cp-item-menu" title="${__("More")}">${CP_ICON.dots}</button>
				</div>
			`);
			$item.on("click", (e) => {
				if ($(e.target).closest(".cp-item-menu").length) return;
				this.open(c.name);
			});
			$item.find(".cp-item-menu").on("click", (e) => {
				e.stopPropagation();
				this.itemMenu(c);
			});
			this.$list.append($item);
		});
	}

	itemMenu(c) {
		const d = new frappe.ui.Dialog({
			title: __("Conversation"),
			fields: [
				{ fieldname: "title", fieldtype: "Data", label: __("Title"), default: c.title },
			],
			primary_action_label: __("Rename"),
			primary_action: (v) => {
				frappe.call({
					method: "ai_assist.copilot.rename",
					args: { conversation: c.name, title: v.title },
					callback: () => {
						d.hide();
						if (this.active && this.active.name === c.name) this.active.title = v.title;
						this.loadConversations({ openFirst: false });
					},
				});
			},
			secondary_action_label: __("Delete"),
			secondary_action: () => {
				frappe.confirm(__("Delete this conversation? It cannot be recovered."), () => {
					frappe.call({
						method: "ai_assist.copilot.remove",
						args: { conversation: c.name },
						callback: () => {
							d.hide();
							if (this.active && this.active.name === c.name) this.newChat();
							this.loadConversations({ openFirst: false });
						},
					});
				});
			},
		});
		d.show();
	}

	renderWelcome() {
		const chips = (this.shortcuts || [])
			.map(
				(s, i) =>
					`<button class="btn btn-default btn-sm cp-chip" data-i="${i}"><span>${frappe.utils.escape_html(s.icon || "")}</span>${frappe.utils.escape_html(s.label)}</button>`
			)
			.join("");
		this.$thread.html(`
			<div class="cp-welcome">
				<div class="cp-spark" style="margin:0 auto;width:38px;height:38px;border-radius:12px;">${CP_ICON.spark}</div>
				<h3>${__("Ask Copilot")}</h3>
				<p>${__("Ask a question about your business in plain language and get the answer with the documents behind it.")}</p>
				<div class="cp-chips">${chips}</div>
			</div>
		`);
		this.$thread.find(".cp-chip").on("click", (e) => {
			const s = this.shortcuts[$(e.currentTarget).data("i")];
			if (s) this.send(s.prompt);
		});
	}

	renderThread() {
		this.$thread.empty();
		if (!this.messages.length) return this.renderWelcome();
		this.messages.forEach((m) => this.appendTurn(m));
		this.scrollDown();
	}

	pushTurn(m) {
		if (this.$thread.find(".cp-welcome").length) this.$thread.empty();
		this.messages.push(m);
		this.appendTurn(m);
		this.scrollDown();
	}

	appendTurn(m) {
		const isUser = m.role === "user";
		const $turn = $(`
			<div class="cp-turn ${isUser ? "is-user" : "is-bot"}">
				${isUser ? "" : `<span class="cp-avatar">${CP_ICON.spark}</span>`}
				<div class="cp-bubble"></div>
			</div>
		`);
		const $bubble = $turn.find(".cp-bubble");
		if (isUser) {
			$bubble.text(m.content || "");
		} else {
			$bubble.html(this.md(m.content || ""));
			(m.actions || []).forEach((a) => {
				const chip = this.actionChip(a);
				if (chip) $bubble.append(chip);
			});
		}
		this.$thread.append($turn);
	}

	actionChip(a) {
		let label = null;
		let go = null;
		if (a.type === "list" && a.doctype) {
			label = __("Open {0} list", [a.doctype]);
			go = () => {
				frappe.route_options = a.filters || {};
				frappe.set_route("List", a.doctype);
			};
		} else if (a.type === "form" && a.doctype && a.name) {
			label = __("Open {0}", [a.name]);
			go = () => frappe.set_route("Form", a.doctype, a.name);
		} else if (a.type === "new" && a.doctype) {
			label = __("New {0}", [a.doctype]);
			go = () => frappe.new_doc(a.doctype);
		} else if ((a.type === "query-report" || a.type === "report") && (a.report || a.doctype)) {
			const target = a.report || a.doctype;
			label = __("Open {0}", [target]);
			go = () => {
				frappe.route_options = a.filters || {};
				frappe.set_route("query-report", target);
			};
		}
		if (!label) return null;
		return $(`<button class="btn btn-default btn-sm cp-chip" style="margin:8px 6px 0 0;">${frappe.utils.escape_html(label)}</button>`).on(
			"click",
			go
		);
	}

	addTyping() {
		const $t = $(`
			<div class="cp-turn is-bot">
				<span class="cp-avatar">${CP_ICON.spark}</span>
				<div class="cp-bubble"><span class="cp-dots"><i></i><i></i><i></i></span></div>
			</div>
		`);
		this.$thread.append($t);
		this.scrollDown();
		return $t;
	}

	scrollDown() {
		const el = this.$thread[0];
		el.scrollTop = el.scrollHeight;
	}

	// ── helpers ────────────────────────────────────────────────────────

	// Escape first, then mark up. The reply is model output and is never
	// trusted as HTML, however helpful it is trying to be.
	md(text) {
		let s = frappe.utils.escape_html(text || "");
		s = s.replace(/```([\s\S]*?)```/g, (_m, code) => `<pre><code>${code.trim()}</code></pre>`);
		s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
		s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
		s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_m, label, url) => {
			const safe = /^(https?:|\/)/i.test(url) ? url : "#";
			return `<a href="${safe}">${label}</a>`;
		});
		return s
			.split(/\n{2,}/)
			.map((block) => `<p>${block.replace(/\n/g, "<br>")}</p>`)
			.join("");
	}

	agentLabel(id) {
		const a = (this.agents || []).find((x) => x.agent_id === id);
		return (a && a.label) || __("Copilot");
	}

	dayGroup(stamp) {
		if (!stamp) return __("Earlier");
		const d = frappe.datetime.str_to_obj(stamp);
		const today = frappe.datetime.str_to_obj(frappe.datetime.now_datetime());
		const days = Math.floor((today.setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 86400000);
		if (days <= 0) return __("Today");
		if (days === 1) return __("Yesterday");
		if (days < 7) return __("This week");
		if (days < 31) return __("This month");
		return __("Earlier");
	}

	stamp(value) {
		if (!value) return "";
		// Today shows a clock, anything older shows a date. str_to_user takes
		// the flags for both, so neither depends on the site's format string.
		const onlyTime = this.dayGroup(value) === __("Today");
		return frappe.datetime.str_to_user(value, onlyTime, !onlyTime);
	}
}
