# Task: Supplier damage and short-receipt claims (StandardMH prototype)

## Context

Repo `deemed-export-business` (Odoo 20). Relevant pieces:

- the import route in `deemed_export_business` (gate entry, QC, storage operations);
- Quality (`quality_control`), with paper QC checks: reel condition, GSM, deckle, moisture, strength;
- lot tracking: one lot per reel, numbered like `KPR-L-150-42-00003`;
- `deemed_vendor_portal`: supplier portal and supplier quotations;
- `deemed_bond_license`: bond licence and deduction.

This is a generic feature for every deemed exporter (part of the Inovi Deemed Export suite), not only for StandardMH.

**Client confirmed (4 Dec):** after gate check and QC, a discrepancy above the tolerance rate leads to a claim. Details below are still assumptions; keep them configurable where noted. If NEW-03 (truck manifest) is already built, use its mismatch data.

## Before you code

Read the modules above, then write a short plan for my OK. The plan says which module the feature goes to (suggestion: a new OPL-1 module `deemed_purchase_claim` depending on `deemed_export_business`) and how it reuses existing code.

## Feature

### 1. Tolerance

- On the supplier (`res.partner`, purchase tab) and on the PO, a **claim tolerance %** field. It defaults from the supplier and can be changed on the PO.
- Optional (behind a setting): the supplier can enter it on the portal quotation, and it is copied to the PO.
- **Company default:** 0.5 %, set in Settings.

### 2. Claim model

New model, e.g. `purchase.supplier.claim`, sequence `CLM/YYYY/####`.

**Fields:**

- PO, vendor, receipt/transfer (the gate entry or QC transfer), claim date, claim type (`shortage`, `damage`, `quality`), currency;
- lines: product, lot, quantity received, quantity claimed, unit, unit price (from the PO line), claim amount (computed), reason, photos/attachments;
- tolerance % (from the PO), quantity within tolerance (computed), net claimable quantity and amount (computed);
- supplier response, settlement type (`credit_note`, `replacement`, `rejected`, `partial`), settled amount, settlement date;
- links to a vendor credit note and/or a replacement PO.

**States:**

1. `draft`
2. `submitted` (sent to the supplier)
3. `supplier_replied`
4. `settled` / `rejected`
5. `cancelled`

### 3. How a claim starts

| Source | Behaviour |
|---|---|
| Gate entry shortage | If the gate-entry quantity is lower than the expected quantity by more than the tolerance, offer "Create Shortage Claim", pre-filled with the shortage. If a weighbridge weight field exists, use the variance from it. Otherwise use done vs demand. |
| QC failure | When a quality check fails on a lot, offer "Create Quality/Damage Claim" with that lot and its quantity. Failed lots go to a configurable reject/quarantine location (use the existing quality fail location if there is one). |
| Gate truck mismatch | If the truck-manifest check (NEW-03) marked a truck as `mismatch`, offer "Create Claim" from the gate entry, pre-filled with the manifest vs actual difference. |
| Manual | From the PO: a "Create Claim" button. |

Multiple lines/lots can sit on one claim. A lot can be on only one open claim.

### 4. Sending and the supplier's reply

- **Submit:**
  - emails the supplier a claim PDF: claim no., PO, receipt, lines with lots, quantities and amounts, tolerance applied, attachments list;
  - the claim becomes visible on the supplier portal under the PO.
- **Supplier portal:** the supplier can **Accept**, **Reject** or **Propose** an amount, with a comment and attachments. State moves to `supplier_replied`, and the buyer is emailed.
- The buyer can also record the reply manually (for replies that came by email).

### 5. Settlement

- **Credit note:** creates a vendor credit note (`in_refund`) for the settled amount, linked to the PO's bill. The claim becomes `settled`.
- **Replacement:** creates a new RFQ/PO to the same supplier for the claimed quantity, at zero or the agreed price (as chosen), linked to the claim.
- **Rejected:** a comment is required.

### 6. Bond licence

Rejected goods returned to the supplier already give the bond balance back through the existing vendor-return logic. Make sure a return created from a claim is a real vendor return, so that this logic applies. Do not adjust the bond balance directly.

### 7. Views, menus, security

- **Purchase/Procurement → Claims:** list, kanban by state, form and search.
  - Filters: open, my claims, by supplier, by type.
  - Group by: supplier, state.
- **Smart buttons** "Claims" on the PO, on the transfer and on the vendor.
- **Supplier scorecard field:** claim count and claim % of purchase value per supplier, for later use in quotation scoring.
- **Security:**
  - Procurement Officer: create and submit claims.
  - Procurement Manager: settle.
  - Portal: a supplier sees only its own claims.
- **Email templates:** claim submitted (supplier), supplier replied (buyer), claim settled (supplier). Use `company_id` for the company name.

## Tests

1. Shortage within tolerance: no claim is offered.
2. Shortage above tolerance: the claim shows the correct net claimable quantity and amount.
3. QC fail on a lot: a claim is created with that lot; the lot is in the reject location.
4. Settlement by credit note: the credit note amount equals the settled amount and is linked.
5. Settlement by replacement: an RFQ is created for the claimed quantity.
6. Portal: supplier A cannot see supplier B's claims; a supplier reply moves the state.
7. A vendor return from the claim restores the bond balance.

## Demo check

On P00017:

1. Gate entry receives 19,850 kg against 20,000 kg, with a tolerance of 0.5 %. A claim of 50 kg is offered: 150 kg short minus 100 kg tolerance.
2. Fail the "Reel condition" check on one lot: a damage claim is created.
3. The supplier replies on the portal.
4. Settle by credit note.

Report anything that blocked the walk-through.
