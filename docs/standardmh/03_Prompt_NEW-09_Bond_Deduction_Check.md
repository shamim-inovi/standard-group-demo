# Task: Verify and fix where the bond licence is deducted on the import route

## Context

Module: `deemed_bond_license` (OPL-1), together with `deemed_export_business` (import route, operation types).

**Client requirement (StandardMH Group):** the bond licence balance is reduced when the purchased goods are received into stock. It is not reduced at shipment, at customs or at manufacturing.

### What the code already does

`stock_move.py`:

- `_action_done` calls `_bond_deduct()`.
- `_bond_is_receipt()` deducts in one of two cases:
  - **(a)** The move's operation type has `bond_deduct = True` (on `stock.picking.type`). The purchase line is found through `_rollup_move_origs()`.
  - **(b)** Otherwise, the move has a purchase line, its destination usage is `internal`, and its source usage is not `internal` or `transit`.
- The help text of `bond_deduct` says it is meant for "an import route's customs release".

### The import route in the demo database

| Step | Operation | From → To |
|---|---|---|
| 1 | Shipment on Board | supplier → `Import/On Sea` |
| 2 | Port Discharge | → `Import/Chattogram Port Yard` |
| 3 | Customs Assessment | → `Import/Customs Examination` |
| 4 | Customs Release & Dispatch | → `Import/Road Transit (CTG - Savar)` |
| 5 | Gate Entry | → `WH/Input` |
| 6 | Quality Control | → `WH/Quality Control` |
| 7 | Storage | → `WH/Stock` |

Example: PO P00017, 20,000 kg Kraft Paper Reel (Liner, 150, 42"), bond licence `BL/CTG/2026/0457` (shown as 580,000 kg left at step 1).

## What to do

### 1. Find where the deduction happens today

- Check the `usage` of every `Import/*` location and the `bond_deduct` flag of every import operation type, in the module data (`deemed_export_business` data/demo XML) and in the demo database if you can query it.
- Work out at which step P00017's 20,000 kg was or will be deducted.
  - If `Import/On Sea` is `internal`, rule (b) deducts already at **Shipment on Board**, which is wrong for this client.
  - If a customs operation type has `bond_deduct`, the deduction happens at customs release.
- Report your finding before changing anything.

### 2. Make the deduction point configurable and correct

- **Goal:** the company chooses where the deduction happens. StandardMH needs **Storage (into WH/Stock)**.
- Preferred approach: keep using the `bond_deduct` flag on operation types. Make sure that:
  - the flag on the **Storage** step (an internal → internal move at the end of a multi-step chain) finds the PO line through `_bond_purchase_line()` and deducts once;
  - when any operation type in the chain has `bond_deduct`, rule (b) does **not** deduct at an earlier step. The existing help text says this already, so verify it in code, especially for step 1 when `Import/On Sea` is internal;
  - import transit locations (`Import/*`) are `transit` usage, or are otherwise excluded from rule (b). Choose the least invasive fix and explain why.
- Update the `bond_deduct` help text: "customs release" is one option, not the only one.
- In the demo/data XML of `deemed_export_business`, set `bond_deduct` on the import Storage operation type, or make it a documented Settings choice. Do not hard-code it for every customer.

### 3. Keep returns and partial receipts right

- A vendor return gives the balance back to the same licence line (existing logic). Verify it still works.
- A partial receipt (backorder) deducts only the received quantity; the backorder deducts later.
- Each move deducts only once (existing guard on `bond.license.deduction.move_id`).

### 4. Tests

1. Multi-step import route with `bond_deduct` on Storage. Validate steps 1 to 6: the balance is unchanged. Validate Storage: the balance is reduced by exactly the quantity, in the licence line's unit (ton/kg conversion).
2. The same with a partial Storage: only the done quantity is deducted.
3. Vendor return after Storage: the balance comes back.
4. One-step receipt (no import route, no flag): still deducts at receipt, as today.

## Done when

Running P00017 through the route reduces `BL/CTG/2026/0457` from 580,000 kg to 560,000 kg at the **Storage** step, and at no earlier step. The deduction history shows the Storage transfer as the source.
