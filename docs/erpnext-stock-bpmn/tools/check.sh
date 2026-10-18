#!/bin/sh
# Rebuild and validate all models. Needs: python3, and node with bpmn-moddle + bpmnlint
# installed in $BPMN_NODE_MODULES/.. (e.g. `npm install bpmn-moddle bpmnlint` in any folder).
set -e
cd "$(dirname "$0")"
python build.py
python validate.py ../bpmn
if [ -n "$BPMN_NODE_MODULES" ]; then
  NODE_PATH="$BPMN_NODE_MODULES" node moddle_check.cjs ../bpmn
  node "$BPMN_NODE_MODULES/bpmnlint/bin/bpmnlint.js" -c .bpmnlintrc ../bpmn/*.bpmn || true
fi
