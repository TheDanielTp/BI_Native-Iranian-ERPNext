"""Whole-system check of the Persian: audit_fa.py <apps dir> <fa.csv> <out dir>

1. Source strings without a translation (po files with empty msgstr, and labels of shipped
   records the gettext extractor does not collect: sidebars, docks, workspaces, reports,
   number cards, charts, dashboards, onboarding).
2. Translations that contradict the glossary (terms that were never checked before).
Never writes outside <out dir>.
"""

import csv
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

from babel.messages.pofile import read_po

apps, csv_path, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
out.mkdir(parents=True, exist_ok=True)
APPS = ("frappe", "erpnext", "hrms")

ours = {}
for row in csv.reader(open(csv_path, encoding="utf-8")):
	if len(row) >= 2 and row[1].strip():
		ours[(row[0], row[2] if len(row) > 2 else "")] = row[1]
effective, untranslated = {}, {}
for app in APPS:
	for m in read_po(open(apps / app / app / "locale/fa.po", "rb")):
		mid = m.id if isinstance(m.id, str) else (m.id[0] if m.id else "")
		if not mid:
			continue
		text = m.string if isinstance(m.string, str) else (m.string[0] if m.string else "")
		key = (mid, m.context or "")
		if text:
			effective[key] = (text, app)
		elif key not in ours and (mid, "") not in ours:
			untranslated[key] = f"{app}: {m.locations[0][0] if m.locations else ''}"
for key, text in ours.items():
	effective[key] = (text, "rahparvaz")
known = {k for k, _c in effective}
untranslated = {k: v for k, v in untranslated.items() if k[0] not in known}

# The record folders, from git so that nothing is walked over the slow mount.
KINDS = {
	"sidebar": ("title",),
	"workspace_sidebar": ("title",),
	"dock": ("title", "label"),
	"workspace": ("title", "label"),
	"report": ("report_name",),
	"number_card": ("label", "empty_state_message"),
	"dashboard": ("dashboard_name",),
	"dashboard_chart": ("chart_name", "empty_state_message"),
	"module_onboarding": ("title", "subtitle", "success_message"),
	"onboarding_step": ("title", "action_label", "description"),
	"desktop_icon": ("label",),
}
ROW_FIELDS = ("label", "title")
records = {}
for app in APPS:
	files = subprocess.run(
		["git", "-c", "safe.directory=*", "ls-files", "*.json"],
		cwd=apps / app,
		capture_output=True,
		text=True,
	).stdout.split("\n")
	for name in files:
		parts = name.split("/")
		kind = next((k for k in KINDS if k in parts[:-1]), None)
		if not kind or "doctype" in parts or "test" in name:
			continue
		try:
			doc = json.loads((apps / app / name).read_text(encoding="utf-8"))
		except Exception:
			continue
		if not isinstance(doc, dict):
			continue
		values = [doc.get(f) for f in KINDS[kind]]
		for rows in (v for v in doc.values() if isinstance(v, list)):
			values += [r.get(f) for r in rows if isinstance(r, dict) for f in ROW_FIELDS]
		for value in values:
			if (
				isinstance(value, str)
				and re.search("[A-Za-z]{2}", value)
				and value.strip() == value
				and value not in known
			):
				records.setdefault(value, f"{app}:{kind}")
missing = [{"msgid": k[0], "context": k[1], "where": v} for k, v in untranslated.items()]
missing += [
	{"msgid": k, "context": "", "where": v} for k, v in records.items() if (k, "") not in untranslated
]

# (english, what the Persian must not say, what it should say)
RULES = [
	(r"\btemplates?\b", r"الگو", "قالب"),
	(r"\bBOMs?\b", r"\bBOMs?\b", "فهرست مواد"),
	(r"\btax withholding\b", r"کسر مالیات", "مالیات تکلیفی"),
	(r"\bprice lists?\b", r"لیست قیمت", "فهرست قیمت"),
	(r"\bpermissions?\b", r"مجوز", "دسترسی"),
	(r"\bwork orders?\b", r"دستور ?کار(?!)|سفارش کار", "دستور کار"),
	(r"\baddress(?:es)?\b", r"آدرس", "نشانی"),
	(r"\bdepartments?\b", r"دپارتمان", "واحد سازمانی"),
	(r"\bdesignations?\b", r"نقش سازمانی", "سمت"),
	(r"\bcurrenc(?:y|ies)\b", r"واحد پول", "ارز"),
	(r"\bcredit notes?\b", r"یادداشت بستانکار", "اعلامیه بستانکار"),
	(r"\bdebit notes?\b", r"یادداشت بدهکار", "اعلامیه بدهکار"),
	(r"\blanded cost\b", r"بهای تمام‌شده در مقصد", "هزینه‌های جانبی خرید"),
	(r"\btimesheets?\b", r"جدول زمانی", "برگه زمان‌کرد"),
	(r"\bstock reconciliation\b", r"تطبیق موجودی", "انبارگردانی"),
	(r"\bstock ledger\b", r"دفتر موجودی", "دفتر انبار"),
	(r"\bdunning\b", r"اخطار بدهی", "اخطاریه پرداخت"),
	(r"\bproduct bundles?\b", r"باندل", "بسته کالا"),
	(r"\bchart of cost cent(?:er|re)s\b", r"نمودار", "سرفصل مراکز هزینه"),
	(r"\bPOS\b", r"\bPOS\b", "صندوق فروش"),
	(r"\bvouchers?\b", r"سند مالی", "سند"),
	(r"\bremarks?\b", r"ملاحظات", "شرح"),
	(r"\bdeferred\b", r"معوق", "انتقالی"),
	(r"\boverdue\b", r"سررسید گذشته|معوق", "سررسیدگذشته"),
	(r"\bimport(?:s|ed|ing)?\b", r"درون‌بُرد|وارد کردن", "درون‌ریزی"),
	(r"\bexport(?:s|ed|ing)?\b", r"برون‌بُرد|صادر کردن", "برون‌بری"),
	(r"\bcomments?\b", r"دیدگاه", "نظر"),
	(r"\bboard\b", r"نمودار کانبان", "تابلوی کانبان"),
	(r"\bgrand total\b", r"مجموع کل", "جمع کل"),
	(r"\bnet total\b", r"مجموع خالص", "جمع خالص"),
	(r"\bcash flow\b", r"جریان نقدی", "جریان وجوه نقد"),
	(r"\bclearance\b", r"ترخیص", "وصول"),
]
compiled = [(re.compile(e, re.I), re.compile(p), f) for e, p, f in RULES]
review = []
for (mid, ctx), (fa, app) in effective.items():
	hints = [
		f"{e.pattern} => {f}"
		for e, p, f in compiled
		if e.search(mid) and p.search(re.sub(r"`[^`]*`|\{[^}]*\}", "", fa))
	]
	if hints:
		review.append({"msgid": mid, "context": ctx, "current": fa, "app": app, "hints": hints})
json.dump(missing, open(out / "missing.json", "w", encoding="utf-8"), ensure_ascii=False)
json.dump(review, open(out / "review.json", "w", encoding="utf-8"), ensure_ascii=False)
print(
	"untranslated catalog strings:",
	len(untranslated),
	Counter(v.split(":")[0] for v in untranslated.values()),
)
print("untranslated record labels:", len(records), Counter(records.values()).most_common())
print("glossary contradictions:", len(review))
for h, n in Counter(h for r in review for h in r["hints"]).most_common():
	print("  ", n, h)
