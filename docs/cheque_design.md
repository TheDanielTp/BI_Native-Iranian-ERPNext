# Cheque core (phase I-core) — design

Status: design for slices I1–I4, written 2026-10-20 after C4; completed on 2026-12-26 by HK-T2a (section 5). Follows the Tafsili principles: the company decides every
account, group and layer; the system forces no rule and creates no Tafsili account on its own; templates are offers.

## 1. What an Iranian office needs

A cheque (چک) is a bearer-like instrument with a serial number, a Sayad id (۱۶ رقم), a bank and branch, an issue date and a
**due date (سررسید)**, an amount and a person. Its life decides the books:

| Received (دریافتنی) | Entry |
|---|---|
| Receive from a customer | Dr اسناد دریافتنی (person, cheque) / Cr حساب دریافتنی (customer) — settles invoices |
| Hand to the bank for collection (واگذاری به بانک) | Dr اسناد در جریان وصول (bank, cheque) / Cr اسناد دریافتنی |
| Collected (وصول) | Dr بانک (bank account) / Cr اسناد در جریان وصول |
| Bounced at the bank (برگشت) | Dr اسناد برگشتی (or the customer's receivable) / Cr اسناد در جریان وصول |
| Endorsed to a supplier (خرج) | Dr حساب پرداختنی (supplier) / Cr اسناد دریافتنی |
| Returned to the drawer (استرداد) | Dr حساب دریافتنی (customer) / Cr اسناد دریافتنی |
| Taken back from the bank before it is presented (پس گرفتن از بانک) | Dr اسناد دریافتنی / Cr اسناد در جریان وصول |
| Endorsed, bounced, and returned by the supplier (برگشت چک خرج‌شده) | Dr اسناد برگشتی / Cr حساب پرداختنی (supplier) |
| Legal action on a returned cheque (اقدام حقوقی) | Dr چک‌های در اقدام حقوقی / Cr اسناد برگشتی |
| Written off as lost (سوخت) | Dr هزینه سوخت, or the allowance for receivables / Cr the account that holds it |

| Issued (پرداختنی) | Entry |
|---|---|
| Issue to a supplier | Dr حساب پرداختنی (supplier) / Cr اسناد پرداختنی (person, cheque) |
| Cleared by the bank (پاس شدن) | Dr اسناد پرداختنی / Cr بانک (bank account) |
| Returned / cancelled before clearing | the reverse of the issue |

Books also want: a statement of cheques in hand / in collection / due by date, aging by person including cheques, a due-date
calendar in Jalali, and a cash forecast. The electronic registry (Sayad, Chakavak) is out of scope; the Sayad id is stored and
validated (16 digits), nothing is fetched.

## 2. Model

* **Cheque** (submittable; submit = receive or issue). Company, type (Received / Issued), serial, Sayad id, bank (free text
  with a Bank link when it exists), branch, drawer's account number, amount, issue date, due date, party (Customer / Supplier /
  Employee...), the company's own Bank Account (the bank that collects a received cheque, or the account an issued cheque is
  drawn on), status, the settled invoices (a table: reference doctype, name, allocated), and the history table (date, from, to,
  voucher, note).
* **Cheque Settings** (single, per company rows): the account of each role — Notes Receivable, Notes In Collection, Returned
  Cheques (optional), Notes Payable, and the optional ones of section 5. A company without a role cannot do the transition that
  needs it, and is told which.
* Statuses — Received: *In Hand*, *In Collection*, *Collected*, *Returned* (by the bank), *In Legal Action*, *Written Off*,
  *Endorsed*, *Given Back*, *Cancelled*; Issued: *Issued*, *Cleared*, *Returned*, *Cancelled*.
* Every transition is an action of the cheque that creates and submits **one voucher** and appends to the history. The first step
  (receive/issue) is a **Payment Entry** (so invoices are settled by ERPNext's own allocation); every later step is a **Journal
  Entry**. "Undo last step" cancels that voucher and steps the status back; a cheque is cancelled only from its first status.
* No cheque is paid twice, collected before it is in collection, or endorsed twice: the allowed transitions are a table in code and
  in the tests. A step locks the cheque and is refused when another request moved it meanwhile; its voucher is undone through the
  cheque, never on its own form; undoing a step that moved the cheque to another bank account puts the account back.
* Cheques are kept in the company's currency: a step refuses an account in another currency.
* Returned to the drawer, or an issued cheque that comes back: the party's rows reference the invoices the cheque settled, so
  those invoices are outstanding again; the rest of the amount is on account. An invoice is never allocated more than it owes.
* Overdue: a received cheque in hand or returned by the bank, or an issued cheque not yet cleared, past its agreement date or, when
  there is none, its due date. A cheque in collection is with the bank, one in legal action is with the court; an issued cheque that
  came back is closed; a guarantee cheque is not to be cashed.

## 3. Tafsili

* **Cheque is a master** (registry): a company connects its cheques to an account of its own cheque group (group masters row
  `Cheque`), by the same dialog every other master uses. Nothing is created by itself; a transition that needs the cheque's account
  and finds none refuses with the usual "create or connect one" message and the button.
* A new context key `cheque` is resolved strongly to the cheque's leaf. Both sides of a Payment Entry and every Journal Entry row
  carry a `cheque` field (custom fields) so the derivation, the contradiction check and the repost all use the ordinary engine.
  Whether the cheque, the person and the bank are layers of the notes accounts is the company's choice (typically person ×
  cheque on اسناد دریافتنی, bank × cheque on اسناد در جریان وصول).
* The person on the notes side is derived from the party of the cheque (same context as the party side) only when the voucher
  names a cheque; a company that does not put a person layer on the notes account is unaffected.

## 4. Slices

| Slice | Content |
|---|---|
| I1 | Cheque and Cheque Settings doctypes, registry master + lifecycle hooks, `cheque` resolver and custom fields, status table, validations (Sayad, amounts, dates), Jalali due date display; tests |
| I2 | The actions: receive/issue (Payment Entry), deposit, collect, return, endorse, give back, clear, undo, cancel; each through the ordinary vouchers; ledger, Tafsili and tie-out tests for the five-cheque scenario (endorse two, deposit two, one bounces) |
| I3 | Reports: cheque statement by status, due-date list and calendar, cash forecast, person card section, aging including cheques; list-view indicators |
| I4 | Cheque print (Persian words, Jalali date, Sayad) and the opening of open cheques from Excel (extends C4) |

## 5. Completion (HK-T2a)

**One table.** `STEPS` in `rahparvaz/cheque/__init__.py` holds every step: its label, the type and statuses it starts from, the
status it leads to, and whether it posts. The form offers what the server returns from it (`available_steps`).

| Step | From | To |
|---|---|---|
| Take Back from Bank | In Collection | In Hand |
| Bounced and Returned by Supplier | Endorsed | Returned |
| Take Legal Action | Returned | In Legal Action |
| Collected | In Collection, In Legal Action | Collected |
| Give Back to Drawer | In Hand, Returned, In Legal Action | Given Back |
| Write Off as Lost | Returned, In Legal Action | Written Off |
| Change Term | In Hand, In Collection, Issued | the same |
| Change Dates, Change Nature (post nothing) | open statuses; In Hand and Issued | the same |

* **Where a cheque is.** `held_in` is the account the last step put the cheque in, and the next step takes it out of that account. A
  change of Cheque Settings therefore never strands a cheque that is already posted. When a step would leave the cheque in the same
  account (a company with no account of its own for returned cheques or for legal action), it changes the status and posts nothing.
* **Legal action** records the route: court execution writ, civil claim, criminal complaint or registry office enforcement. It ends in
  money (Collected), a settlement (Give Back) or a loss (Write Off). Court costs are ordinary vouchers. A cheque is one amount: when
  only part of it is recovered, give it back and receive the money against the person.
* **Written off** goes to an expense or to the allowance for receivables (an asset account with a credit balance): the company chooses
  the account. Money that arrives later is an ordinary receipt.
* **An endorsed cheque that bounced** makes us owe the supplier again. Purchase invoices that the endorsement was reconciled with are
  outstanding again; the rest is on account.
* **Agreement date**: the day the parties agreed to cash the cheque. The statement, forecast, calendar, person card and overdue rule use
  it in place of the due date. `Change Dates` changes either date on a submitted cheque.
* **Term.** An amount expected within twelve months after the reporting date is current, a later one non-current. A long-term cheque
  stays in its own accounts (Long-Term Notes Receivable, In Collection, Payable), which the chart keeps under the non-current groups,
  so the Statement of Financial Position needs no rule of its own.
  - Left empty, the term is decided on submit from the dates, and only when the company has the long-term account. A company without it
    keeps every cheque current. An opening cheque is short-term unless the sheet or the user says otherwise.
  - A long-term cheque that comes within twelve months is moved by **Move Long-Term Cheques to Current** on the Cheque Statement: one
    voucher per cheque, dated the reporting date. Before every step of a Year End Closing the check `year_end_problems` names the
    number still to be moved. A cheque with a voucher after the reporting date is listed there but not moved, since its history stays
    in date order: undo that later step first. The year-end check doesn't count it.
  - The opposite is only shown, never moved: the standard lets a receivable of the normal operating cycle stay current, so a user's
    Short-Term is respected.
* **Nature.** A guarantee cheque is kept as security: it is not expected money, never overdue, and is made normal before it is
  deposited or endorsed. This is for a cheque that is already a receivable or payable. One taken only as security is not in the ledger
  at all: it belongs to the memorandum ledger, with HK-T3.
* **History and undo.** Each row names its step and keeps the values it changed, so undo puts back exactly those: status, account, bank,
  term, dates, supplier. A step that posts nothing writes only its row, with the change in words.
* **Dates.** A step cannot be dated before the cheque's last voucher, so the accounts are right on every date.
* **What is posted is what is stored.** A step locks the cheque and reads it again; the form's copy only names the cheque.
* Companies made from the Iranian chart templates get all nine accounts. An existing company adds the accounts it needs and names them
  in Cheque Settings; Chart Readiness shows the optional ones as not needed until then.

## 6. Out of scope here

Electronic registry integration, cheque books (دسته‌چک) and sheet-level stock, promissory notes (سفته) beyond using the same
document with another type (a later setting), guarantees (انتظامی) — they are memorandum accounts and have their own ledger.
