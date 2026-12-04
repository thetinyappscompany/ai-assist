### AI Assist

Ask your ERPNext a question in plain language and get the answer with the documents behind it. This is the app a
customer installs on their own ERPNext site.

### What this app is, and what it is not

This app is the part that runs on your site: the chat widget and the `/assist` page, the setup and account pages,
the connector for Claude and ChatGPT, the WhatsApp inbox, and the code that reads and drafts documents **as the
person who asked**, under that person's own ERPNext permissions.

It does not contain the assistant. The reasoning runs on the AI Assist service, which this site calls over HTTPS:
it works out what to look up, asks this site for it with the asking user's key, and writes the answer. So the app
needs a connection to the service and credits on the account to answer anything. Without them it installs and
opens, and tells you it is not connected.

What that means for your data:

- Nothing is submitted for you. The assistant creates drafts; a person submits them.
- A question is answered with the permissions of whoever asked it, never more. To make that possible this site
  issues an ERPNext API key for each person the first time they use the assistant, and shares it with the service.
- The connector for Claude and ChatGPT runs entirely on your site and spends no credits. See `docs/CONNECTOR.md`.
- Changes to the ERP itself (fields, workflows, reports) are staged as an AI Build that a System Manager reviews,
  applies, and can take back.
- On WhatsApp the assistant answers only numbers on the team whitelist, each as its own ERP user. A voice note is
  answered in text, and as a voice message too if the number is set to. Asked for a document itself ("send me
  invoice 123"), it attaches the PDF, if that person may print it. See `docs/WHATSAPP-TEAM.md`.
- It is the same ERPNext expert in the app and on WhatsApp: it reads your figures, drafts documents, and explains
  how something is done in ERPNext or why something was refused.

### Installation

You can install this app using the [bench](https://github.com/frappe/bench) CLI:

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app https://github.com/thetinyappscompany/ai-assist --branch version-16
bench install-app ai_assist
```

### After installing

Open the Desk. Whoever administers the site is taken once to **AI Assist → Start Here**, a guide that shows what
is left to do and does each step from its own button:

1. **Connect this site.** One form, and the trial credits are loaded.
2. **Link your WhatsApp number.** Scan one code with the phone that holds the business number, as for WhatsApp Web.
3. **Add your team.** Only the numbers on this list are answered. Each person is answered with their own permissions.
4. **Ask your first question**, on WhatsApp or from the round button at the bottom right of any Desk page.

Everybody else is offered the same guide once, as a tour of what they can ask and where. It stays in the AI Assist
menu for later. See [docs/WHATSAPP-TEAM.md](docs/WHATSAPP-TEAM.md) for the team list.

### Contributing

This app uses `pre-commit` for code formatting and linting. Please [install pre-commit](https://pre-commit.com/#installation) and enable it for this repository:

```bash
cd apps/ai_assist
pre-commit install
```

Pre-commit is configured to use the following tools for checking and formatting your code:

- ruff
- eslint
- prettier
- pyupgrade
### CI

This app can use GitHub Actions for CI. The following workflows are configured:

- CI: Installs this app and runs unit tests on every push to `develop` branch.
- Linters: Runs [Frappe Semgrep Rules](https://github.com/frappe/semgrep-rules) and [pip-audit](https://pypi.org/project/pip-audit/) on every pull request.


### License

mit
