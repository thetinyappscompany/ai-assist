## AI Assist

Ask your ERPNext a question in plain language and get the answer with the
documents behind it.

AI Assist adds a Copilot page to the Desk, a floating widget on every other
page, and a WhatsApp channel. Ask "which customers owe me money" or "what did
we sell last month" and it answers from your own data, with links to the Sales
Invoices, Payment Entries and reports it read.

### What it does

- **Ask in plain language.** No report builder, no filters to learn. The
  answer comes back with the documents behind it, so you can check it.
- **Specialist agents.** Separate agents for analysis, CoWork drafting and
  more, each with its own tools and its own limits.
- **Draft-only writes.** CoWork prepares a document and stops. Nothing is
  submitted without a person submitting it.
- **Invoice vision.** Photograph a supplier invoice and get a draft Purchase
  Invoice with the lines already filled in.
- **A deterministic query engine.** Common questions ("who owes me money",
  "low stock") are answered by real queries, not by a model guessing. The
  numbers are the same every time you ask.
- **Conversations that persist.** Threads are stored per user, readable only
  by their owner, and purged on a retention schedule.

### Privacy

Your ERPNext business data is never stored by AI Assist. Questions are answered
through a model provider you configure in AI Assist Settings. The model
transcript, including tool calls, is kept server-side and is never sent to the
browser. Each user's conversations are readable only by that user: a System
Manager cannot read another person's chat.

### Requirements

Frappe Framework v16 and ERPNext v16. A model provider key, set in AI Assist
Settings.

### Installation

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app https://github.com/Reformiqo/erpera-ai-assist --branch version-16
bench install-app ai_assist
```

### Documentation

- [Copilot](docs/COPILOT.md) — the Desk landing page
- [Connector](docs/CONNECTOR.md) — reaching this site from Claude and ChatGPT

### Contributing

This app uses `pre-commit` for code formatting and linting. Please
[install pre-commit](https://pre-commit.com/#installation) and enable it for
this repository:

```bash
cd apps/ai_assist
pre-commit install
```

Pre-commit is configured to use ruff, eslint, prettier and pyupgrade.

### CI

- **CI** installs the app and runs the unit tests on every push to
  `version-16`.
- **Linters** runs [Frappe Semgrep Rules](https://github.com/frappe/semgrep-rules)
  and [pip-audit](https://pypi.org/project/pip-audit/) on every pull request.

### Support

- Issues: https://github.com/Reformiqo/erpera-ai-assist/issues
- Email: info@thetinyappcompany.com

### License

MIT
