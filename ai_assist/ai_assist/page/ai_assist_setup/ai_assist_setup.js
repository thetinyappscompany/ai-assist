// AI Assist Setup: one page, from a fresh install to a working site.
//
// This is where someone lands after installing the app. It answers two
// questions and nothing else: is this site working, and if not, what do I do.
// Neither the key nor the address it talks to appears anywhere, because
// neither is the customer's to know, and a key on screen is a key in a
// screenshot.
//
// Everything on this page is a fact fetched from the server. The page holds no
// state of its own between loads, so a half-finished enrolment cannot leave it
// claiming something that is not true.

frappe.pages["ai-assist-setup"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("AI Assist Setup"),
		single_column: true,
	});
	wrapper.setup = new AIAssistSetup(page);
};

frappe.pages["ai-assist-setup"].on_page_show = function (wrapper) {
	wrapper.setup && wrapper.setup.load();
};

// What each refusal means in a sentence someone can act on. The server already
// sends a message for most of these; this fills the gaps and gives every state
// a colour.
const STATES = {
	ok: { tone: "ok", title: __("Connected and working") },
	grace: {
		tone: "warn",
		title: __("Working, not confirmed"),
		note: __(
			"We could not reach the licence server a moment ago, so this site is running on its last confirmation. It keeps working for a while yet."
		),
	},
	not_configured: {
		tone: "danger",
		title: __("Not connected yet"),
		note: __("Fill in the form below and this site sets itself up."),
	},
	invalid_key: {
		tone: "danger",
		title: __("The key is not valid"),
		note: __("Ask your supplier to re-issue this site's key."),
	},
	suspended: { tone: "danger", title: __("Suspended") },
	expired: { tone: "danger", title: __("Subscription expired") },
	no_credits: {
		tone: "danger",
		title: __("Out of credits"),
		note: __("Buy credits and AI Assist starts answering again straight away."),
	},
	credits_expired: { tone: "danger", title: __("Credits expired") },
	unreachable: {
		tone: "danger",
		title: __("Cannot reach the licence server"),
		note: __("Check this server's outbound internet access, then try again."),
	},
	pending_approval: {
		tone: "warn",
		title: __("Waiting for approval"),
		note: __("This site is registered. Your supplier still has to approve it."),
	},
};

class AIAssistSetup {
	constructor(page) {
		this.page = page;
		this.$body = $(page.body).addClass("ai-setup");
		this.inject_styles();
	}

	async load(recheck = 0) {
		this.$body.html(
			`<div class="ai-s-loading">${__("Checking this site")}...</div>`
		);
		try {
			const { message } = await frappe.call({
				method: "ai_assist.ai.enrol.status",
				args: { recheck: recheck ? 1 : 0 },
			});
			this.state = message;
			this.render();
		} catch (e) {
			this.$body.html(
				`<div class="ai-s-card"><div class="ai-s-note danger">${frappe.utils.escape_html(
					this.clean(e)
				)}</div></div>`
			);
		}
	}

	// A traceback is never an answer. Pull the sentence the server meant to
	// show and nothing else.
	clean(e) {
		try {
			const msgs = JSON.parse(e._server_messages || "[]");
			if (msgs.length) return JSON.parse(msgs[0]).message;
		} catch (err) {
			/* fall through */
		}
		return (e && e.message) || __("Something went wrong. Please try again.");
	}

	status_key() {
		const s = this.state;
		if (!s.connected) return "not_configured";
		return s.licence.reason === "test" ? "ok" : s.licence.reason || (s.licence.ok ? "ok" : "invalid_key");
	}

	render() {
		const s = this.state;
		const key = this.status_key();
		const meta = STATES[key] || { tone: s.licence.ok ? "ok" : "danger", title: key };
		const note = s.licence.message || meta.note || "";

		this.$body.html(`
			<div class="ai-s-wrap">
				${this.banner_html(meta, note)}
				${this.steps_html()}
				${s.connected ? this.access_html() : ""}
				${s.connected ? this.facts_html() : this.form_html()}
			</div>
		`);

		this.bind();
	}

	banner_html(meta, note) {
		return `
			<div class="ai-s-banner ${meta.tone}">
				<div class="ai-s-dot"></div>
				<div>
					<div class="ai-s-title">${frappe.utils.escape_html(meta.title)}</div>
					${note ? `<div class="ai-s-sub">${frappe.utils.escape_html(note)}</div>` : ""}
				</div>
			</div>
		`;
	}

	// Three things have to be true before a question gets an answer. Showing
	// all three, with the one that is not done marked, saves a support call.
	steps_html() {
		const s = this.state;
		const credits = s.licence.credits;
		const steps = [
			{
				done: !!s.connected,
				label: __("This site is registered"),
				value: s.connected ? __("Yes") : __("Not yet"),
			},
			{
				done: !!s.licence.ok,
				label: __("Licence confirmed"),
				value: s.last_confirmed
					? frappe.datetime.str_to_user(s.last_confirmed)
					: __("Not yet"),
			},
			{
				done: credits === null || credits === undefined ? !!s.licence.ok : flt(credits) > 0,
				label: __("Credits available"),
				value:
					credits === null || credits === undefined
						? "-"
						: format_number(flt(credits), null, 2),
			},
		];

		steps.push({
			done: (s.access || {}).status === "Connected",
			label: __("AI can read this site"),
			value: (s.access || {}).status || __("Not yet"),
		});

		return `
			<div class="ai-s-card">
				<div class="ai-s-h2">${__("Checklist")}</div>
				<div class="ai-s-steps">
					${steps
						.map(
							(st) => `
						<div class="ai-s-step ${st.done ? "done" : ""}">
							<span class="ai-s-tick">${st.done ? "&#10003;" : "&#8226;"}</span>
							<span class="ai-s-label">${frappe.utils.escape_html(st.label)}</span>
							<span class="ai-s-value">${frappe.utils.escape_html(String(st.value))}</span>
						</div>`
						)
						.join("")}
				</div>
			</div>
		`;
	}

	form_html() {
		const s = this.state;
		if (!s.can_connect) {
			return `<div class="ai-s-card"><div class="ai-s-note">${__(
				"Ask an administrator to connect this site."
			)}</div></div>`;
		}

		// Nothing was pointed at anything. That is an unfinished install, which
		// is the supplier's to finish, so the page says so rather than asking
		// for an address nobody here should have to know.
		if (!s.configured) {
			return `<div class="ai-s-card"><div class="ai-s-note danger">${__(
				"AI Assist is not finished installing on this site. Ask your supplier to complete the setup."
			)}</div></div>`;
		}

		return `
			<div class="ai-s-card">
				<div class="ai-s-h2">${__("Connect this site")}</div>
				<p class="ai-s-lede">${__(
					"Fill this in once. This site registers itself and sets itself up. There is nothing to copy and nothing to paste."
				)}</p>

				<div class="ai-s-field">
					<label>${__("This site")}</label>
					<div class="ai-s-fixed">${frappe.utils.escape_html(s.site)}</div>
				</div>

				<div class="ai-s-field">
					<label>${__("Enrolment code")}</label>
					<input type="text" class="form-control ai-s-code" autocomplete="off">
					<div class="ai-s-help">${__("Only if your supplier gave you one. Leave it empty otherwise.")}</div>
				</div>

				<div class="ai-s-two">
					<div class="ai-s-field">
						<label>${__("Contact email")}</label>
						<input type="email" class="form-control ai-s-email"
							value="${frappe.utils.escape_html(s.defaults.email || "")}">
					</div>
					<div class="ai-s-field">
						<label>${__("Company")}</label>
						<input type="text" class="form-control ai-s-company"
							value="${frappe.utils.escape_html(s.defaults.company_name || "")}">
					</div>
				</div>

				<button class="btn btn-primary ai-s-connect">${__("Connect This Site")}</button>
			</div>
		`;
	}

	// AI Assist answers questions about this site's data, so it has to be able
	// to read this site. This is where that permission is given, and it is kept
	// separate from registering the site because they fail for different
	// reasons and a person needs to see which one did.
	access_html() {
		const a = this.state.access || {};
		const connected = a.status === "Connected";
		if (connected) {
			return `
				<div class="ai-s-card">
					<div class="ai-s-h2">${__("Data access")}</div>
					<table class="table ai-s-table"><tbody>
						<tr><td class="ai-s-k">${__("Status")}</td><td>${__("Connected")}</td></tr>
						<tr><td class="ai-s-k">${__("This site's address")}</td><td>${frappe.utils.escape_html(
							a.base_url || "-"
						)}</td></tr>
						<tr><td class="ai-s-k">${__("Last checked")}</td><td>${
							a.last_checked ? frappe.datetime.str_to_user(a.last_checked) : "-"
						}</td></tr>
						<tr><td class="ai-s-k">${__("Keys issued")}</td><td>${frappe.utils.escape_html(
							String(a.users || 0)
						)}</td></tr>
					</tbody></table>
					<div class="ai-s-help">${__(
						"Each person who asks a question gets their own key, so answers never show more than that person can already see."
					)}</div>
					${
						this.state.can_connect
							? `<div class="ai-s-buttons"><button class="btn btn-default ai-s-access">${__(
									"Reconnect"
							  )}</button></div>`
							: ""
					}
				</div>
			`;
		}
		if (!this.state.can_connect) {
			return `<div class="ai-s-card"><div class="ai-s-note warn">${__(
				"An administrator still has to give AI Assist access to this site's data."
			)}</div></div>`;
		}
		return `
			<div class="ai-s-card">
				<div class="ai-s-h2">${__("Give AI Assist access to your data")}</div>
				<p class="ai-s-lede">${__(
					"Questions are answered from this site's own records, so AI Assist needs to be able to read them. Leave the key fields empty and this site will issue one itself."
				)}</p>
				${
					a.error
						? `<div class="ai-s-note danger">${frappe.utils.escape_html(a.error)}</div>`
						: ""
				}
				<div class="ai-s-field">
					<label>${__("This site's address")}</label>
					<input type="text" class="form-control ai-s-url"
						value="${frappe.utils.escape_html(a.base_url || this.state.base_url || "")}">
					<div class="ai-s-help">${__(
						"The address AI Assist should reach this site on, as seen from the internet."
					)}</div>
				</div>
				<div class="ai-s-two">
					<div class="ai-s-field">
						<label>${__("API key")} <span class="text-muted">(${__("optional")})</span></label>
						<input type="text" class="form-control ai-s-key" autocomplete="off">
					</div>
					<div class="ai-s-field">
						<label>${__("API secret")} <span class="text-muted">(${__("optional")})</span></label>
						<input type="password" class="form-control ai-s-secret" autocomplete="new-password">
					</div>
				</div>
				<button class="btn btn-primary ai-s-access">${__("Grant Access")}</button>
			</div>
		`;
	}

	facts_html() {
		const s = this.state;
		const l = s.licence;
		const rows = [
			[__("Site"), s.site],
			[__("Plan"), l.plan || "-"],
			[__("Valid until"), l.valid_until ? frappe.datetime.str_to_user(l.valid_until) : "-"],
			[
				__("Credits"),
				l.credits === null || l.credits === undefined
					? "-"
					: format_number(flt(l.credits), null, 2),
			],
			[
				__("Credits valid upto"),
				l.credits_valid_upto ? frappe.datetime.str_to_user(l.credits_valid_upto) : "-",
			],
		];

		return `
			<div class="ai-s-card">
				<div class="ai-s-h2">${__("This site")}</div>
				<table class="table ai-s-table"><tbody>
					${rows
						.map(
							([k, v]) =>
								`<tr><td class="ai-s-k">${frappe.utils.escape_html(
									k
								)}</td><td>${frappe.utils.escape_html(String(v || "-"))}</td></tr>`
						)
						.join("")}
				</tbody></table>
				${
					l.credits_low
						? `<div class="ai-s-note warn">${__(
								"Running low. Top up before it stops answering."
						  )}</div>`
						: ""
				}
				<div class="ai-s-buttons">
					<button class="btn btn-primary ai-s-buy">${__("Purchase Credits")}</button>
					<button class="btn btn-default ai-s-recheck">${__("Check Again")}</button>
					<button class="btn btn-default ai-s-settings">${__("AI Assist Settings")}</button>
				</div>
			</div>
		`;
	}

	bind() {
		this.$body.find(".ai-s-connect").on("click", () => this.connect());
		this.$body.find(".ai-s-access").on("click", () => this.grant_access());
		this.$body.find(".ai-s-recheck").on("click", () => this.load(1));
		this.$body
			.find(".ai-s-buy")
			.on("click", () => frappe.set_route("ai-assist-account", "purchase-credits"));
		this.$body
			.find(".ai-s-settings")
			.on("click", () => frappe.set_route("Form", "AI Assist Settings"));
	}

	async grant_access() {
		const $btn = this.$body.find(".ai-s-access");
		$btn.prop("disabled", true).text(__("Connecting") + "...");
		try {
			const { message } = await frappe.call({
				method: "ai_assist.ai.enrol.grant_access",
				args: {
					base_url: (this.$body.find(".ai-s-url").val() || "").trim(),
					api_key: (this.$body.find(".ai-s-key").val() || "").trim(),
					api_secret: (this.$body.find(".ai-s-secret").val() || "").trim(),
				},
			});
			frappe.show_alert(
				{
					message: message && message.ok
						? __("AI Assist can now read this site.")
						: __("Saved."),
					indicator: "green",
				},
				7
			);
			await this.load();
		} catch (e) {
			$btn.prop("disabled", false).text(__("Grant Access"));
			frappe.msgprint({
				title: __("Could not connect"),
				message: frappe.utils.escape_html(this.clean(e)),
				indicator: "red",
			});
		}
	}

	async connect() {
		const $btn = this.$body.find(".ai-s-connect");

		// A second click while the first is still in flight would enrol twice,
		// and the server refuses the second with an error that reads like a
		// failure. Cheaper to stop it here.
		$btn.prop("disabled", true).text(__("Connecting") + "...");

		try {
			const { message } = await frappe.call({
				method: "ai_assist.ai.enrol.connect",
				args: {
					enrol_key: (this.$body.find(".ai-s-code").val() || "").trim(),
					email: (this.$body.find(".ai-s-email").val() || "").trim(),
					company_name: (this.$body.find(".ai-s-company").val() || "").trim(),
				},
			});
			frappe.show_alert(
				{ message: message.message || __("This site is connected."), indicator: "green" },
				7
			);
			await this.load(1);
		} catch (e) {
			$btn.prop("disabled", false).text(__("Connect This Site"));
			frappe.msgprint({
				title: __("Could not connect"),
				message: frappe.utils.escape_html(this.clean(e)),
				indicator: "red",
			});
		}
	}

	inject_styles() {
		if (document.getElementById("ai-setup-styles")) return;
		const css = `
		.ai-setup .ai-s-wrap { max-width: 760px; margin: 0 auto; padding: 1rem 0 3rem; }
		.ai-setup .ai-s-loading { padding: 3rem; text-align: center; color: var(--text-muted); }
		.ai-setup .ai-s-card { background: var(--card-bg); border: 1px solid var(--border-color);
			border-radius: var(--border-radius-md); padding: 1.25rem 1.5rem; margin-bottom: 1rem; }
		.ai-setup .ai-s-banner { display: flex; gap: .85rem; align-items: flex-start;
			border-radius: var(--border-radius-md); padding: 1rem 1.25rem; margin-bottom: 1rem;
			border: 1px solid var(--border-color); background: var(--card-bg); }
		.ai-setup .ai-s-banner .ai-s-dot { width: 10px; height: 10px; border-radius: 50%;
			margin-top: .45rem; flex: 0 0 10px; background: var(--text-muted); }
		.ai-setup .ai-s-banner.ok .ai-s-dot { background: var(--green-500); }
		.ai-setup .ai-s-banner.warn .ai-s-dot { background: var(--orange-500); }
		.ai-setup .ai-s-banner.danger .ai-s-dot { background: var(--red-500); }
		.ai-setup .ai-s-title { font-weight: 600; font-size: var(--text-lg); }
		.ai-setup .ai-s-sub { color: var(--text-muted); margin-top: .2rem; }
		.ai-setup .ai-s-h2 { font-weight: 600; margin-bottom: .75rem; }
		.ai-setup .ai-s-lede { color: var(--text-muted); margin-bottom: 1.25rem; }
		.ai-setup .ai-s-steps { display: flex; flex-direction: column; gap: .5rem; }
		.ai-setup .ai-s-step { display: flex; align-items: baseline; gap: .6rem;
			color: var(--text-muted); }
		.ai-setup .ai-s-step.done { color: var(--text-color); }
		.ai-setup .ai-s-tick { width: 1rem; text-align: center; color: var(--text-muted); }
		.ai-setup .ai-s-step.done .ai-s-tick { color: var(--green-500); font-weight: 700; }
		.ai-setup .ai-s-label { flex: 1; }
		.ai-setup .ai-s-value { font-family: var(--font-stack-mono, monospace);
			font-size: var(--text-sm); text-align: right; }
		.ai-setup .ai-s-field { margin-bottom: 1rem; }
		.ai-setup .ai-s-field label { display: block; font-size: var(--text-sm);
			color: var(--text-muted); margin-bottom: .3rem; }
		.ai-setup .ai-s-fixed { font-family: var(--font-stack-mono, monospace);
			padding: .4rem 0; }
		.ai-setup .ai-s-help { font-size: var(--text-sm); color: var(--text-muted);
			margin-top: .25rem; }
		.ai-setup .ai-s-two { display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; }
		.ai-setup .ai-s-table td { padding: .45rem .5rem; }
		.ai-setup .ai-s-k { color: var(--text-muted); width: 45%; }
		.ai-setup .ai-s-note { margin-top: .75rem; font-size: var(--text-sm); }
		.ai-setup .ai-s-note.warn { color: var(--orange-600); }
		.ai-setup .ai-s-note.danger { color: var(--red-600); }
		.ai-setup .ai-s-buttons { display: flex; gap: .5rem; flex-wrap: wrap; margin-top: 1rem; }
		@media (max-width: 640px) { .ai-setup .ai-s-two { grid-template-columns: 1fr; } }
		`;
		$("<style id='ai-setup-styles'></style>").text(css).appendTo(document.head);
	}
}
