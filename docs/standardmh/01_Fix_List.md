# StandardMH Group: Prototype Fix List

Odoo 20 prototype (database `shamim-inovi-standard-group-demo`) for StandardMH Group, a Bangladesh deemed exporter (corrugated cartons and garment accessories). The issues below came from a screen-by-screen review on 4 Dec 2026.

## How to use this file (for Claude Code)

- **Part A** lists fixes to implement now. Find the custom module that owns each screen (estimation, PI / Master PI, export LC, Mushak, procurement / supplier portal, import operations) before changing it.
- Items marked **[config]** are settings or data changes, not code. Do them in the database, or write them as data/XML only if the module ships that data.
- **Part B** items wait for the client's answer. Do not build them yet.
- **Part C** is new features. Build them only when asked.
- Keep every change inside the custom modules. Do not edit Odoo core.
- After each fix, add or update a test where the module has tests, and note the change in the module's changelog.

---

## Part A: Fix now

### A1. CRM: carton estimation

| ID | Priority | Problem | Expected behaviour |
|---|---|---|---|
| CRM-01 | High | Product cost after "Insert into Product" is 66.59 ৳, but the estimation's cost per carton is 65.06 ৳. Scrap value is not deducted in the product/BoM cost. | Product cost equals the estimation's cost per carton (material cost minus scrap value). |
| CRM-02 | High | A new carton product gets a default sales price of 31 ৳. | "Insert into Product" sets the sales price from the estimation's price per carton (at our price, or at the customer's offer if one is registered). |
| CRM-03 | Medium | The estimation shows "Markup at the Offer 35.03 %", while the SO shows "Margin 24 %". Users read these as the same thing. | Label both clearly ("Markup on cost" vs "Margin on price"), or show the same measure in both places. |
| CRM-04 | Medium | Expected Revenue on the opportunity stays 0 ৳ after an estimation is saved. | Saving an estimation updates the opportunity's expected revenue from the estimated amount (company currency). |

### A2. Sales: SO to payment

| ID | Priority | Problem | Expected behaviour |
|---|---|---|---|
| SAL-01 | High [config + templates] | "Standard Group" appears in PI header, PI emails, Mushak 6.3, email signatures ("Regards, Standard Group") and the portal footer. | Use **"StandardMH Group"** everywhere. Prefer `company_id.name` over hardcoded text in reports and templates. |
| SAL-02 | High | PI lacks Bangladesh deemed-export fields. | Add and print: beneficiary bank name and address, account no., SWIFT, seller BIN, ERC no., bond licence no., LC tenor (sight / usance N days), delivery date, and place of delivery. Company-level fields go on `res.company` or the bank account; order-level fields go on the SO / Master PI. |
| SAL-03 | Medium | PI total quantity shows 1,001 (1,000 cartons plus 1 delivery service line). | Exclude service/delivery lines from the quantity total, or show quantity per unit of measure. |
| SAL-04 | High | VAT 15 % is applied on a deemed-export sale. | When Sale Type = Deemed Export, apply the zero-rated tax automatically (fiscal position or onchange), on SO lines and on the invoice. |
| SAL-05 | Medium | On the Export/LC tab, Maturity Date equals Acceptance Date. | Maturity Date = Acceptance Date + LC tenor days. Keep it editable. |
| SAL-06 | Medium | Master PI can merge SOs without checks. | Allow a merge only if all SOs have the same customer and the same delivery address. Otherwise raise a clear error. |
| SAL-07 | High | Mushak 6.3: seller BIN and buyer BIN are empty. | Pull them from company and customer. Block printing with a clear message if either is missing. |
| SAL-08 | High | Mushak 6.3 values are in USD. | Unit price, total value, VAT and total are in BDT, at the invoice's exchange rate. USD may appear only as a reference line. Amount in words in Taka. |
| SAL-09 | Medium | Mushak 6.3: vehicle type/number and the authorised person's designation are empty. | Vehicle comes from the delivery (add fields on the picking if missing). Designation comes from the user's employee record. |
| SAL-10 | Low | Mushak 6.3 shows quantity as "1,000.000". | Whole numbers for unit-based products, without trailing decimals. |
| SAL-11 | Medium | Partial deliveries. | One Mushak 6.3 per delivery/invoice. Confirm that a partial delivery does not reuse an earlier Mushak number. |

### A3. Procurement: requisition to PO

| ID | Priority | Problem | Expected behaviour |
|---|---|---|---|
| PRC-01 | High | The supplier invitation email says "please visit the portal" but has no link. | Add a button that links to the requisition on the portal. Show required date, Incoterm, items and quantities, and the quotation deadline if one is set. |
| PRC-02 | Medium [config] | The portal shows default website content: "Your Logo", +1 555 phone, info@yourcompany, default About-us text, "Copyright © Standard Group". | Use StandardMH Group's logo, phone, email and name. Remove or replace the default About-us text. |
| PRC-03 | Medium | On the supplier quotation, payment terms ("45 Days") and LC (Usance, 30 days) can conflict. | When an LC type is chosen, derive the payment term from the LC (sight, or usance + tenor), or validate that they match. |
| PRC-04 | Medium | System score is 70 for both quotations, although their prices, delivery dates and LC types differ. | Review the scoring formula so that price, delivery date, LC type/tenor and warranty actually change the score. Show the score breakdown in a tooltip or on the form. |
| PRC-05 | Medium | Quotations with different Incoterms (CFR vs CIF) are compared on raw totals. | Add a "Landed cost (normalised)" column. For CFR/FOB, add an estimated insurance (and freight for FOB) at a configurable %, so that offers compare like for like. |
| PRC-06 | Low | The quotation list sums the BDT total column (3,909,318) at the bottom. | Remove the sum on that column in this view. |
| PRC-07 | High | The **Accept** button shows for the Procurement Officer. | Only the Procurement Manager group can accept. The officer can score and recommend. |
| PRC-08 | Medium | A manager can accept a supplier who is not the lowest offer (L1) without a reason. | If the accepted quotation is not L1, ask for a mandatory justification. Store it on the requisition and in the chatter. |
| PRC-09 | Medium | The requisition shows "Total Amount 14,000.00" without currency, and it excludes tax while the quotation list shows $15,400 with tax. | Show the currency. Label it tax-excluded or tax-included, consistently with the quotation list and CS. |
| PRC-10 | Medium | The requisition can go Approved → Recommendation → Accepted without Closed, so suppliers can still quote after the CS. | Printing a CS or recommending closes (unpublishes) the requisition automatically. Alternatively, block CS until the requisition is Closed. |
| PRC-11 | Low | The portal countdown ("27 days left") counts to the required date. | If a quotation deadline exists (see Part B), count to the deadline. Otherwise label it "until required date". |
| PRC-12 | Low | Requisition UoM is ton (t); BoM and stock are in kg. | Check the purchase UoM vs stock UoM conversion (20 t became 20,000 kg on the shipment, which looks right). Add a test. |

### A4. Purchase: PO, import operations, valuation

| ID | Priority | Problem | Expected behaviour |
|---|---|---|---|
| IMP-01 ✅ done 2026-12-04 (`VendorBid`, 8c0365b) | High | The PO carries VAT 10 % on a bonded raw-material import, and inventory valuation includes it. Stock is valued at ৳1,932,696.58 ($15,400 × 125.50) instead of about ৳1,756,997 ($14,000 × 125.50). | No VAT on bonded import POs (fiscal position for foreign/bonded vendors). Inventory valuation must exclude recoverable or non-applicable taxes. Fix the supplier-portal tax field to match (hide it, or default to 0 for import). |
| IMP-02 ✅ done 2026-12-04 (`standard_group_demo`, 8c0365b) | Low [config] | Warehouse/operations show "My Company: Import: …". | Use StandardMH Group's company and warehouse names. |
| IMP-03 ✅ done 2026-12-04 (`standard_group_demo`, 8c0365b) | Medium | Import document activities (B/L, CI, PL, LC copy, marine insurance, CoO, IGM, arrival notice, DO, BoE, assessment, duty challan, release order, gate pass, truck challan, weighbridge, gate slip) are hardcoded per operation. | Make the document checklist configurable per operation type, optionally per Incoterm. For example, marine insurance applies to CFR/FOB, not CIF. Allow optional documents. |
| IMP-04 ✅ done 2026-12-04 (`standard_group_demo`, 8c0365b) | Low | All import activities are due on the transfer's scheduled date ("27 days" / "Today"). | Due date is relative to a configurable reference: shipment date, ETA, or the previous step's done date, plus N days per document. |
| IMP-05 ✅ done 2026-12-04 (`standardmh_bond_license`, 8c0365b) | Low | The Bond Licence column shows on the Shipment on Board step, but not on later import steps. | Show the bond licence consistently on all import steps, or only on shipment and final receipt. Same rule everywhere. |
| IMP-06 ✅ done 2026-12-04 (`standard_group_demo`, 8c0365b) | Medium | Only the "Reel condition" quality check is linked to the lot. GSM, moisture, deckle and strength checks have no lot. | Every quality check on a lot-tracked product is linked to its lot. |
| IMP-07 ✅ done 2026-12-04 (`standard_group_demo`, 8c0365b) | Low [config] | The landed-cost sequence is "LC/2026/0001". In Bangladesh, "LC" means Letter of Credit. | Change the landed-cost prefix to "LDC/" (or "LCOST/"). |
| IMP-08 ✅ done 2026-12-04 (`standard_group_demo`, 8c0365b) | Low | The C&F vendor bill is still Draft while the landed cost from it is Posted. | Guard: the landed cost can be validated only when its vendor bill is posted, or show a warning. |
| IMP-09 ✅ done 2026-12-04 (`standard_group_demo`, 8c0365b) | Low [data] | In MPS, the purchased raw material "Kraft Paper Reel (Liner, 150, 42")" has BoM "Carton Box". | Purchased raw materials have no BoM. Clear it, and check that no BoM is linked to the raw material by mistake. |

---

## Part B: Waiting for client confirmation (do not build yet)

| ID | Question | Possible change |
|---|---|---|
| Q-01 | Requisition approval: does one of the managers approve, or all of them? Does the other managers' activity close automatically? | Approval rule plus auto-closing of the other activities. |
| Q-02 | Quotation deadline: is there a bidding deadline, or does the manager close manually? | Deadline field plus a scheduled action that auto-closes the requisition. |
| Q-03 | Supplier quotation tax %: is it needed at all for imports? | Hide it or make it optional (linked to IMP-01). |
| Q-04 | Damage tolerance %: on the quotation, or only in the damage claim? | Tolerance field on the quotation or PO. |
| Q-05 | CS approvers are fixed users. Do they need role/group-based approvers or delegation when someone is on leave? | Group-based steps and/or delegation. |
| Q-06 | Is a separate PO approval needed after CS approval? | Reuse the CS approval-step model for the PO. |
| Q-07 | What does the PO "Acknowledge" button do? Is it the supplier's acknowledgement? | Clarify and label it. |
| Q-08 | Is one lot one reel? Should lots be imported from the supplier's packing list (reel no. and weight)? When: at shipment or at gate entry? | Lot per reel; packing-list import. |
| Q-09 | QC: are actual values recorded (GSM, moisture, RCT, bursting, Cobb), with limits? What happens on fail and on partial pass? | Measure-type quality points; reject/quarantine location; link to claim. |
| Q-10 | Which ports are used (Chattogram, Mongla, Benapole, ICD)? Which factory receives each PO? | Locations/routes per port and per factory. |
| Q-11 | Are customs duty challans needed for bonded imports? | Make the duty challan activity optional for bonded items. |
| Q-12 | **Partly answered (4 Dec):** the C&F agent gives vessel, berthing, delivery, clearance and truck reports. Still open: do they hand them over by email/paper (internal staff upload), or should they upload on a portal? | C&F portal (NEW-07) only if they want to upload themselves. |
| Q-13 | Mushak 6.3 language: Bangla, English or bilingual? Can StandardMH share sample PI, challan, packing list, invoice and Mushak? | Report layouts. |
| Q-14 | After an import LC is opened, do bank amendments (date, amount, shipment date) need tracking in Odoo? Supplier–buyer PI amendments are already handled. | Bank-amendment history on the import LC. |
| Q-15 | Which documents are mandatory at each import LC stage (LC application, PI, insurance, CI, B/L, PL, CoO, bank set, acceptance letter)? All are optional for now. | Mandatory-document rules per LC state. |

---

## Part C: New features (not started; build only when asked)

| ID | Feature | Notes |
|---|---|---|
| NEW-01 ✅ done 2026-12-04 (`standardmh_import_lc` 20.0.1.0.0) | PO approval, supplier PI, import LC and acceptance | **Prompt ready:** `docs/standardmh/02_Prompt_NEW-01_PO_Approval_Supplier_PI_Import_LC.md`. It covers optional PO approval, supplier PI upload/amendment on the portal, import LC model (one per PO) with approval steps, bank submission, opened (shared with supplier), supplier document upload, acceptance, maturity and payment. |
| NEW-03 ✅ done 2026-12-08 (`standard_group_demo` 20.0.2.63.0) | C&F reports + truck manifest + gate cross-check | **Confirmed by client (4 Dec). Prompt ready:** `docs/standardmh/05_Prompt_NEW-03_CF_Reports_Truck_Manifest.md`. C&F gives vessel, berthing, delivery, clearance and truck reports; gate entry cross-checks the truck manifest; a mismatch is reported to the C&F agent and to procurement. |
| NEW-04 | Weighbridge variance | At gate entry, record weighbridge weight and reel count. Show variance against the packing list, warn above tolerance, feed the claim. |
| NEW-05 ✅ done 2026-12-08 (`standardmh_purchase_claim` 20.0.1.0.0, `standard_group_demo` 20.0.2.64.0; tolerance on the portal quotation 2026-12-10: `standardmh_purchase_claim` 20.0.1.1.0, `standard_group_demo` 20.0.2.66.0) | Damage / short claim. **Confirmed by client (4 Dec): claim when the discrepancy is above the tolerance rate.** (prompt: `docs/standardmh/04_Prompt_NEW-05_Damage_Short_Claim.md`) | From QC fail or weighbridge variance: compare with tolerance, raise and track the claim to the supplier. |
| NEW-06 | Supplier portal document upload | Included in NEW-01 (supplier uploads CI, B/L, PL, CoO on the import LC section of its PO). |
| NEW-07 | C&F agent portal | Portal user type "C&F Agent": sees its assigned shipments, uploads port and customs documents, updates status. |
| NEW-08 | Landed cost auto-link | On a C&F/transport bill, selecting the PO or shipment pre-fills the landed cost with the right transfer. |
| NEW-09 ✅ done 2026-12-08 (`standardmh_bond_license` 20.0.1.4.0, `standard_group_demo` 20.0.2.62.0) | Bond licence deduction check (prompt: `docs/standardmh/03_Prompt_NEW-09_Bond_Deduction_Check.md`) | Confirm that the balance reduces when goods reach WH/Stock (for example 580,000 kg → 560,000 kg for BL/CTG/2026/0457). Build it if missing. |
