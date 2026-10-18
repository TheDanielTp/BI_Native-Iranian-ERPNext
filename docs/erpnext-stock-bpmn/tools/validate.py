"""Structural validation of the generated .bpmn files (stdlib only).

Checks: well-formed XML, unique ids, every IDREF resolves, sequence flows stay inside one process,
message flows cross participants, incoming/outgoing lists match the flows, start/end/gateway arity,
every semantic element has exactly one DI shape/edge, and every DI element points to something real.

Usage: python validate.py <dir-with-bpmn-files>
"""

import sys
from pathlib import Path
from xml.etree import ElementTree as ET

NS = {
	"bpmn": "http://www.omg.org/spec/BPMN/20100524/MODEL",
	"bpmndi": "http://www.omg.org/spec/BPMN/20100524/DI",
	"dc": "http://www.omg.org/spec/DD/20100524/DC",
	"di": "http://www.omg.org/spec/DD/20100524/DI",
}
B = "{%s}" % NS["bpmn"]
FLOW_NODES = {
	"startEvent", "endEvent", "intermediateCatchEvent", "intermediateThrowEvent", "boundaryEvent",
	"task", "userTask", "manualTask", "serviceTask", "businessRuleTask", "sendTask", "receiveTask",
	"scriptTask", "callActivity", "subProcess",
	"exclusiveGateway", "parallelGateway", "inclusiveGateway", "eventBasedGateway",
}
ACTIVITIES = {
	"task", "userTask", "manualTask", "serviceTask", "businessRuleTask", "sendTask", "receiveTask",
	"scriptTask", "callActivity", "subProcess",
}
NEEDS_DI = FLOW_NODES | {
	"sequenceFlow", "messageFlow", "participant", "lane", "dataObjectReference", "dataStoreReference",
	"textAnnotation", "association", "dataInputAssociation", "dataOutputAssociation",
}


def local(tag):
	return tag.split("}", 1)[1] if "}" in tag else tag


def check(path: Path):
	errs, warns = [], []
	tree = ET.parse(path)
	root = tree.getroot()
	ids = {}
	for el in root.iter():
		i = el.get("id")
		if i:
			if i in ids:
				errs.append(f"duplicate id {i}")
			ids[i] = el

	def must(ref, ctx):
		if ref not in ids:
			errs.append(f"{ctx}: unresolved reference {ref}")

	# reference attributes
	for el in root.iter():
		for attr in ("sourceRef", "targetRef", "processRef", "attachedToRef", "dataStoreRef", "dataObjectRef",
			"default", "messageRef", "bpmnElement"):
			v = el.get(attr)
			if v:
				must(v, f"{local(el.tag)}#{el.get('id')}@{attr}")
		if local(el.tag) in ("flowNodeRef", "incoming", "outgoing", "sourceRef", "targetRef"):
			must((el.text or "").strip(), f"{local(el.tag)} text")

	# processes
	node_process = {}
	for proc in root.findall("bpmn:process", NS):
		pid = proc.get("id")
		for el in proc.iter():
			if local(el.tag) in FLOW_NODES:
				node_process[el.get("id")] = pid
		lane_members = [r.text for r in proc.iter(B + "flowNodeRef")]
		dup = {x for x in lane_members if lane_members.count(x) > 1}
		if dup:
			errs.append(f"{pid}: flow nodes in several lanes {dup}")
		if proc.find("bpmn:laneSet", NS) is not None:
			missing = [n for n, p in node_process.items() if p == pid and n not in lane_members]
			if missing:
				errs.append(f"{pid}: flow nodes not in any lane {missing}")

	seq = {}
	for sf in root.iter(B + "sequenceFlow"):
		s, t = sf.get("sourceRef"), sf.get("targetRef")
		seq[sf.get("id")] = (s, t)
		if node_process.get(s) != node_process.get(t):
			errs.append(f"sequenceFlow {sf.get('id')} crosses processes")
	for mf in root.iter(B + "messageFlow"):
		s, t = mf.get("sourceRef"), mf.get("targetRef")

		def owner(x):
			if x in node_process:
				return node_process[x]
			el = ids.get(x)
			return el.get("processRef") or x if el is not None else None

		if owner(s) == owner(t):
			errs.append(f"messageFlow {mf.get('id')} stays inside one participant")

	for nid, _pid in node_process.items():
		el = ids[nid]
		tag = local(el.tag)
		inc = [x.text for x in el.findall("bpmn:incoming", NS)]
		out = [x.text for x in el.findall("bpmn:outgoing", NS)]
		real_in = [f for f, (s, t) in seq.items() if t == nid]
		real_out = [f for f, (s, t) in seq.items() if s == nid]
		if sorted(inc) != sorted(real_in) or sorted(out) != sorted(real_out):
			errs.append(f"{nid}: incoming/outgoing lists do not match sequence flows")
		if tag == "startEvent" and real_in:
			errs.append(f"{nid}: start event has incoming flow")
		if tag in ("startEvent", "boundaryEvent") and not real_out:
			errs.append(f"{nid}: {tag} without outgoing flow")
		if tag == "endEvent" and (real_out or not real_in):
			errs.append(f"{nid}: end event arity")
		if tag in ACTIVITIES | {"intermediateCatchEvent", "intermediateThrowEvent"} and (not real_in or not real_out):
			errs.append(f"{nid}: {tag} must have incoming and outgoing flow")
		if tag.endswith("Gateway"):
			if not real_in or not real_out or (len(real_in) < 2 and len(real_out) < 2):
				errs.append(f"{nid}: gateway neither splits nor joins")
			if tag in ("exclusiveGateway", "inclusiveGateway") and len(real_out) > 1:
				for f in real_out:
					sf = ids[f]
					if sf.find("bpmn:conditionExpression", NS) is None and el.get("default") != f:
						warns.append(f"{f}: outgoing of {nid} without condition")

	# DI coverage
	di_targets = {}
	for el in root.iter():
		if local(el.tag) in ("BPMNShape", "BPMNEdge"):
			be = el.get("bpmnElement")
			di_targets[be] = di_targets.get(be, 0) + 1
			if local(el.tag) == "BPMNShape" and el.find("dc:Bounds", NS) is None:
				errs.append(f"shape {el.get('id')} without bounds")
			if local(el.tag) == "BPMNEdge" and len(el.findall("di:waypoint", NS)) < 2:
				errs.append(f"edge {el.get('id')} with <2 waypoints")
	for i, el in ids.items():
		if local(el.tag) in NEEDS_DI:
			c = di_targets.get(i, 0)
			if c != 1:
				errs.append(f"{local(el.tag)} {i}: {c} DI elements")
	return errs, warns


def main():
	d = Path(sys.argv[1])
	files = sorted(d.glob("*.bpmn"))
	bad = 0
	for f in files:
		errs, warns = check(f)
		status = "OK " if not errs else "ERR"
		print(f"{status} {f.name}  ({len(warns)} warnings)")
		for e in errs:
			print("   -", e)
		for x in warns:
			print("   ~", x)
		bad += bool(errs)
	print(f"{len(files)} files, {bad} with errors")
	sys.exit(1 if bad else 0)


if __name__ == "__main__":
	main()
