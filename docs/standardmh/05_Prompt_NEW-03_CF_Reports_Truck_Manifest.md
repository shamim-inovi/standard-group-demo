# Task: C&F agent reports and truck-manifest cross-check at gate entry (StandardMH prototype)

## Client input (confirmed 4 Dec 2026)

- The C&F agent gives StandardMH these reports for each import shipment:
  1. **Vessel report**
  2. **Berthing report**
  3. **Delivery report**
  4. **Clearance report**
  5. **Truck report** (truck manifest: which trucks carry which goods)
- When a truck reaches the factory gate, the **truck manifest is cross-checked** against what actually arrived.
- **On a mismatch, a report goes to the C&F agent and to the procurement team.**
- Then QC, then stock. A discrepancy above the tolerance rate leads to a claim (a separate task, NEW-05).

The prototype's import route already has document-upload activities per step. Several of them were assumptions (B/L, CI, PL, LC copy, marine insurance, CoO, IGM, arrival notice, DO, BoE, assessment notice, duty challan, release order, gate pass, truck challan, weighbridge slip, gate entry slip).

## Modules

`deemed_export_business` owns the import route, operation types and GRN. Read it, plus `deemed_order_documents` (Documents folder per order). Plan first and wait for the user's OK.

## Part 1: Make the C&F reports the core checklist

- Fix List item IMP-03 asks for a configurable document checklist per operation type. Implement it here if it is not done yet: a model of required documents per operation type, with type, optional/required flag and sequence. Upload activities are created from it instead of from hardcoded lists.
- Seed data for the import route:

  | Operation | Core (client-confirmed) | Optional (keep, not required) |
  |---|---|---|
  | Shipment on Board | **Vessel report** | B/L, commercial invoice, packing list, LC copy, insurance cover note, certificate of origin |
  | Port Discharge | **Berthing report** | IGM, arrival notice, delivery order |
  | Customs Assessment | **Clearance report** | bill of entry, assessment notice, duty challan |
  | Customs Release & Dispatch | **Delivery report**, **Truck report** | release order, port gate pass, truck challan |
  | Gate Entry | — | weighbridge slip, security gate entry slip |

- All documents stay optional (not blocking validation) until the client confirms which are mandatory (Fix List Q-15). Mark the five C&F reports as "core" so they show first and stand out in the UI.
- An uploaded file is stored on the transfer and in the PO's Documents folder (`deemed_order_documents`), if that module provides the folder.

## Part 2: Truck manifest

On the **Customs Release & Dispatch** transfer, a **Trucks** tab, with one line per truck:

- truck no.;
- driver name and mobile;
- C&F challan no.;
- dispatch date/time;
- lines: product, lot/reel (optional), quantity (and number of reels/packages);
- state: `dispatched`, `arrived`, `checked_ok`, `mismatch`.

Rules:

- The total quantity across trucks may not exceed the transfer quantity. Warn if it is less (more trucks may follow).
- The Truck report document can be attached per truck or to the transfer.

## Part 3: Gate entry cross-check

On the **Gate Entry** transfer:

- A **Trucks** tab lists the expected trucks from the manifest.
- Per truck, the gate user records: arrival time, actual quantity, actual number of reels/packages, condition note, and photos (optional).
- **Check Truck** button:
  - If actual = manifest, the truck becomes `checked_ok`.
  - If they differ (quantity, reels, missing truck, or damage noted), the truck becomes `mismatch` and a **Gate Mismatch Report** is produced (PDF: PO, shipment, truck no., manifest vs actual, difference, note, photos list).
  - The report is **emailed to the C&F agent** (the C&F partner set on the PO/shipment; add the field if missing) **and to the procurement team** (the PO buyer plus the Procurement Manager group).
  - The report is logged in the chatter and saved to the documents.
- Validating the gate entry uses the actual received quantities. If less than expected, follow Odoo's normal backorder / no-backorder choice. Leave the claim itself to NEW-05, but keep the mismatch data so the claim can use it.
- Add a field for the C&F agent on the PO (`res.partner`, filtered to a "C&F Agent" partner category or tag). It is copied to the import transfers.

## Part 4: Notifications and views

- **Email templates:** gate mismatch report (to C&F and procurement). Use `company_id` for the company name.
- **Gate Entry list:** a column/badge for trucks expected / arrived / mismatch.
- **Search filter:** "Shipments with mismatch".

## Tests

1. The checklist creates the five C&F report activities on the right steps; optional documents do not block validation.
2. Truck manifest: the sum of truck quantities cannot exceed the transfer quantity.
3. Gate check with equal quantities: `checked_ok`, no email.
4. Gate check with fewer reels: `mismatch`, report generated, email queued to the C&F agent and the procurement users.
5. Gate entry validated with less quantity: a backorder (or none) per the user's choice; mismatch data kept.

## Out of scope

- C&F agent portal (NEW-07).
- Weighbridge variance (NEW-04), until the client confirms they use it.
- The claim itself (NEW-05).

## Demo check

On P00017 (20,000 kg):

1. Customs release is dispatched in 2 trucks of 10,000 kg each.
2. At gate entry, truck 1 arrives OK.
3. Truck 2 arrives with 1 reel fewer (9,500 kg). The mismatch report emails go out.
4. Validate the gate entry, then QC and storage.
