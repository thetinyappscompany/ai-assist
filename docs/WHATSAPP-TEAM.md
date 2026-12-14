# Who the assistant answers on WhatsApp

On WhatsApp a phone number is the whole of the sign-in. There is no password and
no screen, so one list decides who is answered: the **team whitelist**.

A number on the list is answered as the ERP user named beside it, with that
user's permissions and never more. A number that is not on the list gets the
holding text you set on the WhatsApp number, once a day, and nothing else.

No spare phone to link a number with? The list works the same on the
[shared number](WHATSAPP-SHARED-NUMBER.md).

## Add someone

Open **WhatsApp → Team Whitelist** (`/app/whatsapp-team-member`) and press
**Add WhatsApp Team Member**.

Choose the person under **Acts As (ERP User)** first. The rest is filled in
from their user:

- **Name** and **WhatsApp Number**, from the **Mobile No** on their user
  profile.
- **Can Give Tasks**, from their roles. It starts on if their roles let them
  create documents (orders, invoices, stock entries and the like) and off if
  their roles only read.

A line at the top of the form says what was taken and names their roles. Check
the number is the one they use on WhatsApp, correct anything that is not right,
and save.

| Field | What to put |
|---|---|
| **Acts As (ERP User)** | The person's own ERPNext user. Their roles decide what they can see and create. |
| **Name** | Who this is. Filled in from the user. |
| **WhatsApp Number** | Filled in from the user. If you type it: with the country code, `91 98765 43210`. Spaces, `+` and dashes are fine. |
| **Active** | Untick to pause the number without removing it. |
| **Can Give Tasks** | On: the assistant creates what they ask for. Off: they can ask questions only. Set from their roles; change it if you want. |
| **Can Change How The ERP Works** | Off unless you mean it. Lets them ask Builder to stage changes. Can only be ticked for someone with the System Manager or AI Builder role. |

A number written without a country code, as `98765 43210`, is read as a number
in your own country (the one in **System Settings**). If no number is filled
in, the person's user profile has no Mobile No, or it is not a full number:
type it on the form, or put it on their profile.

Only the user record is read. A number kept somewhere else, on an employee or a
contact, is not picked up.

You can add a number before it has ever written to you. If someone has already
written, open them under **WhatsApp → Contacts** and press **Add To Team
Whitelist**: the number is filled in for you.

## Add the whole team at once

On the Team Whitelist list, press **Add From Users**. It shows every enabled
Desk user who has a Mobile No on their user profile and is not on the list yet,
already ticked, with what their roles let them do: **questions and tasks** or
**questions only**. Untick anyone you do not want answered on WhatsApp and
press **Add To Whitelist**.

- Each person is added with the number on their profile and with **Can Give
  Tasks** set from their own roles. You can change it for each person
  afterwards.
- **Can Change How The ERP Works** is never given this way. Tick it on the
  person's own entry if you mean it.
- Administrator, portal users and disabled users are never offered.
- Anyone with no usable number on their profile is named at the bottom, so you
  know whose profile to fill in.

A Mobile No on a user profile does not put anyone on the list by itself.
Somebody is answered only once an administrator has saved their entry here.

## What "Can Give Tasks" creates

Invoices, payments, orders and stock entries are created as **drafts**. A person
opens and submits them. Nothing is submitted over WhatsApp.

Customers, suppliers, items and tasks have no draft state in ERPNext, so they are
**live** as soon as they are created. Give this box to people you would let
create those at their desk.

What a person may create is still limited by their own ERPNext roles.

## Nothing is created until they say yes

There is no screen on WhatsApp to check a draft on, and a voice note is guessed
into words before anything is done with it. So a task is always two messages:

1. They ask. Nothing is created. The assistant says back what it is about to
   create (what kind of record, for whom, the amounts and the dates) and asks
   them to reply **yes**.
2. They reply yes, by text or by voice. What was read back is created, exactly
   as it was read back.

What counts as yes: "yes", "ok", "go ahead", "haan", "kar do", "theek hai", the
same in Hindi and Gujarati script, or a thumbs up.

- **A correction is read back again.** "Yes but make it 6000" is not a yes. The
  assistant reads the corrected version back and waits for a new yes.
- **A no drops it.** "No", "nahi", "cancel" and "wait" all discard what was
  held.
- **The yes has to be the next message.** If they ask something else in
  between, what was held is gone, and a later "yes" creates nothing.
- **In the Desk nothing changes.** There the record opens in front of the
  person, so it is created at once, as before.

## Voice notes in Indian languages

People can speak to the number in English or in any Indian language, and mix
the two. For most languages nothing needs setting up.

Each entry on the list has an optional **Speaks (For Voice Notes)** field. Set
it when a person's voice notes keep being heard as the wrong language:

- Always set it for Odia, Urdu, Sindhi, Konkani, Maithili, Dogri, Bodo,
  Manipuri, Santali and Kashmiri. These cannot be told apart by ear from a
  neighbouring language.
- Set it for Marathi, Nepali or Assamese only if that person's notes come out
  as Hindi or Bengali.
- Leave it empty for everyone else.

It is a help, not a lock. Someone set to Marathi who sends a note in English or
Tamil is still heard in English or Tamil.

A spoken or typed yes is understood in these languages too, so a task read back
for confirmation can be confirmed in the language it was asked in.

## Answering with a voice message

Each WhatsApp number has **Answer With A Voice Message**, on the WhatsApp
Instance form under **Reply with AI**:

| Setting | What happens |
|---|---|
| Never | Text replies only. This is how a number starts. |
| When They Send A Voice Note | Someone who speaks gets the answer in text and then as a voice message. Someone who types gets text. |
| Always | Every answer is sent in text and then as a voice message. |

- The text reply always goes first. The voice message is the same answer again.
- It is spoken in the language of the answer, and the assistant answers in the
  language it was asked in: English or any Indian language.
- Only short answers are spoken. A long list or a table is sent as text only.
- What the person said is shown in the text so a mishearing can be caught. It
  is not read back aloud.
- Only people on the whitelist are ever answered by voice. The reply to
  everyone else stays text.
- Each voice message uses credits. Your AI Assist account page shows how many.
- If nothing is spoken although this is on, voice replies are not part of your
  plan yet. Ask your AI Assist provider.

## Getting the document itself

Someone on the list can ask for a document and get it as a PDF in the chat:
"send me invoice ACC-SINV-2026-00012", "share the quotation for Sunrise
Traders", "I need the PDF of that order".

- The answer comes first as text, and the PDF arrives right after it.
- It is printed as that person. They get it only if they may read and print
  that document in the ERP, exactly as with the Print button. Someone in sales
  who cannot open a purchase invoice cannot be sent one either.
- A draft or a cancelled document is sent only if **Print Settings** allow
  printing those.
- It prints in the document's usual print format, with its letterhead. A
  particular format can be asked for by name.
- At most 3 documents come with one answer. Ask again for more.
- A copy of every PDF sent is kept, privately, on its **WhatsApp Message**
  record, so there is a record of what went to whom.
- If a document cannot be sent, the reply says why in a line of its own.
- Reports and statements are answered in text. Only documents are attached.

## Taking access away

Any one of these stops a number at the next message:

- Untick **Active** on their entry, or delete it.
- **Disable their user** in ERPNext. This is the one to rely on when someone
  leaves: it closes the Desk and WhatsApp together.
- Tick **Blocked** on their contact. Nothing at all is sent back, the holding
  text included.

## Rules the list enforces

- One number is one person. The same number cannot be added twice.
- **Administrator and Guest cannot be chosen.** With Administrator, the only
  thing in front of the whole site would be a phone. Give each person their own
  user.
- **The assistant cannot edit the list.** It can only be changed by someone
  signed in to ERPNext. A change that arrives with an API key is refused,
  whoever's key it is, and the connector for Claude and ChatGPT refuses it too.
- Every change is kept in the entry's history: who added a number, and when.

## Limits that apply to everyone on the list

- A message is acted on only if it was sent in the last 15 minutes. Older ones
  are kept in the inbox for a person to read.
- Messages in a group are never answered.
- One number can start 40 assistant turns an hour.

## Upgrading

Earlier releases kept these settings on each contact (AI Replies, Answer As,
Allow Creating Records). On upgrade every contact that was being answered is
added to the whitelist with exactly the rights it had. Nobody loses access and
nobody gains a right they did not have.
