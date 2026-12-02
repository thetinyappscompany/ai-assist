# Connecting Claude or ChatGPT to this site

One address, pasted once. After that somebody asks "how much do my customers owe
me" in their own Claude or ChatGPT window and the answer comes out of this
site's records, with links to the documents behind it.

It is an MCP connector: the open protocol both Claude and ChatGPT use to reach a
system they do not host. The assistant does the thinking on their subscription,
so this costs no AI Assist credits. The site does the reading, as the person who
signed in, which is the whole design:

**A connector never sees more than its owner can see in the Desk, and it cannot
submit anything.**

---

## What you need first

| | |
|---|---|
| The app | `ai_assist` on a Frappe v16 site. v15 has no OAuth discovery and cannot do this. |
| HTTPS | A real certificate. Claude and ChatGPT both refuse an `http://` connector, and so would we: tokens travel on every call. |
| A login | System Manager, to turn it on. Anyone with a site login can then connect, unless you restrict it below. |

Nothing else. No client id to register, no secret to copy, no key to paste into
Claude. Frappe v16 ships the whole sign-in handshake, including registering the
client on the fly, and the button below switches it on.

---

## 1. Turn it on

Open **/app/ai-assist-setup** and press **Turn On The Connector** on the
*Connect Claude or ChatGPT* card.

That does three things: opens the endpoint, switches on Frappe's OAuth
discovery documents so a client can find the sign-in page by itself, and fetches
the tool list. The card then shows the address, how many tools are offered, the
limits in words, and how many calls the connector made today.

The address is always:

```
https://<your-site>/api/method/ai_assist.mcp.serve
```

Press **Copy Address**.

## 2. Paste it into Claude

Settings → Connectors → **Add custom connector** → paste the address → Add.
Claude then opens your site's sign-in page. Sign in as the user the connector
should act as, press **Allow**, and the tools appear in the chat.

## 3. Or into ChatGPT

Settings → Connectors → **Create** (developer mode) → paste the same address.
The sign-in is the same.

Other MCP clients work too, and need nothing special: Claude Code
(`claude mcp add --transport http erpnext <address>`), Cursor, Zed, anything
that speaks Streamable HTTP. There is no separate configuration for any of them.

---

## Which user to connect as

The connector inherits the roles of whoever signed in. So the question is not
"what can the connector do", it is "who did you sign it in as".

Signing in as Administrator gives an assistant the run of the site. That works,
and it is the wrong default. Make a user with the roles the work needs, say
Accounts User and Sales User, and connect as that. The answers get narrower and
so does anything that goes wrong.

Each person who adds the connector signs in as themselves, so two people on the
same site get two different views of it without any configuration.

---

## What it can do

Fifteen tools, in the order a question usually needs them.

**Finding its feet**

| Tool | What it answers |
|---|---|
| `get_context` | Who am I, which company, what is today, which financial year is open. |
| `resolve_period` | "last fiscal year" into exact dates, on your financial year, not the calendar's. |
| `list_doctypes` | What this site keeps, including the document types added for this business. |
| `list_reports` | Which reports exist and what each one needs to be given. |

**Reading**

| Tool | What it answers |
|---|---|
| `list_documents` | Rows, filtered, sorted, with a link to each. |
| `get_document` | One document in full, child tables included. |
| `count_documents` | How many. |
| `aggregate` | Totals, averages, grouped by anything. Every total comes from here. |
| `search_link` | Finds the real record behind a half-remembered name. |
| `get_doctype_fields` | What a document type holds, so it can filter on the right field. |
| `run_report` | Any report you already have, Accounts Receivable included. |
| `open_in_erpnext` | A link into the Desk: a list, a form, a report, a print view. |

**Writing**

| Tool | What it does |
|---|---|
| `create_record` | Creates a **draft**. |
| `update_record` | Changes a draft. |
| `add_comment` | Leaves a comment on a document, in the assistant's own name. |

Totals never come from counting rows. `list_documents` is capped, so a total
built from it would be quietly wrong, and the tool descriptions say so to the
model before it tries.

## What it cannot do

- **It cannot submit.** Not "it is told not to": there is no submit tool, and no
  branch in the code that submits anything. A draft stays a draft until a person
  opens it and submits it. Same for cancel, amend and delete.
- **It cannot read your secrets.** AI Assist Settings, OAuth clients, Email
  Accounts, Social Login Keys, Webhooks, Connected Apps and Token Caches are
  refused for both reading and writing, whatever roles the user holds. A
  connector that could read an API key could become something else entirely.
- **It cannot change users, roles, permissions or scripts.** Those are
  read-only to it even for an Administrator.
- **It cannot see another site.** One connector, one site, one user.

Creating the same thing twice is also handled: an assistant that retries a
`create_record` within a minute gets the first document back rather than a
second copy of it.

---

## Narrowing it further

All on **AI Assist Settings**, under *Connector (MCP)*. They apply to every
connector on the site, on top of each person's own permissions.

| Setting | Effect |
|---|---|
| **Read only** | The three write tools are not offered at all. The connector cannot draft or comment, whatever roles the person holds. |
| **Restrict to role** | Only holders of that role may connect. Everyone else gets a message naming the role to ask for. |
| **Limit to these document types** | One per line. Everything else is refused, even to an Administrator. Use it to point a connector at Sales Invoice and Payment Entry and nothing else. |
| **Calls per person per hour** | 240 by default, `0` for no limit. An assistant in a loop can make thousands of calls before anyone notices, and the person who notices is whoever is waiting for the site to load. |

Turning the connector off closes it for everybody immediately. It leaves
Frappe's OAuth discovery switched on, because by then another integration on the
site may be relying on it.

---

## Things worth knowing

**Five ready questions.** The connector offers prompts, so the whole question is
one click in the client rather than something to phrase: *Who owes me money*,
*Record a payment received*, *Month-end check*, *Everything about one customer*,
*Stock position*. Each takes an argument and each has a sensible default.

**Two attachments.** `This site` and `Document types` are offered as resources,
so a client that prefers to pin context rather than ask for it can hold the
company, the user and the financial year in the conversation from the start.

**Links, not just numbers.** When a tool answers with a document it also hands
back a link to it, which a client can render as something clickable. An answer
you cannot check against the record is not worth much.

**Test It.** The button on the card walks every tool against this site and shows
what each one answered. What it finds is almost never the connector: no default
company, a mode of payment with no account, a user without the roles they
thought they had. Better found here than in somebody's chat window. Pressing it
creates nothing.

**What It Did.** Every call is logged: who, which tool, when, whether it worked.
Filter AI Call Log on channel `MCP`. Connector calls cost nothing, so the number
beside *Calls today* is for watching usage, not spend.

---

## When it does not work

| What you see | What it is |
|---|---|
| Claude says it cannot connect, before any sign-in page | The address is `http://`, or the site is not reachable from the internet. |
| "Sign-in discovery is switched off in OAuth Settings" on the card | Someone cleared those checkboxes. Turn the connector off and on again. |
| *The AI Assist connector is switched off on this site* | It is off. Setup page, **Turn On The Connector**. |
| *Your account is not allowed to use the AI Assist connector* | **Restrict to role** is set and this user does not hold it. The message names the role. |
| *That is N connector calls in the last hour* | The rate limit. It clears as the hour rolls on. |
| *Tools offered: Could not be read* | The site could not reach the AI Assist service for the tool list. It keeps serving the last list it had. Check that this server can make outbound HTTPS requests, then press **Turn On The Connector** again. |
| A tool answers with an ERPNext complaint | Usually the right answer. The connector passes the site's own message through rather than dressing it up. |
