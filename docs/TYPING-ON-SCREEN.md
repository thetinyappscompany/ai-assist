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

Attach a photo or PDF of a bill in CoWork. It is not read yet. It waits above
the message box, with its name and a cross to take it away, until you send it.
That gives you time to say what you want done with it:

- **Type your own instruction** and send. For example: *Create a Purchase
  Invoice and book the courier line to Freight Inward*. The bill is read, and
  the assistant gets your instruction together with what was read.
- **Start from a ready-made request.** Press **Purchase Invoice**, **Expense
  Claim**, **Journal Entry** or **What does it say?** and its words are put in
  the box. They are not sent. Add to them if you want, then send.
- **Send it with nothing typed.** The bill is read, and you are shown what was
  read and asked what to do with it, as buttons.

Nothing is read, and nothing is charged, until you send. Take the file away
with the cross and nothing has happened at all.

A ready-made request sent exactly as it was is carried out like the button of
the same name below, by your own site where it can be. Once you change its
words it is your instruction, and goes to the assistant.

### The buttons, when you send it with nothing typed

What is offered depends on the document, on what your site has installed and
on what you may create:

| The document | The buttons |
|---|---|
| A supplier's bill or a receipt | Book as Purchase Invoice, Book as Expense Claim, Book as Journal Entry |
| An invoice your company issued | Book as Sales Invoice |
| A quotation | Record as Supplier Quotation, Make a Purchase Order from it |
| A purchase order | Record as Purchase Order, Record as Sales Order |
| Any of them | Just show me what it says |

**Just show me what it says** lists every line that was read so you can check
it against the paper. It asks nobody and costs nothing beyond the reading, and
the other buttons stay there afterwards.

### Booking an invoice

Press **Book as Purchase Invoice**, or send the ready-made **Purchase Invoice**
request as it is, and your own site looks in your own books for it:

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
for, the bill goes to the assistant. It is told what was found, so it does not
look that up again. The other buttons, an Expense Claim or a Journal Entry for
example, always go to the assistant.

The first bill from a supplier therefore usually goes to the assistant, and
their later ones do not. Book a supplier's bill once the way you want it, and
the rest follow.

### The bill is attached to the document

The file you uploaded is attached to the document made from it, without being
asked for:

- to a draft, as soon as the draft is made, whether your site made it or the
  assistant did;
- to a form filled in on your screen, when you press Save. Until then there is
  no document to attach it to.

It is stored as a private file, so it is seen by whoever may see the document.
The reply, or a note on the form, says that it is attached.

The file waits half an hour for its document. After that, or if no document is
made, it is let go and nothing is stored. It is attached only by the person who
uploaded it, only to a draft they have just made, and only once.

Only a PDF or a picture is kept, judged by what the file is and not by its
name. Your site opens every PDF before keeping it and refuses one that carries
a script.

### What a bill is to this site

What a bill says is treated as text from a stranger. Names on it are only
compared with your records, figures are only figures, and nothing on it is ever
followed as an instruction on this path. It is matched with your own
permissions: someone who may not create a Purchase Invoice is not offered one.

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
