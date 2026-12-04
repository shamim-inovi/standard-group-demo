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
  license unit (not convertible: an error). Multi-step receipts: only the first step (vendor to
  Input) counts.
- **Orders under bond** (20.0.1.3.0): `purchase.order._bond_applies()` (every order here) decides
  which orders are checked at confirmation, committed and deducted; `standard_group_demo` narrows
  it to orders against an LC. Committed = ordered - deducted (not - received: on an import route
  the goods leave the vendor long before the deduction).
- **Import route** (20.0.1.2.0): an operation type with **Deduct Bond License** (`bond_deduct`,
  internal types) deducts when its transfer is done, for the purchase line its move chain starts
  with (customs release, before the goods reach the factory). The receipt from the vendor goes
  to a transit location (on sea), which never counts.
- **Vendor return**: a done move from stock to a vendor location, for a purchase, gives the
  quantity back to the item the original receipt was deducted from.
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
