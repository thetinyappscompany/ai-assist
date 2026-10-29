/* AI Assist app-mode adapter.
 * Injected before the app's own scripts. Routes the UI's legacy /api/* calls onto
 * Frappe whitelisted methods (ai_assist.api.*). Auth = the Frappe session.
 * The UI itself is untouched — same file, same look, same flows. */
window.AI_ASSIST_APP_MODE = true;
(function () {
  var origFetch = window.fetch.bind(window);
  var csrf = null, bootUser = null, bootConn = null, bootCompany = "";

  var bootP = origFetch("/api/method/ai_assist.api.boot", { headers: { Accept: "application/json" }, credentials: "include" })
    .then(function (r) {
      if (r.status === 401 || r.status === 403) { window.location.href = "/login?redirect-to=%2Fassist"; throw new Error("guest"); }
      return r.json();
    })
    .then(function (j) {
      var m = j.message || {};
      csrf = m.csrf_token; bootUser = m.user; bootConn = m.connection; bootCompany = m.company || "";
    });

  function mkResp(obj, status) {
    return new Response(JSON.stringify(obj), { status: status || 200, headers: { "Content-Type": "application/json" } });
  }
  function stub(obj, status) { return Promise.resolve(mkResp(obj, status)); }

  function frappeErrMsg(j) {
    var msg = "";
    try {
      var sm = JSON.parse(j._server_messages || "[]");
      if (sm.length) msg = (JSON.parse(sm[0]) || {}).message || "";
    } catch (e) {}
    if (!msg && j.exception) msg = String(j.exception).split("\n")[0].replace(/^[\w.]*(Error|Exception)[:]?\s*/i, "").trim();
    if (!msg && j.exc_type) msg = j.exc_type;
    return (msg || "Request failed").replace(/<[^>]+>/g, "");
  }

  async function call(method, args) {
    await bootP;
    var r = await origFetch("/api/method/" + method, {
      method: "POST", credentials: "include",
      headers: { "Content-Type": "application/json", Accept: "application/json", "X-Frappe-CSRF-Token": csrf },
      body: JSON.stringify(args || {}),
    });
    var j = {};
    try { j = await r.json(); } catch (e) {}
    if (!r.ok) return mkResp({ success: false, error: frappeErrMsg(j) }, 200);
    return mkResp(j.message !== undefined ? j.message : j, 200);
  }

  function sse(events) {
    var text = events.map(function (e) { return "data: " + JSON.stringify(e) + "\n\n"; }).join("");
    return new Response(text, { status: 200, headers: { "Content-Type": "text/event-stream" } });
  }

  function parseBody(opts) {
    try { return opts && opts.body ? JSON.parse(opts.body) : {}; } catch (e) { return {}; }
  }

  async function route(path, opts) {
    var b = parseBody(opts);
    var company = b.company || bootCompany;

    /* auth / session */
    if (path === "/api/auth/me") return call("ai_assist.api.me");
    if (path === "/api/auth/logout") {
      await bootP;
      await origFetch("/api/method/logout", { headers: { "X-Frappe-CSRF-Token": csrf } });
      window.location.href = "/login?redirect-to=%2Fassist";
      return mkResp({ success: true });
    }
    if (path.indexOf("/api/auth/") === 0)
      return stub({ success: false, error: "Sign-in is managed by your ERPNext login." });

    /* basic / pro */
    if (path === "/api/basic") return call("ai_assist.api.basic", { message: b.message, company: company });
    if (path === "/api/basic/query") return call("ai_assist.api.basic_query", { query_id: b.query_id, company: company });
    if (path === "/api/basic/filtered")
      return call("ai_assist.api.basic_filtered", { query_id: b.query_id, applied_filters: b.applied_filters || [], sort_by: b.sort_by || "", company: company });

    /* max — emulate the SSE stream over one blocking call */
    if (path === "/api/max/stream") {
      var r = await call("ai_assist.api.max_chat", { message: b.message, conversation_history: b.conversation_history || [] });
      var d = await r.json();
      if (!d.success) return sse([{ type: "error", text: d.error || "AI error" }]);
      return sse([
        { type: "status", text: "Thinking…" },
        { type: "token", text: d.answer || "" },
        { type: "done", session_id: null, conversation_history: d.conversation_history || [], suggestions: [], deskLinks: [], usage: d.usage || {}, credits_used: d.credits_used },
      ]);
    }
    if (path === "/api/max/improvement-analysis") return stub({ success: true, answer: "Noted — thank you." });

    /* cowork */
    if (path === "/api/cowork/chat")
      return call("ai_assist.api.cowork_chat", { message: b.message, state: b.state || null, history: b.history || [] });
    if (path === "/api/cowork/tasks") return call("ai_assist.api.cowork_tasks", {});
    if (path === "/api/cowork/search") return call("ai_assist.api.cowork_search", { doctype: b.doctype, text: b.text || "" });
    if (path === "/api/cowork/vision") return call("ai_assist.api.vision_extract", { image: b.image });
    if (path === "/api/cowork/submit" || path === "/api/cowork/ocr-parse")
      return stub({ success: false, error: "Use the CoWork chat instead." });

    /* dashboard */
    if (path === "/api/today-summary") return call("ai_assist.api.today_summary_api", { company: company });
    if (path === "/api/dashboard-trends") return call("ai_assist.api.dashboard_trends", { company: company, days: b.days || 30 });
    if (path === "/api/business-health")
      return stub({ success: false, error: "Health score is coming to the app edition soon." });

    /* settings */
    if (path === "/api/settings/ai-provider")
      return call("ai_assist.api.set_provider", { llm_provider: b.llm_provider, llm_key: b.llm_key });
    if (path === "/api/save-connection" || path === "/api/save-connection-v2" || path === "/api/connection/update" ||
        path === "/api/test-connection" || path === "/api/onboarding/complete")
      return stub({ success: true, user: bootUser });

    /* stubs: things the app edition doesn't need */
    if (path === "/api/alerts") return stub({ success: true, alerts: [] });
    if (path.indexOf("/api/alerts/") === 0) return stub({ success: true });
    if (path === "/api/usage") return stub({ success: true, usage: {}, recent: [] });
    if (path === "/api/sessions") return stub({ success: true, sessions: [] });
    if (path.indexOf("/api/sessions/") === 0) return stub({ success: true, messages: [] });
    if (path === "/api/profile") return stub({ success: true, user: bootUser, profile: bootUser, employee: null, connection: bootConn });
    if (path === "/api/pricing") return stub({ success: true, plans: [] });
    if (path === "/api/billing/status") return stub({ success: true, synced: false, user: bootUser });
    if (path === "/api/billing/invoices") return stub({ success: true, invoices: [], portal_url: null });
    if (path.indexOf("/api/billing/") === 0) return stub({ success: false, error: "Billing is managed by your site." });
    if (path.indexOf("/api/team") === 0) return stub({ success: false, error: "Team access is managed in ERPNext → Users." });
    if (path.indexOf("/api/admin/") === 0) return stub({ success: false, error: "Not available in the app edition." });
    if (path === "/api/feedback" || path === "/api/feedback/nps") return stub({ success: true });
    if (path === "/api/search-link") return call("ai_assist.api.cowork_search", { doctype: b.doctype, text: b.txt || b.text || "" });
    if (path === "/api/filter-options/batch") return stub({ success: true, options: {} });
    if (path === "/api/health") return stub({ status: "ok", server: "ai_assist", modes: ["basic", "pro", "max"] });

    return stub({ success: false, error: "Not available in the app edition: " + path });
  }

  window.fetch = function (url, opts) {
    try {
      var u = typeof url === "string" ? url : (url && url.url) || "";
      if (u && u[0] === "/" && u.indexOf("/api/") === 0 && u.indexOf("/api/method/") !== 0) {
        return route(u.split("?")[0], opts);
      }
    } catch (e) {}
    return origFetch(url, opts);
  };

  /* App-mode cosmetics: hide SaaS-only chrome (billing, team, trial banner). */
  var css = document.createElement("style");
  css.textContent =
    "#nav-billing,#nav-team,#pg-billing,#billingBanner,#bnav-billing{display:none !important}" +
    ".upgrade-modal,.pill-lock{display:none !important}" +
    /* app edition: no marketing site, no in-app sign-in — Frappe session only */
    "#landing,#pg-auth{display:none !important}" +
    /* account/profile is managed by Frappe (Desk -> My Settings) */
    "#nav-profile,#pg-profile,#bnav-profile{display:none !important}";
  document.addEventListener("DOMContentLoaded", function () {
    document.head.appendChild(css);
    if ((location.hash || "").indexOf("profile") !== -1) history.replaceState({}, "", "#chat");
  });
})();
