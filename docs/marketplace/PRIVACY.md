# Privacy Policy — AI Assist

Draft. Publish this as a web page and put that URL in the Marketplace listing;
a file in a repository does not satisfy the Privacy Policy URL requirement.

Replace the bracketed items before publishing. Every factual claim below was
checked against the code on 27 November 2026 — if the app changes, change this.

**Last updated: [date]**
**Published by: The Tiny App Company ("we")**
**Contact: info@thetinyappcompany.com**

## What this covers

AI Assist is an app you install on your own Frappe or ERPNext site. This policy
covers what the app does with data when you use it. It does not cover your
Frappe Cloud account, which Frappe handles under its own policy.

## What leaves your site

When you ask AI Assist a question, these leave your site:

- **Your question**, as you typed or spoke it.
- **The data needed to answer it.** The app reads records from your site, such
  as invoices, payments and stock levels, and the relevant parts are sent to a
  language model so it can phrase an answer.
- **Who asked**, as a user identifier, so answers respect that person's
  permissions.

They go to our service at `[control plane hostname]`, which forwards them to
the language model provider configured in AI Assist Settings.

**Your business records are not copied into our systems for storage.** They
pass through in order to answer the question in front of you.

## What we keep, and for how long

| What | Where | How long |
|---|---|---|
| Usage counts: tokens, cost, timing, model | Your site, in AI Call Log | Kept, so you can see what the app costs |
| The question and the answer text | Your site, in AI Call Log | **30 days by default**, then blanked. Change it in AI Assist Settings, or set 0 to keep indefinitely |
| Your conversations | Your site, in AI Conversation | Until you delete them |
| Licence and billing records | Our systems | As long as your licence is active, plus any period the law requires |

Storing the question and answer text can be switched off entirely: **AI Assist
Settings → Store Prompts and Responses**.

## Who can read your conversations

Each conversation belongs to the person who had it. The app enforces this in
the database, not only in the interface: **a System Manager cannot read another
person's chat.** The full model transcript, including the tool calls made to
answer a question, is never sent to any browser.

## Language model providers

The provider is yours to choose in AI Assist Settings. Your question and the
relevant records are processed under that provider's terms, which you should
read. We do not control their retention. Providers that offer a no-training
option are preferred, but this is a setting you own.

## WhatsApp

If you use the WhatsApp channel, messages pass through our gateway so they can
be delivered. Message content and sender numbers are stored on your own site as
WhatsApp Message records. Voice notes are transcribed by a provider you
configure.

## Your choices

- Turn off content storage, or shorten the retention window, in AI Assist
  Settings.
- Delete any conversation, or all of them, from the Copilot page.
- Uninstall the app. Records created on your site are yours and stay on your
  site.
- Ask us what licence and billing data we hold, and ask us to delete it, at the
  contact address above.

## Children

The app is for business use and is not directed at children.

## Changes

If this policy changes materially we will update the date above and note the
change on the listing.
