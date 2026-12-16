/* AI Assist — typing on the screen.
 * The assistant can fill the form the person is looking at while they watch:
 *  - capture(): what form is open right now, small enough to send with a question
 *  - play(plan): carry out checked steps on the open form, one at a time, each
 *    one lit up as it lands, through the form's own set_value so its scripts
 *    work out prices, taxes and totals exactly as they do for a person typing
 *  - stop(): halt between two steps (the Stop button, Esc, or a new instruction)
 * There is no step that saves, submits, cancels or deletes. The vocabulary is:
 * new, set, row, row_set, row_remove. Anything else is ignored.
 * The steps arrive already checked by ai_assist.live on this site. */
(function () {
	"use strict";
	if (window.__ai_assist_live) return;

	var STEP_PAUSE = 110; // long enough to see each value land, short enough to feel quick
	var FORM_WAIT = 10000;
	var SEEN_VALUES = 40;
	var SEEN_ROWS = 25;
	var SEEN_ROW_FIELDS = 8;
	var SEEN_TEXT = 140;
	var NOT_SENT = {
		"Section Break": 1,
		"Column Break": 1,
		"Tab Break": 1,
		HTML: 1,
		Button: 1,
		Heading: 1,
		Fold: 1,
		Image: 1,
		Attach: 1,
		"Attach Image": 1,
		Password: 1,
		Signature: 1,
		Geolocation: 1,
		"Text Editor": 1,
		"HTML Editor": 1,
		"Markdown Editor": 1,
		Code: 1,
		JSON: 1,
		"Table MultiSelect": 1,
	};

	var run = null; // the play in progress: { stopped: bool }
	var bar = null;
	var hideTimer = null;

	function sleep(ms) {
		return new Promise(function (r) {
			setTimeout(r, ms);
		});
	}

	// Resolves when the Desk has no request in flight: a value that triggers a
	// fetch (an item's price, a customer's address) has finished landing.
	function settled() {
		return new Promise(function (resolve) {
			var done = false;
			function ok() {
				if (!done) {
					done = true;
					resolve();
				}
			}
			try {
				frappe.after_ajax(ok);
			} catch (e) {
				ok();
			}
			setTimeout(ok, 6000);
		});
	}

	function waitFor(test, ms) {
		return new Promise(function (resolve, reject) {
			var until = Date.now() + ms;
			(function again() {
				var got;
				try {
					got = test();
				} catch (e) {
					got = null;
				}
				if (got) return resolve(got);
				if (Date.now() > until) return reject(new Error("timeout"));
				setTimeout(again, 60);
			})();
		});
	}

	function plain(v) {
		if (typeof v === "number") return v;
		return String(v == null ? "" : v)
			.replace(/\s+/g, " ")
			.trim()
			.slice(0, SEEN_TEXT);
	}

	function has(v) {
		return !(v === undefined || v === null || v === "" || v === 0);
	}

	/* ── what is on the screen ──────────────────────────────────────────── */
	function openForm() {
		var route = (window.frappe && frappe.get_route && frappe.get_route()) || [];
		var frm = window.cur_frm;
		if (route[0] !== "Form" || !frm || !frm.doc || frm.doctype !== route[1]) return null;
		if (frm.doc.name !== route.slice(2).join("/")) return null;
		return frm;
	}

	function capture() {
		try {
			var frm = openForm();
			if (!frm) return {};
			var doc = frm.doc;
			var values = {};
			var rows = {};
			var n = 0;
			// What a person would name first: the fields that must be filled,
			// then the ones the list shows, then the rest.
			var fields = frm.meta.fields.slice().sort(function (a, b) {
				function rank(df) {
					return df.reqd ? 0 : df.in_list_view || df.bold ? 1 : 2;
				}
				return rank(a) - rank(b);
			});
			fields.forEach(function (df) {
				if (NOT_SENT[df.fieldtype] || df.hidden) return;
				if (df.fieldtype === "Table") {
					var list = doc[df.fieldname] || [];
					if (!list.length || Object.keys(rows).length >= 6) return;
					var cols = frappe.get_meta(df.options)
						? frappe.get_meta(df.options).fields.filter(function (c) {
								return (
									!NOT_SENT[c.fieldtype] &&
									c.fieldtype !== "Table" &&
									(c.in_list_view || c.reqd)
								);
						  })
						: [];
					rows[df.fieldname] = list.slice(0, SEEN_ROWS).map(function (r) {
						var one = {};
						cols.slice(0, SEEN_ROW_FIELDS).forEach(function (c) {
							if (has(r[c.fieldname])) one[c.fieldname] = plain(r[c.fieldname]);
						});
						return one;
					});
					return;
				}
				if (n >= SEEN_VALUES || !has(doc[df.fieldname])) return;
				values[df.fieldname] = plain(doc[df.fieldname]);
				n++;
			});
			return {
				doctype: frm.doctype,
				name: doc.name,
				is_new: frm.is_new() ? 1 : 0,
				unsaved: frm.is_dirty() ? 1 : 0,
				docstatus: doc.docstatus || 0,
				values: values,
				rows: rows,
			};
		} catch (e) {
			return {};
		}
	}

	/* ── the strip that says what is happening, with the way to stop it ─── */
	function css() {
		if (document.getElementById("aiassist-live-css")) return;
		var s = document.createElement("style");
		s.id = "aiassist-live-css";
		s.textContent = [
			".aiassist-live{position:fixed;top:64px;left:50%;transform:translateX(-50%);z-index:1040;display:flex;align-items:center;gap:10px;max-width:min(92vw,560px);padding:8px 8px 8px 14px;border-radius:999px;background:#1f2233;color:#fff;font-size:13px;box-shadow:0 8px 28px rgba(0,0,0,.22)}",
			".aiassist-live[hidden]{display:none}",
			".aiassist-live i{flex:none;width:8px;height:8px;border-radius:50%;background:#5ad19a}",
			".aiassist-live.aiassist-live-on i{animation:aiassist-live-p 1s infinite}",
			".aiassist-live.aiassist-live-warn i{background:#f0a64b}",
			".aiassist-live span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
			".aiassist-live button{flex:none;border:0;border-radius:999px;padding:5px 12px;font-size:12px;font-weight:600;cursor:pointer;background:#fff;color:#1f2233}",
			".aiassist-live button:focus-visible{outline:2px solid #8ab4ff;outline-offset:2px}",
			"@keyframes aiassist-live-p{0%,100%{opacity:1}50%{opacity:.25}}",
			".aiassist-typed{animation:aiassist-live-f 1.6s ease-out}",
			"@keyframes aiassist-live-f{0%{box-shadow:0 0 0 3px rgba(90,209,154,.9);background:rgba(90,209,154,.18)}100%{box-shadow:0 0 0 0 rgba(90,209,154,0);background:transparent}}",
			"@media (prefers-reduced-motion:reduce){.aiassist-live.aiassist-live-on i,.aiassist-typed{animation:none}}",
		].join("");
		document.head.appendChild(s);
	}

	function show(text, mode) {
		css();
		if (!bar) {
			bar = document.createElement("div");
			bar.className = "aiassist-live";
			bar.setAttribute("role", "status");
			bar.setAttribute("aria-live", "polite");
			bar.innerHTML = "<i></i><span></span><button type='button'></button>";
			bar.querySelector("button").addEventListener("click", function () {
				if (run && !run.stopped) stop();
				else hide();
			});
			document.body.appendChild(bar);
		}
		clearTimeout(hideTimer);
		bar.hidden = false;
		bar.className =
			"aiassist-live" +
			(mode === "on" ? " aiassist-live-on" : mode === "warn" ? " aiassist-live-warn" : "");
		bar.querySelector("span").textContent = text;
		bar.querySelector("button").textContent = mode === "on" ? __("Stop") : __("OK");
		if (mode !== "on") hideTimer = setTimeout(hide, 9000);
	}

	function hide() {
		clearTimeout(hideTimer);
		if (bar) bar.hidden = true;
	}

	function lit($el) {
		if (!$el || !$el.length) return;
		$el.removeClass("aiassist-typed");
		// Restart the animation for a field typed into twice.
		void $el[0].offsetWidth;
		$el.addClass("aiassist-typed");
	}

	/* ── the steps ──────────────────────────────────────────────────────── */
	function openNew(doctype) {
		return new Promise(function (resolve, reject) {
			frappe.model.with_doctype(doctype, function () {
				// The whole form, not the quick-entry box: the person should see
				// every field that gets filled.
				var doc = frappe.model.get_new_doc(doctype, null, null, true);
				frappe.set_route("Form", doctype, doc.name);
				waitFor(function () {
					var frm = openForm();
					return frm && frm.doctype === doctype && frm.doc.name === doc.name && frm;
				}, FORM_WAIT).then(resolve, reject);
			});
		});
	}

	// The form a step was meant for, if it is still the one on screen.
	function formFor(on) {
		var frm = openForm();
		if (!frm || !on || frm.doctype !== on.doctype) return null;
		// A new form has no name the server knows; it is checked by type alone.
		if (on.name && frm.doc.name !== on.name && !frm.is_new()) return null;
		return frm;
	}

	// Is what the form holds what was typed? Numbers are compared as numbers:
	// the form keeps 12 where "12" was typed.
	function holds(have, want) {
		if (typeof want === "number" || (want !== "" && !isNaN(want) && !isNaN(parseFloat(have))))
			return Math.abs(parseFloat(have) - parseFloat(want)) < 1e-9;
		return String(have == null ? "" : have) === String(want == null ? "" : want);
	}

	function setField(frm, step) {
		var field = frm.get_field(step.field);
		if (!field) return Promise.resolve(false);
		try {
			frm.scroll_to_field(step.field, false);
		} catch (e) {
			/* seeing it is a nicety */
		}
		return Promise.resolve(frm.set_value(step.field, step.value))
			.then(settled)
			.then(function () {
				// The form's own scripts may write over a field a moment after
				// it is set (a customer brings a delivery date of its own).
				// What the person asked for is typed once more, and then left.
				if (frm.doc && !holds(frm.doc[step.field], step.value))
					return frm.set_value(step.field, step.value);
			})
			.then(function () {
				lit(field.$wrapper);
				return true;
			});
	}

	function blank(row, values) {
		return values.every(function (v) {
			return !has(row[v.field]);
		});
	}

	function litRow(frm, table, row) {
		try {
			var grid = frm.get_field(table).grid;
			var gr = grid.grid_rows_by_docname[row.name];
			if (gr && gr.wrapper) lit(gr.wrapper);
		} catch (e) {
			/* seeing it is a nicety */
		}
	}

	function typeInto(frm, table, row, values) {
		var chain = Promise.resolve();
		values.forEach(function (v) {
			chain = chain
				.then(function () {
					return frappe.model.set_value(row.doctype, row.name, v.field, v.value);
				})
				.then(settled);
		});
		return chain
			.then(function () {
				return sleep(200);
			})
			.then(settled)
			.then(function () {
				// An item brings its price list rate, and a quantity can bring a
				// pricing rule, each a moment after it is typed. A rate the
				// person stated is typed once more after all that, and stays.
				var again = Promise.resolve();
				values.forEach(function (v) {
					if (
						locals[row.doctype] &&
						locals[row.doctype][row.name] &&
						!holds(row[v.field], v.value)
					)
						again = again
							.then(function () {
								return frappe.model.set_value(
									row.doctype,
									row.name,
									v.field,
									v.value
								);
							})
							.then(settled);
				});
				return again;
			})
			.then(function () {
				frm.refresh_field(table);
				litRow(frm, table, row);
				return true;
			});
	}

	function addRow(frm, step) {
		var rows = frm.doc[step.table] || [];
		// A new form starts with one empty line in a table that must have one.
		// Typed into, not added after, or the form would keep an empty line.
		var row = rows.length === 1 && blank(rows[0], step.values) ? rows[0] : null;
		if (!row) {
			row = frm.add_child(step.table);
			frm.refresh_field(step.table);
		}
		try {
			frm.scroll_to_field(step.table, false);
		} catch (e) {
			/* seeing it is a nicety */
		}
		return typeInto(frm, step.table, row, step.values);
	}

	function setRow(frm, step) {
		var row = (frm.doc[step.table] || [])[step.row - 1];
		if (!row) return Promise.resolve(false);
		return typeInto(frm, step.table, row, step.values);
	}

	function removeRow(frm, step) {
		var row = (frm.doc[step.table] || [])[step.row - 1];
		if (!row) return Promise.resolve(false);
		var grid = frm.get_field(step.table).grid;
		var gr = grid.grid_rows_by_docname[row.name];
		// The grid's own remove, so the form's totals follow as they would for a person.
		if (gr && gr.remove) gr.remove();
		else {
			frappe.model.clear_doc(row.doctype, row.name);
			frm.refresh_field(step.table);
		}
		return Promise.resolve(true);
	}

	function label(step) {
		if (step.op === "row") return __("Adding to {0}", [__(step.label || step.table)]);
		if (step.op === "row_set")
			return __("Changing line {0} of {1}", [step.row, __(step.label || step.table)]);
		if (step.op === "row_remove")
			return __("Removing line {0} of {1}", [step.row, __(step.label || step.table)]);
		return __(step.label || step.field || "");
	}

	function stop() {
		if (run && !run.stopped) run.stopped = true;
	}

	/* Carry out a checked plan. Resolves with {typed, stopped, problem}. */
	function play(plan) {
		var steps = (plan && plan.steps) || [];
		stop();
		if (!steps.length) return Promise.resolve({ typed: 0 });
		var me = (run = { stopped: false });
		var frm = null;
		var typed = 0;
		var what = "";

		function finish(out) {
			if (run === me) run = null;
			if (out.problem) show(out.problem, "warn");
			else if (out.stopped)
				show(__("Stopped. What was typed is still there, and nothing is saved."), "warn");
			else
				show(
					__("{0} is filled in, not saved. Check it, then press Save.", [what]),
					"done"
				);
			return out;
		}

		var chain = Promise.resolve();
		steps.forEach(function (step) {
			chain = chain.then(function (halt) {
				if (halt) return halt;
				if (me.stopped) return { typed: typed, stopped: true };
				if (step.op === "new") {
					what = __(step.doctype);
					show(__("Opening a new {0}", [what]) + "…", "on");
					return openNew(step.doctype)
						.then(function (f) {
							frm = f;
							return settled();
						})
						.then(function () {
							return sleep(250);
						})
						.then(function () {
							return null;
						})
						.catch(function () {
							return {
								typed: typed,
								problem: __("The {0} form did not open. Nothing was typed.", [
									what,
								]),
							};
						});
				}
				var target = step.on ? formFor(step.on) : frm && openForm() === frm ? frm : null;
				if (!target || (target.doc.docstatus || 0) !== 0) {
					return {
						typed: typed,
						problem: typed
							? __("You moved to another screen, so I stopped. Nothing is saved.")
							: __("The form this was for is no longer open. Nothing was typed."),
					};
				}
				frm = target;
				what = what || __(frm.doctype);
				show(__("Typing") + ": " + label(step), "on");
				var doing =
					step.op === "set"
						? setField(frm, step)
						: step.op === "row"
						? addRow(frm, step)
						: step.op === "row_set"
						? setRow(frm, step)
						: step.op === "row_remove"
						? removeRow(frm, step)
						: Promise.resolve(false);
				return doing
					.then(function (ok) {
						if (ok) typed++;
						return settled();
					})
					.then(function () {
						return sleep(STEP_PAUSE);
					})
					.then(function () {
						return null;
					})
					.catch(function () {
						// One field the form would not take is not a reason to
						// abandon the rest: the person sees what is missing.
						return null;
					});
			});
		});
		return chain.then(function (halt) {
			return finish(halt || { typed: typed, stopped: me.stopped });
		});
	}

	// Esc stops the typing before it does anything else on the page.
	document.addEventListener(
		"keydown",
		function (e) {
			if (e.key === "Escape" && run && !run.stopped) {
				stop();
				e.stopPropagation();
			}
		},
		true
	);

	window.__ai_assist_live = {
		capture: capture,
		play: play,
		stop: stop,
		busy: function () {
			return !!(run && !run.stopped);
		},
	};
})();
