# Persian glossary and style

Every Persian string in the desk follows this file: rahparvaz's own strings and the
overrides that rahparvaz/translations/fa.csv applies on top of Frappe, ERPNext and HRMS
(rahparvaz loads last, so its translations win). One English term has one Persian
rendering; where a word has two senses, both are listed with when each applies.

Decided by the owner (2026-11-17): Item = کالا, Submit = ثبت, Journal Entry = سند حسابداری,
Invoice = صورتحساب.

## Style

- Persian letters only: ی and ک, never the Arabic ي and ك.
- Half-space (ZWNJ, U+200C) inside words: می‌شود، نمی‌توان، کالاها، حساب‌های، ثبت‌شده،
  پیش‌نویس، تأمین‌کننده، بزرگ‌تر. Never a plain space and never fused (حسابها).
- تأمین، تأیید، تأخیر، مسئول، مسئله are written with their hamza.
- Persian punctuation: «» for quotes, ، ؛ ؟. Keep a trailing full stop only when the
  English has one.
- Buttons and menu items are short imperatives or nouns: ذخیره، ثبت، لغو، حذف، افزودن.
  Messages address the user politely (شما) and read as natural Persian, not word for word.
- Keep unchanged: placeholders ({0}, {1}, %s, %(name)s, {{ value }}), HTML tags and
  attributes, Markdown, URLs, code, DocType/field names used as code, keyboard keys,
  and product names (Frappe, ERPNext, HRMS, Google, Razorpay, ...).
- Numbers inside a translation stay as written in the English; the desk shows Persian
  digits by itself.

## Document lifecycle

| English | Persian | Note |
|---|---|---|
| Draft | پیش‌نویس | |
| Save / Saved | ذخیره / ذخیره‌شده | |
| Submit / Submitted | ثبت / ثبت‌شده | also for web forms; never ارسال |
| Cancel / Cancelled | لغو / لغوشده | one msgid serves the document action and dialog buttons |
| Amend / Amended From | اصلاح / اصلاح‌شده از | |
| Discard | صرف‌نظر | |
| Delete | حذف | |
| Duplicate | رونوشت | |
| Rename | تغییر نام | |
| Approve / Reject | تأیید / رد | workflow approvals |
| Workflow / Workflow State | گردش کار / وضعیت گردش کار | |
| Status | وضعیت | |

## Accounting

| English | Persian | Note |
|---|---|---|
| Account | حساب | |
| Chart of Accounts | سرفصل حساب‌ها | |
| Journal Entry | سند حسابداری | Journal Entry Account = ردیف سند حسابداری |
| Payment Entry | سند دریافت و پرداخت | |
| Entry (a document) | سند | Stock Entry = سند انبار; GL Entry = ردیف دفتر کل |
| Voucher / Voucher Type / Voucher No | سند / نوع سند / شماره سند | |
| General Ledger | دفتر کل | Ledger alone = دفتر |
| Debit / Credit (amounts, columns) | بدهکار / بستانکار | |
| Credit Limit / Credit Days | حد اعتبار / مهلت اعتبار | credit in the sense of trust = اعتبار |
| Credit Note / Debit Note | اعلامیه بستانکار / اعلامیه بدهکار | |
| Balance (of an account) | مانده | |
| Trial Balance | تراز آزمایشی | |
| Balance Sheet | ترازنامه | rahparvaz's Iranian statement is صورت وضعیت مالی |
| Stock Balance / stock (on hand) | موجودی | |
| Opening (document, entry) | افتتاحیه | Opening Balance = مانده ابتدای دوره |
| Closing (document, voucher) | اختتامیه | Period Closing Voucher = سند اختتامیه دوره; Closing Balance = مانده پایان دوره |
| Profit and Loss | سود و زیان | |
| Cash Flow | جریان وجوه نقد | |
| Fiscal Year | سال مالی | |
| Accounting Period | دوره مالی | |
| Cost Center | مرکز هزینه | |
| Accounting Dimension | بعد حسابداری | |
| Posting Date / Posting Time | تاریخ ثبت / زمان ثبت | never تاریخ ارسال |
| Remarks | شرح | |
| Reference | مرجع | |
| Party / Party Type | طرف حساب / نوع طرف حساب | |
| Receivable / Payable | دریافتنی / پرداختنی | Accounts Receivable = حساب‌های دریافتنی |
| Outstanding (amount) | مانده | Outstanding Amount = مبلغ مانده |
| Overdue | سررسیدگذشته | |
| Due Date | تاریخ سررسید | |
| Mode of Payment | روش پرداخت | |
| Bank / Bank Account | بانک / حساب بانکی | |
| Bank Reconciliation | مغایرت‌گیری بانکی | |
| Cheque | چک | |
| Tax / Taxes and Charges | مالیات / مالیات‌ها و هزینه‌ها | |
| Discount | تخفیف | |
| Amount / Rate / Quantity (Qty) | مبلغ / نرخ / مقدار | |
| Total / Grand Total / Net Total | جمع / جمع کل / جمع خالص | Rounded Total = جمع گردشده |
| Currency / Exchange Rate | ارز / نرخ ارز | |
| Asset / Liability / Equity | دارایی / بدهی / حقوق مالکانه | |
| Income / Expense | درآمد / هزینه | |
| Depreciation | استهلاک | |
| Write Off | سوخت | Write Off Amount = مبلغ سوخت |
| Budget | بودجه | |
| Company | شرکت | |

## Selling, buying and stock

| English | Persian | Note |
|---|---|---|
| Item / Items | کالا / کالاها | Item Code = کد کالا; Item Group = گروه کالا; never آیتم or مورد |
| Invoice | صورتحساب | Sales Invoice = صورتحساب فروش; Purchase Invoice = صورتحساب خرید; never فاکتور |
| Quotation | پیش‌فاکتور | Supplier Quotation = پیش‌فاکتور تأمین‌کننده; Request for Quotation = درخواست پیش‌فاکتور |
| Customer | مشتری | |
| Supplier | تأمین‌کننده | |
| Sales Order / Purchase Order | سفارش فروش / سفارش خرید | |
| Delivery Note | حواله فروش | |
| Purchase Receipt | رسید خرید | |
| Material Request | درخواست کالا | |
| Stock Entry | سند انبار | |
| Warehouse | انبار | |
| Source Warehouse / Target Warehouse | انبار مبدأ / انبار مقصد | |
| Price List | فهرست قیمت | |
| UOM | واحد | Unit of Measure = واحد اندازه‌گیری |
| Batch / Serial No | دسته / شماره سریال | |
| BOM | فهرست مواد | |
| Lead / Opportunity | سرنخ / فرصت | |

## People

| English | Persian | Note |
|---|---|---|
| Employee / Employees | کارمند / کارکنان | |
| Salary / Payroll | حقوق / حقوق و دستمزد | |
| Leave / Attendance | مرخصی / حضور و غیاب | |
| Department / Designation | واحد سازمانی / سمت | |
| User / Role / Permission | کاربر / نقش / دسترسی | |
| Contact / Address | مخاطب / نشانی | |

## Desk

| English | Persian | Note |
|---|---|---|
| DocType | نوع سند | |
| Document | سند | |
| Field / Custom Field | فیلد / فیلد سفارشی | |
| Report / Dashboard | گزارش / داشبورد | |
| Workspace | محیط کار | |
| Settings | تنظیمات | |
| List / Filter / Sort / Search | فهرست / فیلتر / مرتب‌سازی / جستجو | |
| Naming Series | سری نام‌گذاری | |
| Attachment / Attach | پیوست / پیوست کردن | |
| Comment / Assign / Tag | نظر / واگذاری / برچسب | |
| Notification | اعلان | |
| Import / Export | درون‌ریزی / برون‌بری | |
| Print Format / Letter Head | قالب چاپ / سربرگ | |
| Customize | سفارشی‌سازی | |
| Error Log | گزارش خطا | |
| Background Job / Scheduler | کار پس‌زمینه / زمان‌بند | |
| Module / App | ماژول / برنامه | |
| Desk | میز کار | the desk UI as a whole; a Workspace is محیط کار |
| Sidebar / Dock / Rail | نوار کناری / داک / نوار ناوبری | |
| sidebar or dock item / entry | گزینه | not کالا (Item doctype) and not سند |
| Label | عنوان | Tag is برچسب |
| Template | قالب | Print Format = قالب چاپ; Email Template = قالب ایمیل |
| Kanban Board | تابلوی کانبان | |
| Swimlane | ردیف افقی | |
| Trigger | محرک | Triggered By = فعال‌شده توسط |
| Onboarding | راه‌اندازی اولیه | |
| Snapshot | تصویر لحظه‌ای | |
| URL | نشانی اینترنتی | |
| Child row (Item of a child table, e.g. "Sync Item") | ردیف | |

## More business terms

| English | Persian | Note |
|---|---|---|
| Stock Reconciliation | انبارگردانی | |
| Stock Ledger / Stock Ledger Entry | دفتر انبار / ردیف دفتر انبار | |
| Repost / Reposting | ارزش‌گذاری مجدد | |
| Exchange Rate Revaluation | تسعیر ارز | |
| Deferred Revenue / Deferred Expense | درآمد انتقالی / هزینه انتقالی | |
| Tax Withholding | مالیات تکلیفی | |
| Bank Statement | گردش حساب بانکی | صورتحساب is Invoice |
| Blanket Order | سفارش کلی | |
| Dunning | اخطاریه پرداخت | |
| Maintenance Visit | بازدید نگهداری | |
| Capital Work in Progress (CWIP) | دارایی در جریان تکمیل | |
| Registered / Unregistered | ثبت‌نام‌شده / ثبت‌نام‌نشده | (thing registered somewhere; not Submit) |
| POS / POS Profile / POS Invoice | صندوق فروش / نمایه صندوق فروش / صورتحساب صندوق فروش | |
| Proforma Invoice | پیش‌صورتحساب | |
| Work Order / Job Card / Routing | دستور کار / کارت کار / مسیر تولید | |
| Subcontracting | پیمانکاری فرعی | |
| Prospect | مشتری بالقوه | |
| Clearance Date / Cleared | تاریخ وصول / وصول‌شده | cheques and bank entries |
| Product Bundle / Bundle | بسته کالا / بسته | |
| Master data / masters | اطلاعات پایه | |
| Landed Cost / Landed Cost Voucher | هزینه‌های جانبی خرید / سند هزینه‌های جانبی خرید | |
| Timesheet | برگه زمان‌کرد | |
| Sales Person / Sales Partner | فروشنده / شریک فروش | |
| Child table rows named "X Item" | ردیف X | use کالای X only when the rows really hold items (Sales Invoice Item = کالای صورتحساب فروش) |
