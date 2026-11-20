# ERPNext v16 process models (BPMN 2.0)

| Model | Scope | Diagrams |
|---|---|---|
| [erpnext-stock-bpmn](erpnext-stock-bpmn/README.md) | Stock / inventory: procurement receiving, quality, transfers, delivery, returns, reconciliation, batches and serials, valuation, manufacturing, subcontracting, inter-company, cancellation | P00-P17 |
| [erpnext-buying-selling-bpmn](erpnext-buying-selling-bpmn/README.md) | Buying (procure-to-pay) and Selling (order-to-cash), including payments | B00-B04, S00-S04 |

Both models are generated from Python sources by `erpnext-stock-bpmn/tools/build.py` and validated by
`erpnext-stock-bpmn/tools/check.sh`. Run each command from the `docs/` folder:

```bash
python erpnext-stock-bpmn/tools/build.py
```

```bash
python erpnext-stock-bpmn/tools/build.py erpnext-buying-selling-bpmn
```

To browse both models, run this from the repository root, then open `http://localhost:8766/<model>/viewer/index.html`:

```bash
python -m http.server 8766 --directory docs
```
