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

## After restoring a backup or moving a site

A site encrypts the secrets it stores with a key of its own, kept in the site's config as `encryption_key`. A
backup restored on another server, or a site moved to a new one, usually comes back with a different key. The
data is all there, but nothing saved in secret can be read any more, including the key that connects the site to
AI Assist.

AI Assist says so plainly. Questions are answered with "This site was restored or moved, and AI Assist has lost
its connection", and **AI Assist → Setup & Status** shows **This site has lost its connection**.

There are two ways back, and neither registers the site twice or touches its plan and credits.

1. **Put the old encryption key back.** Copy `encryption_key` from the old site's config into the new site's
   config (on Frappe Cloud: the site's **Site Config**). This is the better fix when you still have it, because
   it brings back every secret on the site at once, not only AI Assist's.
2. **Paste the site's key.** Ask your supplier for this site's key, open **Setup & Status**, and paste it under
   **Connect this site again**. The key is checked before it is kept and is never shown again.

After the second way, each person's own access is issued afresh the first time they ask something. Other secrets
the site had saved, in AI Assist or anywhere else in ERPNext, stay unreadable until they are entered again, which
is why the first way is the better one when the old key can still be found.
