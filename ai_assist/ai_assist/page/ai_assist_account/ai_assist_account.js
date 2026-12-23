// AI Assist Account: balance, top-up and payment, without leaving the Desk.
//
// Three views behind one page, routed on the trailing path segment so the
// browser's back button works and a link can point at any of them. Plain DOM
// rather than a framework: this page is read, one number is typed, one button
// is pressed, and a build step for that would cost more than it saves.
//
// Nothing here knows the site's key. Every call goes to ai_assist.ai.billing,
// which relays to the licence server from the server side.

frappe.pages["ai-assist-account"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("AI Assist Account"),
		single_column: true,
	});
	wrapper.account = new AIAssistAccount(page);
};

frappe.pages["ai-assist-account"].on_page_show = function (wrapper) {
	wrapper.account && wrapper.account.route();
};

const RUPEE = "₹";

// Indian grouping is not a preference. 14,82,650 and 1,482,650 are read at
// different speeds by the people paying this bill.
function money(v, decimals = 2) {
	return RUPEE + " " + format_number(flt(v), null, decimals);
}

function num(v, decimals = 0) {
	return format_number(flt(v), null, decimals);
}

class AIAssistAccount {
	constructor(page) {
		this.page = page;
		this.$body = $(page.body).addClass("ai-account");
		this.state = {};
		this.inject_styles();
	}

	route() {
		const parts = frappe.get_route();
		const view = parts[1] || "home";
		if (view === "purchase-credits") return this.show_purchase();
		if (view === "payment") return this.show_payment();
		if (view === "invoices") return this.show_invoices();
		if (view === "usage") return this.show_usage();
		return this.show_home();
	}

	go(view) {
		frappe.set_route(view ? ["ai-assist-account", view] : ["ai-assist-account"]);
	}

	loading(text) {
		this.$body.html(
			`<div class="text-muted" style="padding:3rem;text-align:center">${frappe.utils.escape_html(
				text || __("Loading") + "..."
			)}</div>`
		);
	}

	async fetch() {
		const { message } = await frappe.call("ai_assist.ai.billing.account");
		this.state.account = message;
		return message;
	}

	// ------------------------------------------------------------ the balance

	async show_home() {
		this.page.set_title(__("AI Assist Account"));
		this.loading();
		let a;
		try {
			a = await this.fetch();
		} catch (e) {
			return this.show_error(e);
		}

		const expired = a.expired;
		// Whether this site is running low is the licence server's to say, by
		// this site's own line: one that has only its trial is not measured
		// against the line for a site that buys. An older server does not say,
		// and then it is worked out here as it always was.
		const low =
			a.low !== undefined
				? !!a.low
				: a.pricing.low_threshold && a.balance < a.pricing.low_threshold;
		// True while all this site has is what it was given to try.
		const trial = !!a.trial && !expired;

		this.$body.html(`
			<div class="ai-grid">
				<div class="ai-card ai-card-centre">
					<div class="ai-muted">${trial ? __("Trial Credits Left") : __("Available Credits")}</div>
					<div class="ai-big ${expired || a.balance <= 0 ? "ai-danger" : ""}">${num(a.balance)}</div>
					<div class="ai-muted ai-spacer">${__("Valid Upto")}</div>
					<div class="ai-mid ${expired ? "ai-danger" : ""}">${
			a.valid_upto ? frappe.datetime.str_to_user(a.valid_upto) : "-"
		}</div>
					<div class="ai-muted ai-spacer">${__("Used This Month")}</div>
					<div class="ai-mid">${num(a.used_this_month || 0)}</div>
					${expired ? `<div class="ai-note ai-danger">${__("These credits have expired.")}</div>` : ""}
					${
						!expired && low
							? `<div class="ai-note ai-warn">${
									trial
										? __(
												"Your trial credits are nearly used. Buy credits to keep it answering."
										  )
										: __("Running low. Top up before it stops answering.")
							  }</div>`
							: ""
					}
					${
						trial && !low
							? `<div class="ai-note ai-muted">${__(
									"These are the credits you were given to try it. Buy a pack whenever you are ready."
							  )}</div>`
							: ""
					}
					<button class="btn btn-primary ai-buy">${__("Purchase Credits")}</button>
					${
						!a.on_credits
							? `<div class="ai-note ai-muted">${__(
									"This site is not on credit billing yet. Buying will not change that on its own."
							  )}</div>`
							: ""
					}
				</div>
				<div class="ai-card">
					<div class="ai-h2">${__("Actions")}</div>
					<div class="ai-actions">
						<a class="ai-act" data-go="usage">${__("Credit Usage")}</a>
						<a class="ai-act" data-go="invoices">${__("Purchase History")}</a>
						<a class="ai-act" data-route="ai-assist-settings">${__("AI Assist Settings")}</a>
					</div>
					<div class="ai-h3">${__("Last purchase")}</div>
					${this.last_purchase_html(a.history)}
				</div>
			</div>
		`);

		this.$body.find(".ai-buy").on("click", () => this.go("purchase-credits"));
		this.$body
			.find(".ai-act[data-go]")
			.on("click", (e) => this.go($(e.currentTarget).data("go")));
		this.$body
			.find(".ai-act[data-route]")
			.on("click", (e) => frappe.set_route($(e.currentTarget).data("route")));
	}

	last_purchase_html(rows) {
		if (!rows || !rows.length) {
			return `<div class="ai-muted">${__("Nothing bought yet.")}</div>`;
		}
		const r = rows[0];
		return `<div class="ai-muted">${__("{0} credits for {1} on {2}.", [
			num(r.credits),
			money(r.total),
			r.paid_on ? frappe.datetime.str_to_user(r.paid_on) : "-",
		])}</div>`;
	}

	async show_invoices() {
		this.page.set_title(__("Purchase History"));
		this.loading();
		let a;
		try {
			a = await this.fetch();
		} catch (e) {
			return this.show_error(e);
		}
		this.$body.html(`
			<div class="ai-card" style="margin-top:1rem">
				<div class="ai-h2">${__("Purchase History")}</div>
				${this.history_html(a.history)}
				<a class="ai-back">${__("Back to account")}</a>
			</div>
		`);
		this.$body.find(".ai-back").on("click", () => this.go(""));
	}

	async show_usage() {
		this.page.set_title(__("Credit Usage"));
		this.loading();
		let u;
		try {
			({ message: u } = await frappe.call("ai_assist.ai.billing.usage", { days: 30 }));
		} catch (e) {
			return this.show_error(e);
		}
		const rows = (u && u.rows) || [];
		const body = rows
			.map(
				(r) => `
			<tr>
				<td>${frappe.datetime.str_to_user(r.occurred_on)}</td>
				<td>${frappe.utils.escape_html(r.user || "-")}</td>
				<td>${frappe.utils.escape_html(__(r.channel || "Desk"))}</td>
				<td>${frappe.utils.escape_html(__(r.what))}</td>
				<td class="text-right">${num(r.credits, 2)}</td>
			</tr>`
			)
			.join("");
		this.$body.html(`
			<div class="ai-card" style="margin-top:1rem">
				<div class="ai-h2">${__("Credit Usage, Last 30 Days")}</div>
				<div class="ai-muted ai-note">${__("Used this month: {0} credits.", [
					num((u && u.used_this_month) || 0),
				])}</div>
				${
					rows.length
						? `<table class="table ai-table">
					<thead><tr>
						<th>${__("When")}</th>
						<th>${__("Who")}</th>
						<th>${__("From")}</th>
						<th>${__("What")}</th>
						<th class="text-right">${__("Credits")}</th>
					</tr></thead>
					<tbody>${body}</tbody>
				</table>`
						: `<div class="ai-muted" style="padding:1rem 0">${__(
								"No credits used yet."
						  )}</div>`
				}
				<a class="ai-back">${__("Back to account")}</a>
			</div>
		`);
		this.$body.find(".ai-back").on("click", () => this.go(""));
	}

	history_html(rows) {
		if (!rows || !rows.length) {
			return `<div class="ai-muted" style="padding:1rem 0">${__(
				"Nothing bought yet."
			)}</div>`;
		}
		const body = rows
			.map(
				(r) => `
			<tr>
				<td>${r.paid_on ? frappe.datetime.str_to_user(r.paid_on) : "-"}</td>
				<td class="text-right">${num(r.credits, 0)}</td>
				<td class="text-right">${money(r.total)}</td>
				<td>${frappe.utils.escape_html(r.method || "-")}</td>
				<td>${
					r.invoice_url
						? `<a href="${frappe.utils.escape_html(
								r.invoice_url
						  )}" target="_blank">${frappe.utils.escape_html(
								r.invoice_no || __("Invoice")
						  )}</a>`
						: frappe.utils.escape_html(r.invoice_no || "-")
				}</td>
			</tr>`
			)
			.join("");
		return `<table class="table ai-table">
			<thead><tr>
				<th>${__("Date")}</th>
				<th class="text-right">${__("Credits")}</th>
				<th class="text-right">${__("Paid")}</th>
				<th>${__("Method")}</th>
				<th>${__("Invoice")}</th>
			</tr></thead>
			<tbody>${body}</tbody>
		</table>`;
	}

	// ----------------------------------------------------------- the calculator

	async show_purchase() {
		this.page.set_title(__("Purchase Credits"));
		this.loading();
		let a;
		try {
			a = this.state.account || (await this.fetch());
		} catch (e) {
			return this.show_error(e);
		}

		const p = a.pricing;
		const step = p.multiplier || 100;
		// Two packs to start with: ₹1,000 at the default 100 credits per ₹1.
		const start = step * 2;

		this.$body.html(`
			<div class="ai-grid">
				<div class="ai-card">
					<div class="ai-h2">${__("Calculator")}</div>
					<input type="number" class="form-control ai-input" value="${start}"
						min="${step}" step="${step}">
					<div class="ai-muted ai-note">${__("Credits to buy, in packs of {0} credits ({1}).", [
						num(step),
						money(p.pack_rupees || step / (p.credits_per_rupee || 1), 0),
					])}</div>
					<button class="btn btn-primary ai-proceed" ${a.payments_ok === false ? "disabled" : ""}>${__(
			"Proceed to Payment"
		)}</button>
					${
						a.payments_ok === false
							? `<div class="ai-note ai-warn">${__(
									"Card payment is temporarily unavailable. Your credits and balance are unaffected. Please try again shortly, or contact support to pay another way."
							  )}</div>`
							: ""
					}
					<div class="ai-summary"></div>
				</div>
				<div class="ai-card">
					<div class="ai-h2">${__("Simple, predictable pricing")}</div>
					<div class="ai-mid">${__("{0} = {1} credits", [
						money(1000, 0),
						num(1000 * (p.credits_per_rupee || 100)),
					])}</div>
					<p class="ai-muted ai-note">${__(
						"Credits are spent as you use AI Assist. A short question costs less than a long one, so you only pay for the work you actually ask for."
					)}${
			p.quick_answer_credits
				? " " +
				  __("A ready-made report answer costs {0} credits.", [
						num(p.quick_answer_credits),
				  ])
				: ""
		}</p>
					<div class="ai-h3">${__("About how many questions")}</div>
					<div class="ai-estimates ai-muted">${__("Enter an amount to see an estimate.")}</div>
					<div class="ai-h3">${__("Validity")}</div>
					<div class="ai-muted">${__("Credits last {0} months. Buying more extends the whole balance.", [
						num(p.validity_months),
					])}</div>
				</div>
			</div>
		`);

		const $input = this.$body.find(".ai-input");
		const recalc = frappe.utils.debounce(() => this.recalc($input.val()), 350);
		$input.on("input", recalc);
		this.$body.find(".ai-proceed").on("click", () => this.proceed($input.val()));
		this.recalc($input.val());
	}

	estimates_html(q) {
		// One number. Never which AI answers, tokens, or what a question costs us.
		if (!q.estimated_calls) return __("Depends on how long your questions are.");
		return `<div class="ai-mid">${__("About {0} questions", [num(q.estimated_calls)])}</div>
			<div class="ai-note">${__(
				"For {0} credits, based on a typical question and answer. Long reports use more, short questions less.",
				[num(q.credits)]
			)}</div>`;
	}

	async recalc(credits) {
		const $out = this.$body.find(".ai-summary");
		try {
			const { message: q } = await frappe.call("ai_assist.ai.billing.quote", {
				credits: cint(credits),
			});
			this.state.quote = q;
			this.$body.find(".ai-estimates").html(this.estimates_html(q));
			$out.html(`
				<div class="ai-row"><span>${__("Credits")}</span><span>${num(q.credits)}</span></div>
				<div class="ai-row"><span>${__("Net Amount")}</span><span>${money(q.net_total)}</span></div>
				${
					q.tax_percent
						? `<div class="ai-row"><span>${__("GST @ {0}%", [
								q.tax_percent,
						  ])}</span><span>${money(q.tax)}</span></div>`
						: ""
				}
				<div class="ai-row ai-total"><span>${__("Amount Payable")}</span><span>${money(
				q.grand_total
			)}</span></div>
			`);
		} catch (e) {
			this.state.quote = null;
			$out.html(
				`<div class="ai-note ai-danger">${frappe.utils.escape_html(
					(e && e.message) || __("Enter a valid number of credits.")
				)}</div>`
			);
		}
	}

	async proceed(credits) {
		if (!this.state.quote) {
			frappe.msgprint(__("Enter a valid number of credits first."));
			return;
		}
		frappe.dom.freeze(__("Opening payment") + "...");
		try {
			const { message } = await frappe.call({
				method: "ai_assist.ai.billing.create_order",
				args: { credits: cint(credits) },
			});
			this.state.order = message;
			this.go("payment");
		} catch (e) {
			this.show_error(e);
		} finally {
			frappe.dom.unfreeze();
		}
	}

	// -------------------------------------------------------------- the payment

	async show_payment() {
		this.page.set_title(__("Make Payment"));
		const o = this.state.order;
		if (!o) return this.go("purchase-credits");

		const q = o.quote;
		const a = this.state.account || {};
		this.$body.html(`
			<div class="ai-grid">
				<div class="ai-card">
					<div class="ai-h2">${__("Pay")}</div>
					<div id="ai-pay-slot"></div>
				</div>
				<div class="ai-card">
					<div class="ai-h2">${__("Order Summary")}</div>
					<div class="ai-row"><span>${__("Site")}</span><span>${frappe.utils.escape_html(
			a.company_name || o.order.order_id ? a.company_name || frappe.boot.sitename : ""
		)}</span></div>
					<div class="ai-row"><span>${__("Credits")}</span><span>${num(q.credits)}</span></div>
					<div class="ai-row"><span>${__("Valid Upto")}</span><span>${frappe.datetime.str_to_user(
			q.valid_upto
		)}</span></div>
					<div class="ai-row"><span>${__("Net Amount")}</span><span>${money(q.net_total)}</span></div>
					${
						q.tax_percent
							? `<div class="ai-row"><span>${__("GST @ {0}%", [
									q.tax_percent,
							  ])}</span><span>${money(q.tax)}</span></div>`
							: ""
					}
					<div class="ai-row ai-total"><span>${__("Amount Payable")}</span><span>${money(
			q.grand_total
		)}</span></div>
					<div class="ai-note ai-muted">${__("Order")} ${frappe.utils.escape_html(o.order.order_id)}</div>
					<a class="ai-back">${__("Change the amount")}</a>
				</div>
			</div>
		`);
		this.$body.find(".ai-back").on("click", () => this.go("purchase-credits"));

		if (o.order.simulated) return this.render_simulator(o);
		if (o.order.pay_url) return this.render_pay_page(o);
		return this.render_razorpay(o);
	}

	// Razorpay takes a live payment only from a website registered on the
	// account, and this site's own domain never is. When the licence server
	// hands back a pay_url, Checkout opens there, in a new tab, and this page
	// waits for the credits to land.
	render_pay_page(o) {
		$("#ai-pay-slot").html(
			`<button class="btn btn-primary ai-pay-now">${__("Pay {0}", [
				money(o.quote.grand_total),
			])}</button>
			<div class="ai-note ai-muted ai-pay-wait" style="display:none">
				${__(
					"Finish the payment in the tab that just opened. This page updates by itself once it clears."
				)}
				<div style="margin-top:8px"><a class="ai-pay-check">${__("I have paid, check now")}</a></div>
			</div>
			${
				o.order.test_mode
					? `<div class="ai-note ai-warn">${__("Test mode. No money moves.")}</div>`
					: ""
			}`
		);
		$(".ai-pay-now").on("click", () => {
			// Opened straight from the click, or a popup blocker eats it.
			const tab = window.open(o.order.pay_url, "_blank");
			if (!tab) window.location.href = o.order.pay_url;
			$(".ai-pay-now").text(__("Open the payment page again"));
			$(".ai-pay-wait").show();
			this.watch_payment(o);
		});
		$(".ai-pay-check").on("click", () => this.check_payment(o, true));
	}

	watch_payment(o) {
		clearInterval(this.pay_timer);
		const started = Date.now();
		this.pay_timer = setInterval(() => {
			const here =
				frappe.get_route_str() === "ai-assist-account/payment" && this.state.order === o;
			if (!here || Date.now() - started > 20 * 60 * 1000)
				return clearInterval(this.pay_timer);
			if (!document.hidden) this.check_payment(o, false);
		}, 5000);
	}

	async check_payment(o, told) {
		let a;
		try {
			a = await this.fetch();
		} catch (e) {
			if (told) this.show_error(e);
			return;
		}
		const paid = (a.history || []).find((h) => h.name === o.payment);
		if (!paid) {
			if (told) frappe.show_alert({ message: __("Not paid yet."), indicator: "orange" });
			return;
		}
		clearInterval(this.pay_timer);
		this.state.order = null;
		frappe.show_alert(
			{ message: __("{0} credits added.", [num(paid.credits, 2)]), indicator: "green" },
			7
		);
		this.go("");
	}

	render_simulator(o) {
		$("#ai-pay-slot").html(`
			<div class="ai-note ai-warn">${__(
				"This server has no working payment key, so the gateway is being stood in for. The signature and amount are still checked for real."
			)}</div>
			<button class="btn btn-primary ai-sim-ok">${__("Simulate a successful payment")}</button>
			<button class="btn btn-default ai-sim-fail">${__("Simulate a failure")}</button>
		`);
		$(".ai-sim-ok").on("click", () => this.simulate(o, 0));
		$(".ai-sim-fail").on("click", () => this.simulate(o, 1));
	}

	async simulate(o, fail) {
		frappe.dom.freeze(__("Paying") + "...");
		try {
			const { message: cb } = await frappe.call({
				method: "ai_assist.ai.billing.simulate",
				args: { order_id: o.order.order_id, fail: fail },
			});
			await this.settle(cb);
		} catch (e) {
			this.show_error(e);
		} finally {
			frappe.dom.unfreeze();
		}
	}

	render_razorpay(o) {
		// Start fetching the gateway script now rather than on the click. It is
		// a few hundred KB from a third party, and paying that cost while the
		// customer is still reading the summary is free.
		this.load_script("https://checkout.razorpay.com/v1/checkout.js").catch((e) =>
			console.warn("[ai-assist] checkout prefetch failed, will retry on click", e)
		);
		$("#ai-pay-slot").html(
			`<button class="btn btn-primary ai-pay-now">${__("Pay {0}", [
				money(o.quote.grand_total),
			])}</button>
			${
				o.order.test_mode
					? `<div class="ai-note ai-warn">${__("Test mode. No money moves.")}</div>`
					: ""
			}`
		);
		$(".ai-pay-now").on("click", async (e) => {
			const $b = $(e.currentTarget);
			$b.prop("disabled", true).text(__("Opening payment") + "...");
			try {
				await this.open_checkout(o);
			} catch (err) {
				// The gateway script is third party and blockable, so say which
				// half failed rather than leaving a dead button.
				console.error("[ai-assist] checkout failed", err);
				frappe.msgprint({
					title: __("Could not open payment"),
					message: __(
						"The payment window could not be loaded. Check that an ad blocker or network filter is not blocking checkout.razorpay.com, then try again."
					),
					indicator: "red",
				});
			} finally {
				$b.prop("disabled", false).text(__("Pay {0}", [money(o.quote.grand_total)]));
			}
		});
	}

	async open_checkout(o) {
		await this.load_script("https://checkout.razorpay.com/v1/checkout.js");
		if (typeof window.Razorpay !== "function") {
			throw new Error("Razorpay checkout did not load.");
		}
		const rzp = new window.Razorpay({
			key: o.order.key_id,
			order_id: o.order.order_id,
			amount: o.order.amount,
			currency: o.order.currency,
			name: "AI Assist",
			description: __("{0} credits", [num(o.quote.credits)]),
			handler: (resp) => this.settle(resp),
			modal: {
				ondismiss: () =>
					frappe.show_alert({ message: __("Payment cancelled"), indicator: "orange" }),
			},
		});
		rzp.on("payment.failed", (r) =>
			frappe.msgprint({
				title: __("Payment failed"),
				message: frappe.utils.escape_html((r.error && r.error.description) || ""),
				indicator: "red",
			})
		);
		rzp.open();
	}

	async settle(cb) {
		frappe.dom.freeze(__("Confirming") + "...");
		try {
			const { message } = await frappe.call({
				method: "ai_assist.ai.billing.confirm",
				args: {
					razorpay_order_id: cb.razorpay_order_id,
					razorpay_payment_id: cb.razorpay_payment_id,
					razorpay_signature: cb.razorpay_signature,
				},
			});
			this.state.account = null;
			this.state.order = null;
			frappe.show_alert(
				{
					message: message.already
						? __("That payment was already credited.")
						: __("{0} credits added.", [num(message.credits_added, 2)]),
					indicator: "green",
				},
				7
			);
			this.go("");
		} catch (e) {
			this.show_error(e);
		} finally {
			frappe.dom.unfreeze();
		}
	}

	load_script(src, timeout_ms = 20000) {
		return new Promise((resolve, reject) => {
			if (document.querySelector(`script[src="${src}"]`)) return resolve();
			const s = document.createElement("script");
			let done = false;
			const finish = (fn, arg) => {
				if (done) return;
				done = true;
				clearTimeout(timer);
				fn(arg);
			};
			// A blocked request can fire neither onload nor onerror, so the
			// timeout is the only thing that ends the wait.
			const timer = setTimeout(
				() => finish(reject, new Error("Timed out loading " + src)),
				timeout_ms
			);
			s.src = src;
			s.onload = () => finish(resolve);
			s.onerror = () => finish(reject, new Error("Could not load " + src));
			document.head.appendChild(s);
		});
	}

	clean_message(e) {
		if (!e) return __("Something went wrong.");
		try {
			const raw = e._server_messages || (e.responseJSON || {})._server_messages;
			if (raw) {
				const first = JSON.parse(raw)[0];
				const parsed = typeof first === "string" ? JSON.parse(first) : first;
				if (parsed && parsed.message) return parsed.message;
			}
		} catch (ignored) {
			// fall through to the plain message
		}
		if (e.message && !/Traceback|\n\s*File "/.test(e.message)) return e.message;
		return __("Something went wrong.");
	}

	show_error(e) {
		console.error("[ai-assist] account page", e);
		const msg = this.clean_message(e);
		this.$body.html(
			`<div class="ai-card"><div class="ai-note ai-danger">${frappe.utils.escape_html(
				String(msg)
			)}</div></div>`
		);
	}

	inject_styles() {
		if (document.getElementById("ai-account-styles")) return;
		const css = `
		.ai-account .ai-grid { display:grid; grid-template-columns:1fr 1fr; gap:1rem; padding:1rem 0; }
		@media (max-width: 900px) { .ai-account .ai-grid { grid-template-columns:1fr; } }
		.ai-account .ai-card { background:var(--card-bg); border:1px solid var(--border-color);
			border-radius:var(--border-radius-md); padding:1.5rem; }
		.ai-account .ai-card-centre { text-align:center; }
		.ai-account .ai-big { font-size:3rem; font-weight:700; line-height:1.2; }
		.ai-account .ai-mid { font-size:1.5rem; font-weight:600; }
		.ai-account .ai-h2 { font-size:1.1rem; font-weight:600; margin-bottom:1rem; }
		.ai-account .ai-h3 { font-weight:600; margin-top:1.25rem; margin-bottom:.35rem; }
		.ai-account .ai-muted { color:var(--text-muted); }
		.ai-account .ai-spacer { margin-top:1.5rem; }
		.ai-account .ai-note { font-size:.85rem; margin:.75rem 0; }
		.ai-account .ai-danger { color:var(--red-500); }
		.ai-account .ai-warn { color:var(--orange-500); }
		.ai-account .ai-input { font-size:1.4rem; font-weight:600; text-align:center; margin-bottom:.25rem; }
		.ai-account .ai-row { display:flex; justify-content:space-between; padding:.4rem 0; }
		.ai-account .ai-total { font-size:1.2rem; font-weight:700; border-top:1px solid var(--border-color);
			margin-top:.5rem; padding-top:.75rem; }
		.ai-account .ai-summary { margin-top:1.5rem; }
		.ai-account .ai-table { font-size:.9rem; }
		.ai-account .ai-back { cursor:pointer; color:var(--text-muted); font-size:.85rem; }
		.ai-account .btn { margin-top:.5rem; margin-right:.5rem; }
		.ai-account .ai-actions { display:flex; flex-direction:column; gap:.1rem; }
		.ai-account .ai-act { cursor:pointer; padding:.5rem 0; font-size:1.05rem;
			border-bottom:1px solid var(--border-color); }
		.ai-account .ai-act:last-child { border-bottom:none; }
		`;
		$(`<style id="ai-account-styles">${css}</style>`).appendTo(document.head);
	}
}
