# Copilot

A Desk page at `/app/copilot` that opens on a conversation instead of a grid of
app icons: saved threads down the left, the transcript in the middle, one box to
type in at the bottom.

## Why it exists alongside the widget

The floating widget is for the page you are already on. You are looking at a
Sales Invoice, you ask something, you carry on. It keeps its thread in the
browser and loses it on reload, which is right for that job.

Copilot is for the other half: arriving with a question and no idea which list
answers it. That needs history, so threads live in the database and a question
asked on Monday on one machine is still there on Friday on another.

One deliberate difference. When a reply comes back with an action, the widget
*follows* it, because it floats over whatever you were doing and navigating
costs nothing. Copilot offers it as a chip instead, because navigating would
close the conversation you are reading.

## What is stored

| Doctype | Holds |
|---|---|
| `AI Conversation` | One thread: title, owner, agent, the model transcript, the agent's draft state |
| `AI Conversation Message` | One turn: role, content, time, any actions that came with it |

Two fields look redundant and are not. `messages` is what a person reads.
`history` is what the model is given on the next turn, tool calls and all, and
it is never sent to the browser.

**A thread is readable only by the person who had it.** The doctype's single
permission rule is `if_owner`, and `copilot._mine()` refuses by name as well, so
a System Manager cannot open someone else's chat from a list view. This is
deliberate: a chat with an ERP contains salaries, margins and customer names,
and it should not be browsable like ordinary configuration. `test_copilot.py`
fails if either guard is softened.

## Navigation

The page carries its own module rail: a narrow icon column on the left, built
from `frappe.boot.workspaces`, with each name shown on hover.

It is there because the Desk sidebar shows whichever workspace you arrived
from. On a page you land on, that is whatever you happened to open last, which
is not navigation. The rail lists the site's modules instead, and because it
reads the boot list it is already filtered by the user's blocked modules and
active domains: a user who cannot see Accounting gets no icon for it.

While Copilot is on screen the Desk sidebar is hidden, by a class on `<body>`
that the page removes when you route away. Two navigation columns side by side,
showing different things, is worse than either alone. Nothing about the sidebar
is written to, so its own width and collapsed state come back untouched.

The rail collapses to icons and opens to a list of names. The state is kept in
Frappe user settings, not in the browser: this app stores nothing client-side,
and a preference held server-side follows the person to their next machine.

Hiding the Desk sidebar needs `!important`, because the Desk sets `display`
inline from its own JS and an inline style beats a rule. That is the one place
in this stylesheet where overriding another component is the intent.

## Styling

Every colour is a Frappe token (`--primary`, `--card-bg`, `--control-bg`,
`--border-color`, `--text-muted`), and the buttons and the search field are
Frappe's own `btn` and `form-control` classes. The page follows the site's
theme and brand colour without being told what they are, and dark mode needs no
rule of its own.

The stylesheet is a bundle (`app_include_css = "copilot.bundle.css"`), not a
fixed `/assets/` URL. `/assets` is served with a one-year cache, so a fixed URL
would leave an edit unseen by anyone who had already loaded the old file.

## Making it the landing page

**AI Assist Settings → Copilot Page → "Open Copilot instead of the app grid".**

The checkbox writes `desktop:home_page`, which is the one value Frappe reads to
decide what `/app` opens. Clearing it writes `workspace` back and the app grid
returns. Nothing else moves: every workspace, list and report stays where it
was, and `/app/copilot` works either way.

## Endpoints

All of `ai_assist.copilot`, all scoped to the calling user:

| Method | Does |
|---|---|
| `conversations()` | The sidebar list, newest first |
| `conversation(name)` | One thread, without the model transcript |
| `start(agent)` | An empty thread |
| `send(message, conversation, agent)` | One turn, then writes both halves down |
| `rename(conversation, title)` | Retitle |
| `remove(conversation)` / `clear_all()` | Delete |
| `shortcuts()` | The opening suggestions |

`send` calls the agent **before** it writes anything. That is what makes the
page's own error message true: "your question was not saved, so you can send it
again". A refactor that saves the user's turn first would make that sentence a
lie, which is why there is a test for it.

## Titles

A thread is called "New chat" until the first question lands, then takes its
title from that question, cut at a word boundary at 70 characters. A title the
user has typed is never overwritten.
