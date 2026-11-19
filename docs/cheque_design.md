# Cheque core (phase I-core) — design

Status: design for slices I1–I4, written 2026-10-20 after C4. Follows the Tafsili principles: the company decides every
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
  Cheques (optional), Notes Payable. A company without a role cannot do the transition that needs it, and is told which.
* Statuses — Received: *In Hand*, *In Collection*, *Collected*, *Returned* (by the bank), *Endorsed*, *Given Back*, *Cancelled*;
  Issued: *Issued*, *Cleared*, *Returned*, *Cancelled*.
* Every transition is an action of the cheque that creates and submits **one voucher** and appends to the history. The first step
  (receive/issue) is a **Payment Entry** (so invoices are settled by ERPNext's own allocation); every later step is a **Journal
  Entry**. "Undo last step" cancels that voucher and steps the status back; a cheque is cancelled only from its first status.
* No cheque is paid twice, collected before it is in collection, or endorsed twice: the allowed transitions are a table in code and
  in the tests. A step locks the cheque and is refused when another request moved it meanwhile; its voucher is undone through the
  cheque, never on its own form; undoing a step that moved the cheque to another bank account puts the account back.
* Cheques are kept in the company's currency: a step refuses an account in another currency.
* Returned to the drawer, or an issued cheque that comes back: the party's rows reference the invoices the cheque settled, so
  those invoices are outstanding again; the rest of the amount is on account. An invoice is never allocated more than it owes.
* Overdue: a received cheque in hand or returned by the bank, or an issued cheque not yet cleared, past its due date. A cheque in
  collection is with the bank; an issued cheque that came back is closed.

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

## 5. Out of scope here

Electronic registry integration, cheque books (دسته‌چک) and sheet-level stock, promissory notes (سفته) beyond using the same
document with another type (a later setting), guarantees (انتظامی) — they are memorandum accounts and have their own ledger.
