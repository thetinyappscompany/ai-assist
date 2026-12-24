# Installing on a bench you host yourself

On Frappe Cloud, add AI Assist to your site from the Marketplace and skip this page.

On your own bench, with ERPNext version 16 already on the site:

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app https://github.com/thetinyappscompany/ai-assist --branch version-16
bench --site your-site.example install-app ai_assist
```

Then open the Desk. Whoever administers the site is taken once to **AI Assist → Start Here**, which walks through
connecting the site, linking a WhatsApp number and adding the team. The README describes each step.

Nothing else has to be installed on the machine: attached PDFs are read by a Python package that comes with the app.

## What the site needs before it can be connected

- **An address on the internet that starts with `https://`.** The assistant reads your ERP through that address,
  as the person who asked and with their permissions, so it has to be able to reach it. A site that only answers
  inside an office network, on `localhost`, or on plain `http://` cannot be connected, and **Connect This Site**
  says so.
- **The right address on record.** It is the site's `host_name` if one is set, and otherwise the address in your
  browser when you press **Connect This Site**. On Frappe Cloud this is already right. On your own bench, set it
  once if the site is ever opened by another name: `bench --site your-site.example set-config host_name
  https://your-site.example`.
- **Background workers running**, as on any production bench. WhatsApp replies, briefings and alerts are sent by
  them.

## After restoring a backup or moving a site

A site encrypts the secrets it stores with a key of its own, kept in the site's config as `encryption_key`. A
backup restored on another server, or a site moved to a new one, usually comes back with a different key. The
data is all there, but nothing saved in secret can be read any more, including the key that connects the site to
AI Assist.

AI Assist notices, and reconnects by itself. It asks the licence server for its key again, and the licence server
checks the request by calling the site back at the address it already has on record for it. Only the site at that
address gets a key, so a copy of the site running somewhere else cannot take over the account. This happens within
the hour, or within a minute of somebody asking a question or opening **AI Assist → Setup & Status**. The plan and
credits are untouched, and nothing is registered twice.

Until it has reconnected, questions are answered with "This site was restored or moved, and AI Assist has lost its
connection", and Setup & Status shows **This site has lost its connection** with a **Reconnect Now** button.

Reconnecting by itself needs the site to still answer at the address it was connected with. If the site now has a
different address, or cannot be reached from the internet, there are two other ways back:

1. **Put the old encryption key back.** Copy `encryption_key` from the old site's config into the new site's
   config (on Frappe Cloud: the site's **Site Config**). When you still have it this is the best fix of all,
   because it brings back every secret on the site at once, not only AI Assist's.
2. **Paste the site's key.** Ask your supplier for this site's key, open **Setup & Status**, and paste it under
   **Connect this site again**. The key is checked before it is kept and is never shown again.

Each person's own access is issued afresh the first time they ask something. Other secrets the site had saved, in
AI Assist or anywhere else in ERPNext, stay unreadable until they are entered again or the old encryption key is
put back.
