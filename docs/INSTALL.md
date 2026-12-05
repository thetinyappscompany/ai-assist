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
