# The assistant types on your screen

Ask CoWork for a document and it opens the form in front of you and fills it
in while you watch, as if somebody quick were typing it. Nothing is saved. You
check it, change what you like, and press **Save** yourself.

> "Sales order for Ramesh Traders, 10 bags of rice at 450"

A new Sales Order opens. The customer lands, then the item, the quantity and
the price. The form does the rest exactly as it does when you type: the
customer's address, the taxes, the totals.

## Say it, or speak it

Type in the CoWork box, or press the microphone and speak. While typing on
screen is on, what you say is sent as soon as you stop speaking. Voice input
needs Chrome or Edge.

## Change your mind as it goes

- **Correct it by saying so.** "Make it 12", "add 5 bags of sugar", "remove the
  second line", "deliver on Friday". The change goes to the form that is open,
  including anything you edited by hand.
- **Stop it.** Press **Stop** on the strip at the top of the page, or press
  **Esc**. What was already typed stays, and nothing is saved.
- **Say something new while it is still typing.** It stops, and does what you
  said next.
- **Walk away.** If you open another screen, it stops. It never types into a
  form it was not asked about.

## Upload a bill

Attach a photo or PDF of a bill in CoWork. It is read once, and then your own
site looks in your own books for it:

- **Who it is from.** The supplier with the name printed on the bill. "Pvt.
  Ltd.", "Limited", "M/s" and the like are set aside, so *BLUE DART EXPRESS
  LIMITED* on the bill is *Blue Dart Express Pvt. Ltd.* in your books. If two
  suppliers could both be meant, neither is chosen.
- **What each line is.** First, the item the same line from this supplier was
  booked to on an earlier bill. If the line is worded differently and every
  earlier bill from this supplier used one item, that item. Otherwise an item
  with exactly that name.

When all of it is found, a Purchase Invoice is filled in on your screen, with
the supplier, the bill's number and date, and each line. Nothing is saved. The
reply says which lines were booked "as on their last bill", so you know what to
look at, and what the bill's own total is, so you can check it against the
form's. On the AI Assist page, where there is no form to fill, a draft is made
instead and is not submitted.

A bill booked this way costs only the reading. The assistant is not asked
anything, so there is nothing more to charge.

When something is not found, a new supplier or a line your books have no item
for, the bill goes to the assistant as before. It is told what was found, so it
does not look that up again.

The first bill from a supplier therefore usually goes to the assistant, and
their later ones do not. Book a supplier's bill once the way you want it, and
the rest follow.

What a bill says is treated as text from a stranger. Names on it are only
compared with your records, figures are only figures, and nothing on it is ever
followed as an instruction on this path. It is matched with your own
permissions: someone who may not create a Purchase Invoice gets no form.

## What it cannot do

There is no way for it to save, submit, cancel or delete. Those stay yours: the
**Save** and **Submit** buttons, with every check your ERP runs when you press
them.

Each thing it is about to type is checked by your own site first, as you:

- you must be allowed to create that kind of document
- the field must exist, and not be hidden or read-only
- the field must be at a permission level you may write
- a customer, item or any other linked record must really exist
- a table line is typed whole or not at all

Anything that fails is left out, and the reply says what was left out and why.

## What is sent

To understand "make it 12", the assistant needs to know what form is open. So
with each CoWork message, the form on your screen goes with it: the document
type, up to 40 filled-in fields, and up to 25 lines of each table. It is used
for that one answer and is not kept. No picture of your screen is taken, and
nothing is sent from any other tab or window.

## Turn it off

Open the assistant, press **⋯**, and choose **Type on my screen: on** to switch
it off. CoWork then makes drafts as before, and nothing about your screen is
sent. The choice is remembered in this browser.

A Payment Entry is always made as a draft, on or off, because its accounts are
worked out for you.

## On WhatsApp

A phone has no ERPNext screen to type on, so on WhatsApp the same thing happens
in the chat. The form is held for the person, sent back to them in full after
every change with the prices and totals your ERP worked out, and saved as a
draft only when they reply **save**. See "Nothing is saved until they say so"
in `WHATSAPP-TEAM.md`.
