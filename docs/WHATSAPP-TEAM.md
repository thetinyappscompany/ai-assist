# Who the assistant answers on WhatsApp

On WhatsApp a phone number is the whole of the sign-in. There is no password and
no screen, so one list decides who is answered: the **team whitelist**.

A number on the list is answered as the ERP user named beside it, with that
user's permissions and never more. A number that is not on the list gets the
holding text you set on the WhatsApp number, once a day, and nothing else.

## Add someone

Open **WhatsApp → Team Whitelist** (`/app/whatsapp-team-member`) and press
**Add WhatsApp Team Member**.

| Field | What to put |
|---|---|
| **Name** | Who this is. |
| **WhatsApp Number** | With the country code: `91 98765 43210`. Spaces, `+` and dashes are fine. |
| **Acts As (ERP User)** | The person's own ERPNext user. Their roles decide what they can see and create. |
| **Active** | Untick to pause the number without removing it. |
| **Can Give Tasks** | On: the assistant creates what they ask for. Off: they can ask questions only. |
| **Can Change How The ERP Works** | Off unless you mean it. Lets them ask Builder to stage changes. |

You can add a number before it has ever written to you. If someone has already
written, open them under **WhatsApp → Contacts** and press **Add To Team
Whitelist**: the number is filled in for you.

## What "Can Give Tasks" creates

Invoices, payments, orders and stock entries are created as **drafts**. A person
opens and submits them. Nothing is submitted over WhatsApp.

Customers, suppliers, items and tasks have no draft state in ERPNext, so they are
**live** as soon as they are created. Give this box to people you would let
create those at their desk.

What a person may create is still limited by their own ERPNext roles.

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
