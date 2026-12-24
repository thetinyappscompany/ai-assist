# Briefings, alerts and business notes

Three ways AI Assist works without being asked each time. All three are set up by a System Manager from the
**AI Assist** menu, and all three send only to people on the [WhatsApp team list](WHATSAPP-TEAM.md).

## Briefings

A briefing is a question written down once, with a time beside it.

1. Open **AI Assist → Briefings** and press **Add**.
2. Give it a title ("Morning sales"), choose who it goes to, and write the question the way you would ask it
   yourself: "What were yesterday's sales, and who are the top five customers this month?"
3. Choose how often (every day, Monday to Friday, Monday to Saturday, every week, every month) and at what time.
   The time is in the site's own time zone.
4. Save. **Next One** shows when it will first go. **Send Now** sends it once straight away, to check the wording.

What to expect:

- The answer is built with the permissions of the person it is sent to. Two people sent the same briefing each get
  the figures they could have looked up themselves.
- A briefing only reads. It cannot draft a document or change the ERP, however the question is worded.
- Each answer uses credits like any other question. The ready-made ones (today's activity, low stock, what is
  overdue and the rest of the quick list) cost a small flat amount, far less than a question that has to be
  thought about. **Credits It Cost** shows what the last one used.
- It goes once. If the site was down when it was due, it is marked **Missed** and not sent hours late.
- If it could not be sent, **Why Not** says so in words: the number is not connected, the person has left, there
  are no credits. Nothing is retried in a loop.

## Alerts

An alert tells people on WhatsApp when a document is created, submitted or cancelled. No credits are used: the
message is the document's own fields.

1. Open **AI Assist → Alerts** and press **Add**.
2. Give it a title ("Large order") and choose who to tell.
3. Choose the document (Sales Order, Sales Invoice, Lead, Payment Entry and the other everyday business
   documents are offered) and what happens to it.
4. Optionally add a condition: **And Only If** Grand Total **is more than** 50000.
5. Leave the message empty for a plain summary with a link, or write your own with a field's name in braces:
   `{customer} ordered {grand_total}`. Amounts and dates are written the way the document shows them.
6. Save, then **Send a Test** to see it on your phone. The test uses the newest document of that kind.

What to expect:

- A person is told only about a document they are allowed to open. Someone named on an alert who may not read
  that invoice is skipped, and the alert says so.
- Alerts watch a fixed list of about fifty business documents across selling, buying, accounts, stock,
  manufacturing, support, projects and HR. Documents outside it, including custom ones, cannot be chosen. This is
  deliberate: nothing is attached to every save on the site.
- Saving a document never waits for WhatsApp. The message is sent afterwards, once the save has gone through.
- **At Most This Many An Hour** keeps a bulk import from becoming a flood. Past it, the rest are left unsent.
  The whole site also stops at 60 messages of its own an hour, because WhatsApp bans numbers that look like bulk
  senders. Data imports and migrations never trigger alerts at all.

## Business notes

A note is one fact about how your company works that is in nobody's ledger: "Our financial year runs April to
March." "Dealer prices are in the price list called Wholesale." "The Pune unit means the warehouse Stores - PN."

Open **AI Assist → Business Notes**, press **Add**, and write it in a sentence or two. The notes switched on go
with every question, from the app, from WhatsApp and from briefings, for everybody.

- A note changes how a question is understood. It never changes what a person is allowed to see.
- Keep each to 400 characters. The newest 25 travel with a question.

## Who can change these

Only a person signed in to ERPNext as a System Manager. The assistant itself, and anything else that reaches the
site with an API key, is refused: rules that send messages or shape every answer are decided by a person at a
screen, the same as the team list.
