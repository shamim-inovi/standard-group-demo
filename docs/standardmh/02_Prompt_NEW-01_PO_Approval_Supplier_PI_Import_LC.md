# Task: PO approval, supplier PI and import LC (StandardMH prototype)

## Context

This is an Odoo 20 prototype for StandardMH Group, a Bangladesh deemed exporter that imports raw materials (kraft paper reels) under LC. The database already has custom modules for:

- procurement: requisition → supplier portal quotation → scoring → CS with configurable approval steps → accept → PO;
- import operations: shipment on board → port discharge → customs → release → gate entry → QC → stock;
- export LC on the sales side: PI, Master PI, LC/UD/UP, document status, acceptance.

This task adds the supplier ↔ buyer back-and-forth after the PO, up to payment.

## Before you code

Repo: `deemed-export-business` (branch `20.0`, Odoo Apps Store modules). Relevant modules:

- `deemed_vendor_portal` (LGPL-3): supplier registration, portal, requisition (`supplies.rfp`), quotations, CS and CS approval steps (`supplies_cs.py`), purchase order extensions.
- `deemed_proforma_lc` (OPL-1): sales-side PI, Master PI, export LC, acceptance and maturity, Mushok 6.3.
- `deemed_export_business` (OPL-1): the package, import route, GRN, operation types.
- `deemed_bond_license` (OPL-1): bond licence and deduction.
- `deemed_order_documents` (OPL-1): Documents folder per order.

Steps:

1. Read these modules. Find:
   - the CS approval-step model and its Settings menu;
   - the supplier portal controllers and templates ("Open Requisitions", "My Quotations", "Our Orders");
   - the export-LC acceptance/maturity logic;
   - where the PO fields `LC Type` and `LC Tenor (days)` are defined.
2. Write a short plan and wait for my OK. The plan must cover:
   - which module gets each feature (respect licences: portal and approval code that extends `deemed_vendor_portal` stays LGPL-compatible; import LC can go to `deemed_proforma_lc` or a new OPL-1 module);
   - the models and files you will add or change;
   - what you will reuse.
3. Reuse existing patterns, in particular the CS approval-step design, for the PO and LC approvals. Do not modify Odoo core. Bump module versions and update each module's README where behaviour changes.

## Feature 1: PO approval (optional, from Settings)

- Settings → Procurement: a checkbox **"PO approval"** (company level). Default off.
- Configuration menu **"PO Approval Steps"**: sequence (drag), step name, approver (user). Same design as "CS Approval Steps".
- **Setting off:** current behaviour; nothing changes.
- **Setting on:**
  - A PO cannot be confirmed or sent to the supplier until every step is approved, in order.
  - This applies to POs created by accepting a quotation from the requisition too. Hook into that accept action, not only into `button_confirm`.
  - "Send for Approval" creates the approval lines from the configured steps and an activity for the first approver. Each approval moves on to the next approver.
  - **Approve** and **Reject** buttons are visible only to the current step's approver. Reject asks for a comment and returns the PO to draft/RFQ.
  - An **Approvals** tab on the PO shows: step, approver, state, date, comment. Every action is logged in the chatter.
  - When the last step approves, the PO is confirmed. The existing PO email / portal access then works as it does today.
- If the setting is on but no steps are configured, the PO confirms as today, with a warning in the chatter.

## Feature 2: Supplier PI (portal upload, review, amendment)

New model, e.g. `purchase.supplier.pi`:

- **Fields:** PO (required), vendor (related), version (1, 2, 3…), PI number, PI date, amount, currency, attachments (one or more files), supplier note, buyer comment.
- **States:** `submitted`, `accepted`, `amendment_requested`, `superseded`.

Behaviour:

- **Portal:** on the supplier's PO page (under "Our Orders"), add a "Proforma Invoice" section.
  - Upload form: PI no., date, amount, currency (default from the PO), files, note.
  - History of all versions, with state and the buyer's comment.
  - When the latest PI is `amendment_requested`, show the buyer's comment clearly and allow a new upload.
- **A new upload** creates the next version and marks the previous one `superseded`. Only the latest version is active.
- **On the PO:** a smart button "Supplier PI" shows the count and opens the latest version. On the PI form:
  - **Accept**: state becomes `accepted`, the supplier is notified by email, and the PO shows "PI accepted".
  - **Request Amendment**: a comment is mandatory. State becomes `amendment_requested` and the supplier gets an email with the comment and the portal link.
- **Emails:**
  - to procurement users (the PO's buyer plus the Procurement Manager group) on each upload;
  - to the supplier on accept and on amendment request.
- The supplier can upload a PI only when the PO is confirmed (approved, if approval is on).

## Feature 3: Import LC (separate model, one per PO)

New model, e.g. `purchase.import.lc`, with sequence `ILC/YYYY/####`. Do not use the bare "LC/" prefix, because the landed cost uses it.

### Fields

- PO (required), vendor (related), accepted supplier PI.
- Issuing bank (`res.bank` or bank journal; follow what the sales-side LC uses).
- LC type (sight / usance) and tenor days: default from the PO, editable.
- Amount and currency: default from the PO total.
- Expiry date, latest shipment date.
- LC number (from the bank), issue date, bank submission date.
- Documents received from bank date, discrepancy note.
- Acceptance date; maturity date (computed and stored: usance = acceptance + tenor, sight = acceptance; editable).
- Payment date.
- Notes.

### Constraint

At most one LC per PO, ignoring cancelled LCs. Enforce it with a SQL or Python constraint.

### States, in order

1. `draft`
2. `to_approve`
3. `approved`
4. `submitted` (to bank)
5. `opened`
6. `docs_received`
7. `accepted`
8. `paid`
9. `cancelled` (separate end state)

Show them in the statusbar and allow a kanban view grouped by state.

### Approval

- Configuration menu **"LC Approval Steps"**: sequence, step name, approver. Same design as CS/PO steps.
- "Send for Approval" from `draft` creates the approval lines and the activity for the first approver.
- Approve/Reject work as for the PO. Reject asks for a comment and returns the LC to `draft`.
- If no steps are configured, a user in the Procurement Manager group can approve directly.

### Flow buttons

| Button | Allowed from | Action |
|---|---|---|
| Create Import LC (on the PO) | PO has an **accepted** supplier PI and no LC yet | Creates the LC in `draft`, pre-filled. |
| Submit to Bank | `approved` | Requires bank and submission date. State → `submitted`. |
| Mark Opened | `submitted` | Requires LC number and issue date; LC copy upload recommended. State → `opened`. **Sends the supplier an email** with LC no., issue date, expiry, tenor, amount, the LC copy attached, and the portal link. |
| Documents Received | `opened` | Asks for the received date and an optional discrepancy note. State → `docs_received`. |
| Accept | `docs_received` | Asks for the acceptance date. Maturity is computed. State → `accepted`. Set `invoice_date_due` = maturity on the PO's posted or draft vendor bills; for bills created later from this PO, default the due date to the maturity. Schedule a reminder activity N days before maturity (N in Settings, default 7) for the Procurement Manager group. |
| Mark Paid | `accepted` | Manual. Also set it automatically when all vendor bills of the PO are fully paid. State → `paid`, payment date stored. |
| Cancel | any state except `paid` | Comment required. |

### Documents (all optional for now)

Add a child model, e.g. `purchase.import.lc.document`, with:

- document type: a configurable model, seeded with LC application, Supplier PI, LC copy, Insurance cover note, Commercial invoice, Bill of lading, Packing list, Certificate of origin, Bank document set, Acceptance letter, Other;
- file;
- uploaded by (internal user or portal partner);
- upload date;
- note.

Show it as a **Documents** tab on the LC form. Any internal user with LC access can upload at any stage. Do not make any type mandatory; mandatory rules come later from the client.

### Supplier portal

On the supplier's PO page, show an "Import LC" section once the LC is `opened` or later:

- LC no., issue date, expiry, type/tenor, amount, and current state;
- LC copy download;
- an **upload form for shipping documents**: commercial invoice, B/L, packing list, certificate of origin, other. The supplier picks the document type and attaches the file. All are optional.

Each supplier upload:

- creates an LC document line (uploaded by the supplier);
- emails the PO buyer and the Procurement Manager group;
- if the PO's import "Shipment on Board" transfer has an open upload activity for the same document type, attaches the file there and marks that activity done. Match by document type name; skip silently if there is no match.

## Menus, views, security

- **Procurement → Import LCs:** list, kanban (by state), form and search.
  - Filters: my LCs, to approve, opened, maturity this week, maturity this month.
  - Group by: vendor, bank, state.
- **PO form:** smart buttons "Supplier PI" and "Import LC". Show the PO approval tab only when the setting is on.
- **Settings:** PO approval checkbox, links to "PO Approval Steps" and "LC Approval Steps", and the maturity reminder days.
- **Security:**
  - Procurement Officer: create and edit LC drafts, read the rest.
  - Procurement Manager: everything.
  - Portal record rules: a supplier sees only the PIs, LCs and documents of its own POs (commercial partner). Portal users can only create PI records and LC document lines through the controllers; no direct model access beyond what the portal needs.
- **Email templates:**
  - PO approval request;
  - PO rejected;
  - PI uploaded (to buyer);
  - PI accepted (to supplier);
  - PI amendment requested (to supplier);
  - LC approval request;
  - LC opened (to supplier, with LC copy);
  - supplier document uploaded (to buyer);
  - maturity reminder.

  Use the company name from `company_id`. Do not hardcode "Standard Group".

## Tests

Add tests where the module has a test suite, at least:

1. PO approval off: a PO confirms as before.
2. PO approval on: a PO cannot be confirmed until all steps approve, in order. Reject returns it to draft.
3. Supplier PI: v1 upload, amendment request, v2 upload. v1 is superseded and v2 can be accepted.
4. Import LC: a second LC for the same PO raises an error; the LC cannot be created without an accepted PI.
5. LC flow: draft → approved → submitted → opened (supplier email queued) → docs_received → accepted. Maturity = acceptance + tenor; the vendor bill due date is updated.
6. Bill fully paid → LC becomes `paid`.
7. Portal access: supplier A cannot see supplier B's PI or LC.

## Out of scope (do not build)

- Tracking bank amendments after the LC is opened.
- Linking the import LC to the export LC (back-to-back).
- Reading LC/CI data from PDF (OCR/AI).
- Mandatory-document rules.

## Demo check after build

Use REQ0004 / P00017 (Hebei Yongxin, 20 t kraft liner, usance 30 days). Walk through:

PO approval on → approve → supplier uploads PI → amendment → PI v2 → accept → create LC → approve → submit → opened (supplier sees LC in portal) → supplier uploads CI and B/L → documents received → accept → check maturity and bill due date → pay bill → LC paid.

Report anything that blocked the walk-through.
