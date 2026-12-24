// Welcome to AI Assist: the guide somebody lands on after the app is installed.
//
// One page for two readers. Whoever runs the site sees what is left to set up,
// each step with its own button, so that going from "installed" to "my team
// asks the ERP on WhatsApp" never means hunting through menus. Everybody else
// sees what the assistant does for them and where to find it.
//
// Every tick on this page is a fact fetched from the server (ai_assist.guide.state).
// The conversations in the phone are examples, and are labelled as examples:
// they show what an answer looks like, not this site's figures.

frappe.pages["ai-assist-guide"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Welcome to AI Assist"),
		single_column: true,
	});
	wrapper.guide = new AIAssistGuide(page);
};

frappe.pages["ai-assist-guide"].on_page_show = function (wrapper) {
	wrapper.guide && wrapper.guide.load();
};

frappe.pages["ai-assist-guide"].on_page_hide = function (wrapper) {
	wrapper.guide && wrapper.guide.demo_stop();
};

// ── drawings ─────────────────────────────────────────────────────────────
// One stroke style, drawn here, so the page asks nothing of an icon set.
const AIG_ICON = (d, extra) =>
	`<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" ${
		extra || ""
	}>${d}</svg>`;

const AIG_ICONS = {
	spark: AIG_ICON(
		'<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z"/><path d="M19 15l.7 1.8 1.8.7-1.8.7L19 20l-.7-1.8-1.8-.7 1.8-.7L19 15z"/>'
	),
	chat: AIG_ICON('<path d="M21 12a8 8 0 0 1-11.8 7L4 20l1.2-4.6A8 8 0 1 1 21 12z"/>'),
	bolt: AIG_ICON('<path d="M13 3L5 13.5h6L10 21l8-10.5h-6L13 3z"/>'),
	mic: AIG_ICON(
		'<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0"/><path d="M12 17.5V21"/>'
	),
	doc: AIG_ICON(
		'<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5z"/><path d="M14 3v5h5"/><path d="M9 13h6M9 17h4"/>'
	),
	pencil: AIG_ICON(
		'<path d="M4 20h4L19 9a2.1 2.1 0 0 0-3-3L5 17l-1 3z"/><path d="M14.5 7.5l3 3"/>'
	),
	camera: AIG_ICON(
		'<path d="M4 8h3l1.5-2h7L17 8h3v11H4V8z"/><circle cx="12" cy="13.2" r="3.4"/>'
	),
	tool: AIG_ICON(
		'<path d="M14.5 6.5a4 4 0 0 0-5.3 5.3L4 17v3h3l5.2-5.2a4 4 0 0 0 5.3-5.3L15 12l-3-3 2.5-2.5z"/>'
	),
	plug: AIG_ICON(
		'<path d="M9 3v5M15 3v5"/><path d="M7 8h10v3a5 5 0 0 1-10 0V8z"/><path d="M12 16v5"/>'
	),
	shield: AIG_ICON(
		'<path d="M12 3l7 3v5.5c0 4.3-2.9 7.6-7 9.5-4.1-1.9-7-5.2-7-9.5V6l7-3z"/><path d="M9 12l2.2 2.2L15 10.4"/>'
	),
	lock: AIG_ICON(
		'<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>'
	),
	users: AIG_ICON(
		'<circle cx="9" cy="8.5" r="3.2"/><path d="M3 20a6 6 0 0 1 12 0"/><path d="M16 5.6a3.2 3.2 0 0 1 0 5.8"/><path d="M17.5 14.5A6 6 0 0 1 21 20"/>'
	),
	check: AIG_ICON('<path d="M5 12.5l4.5 4.5L19 7.5"/>', 'stroke-width="2.4"'),
	arrow: AIG_ICON('<path d="M5 12h14"/><path d="M13 6l6 6-6 6"/>'),
	phone: AIG_ICON('<rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18.5h2"/>'),
	desk: AIG_ICON('<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>'),
	expand: AIG_ICON('<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>'),
	link: AIG_ICON(
		'<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3A4 4 0 0 0 11 18.7l1-1"/>'
	),
	clock: AIG_ICON('<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>'),
	bell: AIG_ICON(
		'<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15l1.5-2z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>'
	),
	note: AIG_ICON(
		'<path d="M6 3.5h9l3.5 3.5v13.5h-12.5z"/><path d="M15 3.5V7h3.5"/><path d="M9 12h6M9 15.5h6"/>'
	),
	play: '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M8 5.5v13l11-6.5-11-6.5z" fill="currentColor"/></svg>',
	ticks: '<svg viewBox="0 0 18 12" width="15" height="10" aria-hidden="true"><path d="M1 6.5l3 3L10.5 2M7 9.2l.4.3L14 2" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
};

// ── the phone's example conversations ────────────────────────────────────
// Kept short enough to fit the screen without scrolling. Figures are made up.
const AIG_SCENES = [
	{
		id: "ask",
		label: __("Ask"),
		caption: __("Ask for a figure in your own words."),
		steps: [
			{ me: 1, text: __("What is outstanding from Sunrise Traders?") },
			{
				html:
					`<b>${__("Sunrise Traders owes ₹4,82,300")}</b><br>` +
					__("3 unpaid invoices. The oldest is 41 days overdue.") +
					`<div class="aig-rows"><span>SINV-00012</span><span>₹86,400</span><span>SINV-00019</span><span>₹2,10,900</span><span>SINV-00027</span><span>₹1,85,000</span></div>`,
			},
			{ me: 1, text: __("And last month's sales?") },
			{ html: `<b>₹18,40,250</b> ${__("from 212 invoices, up 9% on the month before.")}` },
		],
	},
	{
		id: "voice",
		label: __("Voice note"),
		caption: __("Speak instead of typing, in English or an Indian language."),
		steps: [
			{ me: 1, voice: "0:04" },
			{
				html:
					`<span class="aig-heard">${__("You said")}: “aaj ki sales kitni hui?”</span>` +
					`<b>${__("Aaj ki sales ₹1,26,450 hai")}</b>, ${__("14 invoices se.")}`,
			},
			{ me: 1, voice: "0:03" },
			{
				html:
					`<span class="aig-heard">${__(
						"You said"
					)}: “sabse bada order kiska tha?”</span>` +
					`${__("Sabse bada order")} <b>Mehta & Sons</b> ${__("ka tha: ₹38,900.")}`,
			},
		],
	},
	{
		id: "pdf",
		label: __("Get the PDF"),
		caption: __("Ask for a document and get the document itself."),
		steps: [
			{ me: 1, text: __("Send me the invoice for Sunrise Traders") },
			{
				html: `${__("Here is")} <b>ACC-SINV-2026-00012</b> ${__(
					"for Sunrise Traders, ₹86,400."
				)}`,
			},
			{ file: "ACC-SINV-2026-00012.pdf", meta: __("1 page · PDF · 84 kB") },
			{ me: 1, text: __("Thanks 👍") },
		],
	},
	{
		id: "create",
		label: __("Create"),
		caption: __("Have a draft made. Nothing is created until you say yes."),
		steps: [
			{ me: 1, text: __("Make a quotation for Sunrise: 20 widgets at 450") },
			{
				html:
					`${__("I will create a")} <b>${__("Quotation")}</b> ${__(
						"for Sunrise Traders:"
					)}` +
					`<div class="aig-rows"><span>20 × Widget</span><span>₹450</span><span>${__(
						"Total"
					)}</span><span>₹9,000</span></div>` +
					__("Reply <b>yes</b> to create it."),
			},
			{ me: 1, text: __("yes") },
			{
				html: `${__("Done. Draft")} <b>SAL-QTN-2026-00031</b> ${__(
					"is ready for you to check and submit."
				)}`,
			},
		],
	},
];

class AIAssistGuide {
	constructor(page) {
		this.page = page;
		this.$body = $(page.body).addClass("aig-host");
		this.scene = 0;
		this.timers = [];
		this.inject_styles();
		this.reduced =
			window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
	}

	async load() {
		if (!this.state) {
			this.$body.html(
				`<div class="aig"><div class="aig-loading">${__(
					"Getting things ready"
				)}…</div></div>`
			);
		}
		try {
			const { message } = await frappe.call({ method: "ai_assist.guide.state" });
			this.state = message;
			this.render();
			if (!message.seen) {
				// Shown once is enough: it stops opening itself from here on.
				frappe.call({ method: "ai_assist.guide.seen" });
				if (frappe.boot.ai_assist_guide) frappe.boot.ai_assist_guide.seen = true;
			}
		} catch (e) {
			this.$body.html(
				`<div class="aig"><div class="aig-card aig-error">${frappe.utils.escape_html(
					this.clean(e)
				)}</div></div>`
			);
		}
	}

	clean(e) {
		try {
			const msgs = JSON.parse(e._server_messages || "[]");
			if (msgs.length) return JSON.parse(msgs[0]).message;
		} catch (err) {
			/* fall through */
		}
		return (e && e.message) || __("Something went wrong. Please try again.");
	}

	esc(v) {
		return frappe.utils.escape_html(v == null ? "" : String(v));
	}

	// ── the page ──────────────────────────────────────────────────────────
	render() {
		this.demo_stop();
		this.steps = this.build_steps();
		this.$body.html(`
			<div class="aig">
				${this.hero_html()}
				${this.steps_html()}
				${this.tour_html()}
				${this.places_html()}
				${this.safe_html()}
				${this.foot_html()}
			</div>
		`);
		this.bind();
		this.demo_show(this.scene, true);
	}

	hero_html() {
		const s = this.state;
		// The step the page is pointing at: the first one this person can act
		// on now. Not simply the first that is not done. For somebody who does
		// not run the site, that one is waiting on their administrator and has
		// no button of its own, and the main button came out blank and dead.
		const next = this.steps.find((st) => st.next && st.act && st.cta);
		const hello = s.first_name ? __("Welcome, {0}", [this.esc(s.first_name)]) : __("Welcome");
		const primary = next
			? `<button class="aig-btn aig-btn-primary" data-act="${next.act}">${this.esc(
					next.cta
			  )}${AIG_ICONS.arrow}</button>`
			: `<button class="aig-btn aig-btn-primary" data-act="ask-desk" data-q="${this.esc(
					__("Today's activity")
			  )}">${__("Ask something now")}${AIG_ICONS.arrow}</button>`;
		return `
			<section class="aig-hero">
				<div class="aig-hero-copy">
					<div class="aig-eyebrow">${AIG_ICONS.spark}<span>${hello}</span></div>
					<h1>${__("Your ERP now answers on")} <span class="aig-wa-word">WhatsApp</span></h1>
					<p class="aig-lede">${__(
						"Ask for a figure, send a voice note, get an invoice as a PDF, or have a draft made for you. From your phone, in your own words. The same assistant is on every Desk page too."
					)}</p>
					<div class="aig-cta">
						${primary}
						<button class="aig-btn" data-act="scroll-tour">${__("See what it can do")}</button>
					</div>
					<ul class="aig-points">
						<li>${AIG_ICONS.check}<span>${__("Answers with each person's own permissions")}</span></li>
						<li>${AIG_ICONS.check}<span>${__("Nothing is submitted for you")}</span></li>
						<li>${AIG_ICONS.check}<span>${__("English and Indian languages, typed or spoken")}</span></li>
					</ul>
				</div>
				<div class="aig-hero-demo">
					<div class="aig-phone" aria-label="${__("Example conversation on WhatsApp")}">
						<div class="aig-screen">
							<div class="aig-wa-top">
								<span class="aig-wa-avatar">${AIG_ICONS.spark}</span>
								<span class="aig-wa-who">
									<b>${this.esc(s.company || __("Your company"))}</b>
									<small>${__("AI Assist · online")}</small>
								</span>
							</div>
							<div class="aig-thread" aria-live="off"></div>
							<div class="aig-wa-bar">
								<span class="aig-wa-input">${__("Message")}</span>
								<span class="aig-wa-mic">${AIG_ICONS.mic}</span>
							</div>
						</div>
					</div>
					<div class="aig-scenes" role="tablist" aria-label="${__("Examples")}">
						${AIG_SCENES.map(
							(sc, i) =>
								`<button type="button" role="tab" class="aig-scene" data-scene="${i}" aria-selected="${
									i === this.scene
								}">${this.esc(sc.label)}</button>`
						).join("")}
					</div>
					<div class="aig-caption"><span class="aig-caption-text"></span><span class="aig-example">${__(
						"Example"
					)}</span></div>
				</div>
			</section>
		`;
	}

	// What is left to do, for the person looking. Each step is a fact plus one button.
	build_steps() {
		const s = this.state;
		const wa = s.whatsapp || {};
		const svc = s.service || {};
		const ready = !!(svc.connected && svc.ok);
		const asked = !!(s.asked && (s.asked.desk || s.asked.whatsapp));
		const steps = [];

		if (s.admin) {
			steps.push({
				id: "connect",
				title: __("Connect this site"),
				text: ready
					? svc.credits == null
						? __("Connected and working.")
						: __("Connected, with {0} credits ready to use.", [
								format_number(svc.credits, null, 0),
						  ])
					: svc.connected
					? __("Connected, but it cannot answer yet. Setup & Status says why.")
					: __(
							"One form, under a minute. Your free trial credits are loaded as soon as it connects."
					  ),
				state: ready ? "done" : svc.connected ? "warn" : "todo",
				act: "open-setup",
				cta: svc.connected ? __("Open Setup & Status") : __("Connect now"),
			});
			steps.push({
				id: "link",
				title: wa.linked ? __("Your WhatsApp number") : __("Get WhatsApp answering"),
				text: wa.linked
					? wa.replies
						? wa.shared
							? __(
									"You are using the shared number, {0}. Each person joins it once with your link.",
									[wa.number]
							  )
							: __("{0} is linked and answering.", [wa.number || __("Your number")])
						: __("{0} is linked, but the assistant is switched off for it.", [
								wa.number || __("Your number"),
						  ])
					: __(
							"One press: a WhatsApp number that answers now, your team added from their user profiles, and each person emailed the link that opens the chat. Nothing to scan."
					  ),
				state: wa.linked ? (wa.replies ? "done" : "warn") : "todo",
				act: wa.linked ? "turn-on" : "setup-wa",
				cta: wa.linked ? __("Switch it on") : __("Set up WhatsApp"),
				// Offered beside it, not in place of it: a number of your own
				// is still the one with your name on it.
				more: wa.linked
					? null
					: { act: "link-wa", label: __("Link my own number instead") },
				needs: ready ? "" : __("Connect this site first"),
			});
			steps.push({
				id: "team",
				title: __("Add your team"),
				text:
					wa.team > 0
						? wa.team === 1
							? __("1 person can ask on WhatsApp. Add everyone who should.")
							: __("{0} people can ask on WhatsApp.", [wa.team])
						: __(
								"The assistant answers only the numbers on your list, each as their own ERP user. Start with your own."
						  ),
				state: wa.team > 0 ? "done" : "todo",
				// With a number in place the same press adds the team from
				// their user profiles and sends each of them the link.
				act: wa.linked ? "setup-wa" : "add-member",
				cta: wa.linked
					? wa.team > 0
						? __("Add and invite people")
						: __("Add your team")
					: wa.team > 0
					? __("Add another")
					: __("Add a person"),
				more: wa.linked
					? { act: "add-member", label: __("Add one by hand") }
					: wa.team > 0
					? { act: "open-team", label: __("View the list") }
					: null,
			});
		} else {
			steps.push({
				id: "ready",
				title: __("AI Assist is switched on"),
				text: ready
					? __("It is connected and ready for your questions.")
					: __(
							"Your administrator is still setting it up. You will be able to ask as soon as that is done."
					  ),
				state: ready ? "done" : "wait",
			});
			steps.push({
				id: "onlist",
				title: __("Your number is on the WhatsApp list"),
				text: wa.on_team
					? wa.number
						? __("You can message {0} from your phone.", [wa.number])
						: __("You are on the list. The company number is being linked.")
					: __(
							"Ask your administrator to add your WhatsApp number. Until then you can ask from any Desk page."
					  ),
				state: wa.on_team ? "done" : "wait",
			});
		}

		steps.push({
			id: "ask",
			title: __("Ask your first question"),
			text: asked
				? __("Done. Ask again whenever you need a figure, a document or a draft.")
				: wa.link
				? __("Say hello on WhatsApp, or ask here on the Desk. Try “Today's activity”.")
				: __("Ask here on the Desk. Try “Today's activity”."),
			state: asked ? "done" : "todo",
			act: wa.link ? "ask-wa" : "ask-desk",
			cta: wa.link ? __("Ask on WhatsApp") : __("Ask here"),
			q: __("Today's activity"),
			more: wa.link
				? { act: "ask-desk", label: __("Ask here instead"), q: __("Today's activity") }
				: null,
			needs: ready ? "" : s.admin ? __("Connect this site first") : __("Waiting for setup"),
		});

		// The first thing still to do is the one the page points at.
		const next = steps.find((st) => st.state !== "done" && st.state !== "wait" && !st.needs);
		if (next) next.next = true;
		return steps;
	}

	steps_html() {
		const done = this.steps.filter((st) => st.state === "done").length;
		const total = this.steps.length;
		const all = done === total;
		const chip = {
			done: __("Done"),
			warn: __("Needs a look"),
			wait: __("Waiting"),
		};
		return `
			<section class="aig-section">
				<div class="aig-head">
					<div>
						<h2>${all ? __("You are all set") : __("Get going")}</h2>
						<p>${
							all
								? __(
										"Everything is in place. Your team can ask from WhatsApp and from the Desk."
								  )
								: this.state.admin
								? __(
										"A few steps from installed to answering your team on WhatsApp."
								  )
								: __("Where things stand for you.")
						}</p>
					</div>
					<div class="aig-progress" role="img" aria-label="${__("{0} of {1} done", [done, total])}">
						<div class="aig-progress-bar"><span style="width:${Math.round(
							(done / total) * 100
						)}%"></span></div>
						<small>${__("{0} of {1} done", [done, total])}</small>
					</div>
				</div>
				<ol class="aig-steps">
					${this.steps
						.map((st, i) => {
							const locked = !!st.needs && st.state !== "done";
							return `
						<li class="aig-step ${st.state} ${st.next ? "next" : ""} ${locked ? "locked" : ""}">
							<span class="aig-step-mark">${st.state === "done" ? AIG_ICONS.check : i + 1}</span>
							<div class="aig-step-body">
								<div class="aig-step-title">${this.esc(st.title)}${
								chip[st.state]
									? `<span class="aig-chip ${st.state}">${chip[st.state]}</span>`
									: ""
							}${
								st.next ? `<span class="aig-chip next">${__("Next")}</span>` : ""
							}</div>
								<div class="aig-step-text">${this.esc(st.text)}</div>
							</div>
							<div class="aig-step-act">
								${
									locked
										? `<span class="aig-locked">${AIG_ICONS.lock}${this.esc(
												st.needs
										  )}</span>`
										: st.act && (st.state !== "done" || st.id === "team")
										? `<button class="aig-btn ${
												st.next ? "aig-btn-primary" : ""
										  }" data-act="${st.act}" ${
												st.q ? `data-q="${this.esc(st.q)}"` : ""
										  }>${this.esc(st.cta)}</button>`
										: ""
								}
								${
									st.more && !locked
										? `<button class="aig-link" data-act="${st.more.act}" ${
												st.more.q ? `data-q="${this.esc(st.more.q)}"` : ""
										  }>${this.esc(st.more.label)}</button>`
										: ""
								}
							</div>
						</li>`;
						})
						.join("")}
				</ol>
			</section>
		`;
	}

	tour_html() {
		const s = this.state;
		const both = __("WhatsApp and Desk");
		const cards = [
			{
				icon: "chat",
				hue: "violet",
				where: both,
				title: __("Ask in your own words"),
				text: __(
					"Sales, stock, money owed, who bought what. You get the answer and the documents behind it."
				),
				q: __("Outstanding receivables"),
			},
			{
				icon: "bolt",
				hue: "amber",
				where: both,
				title: __("Instant answers"),
				text: __(
					"The everyday questions come back in under a second: today's activity, low stock, what is overdue."
				),
				q: __("Today's activity"),
			},
			{
				icon: "mic",
				hue: "green",
				where: both,
				title: __("Speak, don't type"),
				text: __(
					"Send a voice note in English, Hindi, Gujarati, Marathi, Tamil and more. Mix them if you like."
				),
				q: "",
				hint: __("On WhatsApp: hold the mic and ask."),
			},
			{
				icon: "doc",
				hue: "rose",
				where: __("WhatsApp"),
				title: __("Get the document itself"),
				text: __(
					"“Send me invoice 123.” The PDF arrives in the chat, in your usual print format, if you may print it."
				),
				q: "",
				hint: __("On WhatsApp: “Send me the invoice for …”"),
			},
			{
				icon: "pencil",
				hue: "mint",
				where: both,
				title: __("Have a draft made"),
				text: __(
					"Quotations, invoices, orders, payments. It prepares the draft; a person checks and submits it."
				),
				q: __("Create a sales invoice"),
				tab: "cowork",
			},
			{
				icon: "camera",
				hue: "sky",
				where: __("Desk"),
				title: __("Read a bill or receipt"),
				text: __(
					"Upload a photo or PDF of a supplier bill and get it filled in as a draft, ready to check."
				),
				q: "",
				tab: "cowork",
				hint: __("In CoWork: press the paperclip."),
			},
		];
		if (s.admin) {
			cards.push({
				icon: "tool",
				wide: 1,
				hue: "violet",
				where: __("Administrators"),
				title: __("Change the ERP by asking"),
				text: __(
					"A field, a workflow, a report. Builder stages the change for you to review, apply and take back."
				),
				q: __("Add a field to Sales Invoice"),
				tab: "builder",
			});
			cards.push({
				icon: "plug",
				wide: 1,
				hue: "sky",
				where: __("Administrators"),
				title: __("Use your ERP from Claude or ChatGPT (MCP)"),
				text: __(
					"An MCP connector: people query this site from the assistant they already use. It runs on your site and uses no credits."
				),
				act: "open-setup",
				cta: __("Open the connector"),
			});
			cards.push({
				icon: "clock",
				hue: "green",
				where: __("WhatsApp"),
				title: __("Briefings, without asking"),
				text: __(
					"Write a question once and choose when. The answer arrives on that person's WhatsApp every morning, week or month."
				),
				act: "open-briefings",
				cta: __("Set up a briefing"),
			});
			cards.push({
				icon: "bell",
				hue: "amber",
				where: __("WhatsApp"),
				title: __("Alerts the moment it happens"),
				text: __(
					"A large order submitted, an invoice cancelled, a new lead. The right people are told on WhatsApp. No credits are used."
				),
				act: "open-alerts",
				cta: __("Set up an alert"),
			});
			cards.push({
				icon: "note",
				hue: "mint",
				where: both,
				title: __("Teach it your business"),
				text: __(
					"Your year, your price lists, what things are called here. Write it down once and every answer takes it into account."
				),
				act: "open-notes",
				cta: __("Write a note"),
			});
		}
		return `
			<section class="aig-section" id="aig-tour">
				<div class="aig-head">
					<div>
						<h2>${__("What you can do")}</h2>
						<p>${__(
							"One assistant that knows your ERP. Press “Try it” and the question is typed in for you."
						)}</p>
					</div>
				</div>
				<div class="aig-grid">
					${cards
						.map(
							(c) => `
						<article class="aig-tile aig-${c.hue} ${c.wide ? "aig-wide" : ""}">
							<div class="aig-tile-top">
								<span class="aig-tile-icon">${AIG_ICONS[c.icon]}</span>
								<span class="aig-where">${this.esc(c.where)}</span>
							</div>
							<h3>${this.esc(c.title)}</h3>
							<p>${this.esc(c.text)}</p>
							<div class="aig-tile-foot">
								${
									c.act
										? `<button class="aig-try" data-act="${c.act}">${this.esc(
												c.cta
										  )}${AIG_ICONS.arrow}</button>`
										: c.q
										? `<button class="aig-try" data-act="ask-desk" data-tab="${
												c.tab || "chat"
										  }" data-q="${this.esc(c.q)}">${__(
												"Try it"
										  )}: “${this.esc(c.q)}”${AIG_ICONS.arrow}</button>`
										: `<span class="aig-hint">${this.esc(c.hint || "")}</span>`
								}
							</div>
						</article>`
						)
						.join("")}
				</div>
			</section>
		`;
	}

	places_html() {
		const wa = this.state.whatsapp || {};
		const waBody = wa.link
			? `<p>${__(
					"Save this number and message it like any other contact. Send menu for a short list to pick from by number."
			  )}</p>
				<div class="aig-number">${this.esc(wa.number)}</div>
				<button class="aig-btn aig-btn-wa" data-act="ask-wa">${__("Say hello")}</button>`
			: this.state.admin
			? `<p>${__(
					"Your team asks from the app they already have open all day. Link your number to switch it on."
			  )}</p>
				<button class="aig-btn aig-btn-wa" data-act="${wa.linked ? "add-member" : "link-wa"}">${
					wa.linked ? __("Add a person") : __("Link WhatsApp")
			  }</button>`
			: wa.on_team
			? `<p>${__(
					"Your number is on the list. As soon as the company number is linked, you can ask from the app you already have open all day."
			  )}</p>`
			: `<p>${__(
					"Once your administrator adds your number, you can ask from the app you already have open all day."
			  )}</p>`;
		return `
			<section class="aig-section">
				<div class="aig-head"><div>
					<h2>${__("Three places, one assistant")}</h2>
					<p>${__("It knows the same things and follows the same rules wherever you ask.")}</p>
				</div></div>
				<div class="aig-places">
					<div class="aig-place aig-place-wa">
						<span class="aig-place-icon">${AIG_ICONS.phone}</span>
						<h3>${__("On WhatsApp")}</h3>
						${waBody}
					</div>
					<div class="aig-place">
						<span class="aig-place-icon">${AIG_ICONS.desk}</span>
						<h3>${__("On every Desk page")}</h3>
						<p>${__(
							"The round button at the bottom right of any page. It can open the right list or report for you. Press the bolt beside the box, or type / in it, for shortcuts: the ready-made answers, and any request you save to ask again."
						)}</p>
						<button class="aig-btn" data-act="ask-desk" data-q="">${__("Open it")}<kbd>Alt + A</kbd></button>
					</div>
					<div class="aig-place">
						<span class="aig-place-icon">${AIG_ICONS.expand}</span>
						<h3>${__("As a full page")}</h3>
						<p>${__(
							"Room for longer work, with the ready-made questions for each department down the side."
						)}</p>
						<a class="aig-btn" href="/assist" target="_blank" rel="noopener">${__("Open the full page")}</a>
					</div>
				</div>
			</section>
		`;
	}

	safe_html() {
		const items = [
			[
				"shield",
				__("Your permissions, always"),
				__("A question is answered with the permissions of whoever asked it, never more."),
			],
			[
				"pencil",
				__("Drafts, not submissions"),
				__("Invoices, payments and orders are made as drafts. A person submits them."),
			],
			[
				"users",
				__("Only your team on WhatsApp"),
				__("A number that is not on your list gets no answers, however it asks."),
			],
			[
				"chat",
				__("It asks before it creates"),
				__("On WhatsApp it reads back what it is about to create and waits for your yes."),
			],
		];
		return `
			<section class="aig-section">
				<div class="aig-head"><div>
					<h2>${__("Built to be safe with your books")}</h2>
				</div></div>
				<div class="aig-safe">
					${items
						.map(
							(it) =>
								`<div class="aig-safe-item"><span>${
									AIG_ICONS[it[0]]
								}</span><div><b>${this.esc(it[1])}</b><p>${this.esc(
									it[2]
								)}</p></div></div>`
						)
						.join("")}
				</div>
			</section>
		`;
	}

	foot_html() {
		const admin = this.state.admin;
		return `
			<footer class="aig-foot">
				<span>${__("This guide stays under AI Assist → Start Here.")}</span>
				<span class="aig-foot-links">
					${admin ? `<a href="/app/ai-assist-setup">${__("Setup & Status")}</a>` : ""}
					${admin ? `<a href="/app/ai-assist-account">${__("Account & Credits")}</a>` : ""}
					${admin ? `<a href="/app/ai-assist-whatsapp-team-member">${__("WhatsApp team list")}</a>` : ""}
					<a href="/assist" target="_blank" rel="noopener">${__("Open AI Assist")}</a>
				</span>
			</footer>
		`;
	}

	// ── buttons ───────────────────────────────────────────────────────────
	bind() {
		const me = this;
		this.$body.find("[data-act]").on("click", function () {
			const $b = $(this);
			me.act($b.attr("data-act"), $b);
		});
		this.$body.find(".aig-scene").on("click", function () {
			me.paused_until = Date.now() + 20000;
			me.demo_show(cint($(this).attr("data-scene")), true);
		});
	}

	act(name, $b) {
		const q = $b.attr("data-q") || "";
		const tab = $b.attr("data-tab") || "chat";
		if (name === "open-setup") return frappe.set_route("ai-assist-setup");
		if (name === "open-team")
			return frappe.set_route("List", "AI Assist WhatsApp Team Member");
		if (name === "open-briefings") return frappe.set_route("List", "AI Assist Briefing");
		if (name === "open-alerts") return frappe.set_route("List", "AI Assist Alert");
		if (name === "open-notes") return frappe.set_route("List", "AI Assist Note");
		if (name === "scroll-tour") {
			const el = document.getElementById("aig-tour");
			if (el)
				el.scrollIntoView({ behavior: this.reduced ? "auto" : "smooth", block: "start" });
			return;
		}
		if (name === "ask-desk") return this.ask_here(q, tab);
		if (name === "ask-wa") return this.hello_dialog();
		if (name === "link-wa") return this.link_whatsapp($b);
		if (name === "setup-wa") return this.setup_whatsapp($b);
		if (name === "turn-on") return this.turn_on($b);
		if (name === "add-member") return this.add_member();
	}

	// Opens the assistant on this page with the question typed in, not sent:
	// the person presses Enter, so nothing is spent by clicking around a guide.
	ask_here(q, tab) {
		if (window.aiAssist && window.aiAssist.ask) return window.aiAssist.ask(q, tab);
		window.open("/assist", "_blank", "noopener");
	}

	hello_dialog() {
		const wa = this.state.whatsapp || {};
		const d = new frappe.ui.Dialog({
			title: __("Ask on WhatsApp"),
			fields: [{ fieldtype: "HTML", fieldname: "body" }],
		});
		d.fields_dict.body.$wrapper.html(`
			<div class="aig-dialog">
				${
					wa.qr
						? `<img class="aig-qr" src="${wa.qr}" width="200" height="200" alt="${__(
								"Code that opens the chat"
						  )}">`
						: ""
				}
				<div class="aig-number">${this.esc(wa.number)}</div>
				<p>${
					wa.shared
						? __(
								"Scan with your phone's camera. WhatsApp opens with a join message already typed: send it once, and this number knows you belong to this company."
						  )
						: __(
								"Scan with your phone's camera to open the chat, or save the number as a contact."
						  )
				}</p>
				<a class="aig-btn aig-btn-wa" href="${this.esc(wa.link)}" target="_blank" rel="noopener">${__(
			"Open WhatsApp on this computer"
		)}</a>
				<p class="aig-small">${__(
					"Then ask anything. Try “Today's activity”, or hold the mic and say it."
				)}</p>
			</div>`);
		d.show();
	}

	// One press for the whole of it: a number that answers, the team added from
	// their user profiles, and each person emailed their link. The administrator
	// is shown what will happen, and who to, before anything does.
	async setup_whatsapp($b) {
		const ONBOARD = "ai_assist.whatsapp.onboard.";
		$b.prop("disabled", true);
		let plan;
		try {
			plan = (await frappe.call({ method: ONBOARD + "plan", freeze: true })).message || {};
		} catch (e) {
			return;
		} finally {
			$b.prop("disabled", false);
		}
		const number = plan.number || {};
		const me = plan.me || {};
		const people = plan.people || [];
		if (number.kind === "none") {
			frappe.msgprint({
				title: __("No number to use yet"),
				indicator: "orange",
				message: __(
					"There is no shared number to use just now. Link your own number with “Link my own number instead”, and press this again to add your team."
				),
			});
			return;
		}
		const has_number = number.kind === "own" || number.kind === "shared";
		// Nothing to choose: straight to who has arrived.
		if (has_number && !people.length && !me.needs_number && number.answers !== false) {
			let now;
			try {
				now = (await frappe.call({ method: ONBOARD + "progress" })).message || {};
			} catch (e) {
				return;
			}
			return this.waiting_dialog(now, { without: plan.without_a_number || [] });
		}

		const about = {
			own: number.answers
				? __("Your own number, {0}, is linked and answering.", [this.esc(number.number)])
				: __(
						"Your own number, {0}, is linked. The assistant will be switched on for it.",
						[this.esc(number.number)]
				  ),
			shared: __("You are using the shared number, {0}.", [this.esc(number.number)]),
			shared_to_start: __(
				"A shared WhatsApp number will be switched on for this site. There is nothing to scan and no spare phone is needed."
			),
		}[number.kind];
		const caveats =
			number.kind === "shared_to_start"
				? `<ul class="aig-howto">
					<li>${__(
						"Each person sends a join code to it once, from their own phone. Their link types it for them."
					)}</li>
					<li>${__(
						"It only replies. Briefings and alerts, which start a conversation, need a number of your own. You can link one at any time."
					)}</li>
					<li>${__(
						"The chat shows the shared number's name, so every answer starts with this site's address."
					)}</li>
				</ul>`
				: "";
		const without = (plan.without_a_number || []).length
			? `<p class="text-muted">${__(
					"No usable Mobile No on the user profile of: {0}. Add it on their user and press this again.",
					[this.esc(plan.without_a_number.join(", "))]
			  )}</p>`
			: "";
		const fields = [
			{
				fieldtype: "HTML",
				options: `<div class="aig-dialog aig-dialog-left"><p><b>${about}</b></p>${caveats}</div>`,
			},
		];
		if (me.administrator)
			fields.push({
				fieldtype: "HTML",
				options: `<p class="text-muted">${__(
					"You are signed in as Administrator, who is never answered on a phone. To ask on WhatsApp yourself, sign in as your own user and add your number."
				)}</p>`,
			});
		if (me.needs_number)
			fields.push({
				fieldtype: "Data",
				fieldname: "my_number",
				label: __("Your own WhatsApp number"),
				description: __(
					"With the country code, for example 91 98765 43210. Leave it empty to add yourself later."
				),
			});
		if (people.length) {
			fields.push({
				fieldtype: "HTML",
				options: `<p class="text-muted">${__(
					"These people have a Mobile No on their user profile and are not on the WhatsApp list yet. Each is answered as their own ERP user. Untick anyone who should not be."
				)}</p>`,
			});
			fields.push({
				fieldname: "users",
				fieldtype: "MultiCheck",
				columns: 1,
				options: people.map((p) => ({
					label: `${this.esc(p.member_name)}${
						p.you ? " (" + __("you") + ")" : ""
					} · ${this.esc(p.phone)} · ${
						p.can_give_tasks ? __("questions and tasks") : __("questions only")
					}`,
					value: p.user,
					checked: 1,
				})),
			});
		}
		if (without) fields.push({ fieldtype: "HTML", options: without });
		if (plan.can_email)
			fields.push({
				fieldtype: "Check",
				fieldname: "send_email",
				label: __("Email each person the link that opens the chat"),
				default: 1,
			});
		else
			fields.push({
				fieldtype: "HTML",
				options: `<p class="text-muted">${__(
					"Email is not set up on this site, so nobody will be emailed. You will get the link to send them yourself."
				)}</p>`,
			});

		const d = new frappe.ui.Dialog({
			title: __("Set up WhatsApp for your team"),
			fields,
			primary_action_label: has_number ? __("Add And Invite") : __("Set Up WhatsApp"),
			primary_action: async (v) => {
				d.disable_primary_action();
				let res;
				try {
					res =
						(
							await frappe.call({
								method: ONBOARD + "run",
								args: {
									users: v.users || [],
									my_number: v.my_number || "",
									send_email: plan.can_email && v.send_email ? 1 : 0,
								},
								freeze: true,
								freeze_message: __("Setting up") + "…",
							})
						).message || {};
				} catch (e) {
					d.enable_primary_action();
					return;
				}
				d.hide();
				this.waiting_dialog(res, { without: plan.without_a_number || [], ran: true });
			},
		});
		d.show();
	}

	// Who has arrived and who has not. Redraws itself while it is open.
	waiting_dialog(res, extra) {
		const ONBOARD = "ai_assist.whatsapp.onboard.";
		extra = extra || {};
		const d = new frappe.ui.Dialog({
			title: __("WhatsApp is ready"),
			fields: [{ fieldtype: "HTML", fieldname: "body" }],
			primary_action_label: __("Copy The Link"),
			primary_action: () => frappe.utils.copy_to_clipboard(res.link),
		});
		const said = [];
		if (extra.ran) {
			if ((res.added || []).length)
				said.push(
					res.added.length === 1
						? __("1 person added to the list.")
						: __("{0} people added to the list.", [res.added.length])
				);
			if (res.emailed)
				said.push(
					res.emailed === 1
						? __("1 person emailed their link.")
						: __("{0} people emailed their link.", [res.emailed])
				);
			if (res.email_problem) said.push(this.esc(res.email_problem));
			(res.skipped || []).forEach((sk) =>
				said.push(
					`<b>${this.esc(sk.member_name)}</b> ${__("was not added")}: ${this.esc(
						sk.why
					)}`
				)
			);
		}
		const people_html = (now) => {
			const people = now.people || [];
			if (!people.length)
				return `<p class="aig-small">${__(
					"Nobody is on the WhatsApp list yet, so nobody will be answered. Add people from the guide."
				)}</p>`;
			const here = now.kind === "shared" ? __("Joined") : __("Has written");
			return `
				<div class="aig-wait-count">${__("{0} of {1} here", [now.arrived || 0, people.length])}</div>
				<div class="aig-wait">${people
					.map(
						(p) => `<div class="aig-wait-row ${p.arrived ? "is-here" : ""}">
							<span>${this.esc(p.member_name)}${p.you ? " (" + __("you") + ")" : ""}</span>
							<span>${p.arrived ? here : p.emailed ? __("Waiting · link emailed") : __("Waiting")}</span>
						</div>`
					)
					.join("")}</div>`;
		};
		const draw = (now) => {
			const waiting = (now.people || []).some((p) => !p.arrived);
			d.fields_dict.body.$wrapper.html(`
				<div class="aig-dialog">
					${
						now.qr
							? `<img class="aig-qr" src="${
									now.qr
							  }" width="180" height="180" alt="${__("Code that opens the chat")}">`
							: ""
					}
					<div class="aig-number">${this.esc(now.number)}</div>
					<p>${
						now.kind === "shared"
							? __(
									"Scan this with your own phone to join now. Each person opens their link and sends the message it types: {0}",
									[`<b>${this.esc(now.join_message)}</b>`]
							  )
							: __(
									"Scan this with your own phone to open the chat. Each person opens their link and says hi."
							  )
					}</p>
					${said.length ? `<p class="aig-small">${said.join("<br>")}</p>` : ""}
					${people_html(now)}
					${
						now.can_email && waiting
							? `<button class="btn btn-default btn-sm aig-remind" type="button">${__(
									"Email those still waiting"
							  )}</button>`
							: ""
					}
					<p class="aig-small">${__("Then they just ask, by text or voice note. For example: {0}", [
						(now.first_questions || []).map((q) => `“${this.esc(q)}”`).join(", "),
					])}</p>
					${
						(extra.without || []).length
							? `<p class="aig-small">${__(
									"Not added, because there is no usable Mobile No on their user profile: {0}.",
									[this.esc(extra.without.join(", "))]
							  )}</p>`
							: ""
					}
				</div>`);
			d.fields_dict.body.$wrapper.find(".aig-remind").on("click", async (ev) => {
				// An arrow function, so that `this` is still the page: the
				// button is what was pressed. Written the other way, a problem
				// sending the emails was itself an error and nothing was shown.
				const pressed = $(ev.currentTarget);
				pressed.prop("disabled", true);
				try {
					const r = (await frappe.call({ method: ONBOARD + "remind" })).message || {};
					frappe.show_alert({
						message: r.email_problem
							? this.esc(r.email_problem)
							: r.emailed
							? __("{0} emailed again.", [r.emailed])
							: __("Everyone waiting was emailed in the last hour."),
						indicator: r.emailed ? "green" : "orange",
					});
					res = Object.assign(res, r);
					draw(res);
				} catch (e) {
					pressed.prop("disabled", false);
				}
			});
		};
		draw(res);
		d.show();
		// A look every ten seconds, for a quarter of an hour at most.
		let looks = 0;
		const poll = setInterval(async () => {
			looks += 1;
			if (looks > 90) return clearInterval(poll);
			try {
				const now = (await frappe.call({ method: ONBOARD + "progress" })).message || {};
				res = Object.assign(res, now);
				draw(res);
				if ((now.people || []).length && now.people.every((p) => p.arrived))
					clearInterval(poll);
			} catch (e) {
				clearInterval(poll);
			}
		}, 10000);
		d.onhide = () => {
			clearInterval(poll);
			this.load();
		};
	}

	async link_whatsapp($b) {
		$b.prop("disabled", true);
		let res;
		try {
			res =
				(
					await frappe.call({
						method: "ai_assist.guide.link_whatsapp",
						freeze: true,
						freeze_message: __("Starting") + "…",
					})
				).message || {};
		} catch (e) {
			$b.prop("disabled", false);
			return;
		}
		$b.prop("disabled", false);
		if (res.connected) return this.load();
		if (!res.qr_image) {
			frappe.msgprint({
				title: __("Could not start linking"),
				indicator: "orange",
				message: __("No code came back. Please try again in a minute."),
			});
			return;
		}
		const d = new frappe.ui.Dialog({
			title: __("Link your WhatsApp number"),
			fields: [{ fieldtype: "HTML", fieldname: "body" }],
			primary_action_label: __("Done"),
			primary_action: () => d.hide(),
		});
		d.fields_dict.body.$wrapper.html(`
			<div class="aig-dialog">
				<img class="aig-qr" src="${this.esc(res.qr_image)}" width="232" height="232" alt="${__(
			"Code to scan with WhatsApp"
		)}">
				<ol class="aig-howto">
					<li>${__("Open WhatsApp on the phone with your business number.")}</li>
					<li>${__("Go to Settings → Linked Devices → Link a Device.")}</li>
					<li>${__("Point the phone at this code.")}</li>
				</ol>
				<p class="aig-small">${__("This window closes by itself when the scan goes through.")}</p>
			</div>`);
		d.show();
		const poll = setInterval(async () => {
			try {
				const r =
					(
						await frappe.call({
							method: "ai_assist.guide.whatsapp_linked",
							args: { instance: res.instance },
						})
					).message || {};
				if (r.connected) {
					clearInterval(poll);
					d.hide();
					frappe.show_alert({ message: __("WhatsApp is linked"), indicator: "green" });
				}
			} catch (e) {
				clearInterval(poll);
			}
		}, 3000);
		d.onhide = () => {
			clearInterval(poll);
			this.load();
		};
	}

	async turn_on($b) {
		const inst = (this.state.whatsapp || {}).instance;
		if (!inst) return;
		$b.prop("disabled", true);
		try {
			await frappe.call({
				method: "ai_assist.guide.answer_with_ai",
				args: { instance: inst },
			});
			frappe.show_alert({
				message: __("The assistant now answers this number"),
				indicator: "green",
			});
		} finally {
			this.load();
		}
	}

	add_member() {
		const d = new frappe.ui.Dialog({
			title: __("Add a person to the WhatsApp list"),
			fields: [
				{
					fieldtype: "Data",
					fieldname: "member_name",
					label: __("Name"),
					reqd: 1,
					default: frappe.session.user_fullname,
				},
				{
					fieldtype: "Data",
					fieldname: "phone",
					label: __("WhatsApp number"),
					reqd: 1,
					description: __("With the country code, for example 91 98765 43210."),
				},
				{
					fieldtype: "Link",
					fieldname: "user",
					label: __("Answers as (ERP user)"),
					options: "User",
					reqd: 1,
					default: frappe.session.user,
					description: __("They see and create only what this user may."),
				},
				{
					fieldtype: "Check",
					fieldname: "allow_create",
					label: __("Can give tasks"),
					default: 1,
					description: __(
						"On: drafts are made for them when they ask. Off: questions only."
					),
				},
			],
			primary_action_label: __("Add"),
			primary_action: async (v) => {
				d.disable_primary_action();
				try {
					await frappe.call({
						method: "frappe.client.insert",
						args: {
							doc: Object.assign(
								{ doctype: "AI Assist WhatsApp Team Member", enabled: 1 },
								v
							),
						},
					});
					d.hide();
					frappe.show_alert({
						message: __("{0} can now ask on WhatsApp", [this.esc(v.member_name)]),
						indicator: "green",
					});
					this.load();
				} catch (e) {
					d.enable_primary_action();
				}
			},
		});
		d.show();
	}

	// ── the phone ─────────────────────────────────────────────────────────
	demo_stop() {
		this.timers.forEach(clearTimeout);
		this.timers = [];
	}

	later(fn, ms) {
		this.timers.push(setTimeout(fn, ms));
	}

	bubble_html(st) {
		const now = "10:42";
		const meta = `<span class="aig-meta">${now}${st.me ? AIG_ICONS.ticks : ""}</span>`;
		if (st.voice) {
			const bars = [
				5, 9, 14, 8, 12, 17, 10, 6, 13, 16, 9, 5, 11, 15, 8, 12, 6, 10, 14, 7, 4, 9, 6,
			]
				.map((h) => `<i style="height:${h}px"></i>`)
				.join("");
			return `<div class="aig-b me aig-voice"><span class="aig-play">${AIG_ICONS.play}</span><span class="aig-wave">${bars}</span><span class="aig-len">${st.voice}</span>${meta}</div>`;
		}
		if (st.file) {
			return `<div class="aig-b bot aig-file"><span class="aig-file-icon">PDF</span><span class="aig-file-name"><b>${this.esc(
				st.file
			)}</b><small>${this.esc(st.meta)}</small></span>${meta}</div>`;
		}
		const inner = st.html || this.esc(st.text);
		return `<div class="aig-b ${
			st.me ? "me" : "bot"
		}"><span class="aig-b-text">${inner}</span>${meta}</div>`;
	}

	demo_show(index, restart) {
		this.demo_stop();
		const $thread = this.$body.find(".aig-thread");
		if (!$thread.length) return;
		this.scene = index % AIG_SCENES.length;
		const scene = AIG_SCENES[this.scene];
		this.$body
			.find(".aig-scene")
			.each((i, el) => el.setAttribute("aria-selected", i === this.scene));
		this.$body.find(".aig-caption-text").text(scene.caption);
		$thread.empty();

		// Somebody who has asked for less movement gets the finished conversation.
		if (this.reduced) {
			$thread.html(scene.steps.map((st) => this.bubble_html(st)).join(""));
			return;
		}

		let at = restart ? 350 : 700;
		scene.steps.forEach((st) => {
			if (!st.me) {
				this.later(() => {
					$thread.append(
						`<div class="aig-b bot aig-typing"><i></i><i></i><i></i></div>`
					);
				}, at);
				at += 950;
			}
			this.later(() => {
				$thread.find(".aig-typing").remove();
				$thread.append(this.bubble_html(st));
			}, at);
			at += st.me ? 800 : 1500;
		});
		// On to the next example, unless the page has gone or somebody just chose one.
		this.later(() => {
			if (!document.body.contains($thread[0])) return;
			const wait = Math.max(0, (this.paused_until || 0) - Date.now());
			this.later(() => this.demo_show(this.scene + 1), wait);
		}, at + 3200);
	}

	// ── styles ────────────────────────────────────────────────────────────
	inject_styles() {
		if (document.getElementById("aig-styles")) return;
		const css = `
.aig-host { padding-top: 0 !important; }
.aig {
	--g-ink: var(--text-color, #1f1b2e); --g-muted: var(--text-muted, #5d5873); --g-card: var(--card-bg, #fff);
	--g-line: var(--border-color, #ece9f6); --g-a: #6352dc; --g-b: #9a86f5; --g-soft: #f3f0ff; --g-soft-ink: #4c3ab5;
	--g-wa: #128c4a; --g-wa-bright: #25d366; --g-wa-soft: #e6f7ed; --g-ok: #17804a; --g-ok-soft: #e4f6ec;
	--g-warn: #a3590b; --g-warn-soft: #fdf1df; --g-shadow: 0 1px 2px rgba(40,30,100,.05), 0 8px 24px rgba(40,30,100,.07);
	--w-top: #075e54; --w-bg: #efe9df; --w-in: #ffffff; --w-out: #d9fdd3; --w-ink: #111b21; --w-meta: #667781; --w-tick: #53bdeb; --w-bar: #f0f2f5;
	max-width: 1112px; margin: 0 auto; padding: 8px 16px 56px; color: var(--g-ink); font-size: 14px; line-height: 1.5;
}
[data-theme="dark"] .aig {
	--g-a: #8f7ff5; --g-b: #b3a4ff; --g-soft: rgba(143,127,245,.14); --g-soft-ink: #cfc6ff;
	--g-wa: #4fd58a; --g-wa-soft: rgba(37,211,102,.12); --g-ok: #5fd79a; --g-ok-soft: rgba(52,199,123,.14);
	--g-warn: #f0b266; --g-warn-soft: rgba(240,160,60,.14); --g-shadow: 0 1px 2px rgba(0,0,0,.3), 0 8px 24px rgba(0,0,0,.28);
	--w-top: #1f2c33; --w-bg: #0b141a; --w-in: #202c33; --w-out: #005c4b; --w-ink: #e9edef; --w-meta: #8696a0; --w-bar: #1f2c33;
}
.aig *, .aig *::before, .aig *::after { box-sizing: border-box; }
.aig :where(h1, h2, h3, p, ol, ul) { margin: 0; padding: 0; }
.aig-loading { padding: 80px 0; text-align: center; color: var(--g-muted); }
.aig-card { background: var(--g-card); border: 1px solid var(--g-line); border-radius: 16px; padding: 20px; }
.aig-error { color: var(--red-600, #c2334d); }

/* hero */
.aig-hero { display: grid; grid-template-columns: minmax(0, 1.08fr) minmax(0, .92fr); gap: 40px; align-items: center;
	padding: 44px 48px; border: 1px solid var(--g-line); border-radius: 24px; overflow: hidden; position: relative;
	background:
		radial-gradient(620px 340px at 92% 8%, rgba(37,211,102,.16), transparent 62%),
		radial-gradient(700px 420px at 0% 0%, rgba(99,82,220,.15), transparent 60%),
		var(--g-card); box-shadow: var(--g-shadow); }
.aig-eyebrow { display: inline-flex; align-items: center; gap: 7px; padding: 5px 12px 5px 9px; border-radius: 999px;
	background: var(--g-soft); color: var(--g-soft-ink); font-weight: 600; font-size: 12.5px; }
.aig-eyebrow svg { width: 15px; height: 15px; }
.aig h1 { font-size: clamp(28px, 3.3vw, 40px); line-height: 1.12; letter-spacing: -.025em; font-weight: 700; margin-top: 18px; color: var(--g-ink); }
.aig-wa-word { color: var(--g-wa); white-space: nowrap; }
.aig-lede { margin-top: 16px; font-size: 16px; line-height: 1.6; color: var(--g-muted); max-width: 34em; }
.aig-cta { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 26px; }
.aig-points { list-style: none; margin-top: 26px; display: grid; gap: 9px; }
.aig-points li { display: flex; align-items: center; gap: 9px; color: var(--g-muted); font-size: 13.5px; }
.aig-points svg { width: 16px; height: 16px; color: var(--g-ok); flex: none; }

/* buttons */
.aig-btn { display: inline-flex; align-items: center; justify-content: center; gap: 8px; height: 38px; padding: 0 16px; border-radius: 10px;
	border: 1px solid var(--g-line); background: var(--g-card); color: var(--g-ink); font: inherit; font-weight: 600; font-size: 13.5px;
	cursor: pointer; text-decoration: none !important; transition: transform .12s ease, box-shadow .12s ease, background .12s ease, border-color .12s ease; white-space: nowrap; }
.aig-btn:hover { border-color: var(--g-b); color: var(--g-ink); transform: translateY(-1px); box-shadow: 0 4px 12px rgba(60,40,140,.10); }
.aig-btn:active { transform: translateY(0); }
.aig-btn:focus-visible, .aig-try:focus-visible, .aig-scene:focus-visible, .aig-link:focus-visible { outline: 2px solid var(--g-a); outline-offset: 2px; }
.aig-btn[disabled] { opacity: .6; pointer-events: none; }
.aig-btn svg { width: 16px; height: 16px; }
.aig-btn-primary { background: linear-gradient(135deg, var(--g-a), var(--g-b)); border-color: transparent; color: #fff !important; box-shadow: 0 6px 16px rgba(99,82,220,.28); }
.aig-btn-primary:hover { border-color: transparent; box-shadow: 0 8px 20px rgba(99,82,220,.36); }
.aig-btn-wa { background: var(--g-wa-bright); border-color: transparent; color: #06301a !important; }
.aig-btn-wa:hover { border-color: transparent; box-shadow: 0 6px 16px rgba(37,211,102,.32); }
.aig-btn kbd { font: inherit; font-size: 11px; font-weight: 600; padding: 2px 6px; border-radius: 6px; border: 1px solid var(--g-line); background: var(--g-soft); color: var(--g-soft-ink); box-shadow: none; }
.aig-link { background: none; border: 0; padding: 0; font: inherit; font-size: 13px; font-weight: 600; color: var(--g-a); cursor: pointer; }
.aig-link:hover { text-decoration: underline; }

/* the phone */
.aig-hero-demo { display: flex; flex-direction: column; align-items: center; }
.aig-phone { width: 292px; padding: 9px; border-radius: 40px; background: #15131c; box-shadow: 0 24px 48px rgba(30,20,80,.22), 0 0 0 1px rgba(255,255,255,.06) inset; }
.aig-screen { height: 468px; border-radius: 32px; overflow: hidden; display: flex; flex-direction: column; background: var(--w-bg); color: var(--w-ink); }
.aig-wa-top { display: flex; align-items: center; gap: 10px; padding: 14px 14px 10px; background: var(--w-top); color: #fff; }
.aig-wa-avatar { width: 34px; height: 34px; border-radius: 50%; display: grid; place-items: center; background: linear-gradient(135deg, #6352dc, #9a86f5); color: #fff; flex: none; }
.aig-wa-avatar svg { width: 17px; height: 17px; }
.aig-wa-who { display: flex; flex-direction: column; min-width: 0; line-height: 1.25; }
.aig-wa-who b { font-size: 13.5px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.aig-wa-who small { font-size: 11px; opacity: .8; }
.aig-thread { flex: 1; min-height: 0; overflow: hidden; display: flex; flex-direction: column; justify-content: flex-end; gap: 6px; padding: 12px 10px 10px; }
.aig-b { position: relative; max-width: 86%; min-width: 78px; padding: 6px 9px 16px; border-radius: 10px; font-size: 12.5px; line-height: 1.4; color: var(--w-ink);
	box-shadow: 0 1px .5px rgba(11,20,26,.13); animation: aig-pop .26s cubic-bezier(.2,.8,.3,1.1) both; overflow-wrap: anywhere; }
.aig-b.me { align-self: flex-end; background: var(--w-out); border-top-right-radius: 3px; }
.aig-b.bot { align-self: flex-start; background: var(--w-in); border-top-left-radius: 3px; }
.aig-b b { font-weight: 600; }
.aig-meta { position: absolute; right: 8px; bottom: 3px; display: inline-flex; align-items: center; gap: 3px; font-size: 9.5px; color: var(--w-meta); }
.aig-meta svg { color: var(--w-tick); }
.aig-heard { display: block; font-size: 11px; color: var(--w-meta); font-style: italic; margin-bottom: 3px; }
.aig-rows { display: grid; grid-template-columns: 1fr auto; gap: 2px 12px; margin: 6px 0 4px; padding: 6px 8px; border-radius: 7px; background: rgba(11,20,26,.05); font-size: 11.5px; font-variant-numeric: tabular-nums; }
[data-theme="dark"] .aig-rows { background: rgba(255,255,255,.06); }
[data-theme="dark"] .aig-phone { background: #2b2836; box-shadow: 0 24px 48px rgba(0,0,0,.45), 0 0 0 1px rgba(255,255,255,.10) inset; }
.aig-rows span:nth-child(even) { text-align: right; font-weight: 600; }
.aig-voice { display: flex; align-items: center; gap: 8px; min-width: 190px; padding: 8px 10px 16px; }
.aig-play { width: 26px; height: 26px; border-radius: 50%; display: grid; place-items: center; background: rgba(11,20,26,.10); color: var(--w-ink); flex: none; }
[data-theme="dark"] .aig-play { background: rgba(255,255,255,.14); }
.aig-play svg { width: 13px; height: 13px; margin-left: 1px; }
.aig-wave { display: flex; align-items: center; gap: 2px; flex: 1; height: 20px; }
.aig-wave i { width: 2.5px; border-radius: 2px; background: currentColor; opacity: .45; }
.aig-len { font-size: 10.5px; color: var(--w-meta); }
.aig-file { display: flex; align-items: center; gap: 9px; min-width: 226px; max-width: 94%; padding: 8px 9px 17px; }
.aig-file-icon { width: 32px; height: 38px; border-radius: 6px; display: grid; place-items: center; background: #e5484d; color: #fff; font-size: 9.5px; font-weight: 700; letter-spacing: .04em; flex: none; }
.aig-file-name { display: flex; flex-direction: column; min-width: 0; line-height: 1.3; }
.aig-file-name b { font-size: 11.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.aig-file-name small { font-size: 10.5px; color: var(--w-meta); }
.aig-typing { display: inline-flex; gap: 4px; padding: 11px 12px; }
.aig-typing i { width: 6px; height: 6px; border-radius: 50%; background: var(--w-meta); animation: aig-dot 1s infinite ease-in-out; }
.aig-typing i:nth-child(2) { animation-delay: .15s; } .aig-typing i:nth-child(3) { animation-delay: .3s; }
.aig-wa-bar { display: flex; align-items: center; gap: 8px; padding: 8px 10px 12px; }
.aig-wa-input { flex: 1; height: 34px; border-radius: 18px; background: var(--w-in); color: var(--w-meta); font-size: 12.5px; display: flex; align-items: center; padding: 0 14px; box-shadow: 0 1px .5px rgba(11,20,26,.10); }
.aig-wa-mic { width: 34px; height: 34px; border-radius: 50%; display: grid; place-items: center; background: #00a884; color: #fff; flex: none; }
.aig-wa-mic svg { width: 17px; height: 17px; }
.aig-scenes { display: flex; flex-wrap: wrap; justify-content: center; gap: 6px; margin-top: 18px; padding: 4px; border-radius: 999px; background: var(--g-card); border: 1px solid var(--g-line); }
.aig-scene { border: 0; background: transparent; color: var(--g-muted); font: inherit; font-size: 12.5px; font-weight: 600; padding: 6px 13px; border-radius: 999px; cursor: pointer; transition: background .15s ease, color .15s ease; }
.aig-scene:hover { color: var(--g-ink); }
.aig-scene[aria-selected="true"] { background: var(--g-wa-soft); color: var(--g-wa); }
.aig-caption { margin-top: 12px; min-height: 40px; display: flex; align-items: flex-start; justify-content: center; gap: 8px; font-size: 13px; color: var(--g-muted); text-align: center; max-width: 320px; }
.aig-example { flex: none; font-size: 10.5px; font-weight: 700; letter-spacing: .05em; text-transform: uppercase; padding: 2px 7px; border-radius: 6px; border: 1px solid var(--g-line); color: var(--g-muted); margin-top: 1px; }

/* sections */
.aig-section { margin-top: 44px; }
.aig-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 24px; margin-bottom: 18px; }
.aig h2 { font-size: 22px; font-weight: 700; letter-spacing: -.015em; color: var(--g-ink); }
.aig-head p { margin-top: 5px; color: var(--g-muted); font-size: 14.5px; }
.aig-progress { min-width: 190px; text-align: right; }
.aig-progress-bar { height: 8px; border-radius: 999px; background: var(--g-soft); overflow: hidden; }
.aig-progress-bar span { display: block; height: 100%; border-radius: 999px; background: linear-gradient(90deg, var(--g-a), var(--g-wa-bright)); transition: width .5s ease; }
.aig-progress small { display: block; margin-top: 6px; color: var(--g-muted); font-size: 12.5px; font-weight: 600; }

/* steps */
.aig-steps { list-style: none; display: grid; gap: 10px; }
.aig-step { display: grid; grid-template-columns: 40px minmax(0, 1fr) auto; gap: 16px; align-items: center; padding: 16px 20px;
	background: var(--g-card); border: 1px solid var(--g-line); border-radius: 16px; transition: border-color .15s ease, box-shadow .15s ease; }
.aig-step.next { border-color: var(--g-b); box-shadow: 0 0 0 3px var(--g-soft), var(--g-shadow); }
.aig-step-mark { width: 40px; height: 40px; border-radius: 50%; display: grid; place-items: center; font-weight: 700; font-size: 15px;
	background: var(--g-soft); color: var(--g-soft-ink); }
.aig-step.done .aig-step-mark { background: var(--g-ok-soft); color: var(--g-ok); }
.aig-step.warn .aig-step-mark { background: var(--g-warn-soft); color: var(--g-warn); }
.aig-step.locked .aig-step-mark, .aig-step.wait .aig-step-mark { background: transparent; border: 1.5px dashed var(--g-line); color: var(--g-muted); }
.aig-step-mark svg { width: 19px; height: 19px; }
.aig-step-title { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-weight: 600; font-size: 15px; color: var(--g-ink); }
.aig-step-text { margin-top: 3px; color: var(--g-muted); font-size: 13.5px; }
.aig-step.locked .aig-step-title, .aig-step.locked .aig-step-text { opacity: .72; }
.aig-step-act { display: flex; flex-direction: column; align-items: flex-end; gap: 7px; }
.aig-chip { font-size: 11px; font-weight: 700; letter-spacing: .02em; padding: 2px 8px; border-radius: 999px; }
.aig-chip.done { background: var(--g-ok-soft); color: var(--g-ok); }
.aig-chip.warn { background: var(--g-warn-soft); color: var(--g-warn); }
.aig-chip.wait { background: transparent; border: 1px solid var(--g-line); color: var(--g-muted); }
.aig-chip.next { background: var(--g-soft); color: var(--g-soft-ink); }
.aig-locked { display: inline-flex; align-items: center; gap: 6px; font-size: 12.5px; color: var(--g-muted); white-space: nowrap; }
.aig-locked svg { width: 14px; height: 14px; }

/* tour */
.aig-grid { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 14px; }
.aig-tile { grid-column: span 2; }
.aig-tile.aig-wide { grid-column: span 3; }
.aig-tile { display: flex; flex-direction: column; padding: 20px; background: var(--g-card); border: 1px solid var(--g-line); border-radius: 16px;
	transition: transform .15s ease, box-shadow .15s ease, border-color .15s ease; }
.aig-tile:hover { transform: translateY(-2px); box-shadow: var(--g-shadow); border-color: var(--t-line, var(--g-b)); }
.aig-tile-top { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.aig-tile-icon { width: 40px; height: 40px; border-radius: 12px; display: grid; place-items: center; background: var(--t-bg); color: var(--t-ink); }
.aig-where { font-size: 11px; font-weight: 700; letter-spacing: .03em; padding: 3px 9px; border-radius: 999px; background: var(--t-bg); color: var(--t-ink); white-space: nowrap; }
.aig-tile h3 { margin-top: 14px; font-size: 15.5px; font-weight: 650; color: var(--g-ink); letter-spacing: -.005em; }
.aig-tile p { margin-top: 6px; color: var(--g-muted); font-size: 13.5px; line-height: 1.55; flex: 1; }
.aig-tile-foot { margin-top: 14px; padding-top: 12px; border-top: 1px dashed var(--g-line); min-height: 36px; display: flex; align-items: center; }
.aig-try { display: inline-flex; align-items: center; gap: 6px; background: none; border: 0; padding: 0; font: inherit; font-size: 13px; font-weight: 600; color: var(--t-ink); cursor: pointer; text-align: left; }
.aig-try svg { width: 15px; height: 15px; flex: none; transition: transform .15s ease; }
.aig-try:hover svg { transform: translateX(3px); }
.aig-hint { font-size: 12.5px; color: var(--g-muted); }
.aig-violet { --t-bg: #efecff; --t-ink: #5443c9; --t-line: #cfc6fb; } .aig-amber { --t-bg: #fff3d9; --t-ink: #96590a; --t-line: #f3d79b; }
.aig-green { --t-bg: #e3f6ea; --t-ink: #157a43; --t-line: #b4e3c6; } .aig-rose { --t-bg: #ffe9ec; --t-ink: #b3334a; --t-line: #f6c3cb; }
.aig-mint { --t-bg: #def5ef; --t-ink: #11766a; --t-line: #ade2d7; } .aig-sky { --t-bg: #e3f0ff; --t-ink: #1f62b5; --t-line: #b9d5f7; }
[data-theme="dark"] .aig-violet { --t-bg: rgba(143,127,245,.16); --t-ink: #cfc6ff; --t-line: rgba(143,127,245,.4); }
[data-theme="dark"] .aig-amber { --t-bg: rgba(240,170,60,.15); --t-ink: #f3c27a; --t-line: rgba(240,170,60,.38); }
[data-theme="dark"] .aig-green { --t-bg: rgba(37,211,102,.13); --t-ink: #77dfa4; --t-line: rgba(37,211,102,.36); }
[data-theme="dark"] .aig-rose { --t-bg: rgba(240,90,110,.15); --t-ink: #f7a4b1; --t-line: rgba(240,90,110,.38); }
[data-theme="dark"] .aig-mint { --t-bg: rgba(60,200,180,.13); --t-ink: #7fdccd; --t-line: rgba(60,200,180,.36); }
[data-theme="dark"] .aig-sky { --t-bg: rgba(80,150,240,.15); --t-ink: #9cc6f8; --t-line: rgba(80,150,240,.38); }

/* places */
.aig-places { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.aig-place { display: flex; flex-direction: column; align-items: flex-start; padding: 22px; background: var(--g-card); border: 1px solid var(--g-line); border-radius: 16px; }
.aig-place-wa { background: linear-gradient(180deg, var(--g-wa-soft), var(--g-card) 70%); border-color: color-mix(in srgb, var(--g-wa-bright) 35%, var(--g-line)); }
.aig-place-icon { width: 40px; height: 40px; border-radius: 12px; display: grid; place-items: center; background: var(--g-soft); color: var(--g-soft-ink); }
.aig-place-wa .aig-place-icon { background: var(--g-wa-bright); color: #06301a; }
.aig-place h3 { margin-top: 14px; font-size: 15.5px; font-weight: 650; color: var(--g-ink); }
.aig-place p { margin-top: 6px; color: var(--g-muted); font-size: 13.5px; line-height: 1.55; flex: 1; }
.aig-place .aig-btn { margin-top: 16px; }
.aig-number { margin-top: 10px; font-size: 20px; font-weight: 700; letter-spacing: .01em; font-variant-numeric: tabular-nums; color: var(--g-ink); }

/* safe */
.aig-safe { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0; background: var(--g-card); border: 1px solid var(--g-line); border-radius: 16px; overflow: hidden; }
.aig-safe-item { display: flex; gap: 12px; padding: 20px; border-left: 1px solid var(--g-line); }
.aig-safe-item:first-child { border-left: 0; }
.aig-safe-item > span { width: 34px; height: 34px; border-radius: 10px; display: grid; place-items: center; background: var(--g-ok-soft); color: var(--g-ok); flex: none; }
.aig-safe-item > span svg { width: 18px; height: 18px; }
.aig-safe-item b { display: block; font-size: 14px; font-weight: 650; color: var(--g-ink); }
.aig-safe-item p { margin-top: 3px; color: var(--g-muted); font-size: 13px; line-height: 1.5; }

/* foot */
.aig-foot { margin-top: 36px; padding-top: 18px; border-top: 1px solid var(--g-line); display: flex; flex-wrap: wrap; justify-content: space-between; gap: 10px 24px; color: var(--g-muted); font-size: 13px; }
.aig-foot-links { display: flex; flex-wrap: wrap; gap: 6px 18px; }
.aig-foot a { color: var(--g-a); font-weight: 600; }

/* dialogs opened from the guide */
.aig-dialog { text-align: center; padding: 6px 4px 2px; }
.aig-dialog .aig-qr { background: #fff; padding: 10px; border-radius: 14px; border: 1px solid var(--border-color, #e5e5e5); }
.aig-dialog p { margin: 12px auto 0; color: var(--text-muted); max-width: 30em; }
.aig-dialog .aig-small { font-size: 12.5px; }
.aig-dialog-left { text-align: left; }
.aig-dialog-left p { margin-left: 0; }
.aig-dialog-left .aig-howto { margin-left: 0; }
.aig-dialog .aig-number { font-size: 22px; font-weight: 700; margin-top: 12px; font-variant-numeric: tabular-nums; }
.aig-dialog .aig-btn { margin-top: 14px; display: inline-flex; align-items: center; height: 38px; padding: 0 16px; border-radius: 10px; font-weight: 600; text-decoration: none; background: #25d366; color: #06301a; }
.aig-howto { text-align: left; margin: 16px auto 0; max-width: 26em; padding-left: 20px; color: var(--text-color); line-height: 1.7; }
.aig-wait-count { margin-top: 16px; font-weight: 600; }
.aig-wait { margin: 8px auto 0; max-width: 26em; max-height: 220px; overflow-y: auto; border: 1px solid var(--border-color, #e5e5e5); border-radius: 12px; text-align: left; }
.aig-wait-row { display: flex; justify-content: space-between; gap: 12px; padding: 8px 12px; border-top: 1px solid var(--border-color, #e5e5e5); color: var(--text-muted); }
.aig-wait-row:first-child { border-top: 0; }
.aig-wait-row.is-here { color: var(--text-color); }
.aig-wait-row.is-here span:last-child { color: var(--green-600, #16a34a); font-weight: 600; }
.aig-dialog .aig-remind { margin-top: 12px; }

@keyframes aig-pop { from { opacity: 0; transform: translateY(8px) scale(.97); } to { opacity: 1; transform: none; } }
@keyframes aig-dot { 0%, 60%, 100% { transform: translateY(0); opacity: .45; } 30% { transform: translateY(-4px); opacity: 1; } }

@media (max-width: 991px) {
	.aig-hero { grid-template-columns: 1fr; gap: 32px; padding: 32px 28px; }
	.aig-places { grid-template-columns: repeat(2, minmax(0, 1fr)); }
	.aig-place-wa { grid-column: 1 / -1; }
	.aig-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
	.aig-tile, .aig-tile.aig-wide { grid-column: span 1; }
	.aig-safe { grid-template-columns: repeat(2, minmax(0, 1fr)); }
	.aig-safe-item:nth-child(odd) { border-left: 0; }
	.aig-safe-item:nth-child(n+3) { border-top: 1px solid var(--g-line); }
}
@media (max-width: 640px) {
	.aig { padding: 4px 12px 96px; }
	.aig-hero { padding: 24px 18px; border-radius: 18px; }
	.aig-lede { font-size: 15px; }
	.aig-cta .aig-btn { flex: 1 1 100%; }
	.aig-head { flex-direction: column; align-items: stretch; gap: 12px; }
	.aig-progress { text-align: left; min-width: 0; }
	.aig-step { grid-template-columns: 34px minmax(0, 1fr); gap: 12px; padding: 14px; }
	.aig-step-mark { width: 34px; height: 34px; font-size: 14px; }
	.aig-step-act { grid-column: 2; align-items: flex-start; flex-direction: row; flex-wrap: wrap; align-items: center; gap: 12px; }
	.aig-grid, .aig-places, .aig-safe { grid-template-columns: 1fr; }
	.aig-safe-item { border-left: 0; border-top: 1px solid var(--g-line); }
	.aig-safe-item:first-child { border-top: 0; }
	.aig-section { margin-top: 34px; }
	.aig-scenes { flex-wrap: nowrap; gap: 2px; max-width: 100%; }
	.aig-scene { padding: 6px 9px; font-size: 12px; white-space: nowrap; }
}
@media (prefers-reduced-motion: reduce) {
	.aig *, .aig *::before, .aig *::after { animation: none !important; transition: none !important; }
}
`;
		const style = document.createElement("style");
		style.id = "aig-styles";
		style.textContent = css;
		document.head.appendChild(style);
	}
}
