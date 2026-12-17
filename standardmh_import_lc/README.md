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
