import tempfile
import unittest
from pathlib import Path

from rahparvaz.accounting_import.nosa_xml import NosaXMLValidationError, analyze_file


VALID_XML = """<?xml version="1.0" encoding="UTF-8"?>
<_XPXML Ver="1402" DBN="sample" CN="نمونه">
  <_AccTree><_Acc Key="g1" Num="1" Name="دارایی" /></_AccTree>
  <_AccLs>
    <_AccL Key="a1" PCode="1" Num="1" Name="حساب یک">
      <_DetRel DetCode="10" Level="1" />
      <_DetRel DetLeaf="-1" DetKey="d2" Level="1" />
    </_AccL>
  </_AccLs>
  <_DetTree><_Det Key="dg1" Num="10" Name="اشخاص" /></_DetTree>
  <_DetLs>
    <_DetL Key="d1" PCode="10" Num="1" Name="شخص یک" />
    <_DetL Key="d2" PCode="20" Num="1" Name="پروژه خاص" />
  </_DetLs>
  <_Arts>
    <_Art Key="v1" DNum="1" Date="46000">
      <_Trans Key="l1" Acc="a1" Det1="d1" Deb="100" />
      <_Trans Key="l2" Acc="a1" Det1="d2" Cre="100" />
    </_Art>
  </_Arts>
</_XPXML>
"""


class TestNosaXML(unittest.TestCase):
	def analyze(self, content):
		with tempfile.TemporaryDirectory() as directory:
			path = Path(directory) / "source.xml"
			path.write_text(content, encoding="utf-8")
			return analyze_file(path)

	def test_preserves_group_and_exact_leaf_rules_in_same_layer(self):
		analysis = self.analyze(VALID_XML)
		self.assertEqual(analysis["error_count"], 0)
		self.assertEqual(analysis["counts"]["Account Tafsili Rule"], 2)
		self.assertEqual(analysis["statistics"]["group_wide_rule_count"], 1)
		self.assertEqual(analysis["statistics"]["exact_leaf_rule_count"], 1)
		self.assertEqual(analysis["statistics"]["tafsili_layers_in_rules"], [1])
		self.assertEqual(analysis["statistics"]["optional_rule_count"], 0)

	def test_infers_every_rule_in_an_omitted_account_layer_as_optional(self):
		without_tafsili = VALID_XML.replace(' Det1="d1"', "").replace(' Det1="d2"', "")
		analysis = self.analyze(without_tafsili)
		rules = [
			record["payload"]
			for record in analysis["records"]
			if record["record_type"] == "Account Tafsili Rule"
		]
		self.assertTrue(all(rule["mandatory"] is False for rule in rules))
		self.assertEqual(analysis["statistics"]["optional_rule_count"], 2)
		self.assertEqual(analysis["issues"][0]["code"], "OPTIONAL_TAFSILI_INFERRED")

	def test_marks_exact_leaf_redundant_when_entire_group_is_allowed(self):
		with_redundancy = VALID_XML.replace('Key="d2" PCode="20"', 'Key="d2" PCode="10"')
		analysis = self.analyze(with_redundancy)
		rules = [record for record in analysis["records"] if record["record_type"] == "Account Tafsili Rule"]
		exact_rule = next(rule for rule in rules if rule["payload"]["restriction_type"] == "Specific Leaf")
		self.assertTrue(exact_rule["payload"]["redundant"])
		self.assertTrue(any(issue["code"] == "REDUNDANT_TAFSILI_RULE" for issue in analysis["issues"]))

	def test_rejects_tafsili_outside_exact_or_group_permission(self):
		invalid = VALID_XML.replace('Det1="d2" Cre="100"', 'Det1="forbidden" Cre="100"').replace(
			'<_DetL Key="d2"', '<_DetL Key="forbidden"'
		)
		analysis = self.analyze(invalid)
		self.assertEqual(analysis["error_count"], 1)
		self.assertEqual(analysis["issues"][0]["code"], "TAFSILI_NOT_ALLOWED")

	def test_rejects_entity_declarations_anywhere_in_source(self):
		content = (" " * 5000) + '<!DOCTYPE x [<!ENTITY y "z">]><_XPXML />'
		with self.assertRaises(NosaXMLValidationError):
			self.analyze(content)


if __name__ == "__main__":
	unittest.main()
