# WhatsApp without a phone to link: the shared number

Linking your own WhatsApp number needs a spare phone and a scan. The shared
number needs neither. It is one WhatsApp number that AI Assist keeps connected,
and it answers for every company that chooses it.

It is the quick way to start, and the right way to try AI Assist on WhatsApp.
A number of your own is still the better home once your team relies on it.

## What is the same

Everything about who is answered. A message that arrives by the shared number
is treated exactly like one on a number you linked:

- Only people on the [WhatsApp team list](WHATSAPP-TEAM.md) are answered.
- Each is answered as their own ERP user, with that user's permissions.
- Tasks still need **Can Give Tasks**, and still read back what they are about
  to create and wait for a yes.

## What is different

| | Shared number | Your own number |
|---|---|---|
| Setting up | One button | A spare phone and a scan |
| Each person | Sends a join code once | Just writes |
| Answers questions and takes tasks | Yes | Yes |
| Briefings and alerts | No | Yes |
| Name on the chat | The shared number's | Your company's |

The shared number **only replies**. Each message a person writes lets it send
a few back, within 24 hours, and it never starts a conversation. That is what
keeps one number safe for many companies to share, so it is not a setting.
Briefings and alerts start conversations, so they need a number of your own.

Every answer begins with your ERP's address in square brackets, like
`[erp.yourcompany.com]`. Several companies answer from this one number, and
that line is how a person can see which one is speaking. It cannot be turned
off or changed from your site. Documents go out as PDF.

It is also slower than a number of your own when many companies are busy at
once: one number sends about ten messages a minute in all. A reply that
finds it full is not lost: it waits, and is sent within a few minutes, as soon
as there is room. (This needs the site's scheduler to be running, as it is on
any production bench.)

## Switch it on

1. Open **AI Assist → Start Here** and press **Set up WhatsApp**. (Or: **WhatsApp →
   Numbers / Instances → Use The Shared Number**, and then add and invite people
   yourself.)
2. You are shown what is about to happen: the shared number switched on, and
   the people who will be added, read from their user profiles. Untick anyone
   who should not be answered on WhatsApp and press **Set Up WhatsApp**.
3. Each person is emailed a link. It opens WhatsApp on their phone with a
   message already typed, `JOIN` and your code. They send it once. The reply
   names your ERP's address, so they can see they joined the right company,
   and tells them what they can ask.
4. A list shows who has joined and who has not. It keeps itself up to date
   while it is open.

Joining says which company a phone is writing to. It lets nobody in by itself:
only the people on your team list are answered. See
[WHATSAPP-TEAM.md](WHATSAPP-TEAM.md).

After that they just ask.

The **Join Link** button on the shared number's form shows the link again, and
who on the team list has joined.

## Someone who works for two companies

A phone belongs to one company at a time on the shared number. To move, the
person sends `LEAVE` and then the other company's join code. A join code sent
by a phone that already belongs to a company changes nothing, so a link from
a stranger cannot move anybody.

## Before it starts, your address is checked

When you press the button, AI Assist checks that your site really answers at
the address it has for it, because that address is what your people are shown
when they join. Nothing for you to do. If your site moves to a new address,
update it under **Setup & Status**, press **Use The Shared Number** again,
and ask your team to send the join code once more: nothing is passed on to the
new address until each person has seen it and agreed.

## Change the code, or stop

- **New Join Code** replaces the code. People who have already joined stay
  joined. The old link stops working for anyone new. Use it if the link went
  somewhere it should not have. It still let nobody in: only the team list
  does that.
- **Stop Using The Shared Number** ends it. Everyone who joined for your
  company is forgotten at once. The messages already exchanged stay in your
  inbox.

## Using both

You can link a number of your own at any time, and keep the shared one or stop
it. With both, briefings and alerts leave by your own number, and the guide's
**Ask on WhatsApp** link points at your own number.
