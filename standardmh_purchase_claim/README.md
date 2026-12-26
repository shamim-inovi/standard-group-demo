# Supplier Claims (`standardmh_purchase_claim`)

Claims to suppliers for goods short, damaged or failing quality, above a tolerance (NEW-05 of the
4 Dec 2026 review). Generic: depends on `purchase_stock`, `quality_control` and `portal` only
(the store's `deemed_purchase_claim`). Odoo 20 Enterprise, LGPL-3.

## Models

| Model | What |
|---|---|
| `purchase.supplier.claim` | CLM/YYYY/####: PO, vendor, transfer, date, type (shortage, damage, quality), tolerance %, lines, supplier's reply, settlement, credit note / replacement PO / return. Chatter, portal. |
| `purchase.supplier.claim.line` | Product, lot, expected, received, claimed, within tolerance, net claimable, unit price (PO line, per the product's unit), amounts, reason, photos. A lot on one open claim only. |
| `purchase.supplier.claim.reply` / `.settle` | Wizards: the reply received by email; the settlement. |

## Tolerance

Settings > Purchase > Supplier Claims (company default 0.5 %), the vendor's Purchase tab (empty:
the company's), the PO (from the vendor, editable). It applies to **shortages**: tolerated
quantity = expected x tolerance %, net = claimed - tolerated (20,000 kg, 19,850 received, 0.5 %:
150 - 100 = 50 kg). Damaged or failed goods are claimed in full.

*Vendors Quote Their Tolerance* (same settings, off by default): the vendor gives its tolerance %
with its quotation on the supplier portal (VendorBid, wired in `standard_group_demo`), prefilled
with its own or the company's; it is copied to the quotation's PO and shown in the requisition's
quotation list, so the managers see it before they accept.

## Where a claim starts

- **Receipt closed short**: a done transfer validated without backorder (Odoo 20 keeps the demand
  above the done quantity), or a cancelled backorder; an open backorder may still come. Above the
  tolerance: *Create Shortage Claim* on the transfer. `stock.picking._claim_shortage_lines()` is
  the hook (`standard_group_demo` gives the gate's truck mismatch there).
- **Failed quality check**: Odoo's failure location takes the lot (Quality Point > Failure
  Locations); *Create Claim* on the check, or *Create Quality/Damage Claim* on the transfer for
  all its failed lots. The point's **Claim Type** says damage or quality.
- **By hand**: *Create Claim* on a confirmed PO.

## Flow

Draft > **Submit to Supplier** (PDF by email, the claim on the PO's portal page and its own page
`/my/claims/<id>`) > the supplier **Accepts** (one click), **Rejects** (with a reason) or **Proposes**
an amount there, once: the page then shows the reply as the status, and the server refuses a second
one (or the buyer **Records the Reply**, also to correct it); the buyer is emailed > **Settle** (purchase
managers): credit note (`in_refund` of the settled amount, on the products' expense account, the
PO's bill as reversed entry), partial, replacement (an RFQ for the net quantity, free or at the PO
price) or rejected (a reason) > the supplier is emailed. **Return to Supplier** (damage, quality)
makes a real vendor return of the claimed lots from where they are (`origin_returned_move_id`, PO
line, `to_refund`): stock, received quantity and the bond license follow.

## Screens and security

Purchase > Orders > Supplier Claims (list, kanban by state, form; filters open, mine, by type;
group by supplier, state). Claims smart buttons on the PO, the transfer and the vendor; the vendor's
claim count and claim % of purchases (scorecard). Purchase users create and submit, purchase
managers settle, stock users read; a portal user sees its own company's claims once submitted.

## 20.0.1.2.0

- **Create Claim** on the purchase order shows once goods of the order reached the company: a done
  move of its receipt chain into an internal location (an import's port yard or customs, the gate
  into WH/Input, a local receipt). Before (an import still on the ship), it is hidden and refused
  on the server. Test: `test_create_claim_after_receipt_only`.

## 20.0.1.3.0

- `purchase.supplier.claim._credit_note_line_vals(line)`: the hook that gives a credit note line its
  account (by default the claimed product's expense account), or a product with its own account.
  `standard_group_demo` gives the account of the goods missing on an import there.
