"""Tiny DSL that emits BPMN 2.0 XML (semantic model + BPMN DI) for the ERPNext stock models.

Elements are placed on a grid (lane, col, row) and the layout, waypoints and label bounds are
computed here, so every diagram file is generated consistently from `processes/*.py`.
Only the Python standard library is used.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from xml.sax.saxutils import escape

# ---------------------------------------------------------------- layout constants
COLW = 165  # column pitch
ROWH = 115  # row pitch inside a lane
POOL_X = 150
POOL_HDR = 30  # pool label band
LANE_HDR = 30  # lane label band
CONTENT_PAD = 25
TOP_Y = 60
POOL_GAP = 45
BLACKBOX_H = 70

SIZES = {
	"task": (130, 86),
	"event": (36, 36),
	"gateway": (50, 50),
	"dataObject": (36, 50),
	"dataStore": (50, 50),
}

# fill / stroke colours (bpmn-js "bioc" + OMG "color" extensions; ignored by tools that lack them)
PALETTE = {
	"system": ("#dbeafe", "#1e40af"),  # ERPNext automatic action
	"manual": ("#fef3c7", "#92400e"),  # physical / off-system work
	"optional": ("#f3f4f6", "#4b5563"),  # optional / configurable step
	"ledger": ("#dcfce7", "#166534"),  # persistent ledgers (data stores)
	"doc": ("#ffffff", "#374151"),
	"exception": ("#fee2e2", "#991b1b"),
}

TASK_TAG = {
	"user": "userTask",
	"manual": "manualTask",
	"service": "serviceTask",
	"rule": "businessRuleTask",
	"send": "sendTask",
	"receive": "receiveTask",
	"script": "scriptTask",
	"task": "task",
	"call": "callActivity",
	"sub": "subProcess",
}
EVENT_DEFS = {
	"none": None,
	"message": "messageEventDefinition",
	"timer": "timerEventDefinition",
	"conditional": "conditionalEventDefinition",
	"signal": "signalEventDefinition",
	"error": "errorEventDefinition",
	"escalation": "escalationEventDefinition",
	"terminate": "terminateEventDefinition",
	"link": "linkEventDefinition",
	"compensate": "compensateEventDefinition",
}
GW_TAG = {
	"xor": "exclusiveGateway",
	"and": "parallelGateway",
	"or": "inclusiveGateway",
	"event": "eventBasedGateway",
}


def esc(s: str) -> str:
	return escape(s or "", {'"': "&quot;", "\n": "&#10;"})


def text_esc(s: str) -> str:
	return escape(s or "")


@dataclass
class Box:
	x: float
	y: float
	w: float
	h: float

	@property
	def cx(self):
		return self.x + self.w / 2

	@property
	def cy(self):
		return self.y + self.h / 2

	@property
	def r(self):
		return self.x + self.w

	@property
	def b(self):
		return self.y + self.h


@dataclass
class Node:
	id: str
	kind: str  # task | event | gateway | dataObject | dataStore | note
	sub: str  # userTask, startEvent, exclusiveGateway ...
	name: str
	lane: str | None
	col: float
	row: float
	pool: "Pool"
	meta: dict = field(default_factory=dict)
	box: Box | None = None
	incoming: list = field(default_factory=list)
	outgoing: list = field(default_factory=list)


@dataclass
class Flow:
	id: str
	kind: str  # sequence | message | association | dataIn | dataOut
	src: str
	tgt: str
	name: str = ""
	meta: dict = field(default_factory=dict)


class Pool:
	def __init__(self, diagram: "Diagram", pid: str, name: str, lanes=None, blackbox=False, process_name=None):
		self.d = diagram
		self.id = pid
		self.name = name
		self.blackbox = blackbox
		self.lanes = lanes or []  # list[(lane_id, lane_name)]
		self.process_id = f"Process_{diagram.code}_{pid}"
		self.process_name = process_name or name
		self.nodes: list[Node] = []
		self.flows: list[Flow] = []
		self.box: Box | None = None
		self.lane_boxes: dict[str, Box] = {}
		self.min_rows: dict[str, int] = {}

	# -------------------------------------------------------------- element factories
	def _add(self, node: Node):
		if node.kind == "task" and len(node.name) > 62:
			print(f"  ! {self.d.code} {node.id}: label is {len(node.name)} chars (max 62): {node.name}")
		self.d._register(node.id, node)
		self.nodes.append(node)
		return node.id

	def start(self, nid, name, lane, col, row=0, trigger="none", **meta):
		n = Node(nid, "event", "startEvent", name, lane, col, row, self, dict(meta, trigger=trigger))
		return self._add(n)

	def end(self, nid, name, lane, col, row=0, result="none", **meta):
		n = Node(nid, "event", "endEvent", name, lane, col, row, self, dict(meta, trigger=result))
		return self._add(n)

	def catch(self, nid, name, lane, col, row=0, trigger="message", **meta):
		n = Node(nid, "event", "intermediateCatchEvent", name, lane, col, row, self, dict(meta, trigger=trigger))
		return self._add(n)

	def throw(self, nid, name, lane, col, row=0, trigger="message", **meta):
		n = Node(nid, "event", "intermediateThrowEvent", name, lane, col, row, self, dict(meta, trigger=trigger))
		return self._add(n)

	def boundary(self, nid, name, attached_to, trigger="error", interrupting=True, side="bottom", offset=0.7, **meta):
		host = self.d.nodes[attached_to]
		n = Node(
			nid,
			"event",
			"boundaryEvent",
			name,
			host.lane,
			host.col,
			host.row,
			self,
			dict(meta, trigger=trigger, attached=attached_to, interrupting=interrupting, side=side, offset=offset),
		)
		return self._add(n)

	def task(self, nid, name, lane, col, row=0, type="user", **meta):
		n = Node(nid, "task", TASK_TAG[type], name, lane, col, row, self, dict(meta, ttype=type))
		return self._add(n)

	def gw(self, nid, name, lane, col, row=0, type="xor", **meta):
		n = Node(nid, "gateway", GW_TAG[type], name, lane, col, row, self, dict(meta, gtype=type))
		return self._add(n)

	def doc(self, nid, name, lane, col, row, **meta):
		n = Node(nid, "dataObject", "dataObjectReference", name, lane, col, row, self, meta)
		return self._add(n)

	def store(self, nid, name, lane, col, row, store=None, **meta):
		n = Node(nid, "dataStore", "dataStoreReference", name, lane, col, row, self, dict(meta, store=store or name))
		return self._add(n)

	def note(self, nid, text, lane, col, row, attach=None, width=190, **meta):
		n = Node(nid, "note", "textAnnotation", text, lane, col, row, self, dict(meta, attach=attach, width=width))
		self._add(n)
		if attach:
			for target in [attach] if isinstance(attach, str) else attach:
				self.d.assoc(nid, target)
		return nid

	# -------------------------------------------------------------- flows
	def seq(self, src, tgt, name="", default=False, route=None, cond=None, **meta):
		fid = f"Flow_{src}_{tgt}"
		i = 2
		while fid in self.d.ids:
			fid = f"Flow_{src}_{tgt}_{i}"
			i += 1
		f = Flow(fid, "sequence", src, tgt, name, dict(meta, default=default, route=route, cond=cond))
		self.d._register(fid, f)
		self.flows.append(f)
		self.d.nodes[src].outgoing.append(fid)
		self.d.nodes[tgt].incoming.append(fid)
		return fid

	def chain(self, *ids):
		for a, b in zip(ids, ids[1:]):
			self.seq(a, b)

	def writes(self, task, data, name=""):
		"""dataOutputAssociation task -> data object/store."""
		fid = f"DOA_{task}_{data}"
		f = Flow(fid, "dataOut", task, data, name)
		self.d._register(fid, f)
		self.flows.append(f)
		return fid

	def reads(self, data, task, name=""):
		"""dataInputAssociation data object/store -> task."""
		fid = f"DIA_{data}_{task}"
		f = Flow(fid, "dataIn", data, task, name)
		self.d._register(fid, f)
		self.flows.append(f)
		return fid


class Diagram:
	def __init__(self, code: str, name: str, **info):
		self.code = code  # e.g. "P02"
		self.name = name
		self.info = info  # purpose, trigger, participants, completion, scope, assumptions, unverified ...
		self.pools: list[Pool] = []
		self.nodes: dict[str, Node] = {}
		self.ids: dict[str, object] = {}
		self.messages: list[Flow] = []
		self.assocs: list[Flow] = []
		self.store_defs: dict[str, str] = {}

	def _register(self, oid, obj):
		if oid in self.ids:
			raise ValueError(f"{self.code}: duplicate id {oid}")
		self.ids[oid] = obj
		if isinstance(obj, Node):
			self.nodes[oid] = obj

	def pool(self, pid, name, lanes, process_name=None):
		p = Pool(self, pid, name, lanes, process_name=process_name)
		self._register(f"Participant_{pid}", p)
		self.pools.append(p)
		return p

	def blackbox(self, pid, name):
		p = Pool(self, pid, name, blackbox=True)
		self._register(f"Participant_{pid}", p)
		self.pools.append(p)
		return p

	def msg(self, src, tgt, name="", dx=0, **meta):
		"""Message flow. src/tgt are node ids or blackbox pool ids."""
		fid = f"Msg_{src}_{tgt}"
		f = Flow(fid, "message", src, tgt, name, dict(meta, dx=dx))
		self._register(fid, f)
		self.messages.append(f)
		return fid

	def assoc(self, src, tgt):
		fid = f"Assoc_{src}_{tgt}"
		f = Flow(fid, "association", src, tgt)
		self._register(fid, f)
		self.assocs.append(f)
		return fid

	# ================================================================ layout
	def _pool_of(self, ref):
		if ref in self.nodes:
			return self.nodes[ref].pool
		for p in self.pools:
			if p.id == ref:
				return p
		raise KeyError(ref)

	def layout(self):
		# columns: global across expanded pools so message flows line up vertically
		maxcol = 0
		for p in self.pools:
			for n in p.nodes:
				maxcol = max(maxcol, n.col)
		width = POOL_HDR + LANE_HDR + CONTENT_PAD * 2 + (maxcol + 1) * COLW
		y = TOP_Y
		for p in self.pools:
			if p.blackbox:
				p.box = Box(POOL_X, y, width, BLACKBOX_H)
				y += BLACKBOX_H + POOL_GAP
				continue
			py = y
			for lid, _lname in p.lanes:
				rows = [n.row + (0.6 if n.kind == "note" else 0) for n in p.nodes if n.lane == lid]
				nrows = max([math.ceil(r + 0.001) for r in rows] + [1, p.min_rows.get(lid, 1)])
				h = 2 * 58 + (nrows - 1) * ROWH
				for n in p.nodes:
					if n.lane == lid and n.kind != "note" and n.sub != "boundaryEvent":
						half = SIZES[n.kind][1] / 2
						label = 34 if n.kind in ("event", "dataObject", "dataStore") else 8
						h = max(h, 58 + n.row * ROWH + half + label)
				p.lane_boxes[lid] = Box(POOL_X + POOL_HDR, y, width - POOL_HDR, h)
				y += h
			p.box = Box(POOL_X, py, width, y - py)
			y += POOL_GAP
		# node boxes
		for p in self.pools:
			for n in p.nodes:
				if n.sub == "boundaryEvent":
					continue
				lb = p.lane_boxes[n.lane]
				cx = POOL_X + POOL_HDR + LANE_HDR + CONTENT_PAD + COLW / 2 + n.col * COLW
				cy = lb.y + 58 + n.row * ROWH
				if n.kind == "note":
					w = n.meta["width"]
					lines = _wrap_count(n.name, w)
					h = max(30, 16 * lines + 12)
					n.box = Box(cx - w / 2, cy - h / 2, w, h)
				else:
					w, h = SIZES[n.kind]
					n.box = Box(cx - w / 2, cy - h / 2, w, h)
			for n in p.nodes:
				if n.sub == "boundaryEvent":
					host = self.nodes[n.meta["attached"]].box
					if n.meta["side"] == "bottom":
						bx = host.x + host.w * n.meta["offset"]
						n.box = Box(bx - 18, host.b - 18, 36, 36)
					else:
						bx = host.x + host.w * n.meta["offset"]
						n.box = Box(bx - 18, host.y - 18, 36, 36)

	# ================================================================ routing
	def _seq_waypoints(self, f: Flow):
		s, t = self.nodes[f.src], self.nodes[f.tgt]
		a, b = s.box, t.box
		route = f.meta.get("route")
		if route and isinstance(route, list):  # explicit absolute waypoints (via) in grid units: (col,row,lane)
			pts = [(a.r, a.cy)]
			for c, r, lane in route:
				lb = s.pool.lane_boxes[lane]
				pts.append((POOL_X + POOL_HDR + LANE_HDR + CONTENT_PAD + COLW / 2 + c * COLW, lb.y + 58 + r * ROWH))
			pts.append((b.x, b.cy))
			return _orth(pts)
		if s.sub == "boundaryEvent":
			if abs(a.cx - b.cx) < 2:
				return [(a.cx, a.b), (b.cx, b.y)] if b.y > a.b else [(a.cx, a.y), (b.cx, b.b)]
			if b.cy > a.cy:
				return [(a.cx, a.b), (a.cx, b.cy), (b.x if b.cx > a.cx else b.r, b.cy)]
			return [(a.cx, a.y), (a.cx, b.cy), (b.x if b.cx > a.cx else b.r, b.cy)]
		same_row = abs(a.cy - b.cy) < 1
		if route in ("down", "up") or b.cx <= a.cx:
			if b.cx <= a.cx and same_row is False and route is None:
				# backward to another row: leave from the side facing it
				if b.cy < a.cy:
					route = "up"
				else:
					route = "down"
			route = route or "down"
			if route == "down" and b.y > a.b + 30 and not f.meta.get("gap"):
				yy = (a.b + b.y) / 2
				return [(a.cx, a.b), (a.cx, yy), (b.cx, yy), (b.cx, b.y)]
			if route == "up" and b.b < a.y - 30 and not f.meta.get("gap"):
				yy = (b.b + a.y) / 2
				return [(a.cx, a.y), (a.cx, yy), (b.cx, yy), (b.cx, b.b)]
			if route == "down":
				yy = max(a.b, b.b) + f.meta.get("gap", 22)
				return [(a.cx, a.b), (a.cx, yy), (b.cx, yy), (b.cx, b.b)]
			yy = min(a.y, b.y) - f.meta.get("gap", 22)
			return [(a.cx, a.y), (a.cx, yy), (b.cx, yy), (b.cx, b.y)]
		if same_row:
			return [(a.r, a.cy), (b.x, b.cy)]
		if abs(a.cx - b.cx) < 1:  # vertically aligned: straight line
			return [(a.cx, a.b), (b.cx, b.y)] if b.cy > a.cy else [(a.cx, a.y), (b.cx, b.b)]
		if route == "hfirst":
			# horizontal along the source row, then vertical into the target top/bottom
			return [(a.r, a.cy), (b.cx, a.cy), (b.cx, b.y if b.cy > a.cy else b.b)]
		if s.kind == "gateway":
			if b.cy > a.cy:
				return [(a.cx, a.b), (a.cx, b.cy), (b.x, b.cy)]
			return [(a.cx, a.y), (a.cx, b.cy), (b.x, b.cy)]
		if t.kind == "gateway":
			if a.cy > b.cy:
				return [(a.r, a.cy), (b.cx, a.cy), (b.cx, b.b)]
			return [(a.r, a.cy), (b.cx, a.cy), (b.cx, b.y)]
		xm = b.x - 22
		return [(a.r, a.cy), (xm, a.cy), (xm, b.cy), (b.x, b.cy)]

	def _msg_waypoints(self, f: Flow):
		dx = f.meta.get("dx", 0)

		def end(ref):
			if ref in self.nodes:
				return self.nodes[ref].box, True
			return self._pool_of(ref).box, False

		sb, s_is_node = end(f.src)
		tb, t_is_node = end(f.tgt)
		if s_is_node and t_is_node:
			sx, tx = sb.cx + dx, tb.cx + dx
			if tb.y > sb.b:
				if abs(sx - tx) < 1:
					return [(sx, sb.b), (tx, tb.y)]
				ym = self._gap_between(sb.b, tb.y)
				return [(sx, sb.b), (sx, ym), (tx, ym), (tx, tb.y)]
			if abs(sx - tx) < 1:
				return [(sx, sb.y), (tx, tb.b)]
			ym = self._gap_between(tb.b, sb.y)
			return [(sx, sb.y), (sx, ym), (tx, ym), (tx, tb.b)]
		x = (sb.cx if s_is_node else tb.cx) + dx
		if tb.y > sb.b:
			return [(x, sb.b), (x, tb.y)]
		return [(x, sb.y), (x, tb.b)]

	def _gap_between(self, y1, y2):
		# prefer the gap between pools that lies between y1 and y2
		for p in self.pools:
			gy = p.box.b + POOL_GAP / 2
			if y1 < gy < y2:
				return gy
		return (y1 + y2) / 2

	def _assoc_waypoints(self, src: Node, tgt: Node):
		a, b = src.box, tgt.box
		if b.y >= a.b:
			return [(a.cx, a.b) if src.kind != "note" else (a.cx, a.b), _clip(b, a.cx, a.cy)]
		if b.b <= a.y:
			return [(a.cx, a.y), _clip(b, a.cx, a.cy)]
		if b.x >= a.r:
			return [(a.r, a.cy), (b.x, b.cy)]
		return [(a.x, a.cy), (b.r, b.cy)]

	# ================================================================ serialisation
	def to_xml(self) -> str:
		self.layout()
		out = []
		w = out.append
		w('<?xml version="1.0" encoding="UTF-8"?>')
		w(
			'<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" '
			'xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" '
			'xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" '
			'xmlns:di="http://www.omg.org/spec/DD/20100524/DI" '
			'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
			'xmlns:bioc="http://bpmn.io/schema/bpmn/biocolor/1.0" '
			'xmlns:color="http://www.omg.org/spec/BPMN/non-normative/color/1.0" '
			f'id="Definitions_{self.code}" targetNamespace="https://rahparvaz.local/bpmn/erpnext-stock" '
			'exporter="rahparvaz bpmn_dsl" exporterVersion="1.0">'
		)
		# data store definitions
		stores = {}
		for p in self.pools:
			for n in p.nodes:
				if n.kind == "dataStore":
					sid = "DataStore_" + _slug(n.meta["store"])
					stores[sid] = n.meta["store"]
					n.meta["store_id"] = sid
		for sid, sname in stores.items():
			w(f'  <bpmn:dataStore id="{sid}" name="{esc(sname)}" />')
		# collaboration
		w(f'  <bpmn:collaboration id="Collaboration_{self.code}">')
		if self.info.get("purpose"):
			w(f"    <bpmn:documentation>{text_esc(self.code + ' ' + self.name + ': ' + self.info['purpose'])}</bpmn:documentation>")
		for p in self.pools:
			pr = "" if p.blackbox else f' processRef="{p.process_id}"'
			w(f'    <bpmn:participant id="Participant_{p.id}" name="{esc(p.name)}"{pr} />')
		for m in self.messages:
			sref = m.src if m.src in self.nodes else f"Participant_{m.src}"
			tref = m.tgt if m.tgt in self.nodes else f"Participant_{m.tgt}"
			mref = ""
			w(f'    <bpmn:messageFlow id="{m.id}" name="{esc(m.name)}" sourceRef="{sref}" targetRef="{tref}"{mref} />')
		for p in self.pools:
			for n in p.nodes:
				if n.kind == "note":
					w(f'    <bpmn:textAnnotation id="{n.id}"><bpmn:text>{text_esc(n.name)}</bpmn:text></bpmn:textAnnotation>')
		for a in self.assocs:
			w(f'    <bpmn:association id="{a.id}" sourceRef="{a.src}" targetRef="{a.tgt}" />')
		w("  </bpmn:collaboration>")
		# processes
		for p in self.pools:
			if p.blackbox:
				continue
			w(f'  <bpmn:process id="{p.process_id}" name="{esc(p.process_name)}" isExecutable="false">')
			if p.lanes:
				w(f'    <bpmn:laneSet id="LaneSet_{p.id}">')
				for lid, lname in p.lanes:
					w(f'      <bpmn:lane id="Lane_{p.id}_{lid}" name="{esc(lname)}">')
					for n in p.nodes:
						if n.lane == lid and n.kind in ("task", "event", "gateway"):
							w(f"        <bpmn:flowNodeRef>{n.id}</bpmn:flowNodeRef>")
					w("      </bpmn:lane>")
				w("    </bpmn:laneSet>")
			for n in p.nodes:
				if n.kind in ("note",):
					continue
				self._write_node(w, p, n)
			for f in p.flows:
				if f.kind != "sequence":
					continue
				name = f' name="{esc(f.name)}"' if f.name else ""
				src = self.nodes[f.src]
				needs_cond = (
					src.kind == "gateway"
					and src.meta.get("gtype") in ("xor", "or")
					and len(src.outgoing) > 1
					and not f.meta.get("default")
				)
				if needs_cond:
					cond = f.meta.get("cond") or f.name or "condition"
					w(f'    <bpmn:sequenceFlow id="{f.id}"{name} sourceRef="{f.src}" targetRef="{f.tgt}">')
					w(
						f'      <bpmn:conditionExpression xsi:type="bpmn:tFormalExpression">{text_esc(cond)}</bpmn:conditionExpression>'
					)
					w("    </bpmn:sequenceFlow>")
				else:
					w(f'    <bpmn:sequenceFlow id="{f.id}"{name} sourceRef="{f.src}" targetRef="{f.tgt}" />')
			w("  </bpmn:process>")
		# ------------------------------------------------------------ DI
		w(f'  <bpmndi:BPMNDiagram id="BPMNDiagram_{self.code}" name="{esc(self.code + " " + self.name)}">')
		w(f'    <bpmndi:BPMNPlane id="BPMNPlane_{self.code}" bpmnElement="Collaboration_{self.code}">')
		for p in self.pools:
			b = p.box
			w(
				f'      <bpmndi:BPMNShape id="Participant_{p.id}_di" bpmnElement="Participant_{p.id}" isHorizontal="true">'
				f'<dc:Bounds x="{b.x:.0f}" y="{b.y:.0f}" width="{b.w:.0f}" height="{b.h:.0f}" /></bpmndi:BPMNShape>'
			)
			for lid, _ in p.lanes:
				lb = p.lane_boxes[lid]
				w(
					f'      <bpmndi:BPMNShape id="Lane_{p.id}_{lid}_di" bpmnElement="Lane_{p.id}_{lid}" isHorizontal="true">'
					f'<dc:Bounds x="{lb.x:.0f}" y="{lb.y:.0f}" width="{lb.w:.0f}" height="{lb.h:.0f}" /></bpmndi:BPMNShape>'
				)
		for p in self.pools:
			for n in p.nodes:
				self._write_shape(w, n)
		for p in self.pools:
			for f in p.flows:
				if f.kind == "sequence":
					pts = self._seq_waypoints(f)
					self._write_edge(w, f.id, pts, f.name, self.nodes[f.src])
				else:
					a, b = self.nodes[f.src], self.nodes[f.tgt]
					self._write_edge(w, f.id, self._assoc_waypoints(a, b))
		for m in self.messages:
			self._write_edge(w, m.id, self._msg_waypoints(m), m.name, None, msg=True)
		for a in self.assocs:
			self._write_edge(w, a.id, self._assoc_waypoints(self.nodes[a.src], self.nodes[a.tgt]))
		w("    </bpmndi:BPMNPlane>")
		w("  </bpmndi:BPMNDiagram>")
		w("</bpmn:definitions>")
		return "\n".join(out) + "\n"

	def _documentation(self, n: Node) -> str:
		m = n.meta
		parts = []
		labels = [
			("doctype", "ERPNext DocType"),
			("action", "Action"),
			("status", "Status transition"),
			("sle", "Stock Ledger / Bin"),
			("gl", "General Ledger"),
			("role", "Performer"),
			("module", "Module dependency"),
			("config", "Configuration"),
			("optional", "Optional"),
			("version", "Version note"),
			("source", "Source reference"),
			("desc", "Description"),
		]
		for key, label in labels:
			if m.get(key):
				v = m[key]
				if v is True:
					v = "yes"
				parts.append(f"{label}: {v}")
		return "\n".join(parts)

	def _write_node(self, w, p: Pool, n: Node):
		tag = n.sub
		attrs = f'id="{n.id}" name="{esc(n.name)}"'
		if n.kind == "dataObject":
			w(f'    <bpmn:dataObject id="DataObject_{n.id}" />')
			w(f'    <bpmn:dataObjectReference {attrs} dataObjectRef="DataObject_{n.id}" />')
			return
		if n.kind == "dataStore":
			w(f'    <bpmn:dataStoreReference {attrs} dataStoreRef="{n.meta["store_id"]}" />')
			return
		if n.sub == "boundaryEvent":
			attrs += f' attachedToRef="{n.meta["attached"]}"'
			if not n.meta.get("interrupting", True):
				attrs += ' cancelActivity="false"'
		if n.kind == "gateway":
			defaults = [fid for fid in n.outgoing if self.ids[fid].meta.get("default")]
			if defaults:
				attrs += f' default="{defaults[0]}"'
		if n.sub == "callActivity" and n.meta.get("calls"):
			attrs += f' calledElement="{n.meta["calls"]}"'
		w(f"    <bpmn:{tag} {attrs}>")
		doc = self._documentation(n)
		if doc:
			w(f"      <bpmn:documentation>{text_esc(doc)}</bpmn:documentation>")
		for fid in n.incoming:
			w(f"      <bpmn:incoming>{fid}</bpmn:incoming>")
		for fid in n.outgoing:
			w(f"      <bpmn:outgoing>{fid}</bpmn:outgoing>")
		if n.kind == "task":
			ins = [f for f in p.flows if f.kind == "dataIn" and f.tgt == n.id]
			outs = [f for f in p.flows if f.kind == "dataOut" and f.src == n.id]
			for f in ins:
				w(f'      <bpmn:property id="Property_{f.id}" name="__targetRef_placeholder" />')
			for f in ins:
				w(f'      <bpmn:dataInputAssociation id="{f.id}">')
				w(f"        <bpmn:sourceRef>{f.src}</bpmn:sourceRef>")
				w(f"        <bpmn:targetRef>Property_{f.id}</bpmn:targetRef>")
				w("      </bpmn:dataInputAssociation>")
			for f in outs:
				w(f'      <bpmn:dataOutputAssociation id="{f.id}">')
				w(f"        <bpmn:targetRef>{f.tgt}</bpmn:targetRef>")
				w("      </bpmn:dataOutputAssociation>")
		elif any(f.kind in ("dataIn", "dataOut") and n.id in (f.src, f.tgt) for f in p.flows):
			raise ValueError(f"{self.code}: data associations only supported on activities ({n.id})")
		if n.kind == "event":
			trig = n.meta.get("trigger", "none")
			if trig not in EVENT_DEFS:
				raise ValueError(f"{self.code}: unknown event trigger {trig}")
			if EVENT_DEFS[trig]:
				if trig == "timer":
					w(f'      <bpmn:timerEventDefinition id="TimerDef_{n.id}" />')
				elif trig == "message":
					w(f'      <bpmn:messageEventDefinition id="MessageDef_{n.id}" />')
				else:
					w(f'      <bpmn:{EVENT_DEFS[trig]} id="EvDef_{n.id}" />')
		w(f"    </bpmn:{tag}>")

	def _write_shape(self, w, n: Node):
		b = n.box
		extra = ""
		colour = None
		if n.kind == "task":
			tt = n.meta.get("ttype")
			if n.meta.get("optional"):
				colour = PALETTE["optional"]
			elif tt in ("service", "script", "rule"):
				colour = PALETTE["system"]
			elif tt == "manual":
				colour = PALETTE["manual"]
			if n.meta.get("exception"):
				colour = PALETTE["exception"]
		elif n.kind == "dataStore":
			colour = PALETTE["ledger"]
		elif n.kind == "event" and n.meta.get("exception"):
			colour = PALETTE["exception"]
		if colour:
			extra = (
				f' bioc:fill="{colour[0]}" bioc:stroke="{colour[1]}" '
				f'color:background-color="{colour[0]}" color:border-color="{colour[1]}"'
			)
		if n.kind == "gateway":
			extra += ' isMarkerVisible="true"'
		if n.sub == "callActivity" or (n.sub == "subProcess"):
			extra += ' isExpanded="false"'
		w(f'      <bpmndi:BPMNShape id="{n.id}_di" bpmnElement="{n.id}"{extra}>')
		w(f'        <dc:Bounds x="{b.x:.0f}" y="{b.y:.0f}" width="{b.w:.0f}" height="{b.h:.0f}" />')
		if n.kind in ("event", "gateway", "dataObject", "dataStore") and n.name:
			lines = max(1, _wrap_count(n.name, 110))
			lw, lh = 110, 14 * lines
			if n.kind == "gateway":
				pos = n.meta.get("label", "above")
				if pos == "below":
					lx, ly = b.cx - lw / 2, b.b + 4
				else:
					lx, ly = b.x - lw + 20, b.y - lh - 4
			elif n.sub == "boundaryEvent" and n.meta.get("side") == "top":
				lx, ly = b.x + b.w + 2, b.y - lh + 6
			elif n.kind == "event" and n.meta.get("label") == "above":
				lx, ly = b.cx - lw / 2, b.y - lh - 4
			else:
				lx, ly = b.cx - lw / 2, b.b + 4
			w(f'        <bpmndi:BPMNLabel><dc:Bounds x="{lx:.0f}" y="{ly:.0f}" width="{lw}" height="{lh}" /></bpmndi:BPMNLabel>')
		w("      </bpmndi:BPMNShape>")

	def _write_edge(self, w, eid, pts, name="", src=None, msg=False):
		w(f'      <bpmndi:BPMNEdge id="{eid}_di" bpmnElement="{eid}">')
		for x, y in pts:
			w(f'        <di:waypoint x="{x:.0f}" y="{y:.0f}" />')
		if name:
			(x1, y1), (x2, y2) = pts[0], pts[1]
			lines = _wrap_count(name, 90)
			lh = 14 * lines
			if abs(x1 - x2) < 1 and not msg and len(pts) >= 3 and abs(pts[1][1] - pts[2][1]) < 1:
				# vertical then horizontal: label sits on the horizontal leg, next to the corner
				(cx_, cy_), (x3, _y3) = pts[1], pts[2]
				lx = cx_ + 6 if x3 > cx_ else cx_ - 96
				ly = cy_ - lh - 2
			elif abs(x1 - x2) < 1:  # vertical first segment
				lx, ly = x1 + 6, (y1 + y2) / 2 - lh / 2 if not msg else min(y1, y2) + 6
				if src is not None and src.kind == "gateway":
					ly = (y1 + 8) if y2 > y1 else (y1 - lh - 8)
			else:
				lx, ly = min(x1, x2) + 6, y1 - lh - 2
			w(f'        <bpmndi:BPMNLabel><dc:Bounds x="{lx:.0f}" y="{ly:.0f}" width="90" height="{lh}" /></bpmndi:BPMNLabel>')
		w("      </bpmndi:BPMNEdge>")


# ---------------------------------------------------------------- helpers
def _orth(pts):
	out = [pts[0]]
	for x, y in pts[1:]:
		px, py = out[-1]
		if abs(px - x) > 0.5 and abs(py - y) > 0.5:
			out.append((x, py))
		out.append((x, y))
	return out


def _clip(b: Box, fx, fy):
	"""Point where the segment from (fx,fy) to the box centre enters the box."""
	cx, cy = b.cx, b.cy
	dx, dy = fx - cx, fy - cy
	if dx == 0 and dy == 0:
		return (cx, b.y)
	tx = (b.w / 2) / abs(dx) if dx else math.inf
	ty = (b.h / 2) / abs(dy) if dy else math.inf
	t = min(tx, ty)
	return (cx + dx * t, cy + dy * t)


def _wrap_count(text: str, width: float) -> int:
	chars = max(8, int(width / 6.3))
	n = 0
	for para in (text or "").split("\n"):
		words, cur = para.split(), 0
		lines = 1
		for wd in words:
			if cur and cur + 1 + len(wd) > chars:
				lines += 1
				cur = len(wd)
			else:
				cur += (1 if cur else 0) + len(wd)
		n += lines
	return n


def _slug(s: str) -> str:
	return "".join(ch if ch.isalnum() else "_" for ch in s).strip("_")
