#!/bin/sh
# Rebuild and validate all models. Needs: python3, and node with bpmn-moddle + bpmnlint
# installed in $BPMN_NODE_MODULES/.. (e.g. `npm install bpmn-moddle bpmnlint` in any folder).
# Usage: sh check.sh [MODEL_DIR]   (default: the stock model)
set -e
cd "$(dirname "$0")"
MODEL="${1:-..}"
python build.py "$MODEL"
python validate.py "$MODEL/bpmn"
if [ -n "$BPMN_NODE_MODULES" ]; then
  NODE_PATH="$BPMN_NODE_MODULES" node moddle_check.cjs "$MODEL/bpmn"
  node "$BPMN_NODE_MODULES/bpmnlint/bin/bpmnlint.js" -c .bpmnlintrc "$MODEL"/bpmn/*.bpmn || true
fi
