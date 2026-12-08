# Bond License (`standardmh_bond_license`)

Customs bond licenses of a deemed exporter (Bangladesh). A license permits, for a period, a
quantity of some raw materials; every quantity received into stock against a purchase order is
deducted from it, and confirming a purchase order checks the remaining balance.

Odoo 20 Enterprise, depends on `purchase_stock` and `mail`.

## Models

| Model | What |
|---|---|
| `bond.license` | The license: number (unique per company), validity, state (draft, active, expired, closed), items, scan, notes, chatter |
| `bond.license.line` | A licensed item: HS code, the products that count against it, license unit, permitted quantity. Used and remaining (stored, from the ledger), committed (confirmed POs not received yet), low balance % |
| `bond.license.deduction` | The ledger: opening, receipt (+), vendor return (-), adjustment (+/-, with a reason). A stock move is deducted once (unique index) |

## How it works

- **Receipt** (`stock.move._action_done`): a done move of a purchase line, from outside into an
  internal location, is deducted from the item of the active license valid on the move date
  (several: the one ending first, with a note on the receipt). Product unit converted to the
  license unit (not convertible: an error). Multi-step receipts without a flagged step: only the
  first step (vendor to Input) counts.
- **Orders under bond** (20.0.1.3.0): `purchase.order._bond_applies()` (every order here) decides
  which orders are checked at confirmation, committed and deducted; `standard_group_demo` narrows
  it to orders against an LC. Committed = ordered - deducted (not - received: on an import route
  the goods leave the vendor long before the deduction).
- **Deduction point** (20.0.1.4.0): an operation type with **Deduct Bond License**
  (`bond_deduct`, internal types) deducts when its transfer is done, for the purchase line its
  move chain starts with. The company chooses the step: the warehouse's Storage (into stock), an
  import route's customs release... Goods deducted once: the receipt from the vendor does not
  deduct when a later step of the goods is flagged (the next moves already made, else the push
  rules from its destination), and a flagged step does not deduct goods an earlier step deducted
  already (a flag moved while goods were on the way). A receipt to a transit location (on sea)
  never counts.
- **Vendor return**: a done move from stock to a vendor location, for a purchase (the returned
  move's chain: a Storage step too), gives the quantity back to the item the original move was
  deducted from.
- **No license**: a licensed product received when no active license covers the date is not
  deducted; a note on the receipt and an activity for the bond responsible. The receipt is not
  blocked.
- **PO confirmation** (`purchase.order.button_confirm`): per item, this order + committed
  (confirmed orders of the license period, not received yet) against the remaining balance.
  Settings > Inventory > Bond License: *Warn* (a wizard, the confirmation logged on the PO) or
  *Block* (an error). Context `bond_limit_no_wizard` (VendorBid's quotation Accept): logged, no
  wizard.
- **Low balance**: under the item's low balance % (default 10): an activity, once (again after the
  balance went back up).
- **Daily cron**: licenses past their end become expired; an activity 30 days before the end.
- **Opening / Adjustment** (managers, license header button): the quantity used before going
  live (one per item), or a correction with its reason.

## Screens

Inventory > Bond Licenses: Licenses, Deduction Ledger (list, pivot, graph by license, item and
month). License form: items with a used % bar, smart buttons Deductions and Purchases, Balance
Statement (PDF for a date range). The license item and its balance on the PO lines and on the
receipt's operations.

## Security

Bond User reads licenses and the ledger; Bond Manager creates and edits licenses, enters the
opening and adjustments, sets the settings. Receipt and return deductions are system entries
(nobody edits them). Multi-company: records of the user's companies.

## Assumptions

- Deductions follow the move's done quantity when it is validated; editing a done move's
  quantity afterwards (unlocked receipt) does not change the deduction: adjust by hand.
- All warehouses count (no "bonded warehouse" flag).
- Only receipts are deducted: consumption, utilization declarations (UD/UP) and export against
  the license are out of scope.

## Changes 20.0.1.3.1

- The Bond License column on every step of a receipt, the import's internal steps included.

## Changes 20.0.1.4.0

- The deduction point is the company's choice (NEW-09): `bond_deduct` on any internal step,
  e.g. Storage into WH/Stock; no deduction at the receipt when a later step deducts, none at the
  flagged step after an earlier deduction; vendor returns after a Storage step give the balance
  back.

## Changes 20.0.1.4.1

- A vendor return gives the balance back only when the returned goods were deducted (the returned
  move or a step before it): goods rejected at quality control before a flagged Storage step were
  never deducted, their return changes nothing. A return without an original move keeps the old
  rule (the license item of the product).
