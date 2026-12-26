# Import LC (`standardmh_import_lc`)

The supplier ↔ buyer steps after the purchase order of the Procurement app (`VendorBid`), up to
payment. Depends on `VendorBid`, `purchase_stock`, `account` and `portal`; `standard_group_demo`
depends on it.

## PO approval (optional)

- **Settings › Procurement › PO approval** (`res.company.po_approval_enabled`, off by default).
- **Procurement › Configuration › PO Approval Steps**: sequence (drag), step, approver. This uses
  the same design as the CS Approval Steps (`procurement.approval.step`, scope `po`).
- With the setting on, `button_confirm` starts the approval instead of confirming. This is also
  what VendorBid's Accept on the requisition calls. The PO goes to Odoo's `to approve` state
  (`po_approval_state = to_approve`), and the first approver gets an activity and an email.
- Approve and Reject are shown only to the current step's approver. Reject asks for a comment and
  returns the PO to RFQ. The last approval confirms the PO through `button_approve`, so pickings
  and the PO email work as before.
- While the approval runs, Odoo's Approve Order and Send by email are refused.
- If the setting is on but no step is configured, the PO confirms as before and a warning is
  logged in the chatter.

## Supplier PI (`purchase.supplier.pi`)

- **Upload:** on the supplier's PO page (Our Orders, `/my/purchase/<id>`, section "Proforma
  Invoice"), for a confirmed PO. Each upload is a new version, and the earlier one becomes
  `superseded`. The PO's buyer and the Procurement Managers get an email.
- **Review:** from the PO's "Supplier PI" smart button, which opens the latest version.
  - Accept: the supplier gets an email.
  - Request Amendment: a comment is required. The supplier gets an email with the comment and
    the portal link, and the portal shows the comment with a new upload form.
- **After acceptance:** no new version can be uploaded once the PI is accepted, or once the import
  LC exists.

## Import LC (`purchase.import.lc`, `ILC/YYYY/####`)

- **One LC per PO**, cancelled ones aside. This is enforced by a Python check and a partial unique
  index. An LC is created only from an accepted PI (**Create Import LC** on the PO), prefilled
  with the PO's LC type, tenor, amount and currency.
- **States:** draft → to approve → approved → submitted → opened → docs received → accepted →
  paid, with cancelled as a separate end state.
- **Approval:** LC Approval Steps, scope `lc`. With no step, a Procurement Manager approves.
- **Flow buttons:** officers create and edit drafts; the bank steps are for Procurement Managers.
  - Submit to Bank: requires the bank and the submission date.
  - Mark Opened: requires the LC number and issue date; the LC copy is recommended. The supplier
    gets an email with the LC copy attached.
  - Documents Received: the received date and an optional discrepancy note.
  - Accept: computes the maturity (acceptance, plus the tenor for usance), sets the due date of
    the PO's vendor bills (draft and posted), and schedules a reminder N days before maturity
    (setting, default 7).
  - Mark Paid: manual, and also automatic once every vendor bill is paid.
- **Issuing bank:** a `res.partner.bank` of the company. Odoo 20 has no `res.bank`, and the
  sales-side LC also uses `res.partner.bank`.
- **Bills:**
  - Created after acceptance: due at maturity (`_prepare_invoice`).
  - Paid: detected by three hooks: `account.move.line.reconcile`, `account.payment.action_post`,
    and the bill's `matched_payment_ids`. The last one covers Odoo 20 payments without a journal
    entry.
- **Documents tab:** `purchase.import.lc.document`, with configurable types
  (`purchase.import.lc.document.type`) and none mandatory.
  - Supplier uploads: from the portal "Import LC" section, once the LC is opened, for the types
    marked "Supplier Uploads". The buyer and the managers get an email.
  - Matching: a supplier upload, or the LC copy, completes the PO's Shipment on Board "Upload
    Document" activity whose summary matches the type. Matching uses the type's "Matches" words,
    else its name. The file is attached to that activity, and nothing happens without a match.
  - Linked without an upload (column "Linked From"): the PO's latest vendor quotation PDF (the
    quotation the PO was accepted from, `vb_quotation_pdf_ids`; without one, the PO printed once by
    Odoo, `purchase.order.lc_quotation_print_id`), the files of the accepted supplier
    PI, and the company's papers. Made when the LC is created, refreshed at Submit to Bank and
    whenever a company paper changes. Once submitted, what went to the bank stays: a missing paper
    is added, none is replaced or removed. The supplier's portal never shows them.
- **Company Papers** (`res.company.lc.document`): the company form's smart button lists one line
  per type marked "Company Paper" (IRC, ERC, BIN Certificate, TIN Certificate, Bond License, in
  that order) to upload each PDF once. The numbers themselves stay where they are (the company's
  Export / LC tab, `bd_proforma_invoice`).

## Security

- **Officer:** reads everything, creates and edits LC drafts, reviews PIs.
- **Manager:** everything.
- **Portal:** read-only rules on the PIs, LCs (opened or later) and LC documents of the user's
  commercial partner. Uploads go only through the controllers, which run in sudo after checking
  the PO is the supplier's.

## Tests

```
venv/odoo-20/bin/python server/odoo-20/odoo-bin -c conf/standard_group.conf -d vb_test \
  --db-filter='^vb_test$' -i standardmh_import_lc --test-tags /standardmh_import_lc \
  --stop-after-init --http-port 8099
```

The tests cover:
- PO approval: off, on, rejection, and the requisition's Accept.
- PI: versions and amendment.
- LC: one per PO, an accepted PI required, the full flow with the supplier email, the maturity
  and the bill due date, paid from the bill, and approval with no steps.
- Portal: isolation between suppliers, and the HTTP pages and uploads.

## 20.0.1.0.1

- Mark Opened with an LC copy no longer fails ("Incorrect padding"): the wizard's file is read as
  Odoo 20's `BinaryValue` (the bytes), not base64. The test opens the LC through the wizard.

## 20.0.1.0.2

- The LC's Vendor Bills button shows the count; with no bill yet it says to create the bill from
  the purchase order (Odoo's `action_view_invoice` crashed without a bill: `KeyError: 'context'`).

## 20.0.1.0.7

- PO approval off (Settings > Procurement > PO approval) while PO Approval Steps are configured:
  a confirmed order says so in its chatter (*confirmed without the PO Approval Steps*). With the
  setting on, every confirmation, the requisition's Accept included, goes to the steps
  (`test_04_requisition_accept_waits_for_approval`, `test_04b_approval_off_said`).

## 20.0.1.1.0

- **Where the LC stands**: a badge at the top right of the LC form, opposite its number: the stage
  and its step (*Waiting for approval: Farhana Rahman (Checked by, step 1 of 2)*, *Submitted to
  DBBL: waiting for the bank to open it*, *Opened: 2 shipping document(s) from the supplier*,
  *Documents received with discrepancies: to review*, *Accepted: bill due on ... (usance)*,
  *Paid*), and under it the part paid (a bar) with the amounts paid and remaining. The statusbar
  stays. Paid = the LC's payments and the payments of the PO's vendor bills, posted.
- **LC margin**: LC Margin (%) on the LC (default Settings > Procurement > LC margin, 10 %), the
  margin amount from the LC value. When the bank opens the LC, the margin is recorded as a posted
  outbound payment (on the supplier since 20.0.1.7.0) in the LC's Payment Journal (the
  issuing bank account's journal, else the first bank journal), memo *ILC/... margin 10 %*.
- **LC payments**, linked to the LC and to its purchase order as soon as they are made
  (`account.payment.import_lc_id`, `purchase_order_id`, `lc_payment_kind` margin / payment):
  LC Payments smart button on the LC, LC Paid (%) smart button on the PO and on its LC & Import tab.
- **Acceptance**: an LC at sight records the payment of what remains after the margin (to the
  supplier, through the bank) and is paid in full. A usance LC makes the vendor bill (draft) when
  the PO has none, due at the maturity (acceptance + tenor); **Mark Paid** then records what
  remains as the LC's payment. Paying the vendor bills still marks the LC paid, as before.
- **Imported items billed on the ordered quantities**: creating the LC switches the order's
  products still billed on received quantities to ordered quantities (noted on the LC), so the
  bill can come with the LC documents, before the goods.
- Tests: `test_12_badge_waits_for_whom`, `test_13_sight_margin_then_paid_at_acceptance`,
  `test_14_usance_bill_at_acceptance_paid_at_maturity`, `test_15_no_margin`.

## 20.0.1.2.1

- Form: the Maturity Date shows only on a usance LC (an LC at sight is paid at the acceptance; the
  field is still computed there, for the bills' due date and the reminder).
- Form: LC Number and Issue Date are read-only until the LC is Opened (the Opened step sets them),
  then correctable.
- Test: `test_16_form_maturity_and_bank_fields`.

## 20.0.1.3.0

- **Where the order stands**: a badge at the top right of the purchase order, opposite its number:
  *Waiting for PO approval: (approver)*, *Waiting for the supplier's Proforma Invoice*, *Supplier PI
  ... (v2): waiting for your review*, *PI amendment requested*, *PI ... accepted: create the import
  LC*, then *LC ILC/...: (the LC's own badge)* through its stages to Paid. Test:
  `test_16_po_status_badge`.

## 20.0.1.3.1

- The LC form shows the Order and Terms only until the LC is submitted to the bank: the Bank
  section (submission date, LC number, issue date, documents received) and the Payment section
  appear from Submitted to Bank on (a cancelled LC keeps its cancellation reason in view).

## 20.0.1.4.0

- **Submit to Bank** previews what goes to the bank before it goes: the bank's LC email (bank
  account field *LC Desk Email*, proposed from the account, kept there once used), the email's
  subject and text as they will go, the attachments (the LC's documents: the PO's quotation and PI,
  the company papers, any uploaded; one can be left out) and a *Preview the LC Application*
  button (the PDF, report *LC Application*). *Submit and Email the Bank* then emails the
  application and the attachments and keeps the application on the LC's Documents; without an
  email, *Submit without Email*.
- The submission date is the day of the click (no date asked).
- Tests: `test_17_submit_to_bank_preview_and_email`, `test_18_submit_without_bank_email`.

## 20.0.1.4.1

- LC form: Latest Shipment Date with a tooltip (the supplier ships by this date); a new Actual
  Shipment Date under it, filled when the supplier uploads the Bill of Lading on the portal (or,
  with standard_group_demo 20.0.2.78.0, when the Shipment on Board transfer is validated), and
  editable. Order and Terms balanced: the shipment dates under Order. Test:
  `test_19_actual_shipment_from_bill_of_lading`.

## 20.0.1.5.0

- Bank Submission Date: set by Submit to Bank, read-only; a Procurement Manager corrects it
  (tracked in the chatter), refused on the server for the others.
- Expiry Date proposed 21 days after the Latest Shipment Date (the presentation period), on the
  form and at creation; still editable.
- Actual Shipment Date: entered or corrected by the procurement team (officers and managers),
  read-only for the others.
- The bank's LC copy (uploaded with Mark Opened, *LC Copy (from the bank)*, or later in Documents)
  shown in the Bank section.
- Tests: `test_20_bank_submission_date_managers_only`, `test_21_expiry_from_latest_shipment`,
  `test_22_actual_shipment_by_the_team`.

## 20.0.1.6.0

- **No LC payment without the PO's vendor bill.** When the LC is paid (Accept of an LC at sight, Mark
  Paid of a usance LC), the PO's bill is made when missing, posted (bill date = the payment's), and the
  LC's payments, the margin included, are matched with it: the bill shows In Payment / Paid with its
  payments, each payment shows its bill. When no bill can be made, the payment is refused with the reason.
- The margin is paid at the opening, before any bill: it is matched with the bill at the LC's payment.
- **Match with Vendor Bill** on a paid LC whose payments are on no bill (paid before this version).
- Tests: `test_13`, `test_14`, `test_23_payments_with_entries_reconciled_with_bill`,
  `test_24_no_payment_without_bill`, `test_25_match_an_lc_paid_without_bill`.

## 20.0.1.7.0

- **The margin payment is on the supplier**, like the payment of the rest of the LC (it had no partner).
  The update sets the supplier on the margins paid before, their journal items included; one in a closed
  accounting period is left as it is (a warning in the log).
- Tests: `test_13`, `test_26_old_margin_gets_its_supplier`.

## 20.0.1.9.0

- No vendor quotation PDF (demo quotations, a vendor who uploaded none): the PO printed by Odoo
  (report *Purchase Order*, the accepted lines, prices and terms), made once and kept on the PO
  (`lc_quotation_print_id`), is the LC's Vendor Quotation. The migration adds it to the existing
  LCs (a submitted one keeps what it went with, the missing quotation added).
- The bank gets the documents in a fixed order (`purchase.import.lc.document.bank_position`): the
  LC application, the vendor quotation, the supplier PI, the company papers (IRC, ERC, BIN, TIN,
  Bond License), then any other document by its type's sequence. Same order in the Submit to Bank
  preview. Test: `TestLcBankOrder`.
