### AI Assist

Ask your ERPNext a question in plain language and get the answer with the documents behind it. This is the app a
customer installs on their own ERPNext site.

### Features

**On WhatsApp, the headline**

- **Ask from your phone.** "What is outstanding from Sunrise Traders?" The answer comes back in the chat, from your
  own ERPNext, with the figures behind it.
- **Voice notes.** Hold the mic and ask. English and 22 Indian languages, mixed if you like. It can answer in a
  voice message too.
- **The document itself.** "Send me invoice 123" and the PDF arrives in the chat, in your usual print format.
- **Drafts on request.** "Make a quotation for Sunrise, 20 widgets at 450." It reads back what it will create and
  waits for your yes.
- **Only your team.** A whitelist of numbers, each tied to one ERPNext user and answered with that user's
  permissions. Any other number gets nothing.
- **Linked in a minute.** Scan one code with the phone that holds your business number, as for WhatsApp Web.
- **Briefings, without asking.** Write a question once and choose when: every day, on weekdays, weekly or monthly.
  The answer arrives on that person's WhatsApp each time, built from what they are allowed to see.
- **Alerts the moment it happens.** A large order submitted, an invoice cancelled, a new lead. The people you name
  are told on WhatsApp straight away. No credits are used. See `docs/BRIEFINGS-AND-ALERTS.md`.

**On every Desk page**

- **A round button, bottom right (Alt + A).** Ask about sales, stock or money owed; it answers and opens the right
  list or report.
- **Instant answers.** Ready-made questions for Accounts, Sales, Purchase, Inventory, HR, Manufacturing and
  Projects that come back in under a second. You choose which departments appear.
- **CoWork: say it and watch it typed.** "Sales order for Ramesh, 10 bags of rice at 450." The form opens in front
  of you and fills in as you watch. Correct it by saying so ("make it 12"), stop it at any moment, and save it
  yourself: it has no way to save or submit. See `docs/TYPING-ON-SCREEN.md`.
- **The same on WhatsApp.** Ask by text or voice note and the form comes back in the chat with your ERP's own
  prices and totals. Correct it by replying, and it is saved as a draft only when you reply "save".
- **Or have a draft made.** Quotations, invoices, orders, payments, stock entries. A person checks and submits.
- **Read a bill or receipt.** Attach a photo or PDF, say what you want done with it, and send. Or start from a ready-made request: a purchase invoice, an expense claim, a journal entry. Nothing is read until you send. A bill from a supplier already in your books is matched on your own site, to the item it was booked to last time, and costs only the reading. The file itself is attached to the document made from it.
- **A full page at `/assist`** for longer work, with light and dark themes and voice input.

**For administrators**

- **MCP connector for Claude and ChatGPT.** One address, pasted once, and people query the ERP from the assistant
  they already use: fifteen tools, sign-in through your site, a read-only switch and a rate limit. It runs on your
  site and spends no credits. Works with any MCP client. See `docs/CONNECTOR.md`.
- **Builder: change the ERP by asking.** A field, a workflow, a report, a view. Every change is staged for a
  System Manager to review, apply, and take back.
- **Business notes: teach it your business.** Your financial year, your price lists, what things are called
  here. Written down once, and every answer takes them into account, in the app and on WhatsApp.
- **A welcome guide** that walks through setup step by step, and a status page that says plainly what is wrong.
- **Usage you can see.** Every answer logged with who asked, from where and what it cost; a usage report; a
  credits page to top up. Stored questions can be switched off or deleted after a set number of days.

**Safe with your books**

- Answers follow each person's own ERPNext permissions, never more.
- Nothing is submitted for you. Documents are made as drafts.
- New sites start with free trial credits.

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

### Getting it

AI Assist is installed from the Frappe Cloud Marketplace like any other app: open your site, choose **Apps**, and
add **AI Assist**. For a bench you host yourself, see [docs/INSTALL.md](docs/INSTALL.md).

### After installing

Open the Desk. Whoever administers the site is taken once to **AI Assist → Start Here**, a guide that shows what
is left to do and does each step from its own button:

1. **Connect this site.** One form, and the trial credits are loaded.
2. **Set up WhatsApp.** One press: a number that answers at once with nothing to scan, your team added from their
   user profiles, and each person emailed the link that opens the chat. Or link your own business number by scanning
   one code, as for WhatsApp Web.
3. **Add your team.** Only the numbers on this list are answered. Each person is answered with their own permissions.
4. **Ask your first question**, on WhatsApp or from the round button at the bottom right of any Desk page.

Everybody else is offered the same guide once, as a tour of what they can ask and where. It stays in the AI Assist
menu for later. See [docs/WHATSAPP-TEAM.md](docs/WHATSAPP-TEAM.md) for the team list.

### Shortcuts

What you ask often is one press away: the bolt beside the box, or `/` in an empty box. Keep your own from whatever
you have typed, put `[blanks]` in for the parts that change, and send `menu` on WhatsApp to pick by number. See
[docs/SHORTCUTS.md](docs/SHORTCUTS.md).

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
