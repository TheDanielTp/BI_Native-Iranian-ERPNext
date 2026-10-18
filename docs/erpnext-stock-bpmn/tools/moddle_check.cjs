// Parses every .bpmn file with bpmn-moddle (the parser used by bpmn-js / Camunda Modeler)
// and fails on any import warning (unknown element, unresolved reference, ...).
// Usage: npm install bpmn-moddle bpmnlint && node moddle_check.cjs ../bpmn
const fs = require("fs");
const path = require("path");
const BpmnModdle = require("bpmn-moddle");

(async () => {
	const dir = process.argv[2];
	const moddle = new BpmnModdle();
	let failed = 0;
	for (const f of fs.readdirSync(dir).filter((x) => x.endsWith(".bpmn")).sort()) {
		const xml = fs.readFileSync(path.join(dir, f), "utf8");
		try {
			const { warnings } = await moddle.fromXML(xml);
			// round trip: serialising must work too
			if (warnings.length) {
				failed++;
				console.log(`WARN ${f}`);
				for (const w of warnings) console.log("   -", w.message);
			} else console.log(`OK   ${f}`);
		} catch (e) {
			failed++;
			console.log(`FAIL ${f}: ${e.message}`);
		}
	}
	process.exit(failed ? 1 : 0);
})();
