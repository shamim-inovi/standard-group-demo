# HANDOFF NEW-01: PO approval, supplier PI and import LC

Date: 2026-12-04. Module: `standardmh_import_lc` 20.0.1.0.0 (new). `standard_group_demo`
20.0.2.60.0 depends on it and loads the demo approval steps. Details are in
`standardmh_import_lc/README.md`.

## What was built

- **PO approval**, optional, off by default:
  - Settings › Procurement has a "PO approval" checkbox, links to the PO and LC Approval Steps,
    and the maturity reminder days (default 7).
  - Procurement › Configuration has PO Approval Steps and LC Approval Steps. They reuse the CS
    approval design: one `procurement.approval.step` model with a scope, a drag handle, and an
    approver.
  - `button_confirm` starts the approval, so the requisition's **Accept** is covered too. The PO
    waits in Odoo's `to approve` state.
  - Each step gets an activity and an email. Approve and Reject show only for the current
    approver, and Reject needs a comment and returns the PO to RFQ.
  - The Approvals tab shows only when the setting is on, and every action is logged in the
    chatter.
  - The last approval confirms the PO through `button_approve`, so pickings and the PO email work
    as before.
  - Odoo's own "Approve Order" and "Send" are refused while the approval runs.
  - If the setting is on but no steps exist, the PO confirms with a warning in the chatter.
- **Supplier PI** (`purchase.supplier.pi`):
  - Portal: a "Proforma Invoice" section on the supplier's PO page under Our Orders, with an
    upload form, the version history, and the amendment comment shown prominently.
  - States: submitted, accepted, amendment_requested, superseded.
  - Backend: a "Supplier PI" smart button on the PO, Accept, and Request Amendment (comment
    required).
  - Emails: procurement on each upload; the supplier on accept and on amendment request.
- **Import LC** (`purchase.import.lc`, ILC/YYYY/####):
  - One LC per PO, cancelled ones aside, enforced by a Python check and a partial unique index.
    It is created from an accepted PI and prefilled from the PO.
  - States: draft through paid, plus cancelled, with statusbar, kanban by state, list, and search
    (filters: my LCs, to approve, opened, maturity this week and month; group by vendor, bank,
    state).
  - Approval uses the LC steps. With no steps, a Procurement Manager approves directly.
  - Flow: Submit to Bank (bank and date), Mark Opened (LC number, date, LC copy; the supplier gets
    an email with the copy attached), Documents Received (date and discrepancy note), Accept
    (maturity = acceptance + tenor for usance; due date set on draft and posted bills; bills
    created later default to it; a reminder activity for managers N days before), Mark Paid (also
    automatic when all bills are paid), and Cancel with a comment.
  - Documents tab with configurable document types, none mandatory.
  - Portal "Import LC" section from `opened` on: details, LC copy download, and an upload form for
    shipping documents.
  - Each supplier upload creates a document line, emails the buyer and the managers, and
    completes the Shipment on Board "Upload: …" activity with the same name, attaching the file.
    The internal LC copy also completes "Upload: LC Copy".
- **Security:**
  - Officer: create and edit LC drafts, read the rest, review PIs.
  - Manager: everything.
  - Portal: read-only rules for its own commercial partner. Uploads go only through the
    controllers.
- **Email templates (9):** PO approval request, PO rejected, PI uploaded, PI accepted, PI
  amendment, LC approval request, LC opened, supplier document uploaded, maturity reminder. The
  company name comes from the record's `company_id`.

## Tests (all pass)

`standardmh_import_lc` has 12 tests in `tests/test_import_lc.py` and `tests/test_portal.py`
(an HttpCase):
- PO approval off;
- PO approval on, in order, with reject;
- no steps configured;
- the requisition's Accept waits for the approval;
- PI v1, amendment, v2, accept;
- a second LC refused, and no LC without an accepted PI;
- the flow to accepted, with the supplier email, the maturity and the bill due date;
- a posted bill's due date, and the bill paid making the LC paid;
- a manager approving with no steps;
- an LC reject returning it to draft;
- portal isolation between supplier A and B;
- the portal pages and uploads over HTTP.

These were run on a fresh database together with the existing suites: **0 failed, 0 errors**
(VendorBid 36, standardmh_bond_license 24, standardmh_import_lc 20, counting subtests).

## Walk-through (done on a copy with `standard_group_demo` installed)

REQ0004 and P00017 are not in the local database; they exist only on Odoo.sh. The same scenario
was rebuilt on a fresh database: Hebei Yongxin (China), a portal user, 20 t kraft liner at
610 USD/t, usance 30 days. It used the real demo users: Tanvir (officer), Farhana and Shahidul
(managers).

It ran end to end:
1. Accept on the requisition left the PO in To Approve. Shahidul approving first was refused;
   Farhana, then Shahidul, confirmed it.
2. The Shipment on Board was created with its Upload activities.
3. PI v1, amendment (email sent), v2, accepted.
4. ILC/2026/0001 created, approved by both steps, submitted to DBBL.
5. Opened: the supplier email carried the LC copy, and the supplier saw the LC on the portal.
6. The supplier uploaded the CI and the B/L. The CI, B/L and LC Copy activities were marked done
   with the files attached.
7. Documents received, then accepted: maturity = acceptance + 30 days, the bill due date set to
   the maturity, and reminders for Farhana and Shahidul.
8. The bill was paid and the LC became paid.

Screens were checked in headless Chrome: PO waiting for approval, confirmed PO, PI form, LC form,
LC kanban, Settings › Procurement, and the portal PI, amendment and LC sections.

## Problems found and fixed during the work

- Odoo 20 can pay a bill with no journal entry (the payment is linked by `matched_payment_ids`
  after posting, with no reconcile), so the LC was not marked paid. It now hooks that link as
  well as `reconcile()`.
- The LC copy email attachment was named "file". It now uses the real file name.
- Settings › Procurement crashed for an admin who is not a Procurement Manager, because of a
  `groups` restriction on the settings `<app>`. The restriction is removed; Settings is admin-only
  anyway.

## Blockers and notes

- **Bill in the walk-through:** the kraft reels bill on received quantities, and the 7-step
  import route was not received in the script. The walk-through switched the product to "bill on
  ordered quantity" in the throwaway copy only. In a real demo, receive first or bill on order.
- **Local `standard_group-20` was behind the code:** `standard_group_demo` 20.0.2.57.0, and
  columns from later `bd_proforma_invoice` versions were missing. Updating only the new module
  failed, so all repo modules were updated with
  `-i standardmh_import_lc -u VendorBid,bd_proforma_invoice,carton_estimation,order_document_folder,sale_price_margin,standardmh_bond_license,standard_group_demo`.
  It is now installed and up to date. Odoo.sh updates on deploy because of the version bumps.
- **CS PDF in `odoo shell`:** rendering hangs, because wkhtmltopdf needs the HTTP server. This is
  an environment issue, not a code one; the walk-through skipped the PDF render.
- **Permissions:** the bank steps (Submit, Opened, Documents Received, Accept, Paid, Cancel) are
  Procurement Manager buttons, following "Officer: create/edit drafts, read the rest". Officers
  create the LC and send it for approval.
- **Sending an RFQ by email in draft** is still allowed. Only sending is blocked while the
  approval runs. A confirmed PO can only exist after approval, so the PO itself cannot go out
  early.
- **Not built (out of scope):** bank amendments after opening, back-to-back link to the export
  LC, OCR, and mandatory-document rules.

## How to test on Odoo.sh after the deploy

1. Settings › Procurement: tick **PO approval** and save. The demo steps are Farhana, then
   Shahidul.
2. REQ0004: Accept the quotation (P00017) as Shahidul. If P00017 was already confirmed before this
   change, use a new requisition, or reset P00017 to RFQ and Send for Approval.
3. Approve as Farhana, then as Shahidul. The PO is confirmed.
4. Portal as the Hebei Yongxin user: My Account › Our Orders › P00017 › upload the PI.
5. Backend PO › Supplier PI › Request Amendment (comment). On the portal, upload v2. In the
   backend, Accept.
6. PO › **Create Import LC** › Send for Approval › approve as Farhana, then Shahidul › Submit to
   Bank › Mark Opened (with the LC copy).
7. Portal: the Import LC section shows; upload the CI and the B/L. The Shipment on Board
   activities for those documents are done.
8. LC › Documents Received › Accept. Check the maturity and the bill's due date. Pay the bill:
   the LC becomes Paid.

Local tests:
```
venv/odoo-20/bin/python server/odoo-20/odoo-bin -c conf/standard_group.conf -d vb_test \
  --db-filter='^vb_test$' -i standardmh_import_lc --test-tags /standardmh_import_lc \
  --stop-after-init --http-port 8099
```
