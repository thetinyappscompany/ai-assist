# Marketplace submission checklist

From the Frappe Cloud docs, read 27 November 2026:
publishing-an-app-to-marketplace, marketplace-guidelines, app-authoring-guidelines.

## Blocked on a decision or an asset

- [ ] **Make the repository public.** `Reformiqo/erpera-ai-assist` is private.
      "The dashboard does not accept a private repository." Nothing else can
      start until this is done, and it means publishing the source.
- [ ] **Logo.** Square, at least 200 x 200, logo centred, **no text in it** —
      it renders inside a circle and text does not scale. None in the repo.
- [ ] **Website URL.** No site exists yet.
- [ ] **Terms of Service URL.** Draft at TERMS.md, needs hosting and a lawyer.
- [ ] **Privacy Policy URL.** Draft at PRIVACY.md, needs hosting.
- [ ] **Screenshots.** Four, listed in LISTING.md. Fictional names, not a
      customer's data.
- [ ] **Demo video.** Two to three minutes. Both guideline pages ask for it.

## Done

- [x] **App name is unique.** `ai_assist` checked against all 399 published
      Marketplace apps: no match, nothing starts with it.
- [x] **Open source licence.** MIT. The copyright line used to read
      `[year] [fullname]`; it now names the holder.
- [x] **Current stable version.** v16, declared in
      `pyproject.toml [tool.bench.frappe-dependencies]`.
- [x] **Passing CI.** Mandatory for approval. Every run since October failed on
      a real bug in the MCP unknown-tool path; fixed, and the branch is green.
- [x] **Semgrep clean of real findings.** Errors 4 to 1. Three genuine issues
      fixed; the rest read and judged false positives, with reasons in the
      commit.
- [x] **README.** Was the generator's stub. Now says what the app does, what it
      needs, and how it treats your data.
- [x] **Settings doctype.** Recommended by the authoring guidelines; AI Assist
      Settings already exists.

## Then, in the dashboard

1. Settings › Profile › **Become a Publisher**.
2. Marketplace › **New App** › Add from GitHub › pick the repo and the
   `version-16` branch › **Add App**. Status becomes Draft.
3. **Complete Listing**: logo, the five links, summary and long description,
   then Versions › Show Releases › **Submit** the release.
4. Pricing tab if it is to be sold, then set a payout method.
5. **Mark app ready for review.** Status becomes In Review.

Review takes up to 10 days. The automated checks appear on the Audit Reports
tab; the personalised review starts once the Semgrep scan is clean. If it is
still In Review after 10 days, raise a ticket on the Support Portal.

After publishing, every push to the branch creates a release, which has to be
submitted from Versions › Show Releases to go live.

## One thing to think about before submitting

The guidelines say **"Apps should not persuade the user away from Frappe
Cloud."** Every model call routes through our own control plane, with per-site
licensing and separate billing. Paid connector apps exist on the Marketplace,
so this is unlikely to be disqualifying, but a reviewer will see it. The
listing should be plain about what leaves the site and what is charged for,
rather than letting the reviewer discover it.
