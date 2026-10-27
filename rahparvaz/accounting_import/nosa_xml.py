import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path


MAX_XML_BYTES = 250 * 1024 * 1024
EXCEL_EPOCH = datetime(1899, 12, 30)
DETAIL_ATTRIBUTE = re.compile(r"^Det(?P<level>[1-9][0-9]*)$")


class NosaXMLValidationError(ValueError):
	pass


def analyze_file(path):
	path = Path(path)
	raw = path.read_bytes()
	if len(raw) > MAX_XML_BYTES:
		raise NosaXMLValidationError("XML file exceeds the 250 MiB safety limit.")
	if re.search(rb"<!\s*(?:DOCTYPE|ENTITY)\b", raw, re.IGNORECASE):
		raise NosaXMLValidationError("DTD and entity declarations are not permitted in import XML.")
	try:
		root = ET.fromstring(raw)
	except ET.ParseError as exc:
		raise NosaXMLValidationError(f"Invalid XML: {exc}") from exc
	if root.tag != "_XPXML":
		raise NosaXMLValidationError(f"Unsupported XML root: {root.tag}")

	sections = {child.tag: child for child in root}
	records = []
	issues = []
	sequence = 0

	def add_record(record_type, source_key, payload, parent_source_key=None, source_code=None):
		nonlocal sequence
		sequence += 1
		records.append(
			{
				"record_type": record_type,
				"source_key": str(source_key),
				"parent_source_key": str(parent_source_key) if parent_source_key is not None else None,
				"source_code": str(source_code) if source_code is not None else None,
				"sequence": sequence,
				"payload": payload,
			}
		)

	for element in sections.get("_Depts", ()):
		add_record(
			"Department",
			element.get("Num") or element.get("Code"),
			dict(element.attrib),
			source_code=element.get("Code"),
		)
	for element in sections.get("_Units", ()):
		add_record(
			"Unit",
			element.get("Num") or element.get("Code"),
			dict(element.attrib),
			source_code=element.get("Code"),
		)
	for element in sections.get("_Currs", ()):
		add_record(
			"Currency",
			element.get("Num") or element.get("Code"),
			dict(element.attrib),
			source_code=element.get("Code"),
		)

	account_groups = {}

	def walk_accounts(element, parent_key=None, parent_path=()):
		number = element.get("Num") or ""
		path_parts = parent_path + (number,)
		payload = dict(element.attrib)
		payload["path_parts"] = list(path_parts)
		payload["parent_key"] = parent_key
		key = element.get("Key")
		account_groups[key] = payload
		add_record(
			"Account Group", key, payload, parent_source_key=parent_key, source_code="/".join(path_parts)
		)
		for child in element.findall("_Acc"):
			walk_accounts(child, key, path_parts)

	for element in sections.get("_AccTree", ()):
		if element.tag == "_Acc":
			walk_accounts(element)

	accounts = {}
	account_relations = defaultdict(list)
	for element in sections.get("_AccLs", ()):
		key = element.get("Key")
		payload = dict(element.attrib)
		payload["relations"] = [dict(relation.attrib) for relation in element.findall("_DetRel")]
		accounts[key] = payload
		add_record("Account", key, payload, source_code=_account_leaf_source_code(element))
		for position, relation in enumerate(element.findall("_DetRel"), 1):
			relation_payload = dict(relation.attrib)
			relation_payload["account_key"] = key
			relation_payload["restriction_type"] = (
				"Specific Leaf" if relation.get("DetKey") else "Entire Group"
			)
			target = relation.get("DetKey") or relation.get("DetCode") or str(position)
			relation_key = (
				f"{key}:{relation.get('Level', '1')}:{relation_payload['restriction_type']}:{target}"
			)
			relation_payload["source_rule_key"] = relation_key
			account_relations[key].append(relation_payload)
			add_record("Account Tafsili Rule", relation_key, relation_payload, parent_source_key=key)

	detail_group_codes = _detail_group_codes(sections)
	detail_groups = {}
	for element in sections.get("_DetTree", ()):
		if element.tag != "_Det":
			continue
		key = element.get("Key")
		payload = dict(element.attrib)
		code = detail_group_codes.get(_safe_int(element.get("Num")), element.get("Num"))
		payload["canonical_code"] = code
		detail_groups[key] = payload
		add_record("Tafsili Group", key, payload, source_code=code)

	detail_leaves = {}
	for element in sections.get("_DetLs", ()):
		key = element.get("Key")
		payload = dict(element.attrib)
		payload["full_code"] = f"{element.get('PCode') or ''}{element.get('Num') or ''}"
		detail_leaves[key] = payload
		add_record(
			"Tafsili Leaf",
			key,
			payload,
			parent_source_key=element.get("PCode"),
			source_code=payload["full_code"],
		)

	for account_key, relations in account_relations.items():
		whole_groups = {
			(relation.get("Level", "1"), relation.get("DetCode"))
			for relation in relations
			if relation.get("DetCode")
		}
		for relation in relations:
			leaf = detail_leaves.get(relation.get("DetKey"))
			if leaf and (relation.get("Level", "1"), leaf.get("PCode")) in whole_groups:
				relation["redundant"] = True
				issues.append(
					_issue(
						"Warning",
						"REDUNDANT_TAFSILI_RULE",
						f"Account {account_key} names a specific leaf already allowed by an entire-group rule; the exact-leaf rule will be retained in staging and skipped during master import.",
						relation.get("source_rule_key"),
					)
				)

	voucher_number_counts = Counter()
	missing_detail_by_account_layer = Counter()
	vouchers = list(sections.get("_Arts", ()))
	for voucher in vouchers:
		voucher_key = voucher.get("Key")
		voucher_payload = dict(voucher.attrib)
		voucher_payload["posting_date"] = _serial_to_iso(voucher.get("Date"))
		voucher_payload["fiscal_year"] = _jalali_year(voucher_payload["posting_date"])
		voucher_number_counts[voucher.get("DNum")] += 1
		add_record("Voucher", voucher_key, voucher_payload, source_code=voucher.get("DNum"))

		debit = Decimal("0")
		credit = Decimal("0")
		for line in voucher.findall("_Trans"):
			line_key = line.get("Key")
			line_payload = dict(line.attrib)
			line_debit = _decimal(line.get("Deb"), issues, "INVALID_DEBIT", line_key)
			line_credit = _decimal(line.get("Cre"), issues, "INVALID_CREDIT", line_key)
			debit += line_debit
			credit += line_credit
			line_payload["debit"] = str(line_debit)
			line_payload["credit"] = str(line_credit)
			line_payload["tafsili_keys"] = {
				match.group("level"): value
				for name, value in line.attrib.items()
				if (match := DETAIL_ATTRIBUTE.match(name))
			}
			add_record("Voucher Line", line_key, line_payload, parent_source_key=voucher_key)

			account_key = line.get("Acc")
			if account_key not in accounts:
				issues.append(
					_issue(
						"Error",
						"UNKNOWN_ACCOUNT",
						f"Voucher line {line_key} references account {account_key}.",
						line_key,
					)
				)
				continue
			for level, detail_key in line_payload["tafsili_keys"].items():
				if detail_key not in detail_leaves:
					issues.append(
						_issue(
							"Error",
							"UNKNOWN_TAFSILI",
							f"Voucher line {line_key} references Tafsili {detail_key}.",
							line_key,
						)
					)
					continue
				if not _relation_allows(
					account_relations[account_key], level, detail_key, detail_leaves[detail_key]["PCode"]
				):
					issues.append(
						_issue(
							"Error",
							"TAFSILI_NOT_ALLOWED",
							f"Voucher line {line_key} uses a Tafsili not allowed by account {account_key} at layer {level}.",
							line_key,
						)
					)
			configured_layers = {relation.get("Level", "1") for relation in account_relations[account_key]}
			for level in configured_layers - set(line_payload["tafsili_keys"]):
				missing_detail_by_account_layer[(account_key, level)] += 1

		if debit != credit:
			issues.append(
				_issue(
					"Error",
					"UNBALANCED_VOUCHER",
					f"Voucher {voucher_key} is not balanced: debit={debit}, credit={credit}.",
					voucher_key,
				)
			)

	for account_key, relations in account_relations.items():
		for relation in relations:
			layer = relation.get("Level", "1")
			relation["mandatory"] = not bool(missing_detail_by_account_layer[(account_key, layer)])

	if missing_detail_by_account_layer:
		missing_by_account = Counter()
		for (account_key, _level), count in missing_detail_by_account_layer.items():
			missing_by_account[account_key] += count
		issues.append(
			_issue(
				"Warning",
				"OPTIONAL_TAFSILI_INFERRED",
				f"{sum(missing_detail_by_account_layer.values())} line/layer combinations omit Tafsili; those account layers were inferred as optional.",
				details={
					"by_account": dict(missing_by_account),
					"by_account_and_layer": {
						f"{account_key}:{level}": count
						for (account_key, level), count in missing_detail_by_account_layer.items()
					},
				},
			)
		)
	duplicate_voucher_numbers = sum(1 for count in voucher_number_counts.values() if count > 1)
	if duplicate_voucher_numbers:
		issues.append(
			_issue(
				"Warning",
				"VOUCHER_NUMBERS_REPEAT",
				f"{duplicate_voucher_numbers} voucher numbers repeat across fiscal years.",
			)
		)

	counts = Counter(record["record_type"] for record in records)
	statistics = {
		"posting_date_from": min(
			(record["payload"]["posting_date"] for record in records if record["record_type"] == "Voucher"),
			default=None,
		),
		"posting_date_to": max(
			(record["payload"]["posting_date"] for record in records if record["record_type"] == "Voucher"),
			default=None,
		),
		"tafsili_layers_in_rules": sorted(
			{
				int(relation.get("Level", "1"))
				for relations in account_relations.values()
				for relation in relations
			}
		),
		"group_wide_rule_count": sum(
			relation.get("restriction_type") == "Entire Group"
			for relations in account_relations.values()
			for relation in relations
		),
		"exact_leaf_rule_count": sum(
			relation.get("restriction_type") == "Specific Leaf"
			for relations in account_relations.values()
			for relation in relations
		),
		"mandatory_rule_count": sum(
			relation.get("mandatory", True)
			for relations in account_relations.values()
			for relation in relations
		),
		"optional_rule_count": sum(
			not relation.get("mandatory", True)
			for relations in account_relations.values()
			for relation in relations
		),
	}
	metadata = {
		"source_file_name": path.name,
		"source_sha256": hashlib.sha256(raw).hexdigest(),
		"source_database": root.get("DBN"),
		"source_company_name": root.get("CN"),
		"source_version": root.get("Ver"),
		"root_attributes": dict(root.attrib),
	}
	return {
		"metadata": metadata,
		"counts": dict(counts),
		"statistics": statistics,
		"issues": issues,
		"records": records,
		"error_count": sum(issue["severity"] == "Error" for issue in issues),
		"warning_count": sum(issue["severity"] == "Warning" for issue in issues),
	}


def canonical_payload(payload):
	return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _detail_group_codes(sections):
	candidates = defaultdict(Counter)
	for element in sections.get("_DetLs", ()):
		code = element.get("PCode")
		if code is not None:
			candidates[_safe_int(code)][code] += 1
	for relation in sections.get("_AccLs", ()):
		for target in relation.findall("_DetRel"):
			code = target.get("DetCode")
			if code is not None:
				candidates[_safe_int(code)][code] += 1
	return {number: values.most_common(1)[0][0] for number, values in candidates.items()}


def _account_leaf_source_code(element):
	parent = (element.get("PCode") or "").replace("/", "")
	number = element.get("Num") or ""
	return f"{parent}{number.zfill(2)}"


def _relation_allows(relations, level, detail_key, detail_group_code):
	return any(
		relation.get("Level", "1") == str(level)
		and (relation.get("DetKey") == detail_key or relation.get("DetCode") == detail_group_code)
		for relation in relations
	)


def _decimal(value, issues, code, source_key):
	try:
		return Decimal(value or "0")
	except InvalidOperation:
		issues.append(_issue("Error", code, f"Invalid amount {value!r}.", source_key))
		return Decimal("0")


def _serial_to_iso(value):
	try:
		return (EXCEL_EPOCH + timedelta(days=float(value))).date().isoformat()
	except (TypeError, ValueError, OverflowError) as exc:
		raise NosaXMLValidationError(f"Invalid serial date: {value!r}") from exc


def _jalali_year(iso_date):
	try:
		import jdatetime

		date = datetime.strptime(iso_date, "%Y-%m-%d").date()
		return jdatetime.date.fromgregorian(date=date).year
	except ImportError:
		return None


def _safe_int(value):
	try:
		return int(value)
	except (TypeError, ValueError):
		return value


def _issue(severity, code, message, source_key=None, details=None):
	return {
		"severity": severity,
		"code": code,
		"message": message,
		"source_key": source_key,
		"details": details,
	}
