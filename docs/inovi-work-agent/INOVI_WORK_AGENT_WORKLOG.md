# Inovi Work Agent: work log and manual

The work done by the Inovi official work agent (the work clone, `standard-group-demo-work`), one
section per day, newest first. Each section says what changed, then shows how to use it step by
step, with screenshots.

Screenshots are taken on a throw-away database: the StandardMH demo (`standard_group_demo`) plus
the sample records of the walk-through (so the company shows as "My Company" and the logo as
Odoo's sample). They are in `img/<date>/`.

---

## 2026-12-24 (7): Mark as Shipped, lot numbers at the Gate Entry (standard_group_demo 20.0.2.86.0)

1. The supplier opens its PO on the portal: section **Shipment**, the date and a note, **Mark as
   Shipped**. For a PO against an LC the form appears once the LC is opened.

![Mark as Shipped](img/2026-12-24/04_mark_as_shipped.png)

2. The *Import: Shipment on Board* is validated in full, the LC's Actual Shipment Date is set, the
   buyer gets a note. The Delivery card says **Shipped**.

![Shipped](img/2026-12-24/05_shipped.png)

3. The goods go through port, customs and road without lot numbers. At the **Gate Entry**, Validate
   asks how many lots (reels): the number counted on the trucks is proposed.

![Lots at the Gate Entry](img/2026-12-24/06_lots_at_gate.png)

- Before the quality control, not at the Storage: the checks, the rejected reels and the claims are
  per reel.
- Standard Odoo: only the operation types' *Create New / Use Existing Lots* settings changed.
- Paper reels are valued by quantity (FIFO), no longer by lot.
- A shipment already on its way with lot numbers keeps them and is not asked again.
- A part shipment: the supplier writes in the messages, the team validates the Shipment on Board.

---

## 2026-12-24 (6): the customs clearance dialog (standard_group_demo 20.0.2.85.0)

Replaces sections (3) and (4): unloading the ship is the shipping line's and the port's work, the
clearance is what needs the agent and the documents.

| Step | Needs |
|---|---|
| Port Discharge | Nothing: a yellow warning lists what the customs step will need |
| Customs Assessment | The PO's C&F Agent; bought against an LC, the import LC **Accepted** (or Paid); the **Bill of Entry** and the **Customs Assessment Notice** uploaded |

1. On the Customs Assessment press **Validate**. If something is missing, a dialog asks only for that.

![The dialog](img/2026-12-24/02_customs_dialog.png)

2. Choose the C&F agent, give the LC's dates (documents received, accepted), upload the files.
3. **Confirm and Validate** does it all: the agent on the PO, the LC accepted, the files on the
   transfer with their activities done. **Save Without Validating** keeps the agent and the files only.

![Validated](img/2026-12-24/03_customs_done.png)

- Everything can still be done from the PO, the LC and the activities instead.
- The LC is accepted by a **Procurement Manager** only (at sight it posts the bill and records the
  payment). Others can give the agent and the files, and save.
- An LC not opened by the bank yet, or not created, is settled first: the dialog says so.
- An activity marked Done without a file does not count.
- **Which documents are mandatory**: Inventory > Configuration > Operation Types > Import: Customs
  Assessment > Documents to Upload, untick *Optional*. The Duty and Tax Payment Challan is optional
  (goods under the bond license pay no duty).

Tests: the standard_group_demo tests pass on throw-away copies of the work database, and the
dialog was driven in a browser up to the validation. The work database was upgraded.

---

## 2026-12-24 (5): the approver lists stay as you set them (standard_group_demo 20.0.2.83.0)

**Cause.** A step deleted from an approver list was made again by the next build: Odoo creates a
missing demo record at each module update. (A changed approver was kept.)

**Now.** Steps deleted, added or changed stay so. The default two steps are only made on a new
database. Where to edit them:

- **PO, import LC**: Settings > Procurement > PO Approval Steps / LC Approval Steps (also in
  Procurement > Configuration).
- **CS**: Procurement > Configuration > CS Approval Steps.

Add with *New*; remove by selecting the line > Actions > Delete; drag to reorder. A CS, PO or LC
already waiting for approval keeps the approvers it was sent to.

Tests: steps deleted, changed and added on a throw-away copy, then a real module update: the same
list after it. A new automatic test checks it.

---

## 2026-12-24 (4): no Port Discharge before the LC's documents are received (standard_group_demo 20.0.2.83.0)

For a purchase order bought against an LC, the **Import: Port Discharge** transfer also waits for
the import LC's **Documents Received** step. The message names the LC and its order.

1. Open the purchase order > **Import LC**, press **Documents Received** (Procurement Manager), give
   the date.
2. Go back to the Port Discharge and press **Validate**.

- An order with an LC type but no import LC yet is refused too.
- An order without an LC (e.g. TT) needs the C&F Agent only.
- The Upload Document activities of the transfer stay optional.

Tests: all 36 standard_group_demo tests pass on throw-away copies of the work database, with a new
one for this rule. The work database was upgraded.

---

## 2026-12-24 (3): no Port Discharge without a C&F agent (standard_group_demo 20.0.2.82.0)

The **Import: Port Discharge** transfer cannot be validated while its purchase order has no C&F
Agent. The message names the order and where to set it.

1. Open the purchase order > **LC & Import** tab > **C&F Agent**, choose the agent, save.
2. Go back to the Port Discharge (it now shows the agent) and press **Validate**.

It holds for every way to validate (the button, several transfers at once, a backorder). The other
steps are unchanged.

Tests: the standard_group_demo tests pass on throw-away copies of the work database, with a new
one for this rule. The work database was upgraded.

---

## 2026-12-24 (2): all the shipping documents in one file (standardmh_import_lc 20.0.1.8.0)

**The supplier's order page > Import LC > Shipping Documents > Document** has a new choice,
**Shipping Documents (all in one file)**, for a supplier who sends one PDF with the commercial
invoice, B/L, packing list and certificate of origin. The separate documents are still there.

1. Choose *Shipping Documents (all in one file)*, attach the PDF, press **Upload**.
2. On the Shipment on Board transfer, the Upload Document activities of these four documents are
   done, with the file. The LC Copy and the insurance stay open.
3. The LC's Actual Shipment Date is set to today when empty, as with a B/L.

The list is in Procurement > Configuration > LC Document Types (*Supplier Uploads* = on the portal).

Tests: standardmh_import_lc and the portal status tests pass on a throw-away copy of the work
database. The work database was upgraded.

---

## 2026-12-24: colour tags for the statuses of the supplier's PO page (standard_group_demo 20.0.2.81.0)

**My Account > Our Orders > an order**: the status in each card (order, Proforma Invoice, import
LC, delivery, payment, claims) is a colour tag, no longer plain black text. The card's icon and
left edge have the same colour.

| Colour | Meaning | Statuses |
|---|---|---|
| Green | Done, nothing wrong | Confirmed, Accepted, Received, Paid, no claims |
| Blue | In progress | Request for Quotation, Being approved, Under review, At our bank, Opened, Documents received, To ship, % received, Billed, Partly paid |
| Amber | The supplier has to act | Not uploaded, Amendment requested, LC opened without shipping documents, claim to answer |
| Red | Cancelled | Cancelled |
| Grey | Not started, or closed | Not opened yet, Not billed yet, claims closed, PI not uploaded when there is no LC |

![The status tags](img/2026-12-24/01_portal_po_status_tags.png)

The last row (Demo ...) was added for the picture only, to show the other colours.

Tests: the 3 portal status tests pass on a throw-away copy of the work database. The work
database was upgraded.

---

## 2026-12-17 (18): why an accepted PO had no approval (standardmh_import_lc 20.0.1.0.7, VendorBid 20.0.1.67.0)

**Why:** the PO approval follows **Settings > Procurement > Purchase Orders > PO approval**. The
steps (Checked by, Approved by) are configured, but the **checkbox is off** (on the work
database, a copy of Odoo.sh's). With it off, the requisition's Accept confirms the PO at once,
as intended: the CS approval already approved the choice. With it on, the Accept sends the PO to
the PO Approval Steps and the last approval confirms it.

**Changed:**

- With the setting off but steps configured, the confirmed PO now says so in its chatter: *PO
  approval is off … confirmed without the PO Approval Steps*.
- A bug found while checking this, from the vendor lock of 20.0.1.58.0: a quotation created
  together with its requisition and lines (not by the portal) was refused. That made the
  Accept-with-PO-approval test fail. Fixed: the lock applies to changes, not to the creation.

**To have the PO approval after acceptance:** tick Settings > Procurement > Purchase Orders >
PO approval. **To skip it:** leave it off.

Tests: VendorBid and standardmh_import_lc, 45 tests, all pass on a throw-away database,
including the Accept that waits for approval and the new approval-off note. The work database
was upgraded.

---

## 2026-12-17 (16): the portal dashboard (standardmh_portal_dashboard 20.0.1.0.0, standard_group_demo 20.0.2.75.0)

A supplier or customer now sees **all its numbers with us on one page** instead of opening each
portal list: **My Account > Dashboard** (`/my/dashboard`).

- **Period**: this month, last month, this quarter, this year, last 12 months, all time, or a
  custom range (from / to). **Show**: supplier and/or customer, for a partner who is both.
- **As a supplier**: requisitions and quotations, purchase orders, bills, what is still due
  (overdue in red), payments, proforma invoices, import LCs and claims.
- **As a customer**: quotations, sales orders, invoices, what is still due, and payments.
- Each card opens its list where the portal has one.
- **Month by month**: a bar chart of ordered, billed or invoiced, and paid, with the period's
  totals.

![The dashboard](img/2026-12-17/53_portal_dashboard.png)

![Custom period](img/2026-12-17/54_portal_dashboard_custom.png)

![The Dashboard card on My Account](img/2026-12-17/55_portal_dashboard_home_card.png)

Tests: a temporary HttpCase on a throw-away database with all of `standard_group_demo` built a
partner that is both supplier and customer, with:

- 3 POs, a bill overdue and a paid bill;
- a sales order and its invoice, and a quotation.

It checked the cards and amounts, the supplier-only view, an empty custom period and the card on
My Account. It was then deleted. The work database was upgraded with `-u standard_group_demo`,
which installs the module.

---

## 2026-12-17 (17): no CS sent for approval twice (VendorBid 20.0.1.66.0)

**Actions > Send CS for Approval** no longer sends again:

- When the requisition's CS is already **approved**, the message says it is already approved:
  no need to send it again (Print > Comparative Statement prints it).
- When the same CS is already **waiting for approval**, the message says so and names whom it
  waits for.

All 33 VendorBid tests pass, including the new `test_send_again_refused`. The work database was
upgraded with `-u VendorBid`.

---

## 2026-12-17 (15): supplier's Purchase Orders list, filter by bill status and totals (standard_group_demo 20.0.2.74.0)

On the portal's **Purchase Orders** list (`/my/purchase`):

- **Filter By** also has **Waiting for Bill**, **Fully Billed** and **Nothing to Bill**, next to
  All, Cancelled and Purchase Order.
- A billed order shows a **Fully Billed** badge, next to *Waiting for Bill* and *Cancelled*.
- At the bottom, the **total of the orders shown**, one line per currency. Cancelled orders are
  not counted, unless only cancelled orders are shown.

![Bill status filter and totals](img/2026-12-17/52_po_list_bill_filter_total.png)

A temporary HttpCase on a throw-away database with all of `standard_group_demo` checked:

- each filter shows the right orders;
- the totals are 100 + 200 BDT plus 50 USD, with the cancelled 400 not counted;
- the cancelled total shows when only cancelled orders are shown.

It was then deleted. The work database was upgraded with `-u standard_group_demo`.

---

## 2026-12-17 (14): Accept asks first (VendorBid 20.0.1.65.0)

Like Recommend, the manager's **Accept** now asks for confirmation: *Accept the selected
quotation? It becomes the requisition's purchase order: the other quotations are cancelled and
their vendors told they were not selected. This cannot be undone.* **Ok** accepts; for a
quotation that is not the lowest (L1), the justification still follows. **Discard** leaves
everything as it was.

![Accept: the confirmation](img/2026-12-17/51_accept_confirm.png)

Tests: all 33 VendorBid tests pass on a throw-away database. A temporary HttpCase checked the
dialog as a manager, with nothing accepted before Ok. The work database was upgraded with
`-u VendorBid`.

---

## 2026-12-17 (13): CS approval as a badge on the requisition (VendorBid 20.0.1.63.0 / 20.0.1.64.0)

Once a CS is sent for approval, the requisition shows it under its number as a badge, not as a
stage:

- **CS awaiting approval** (amber), with the CS (REQ0017 / CS v1) and who it is waiting for
  (the current approval step);
- **CS approved** (green), once every step approved;
- **CS rejected** (red), when a step rejected it.

It follows the latest CS version (a superseded one is skipped). Since 20.0.1.64.0 the badge
sits at the **top right of the form, opposite the requisition number**, and leaves room for the
Accepted / Rejected ribbon.

![The CS status badge, opposite the number](img/2026-12-17/49_cs_status_badge.png)

![Accepted: the badge beside the ribbon](img/2026-12-17/50_cs_status_badge_accepted.png)

Tests: all 33 VendorBid tests pass on a throw-away database, including the new
`test_cs_status_badge`. It goes through awaiting (Checker, then Head) to approved, and the
rejection test now checks the badge too. The work database was upgraded with `-u VendorBid`.

---

## 2026-12-17 (12): CS in the Print menu, Send CS for Approval in Actions (VendorBid 20.0.1.62.0)

In the requisition's (recommended) quotations, select the quotations, then:

- **Print > Comparative Statement**: only the PDF. No CS version is kept and nothing goes for
  approval, so it works as a preview. After acceptance it gives the approved CS.
- **Actions > Send CS for Approval**: keeps the CS as a version of the requisition's CS (v1,
  v2…), sends it to the CS approval steps and downloads its PDF. This replaces *Comparative
  Statement (CS)*, which is gone from Actions.
- The list's separate *Comparative Statement* button is removed: it did what Send CS for Approval
  does.
- Both take recommended quotations only, and only Procurement Officers and Managers see them.

![Print > Comparative Statement](img/2026-12-17/47_print_menu_cs.png)

![Actions > Send CS for Approval](img/2026-12-17/48_actions_send_cs.png)

Tests: all VendorBid tests pass on a throw-away database. A new test checks that the Print item
keeps no version and refuses non-recommended quotations, and that Send for Approval makes a
version awaiting approval. The screenshots come from a temporary HttpCase, deleted afterwards.
The work database was upgraded with `-u VendorBid`.

---

## 2026-12-17 (11): Recommend asks first (VendorBid 20.0.1.61.0)

Pressing **Recommend** now asks for confirmation: *Once recommended, you cannot add or remove
quotations from the recommendation: it goes straight to the approval process. Recommend the
selected quotations?* **Ok** recommends; **Discard** leaves everything as it was.

![Recommend: the confirmation](img/2026-12-17/46_recommend_confirm.png)

Checked on a throw-away database with a temporary HttpCase, deleted afterwards: the dialog shows,
and nothing is recommended before Ok. The work database was upgraded with `-u VendorBid`.

---

## 2026-12-17 (10): after the recommendation, the Recommended button and a CS of the recommended (VendorBid 20.0.1.60.0)

- Once the quotations are recommended, the requisition's quotations list **no longer shows
  Recommend**.
- A new **Recommended** smart button on the requisition lists only the recommended quotations.
  From there you compare them, print the CS and accept one.
- The **Comparative Statement** shows recommended quotations only. Select a quotation that is not
  recommended and print the CS, and you get an error naming it. The requisition's own CS button
  (and its AI summary) uses the recommended quotations.

![The Recommended smart button](img/2026-12-17/43_recommended_smart_button.png)

![No Recommend any more; a CS with a non-recommended quotation refused](img/2026-12-17/44_cs_recommended_only.png)

![The recommended quotations](img/2026-12-17/45_recommended_list.png)

Tests: all 30 VendorBid tests pass on a throw-away database, with two new ones for these rules.
The CS approval tests now recommend two quotations and print their CS. The screenshots above
come from a temporary HttpCase, deleted afterwards. The work database was upgraded with
`-u VendorBid`.

---

## 2026-12-17 (9): score before recommending (VendorBid 20.0.1.59.0)

In the requisition's quotations the officer must **score each quotation (Your score) before
recommending it**. Pressing *Recommend* with a selected quotation still unscored is refused,
and the message names it: *Score the quotations first (Your score column), then recommend. Not
scored yet: P00077 (Mill B).* Nothing is recommended and the requisition stays as it was. Score
the quotations, then press Recommend again.

![Recommend refused: a quotation not scored](img/2026-12-17/42_recommend_needs_score.png)

Tests: all 28 VendorBid tests pass on a throw-away database. They include a new
`test_score_before_recommending`: none scored, then one of two, then both. The older tests now
score before they recommend. The work database was upgraded with `-u VendorBid`.

---

## 2026-12-17 (8): Compare shows the terms; the vendor's quotation read-only for the team (VendorBid 20.0.1.57.0 / 20.0.1.58.0, standard_group_demo 20.0.2.73.0)

### Compare: Incoterm, LC type, payment terms

The line-by-line comparison shows each quotation's **Incoterm**, **LC Type** and **Payment Terms**
(LC Tenor too, hidden by default), for managers and for officers. Search them, filter *LC at
sight* / *Usance LC* / *No LC*, and group by Incoterm, LC Type or Payment Terms.

![Compare with the terms](img/2026-12-17/39_compare_terms.png)

![Filters and groups](img/2026-12-17/40_compare_terms_filters.png)

### What the vendor gave cannot be changed by the procurement team

While a requisition's quotation is being compared (RFQ, not confirmed), the procurement team
cannot change what the vendor filled in on the portal. That covers:

- the vendor, currency, payment terms and delivery date;
- the Incoterm, LC type and tenor;
- the lead time, offer validity, mill and port of loading;
- the terms, the claim tolerance, and the lines (prices, quantities, specifications, charges).

The form shows them read-only with a notice, and the server refuses changes from anywhere else
too. The vendor changes them with **Edit** on the portal, so every change is a new vendor
version. Once the order is confirmed it is the team's own order and can be edited as usual.
A manager's *Choose* / *Clear* in Compare still clears quantities, and the quotation's chatter
records who cleared which products.

![A vendor's quotation, read-only](img/2026-12-17/41_vendor_locked_form.png)

### Tests

On a throw-away database (`vb_test_work`) with all of `standard_group_demo`, temporary HttpCases
checked:

- for both an officer and a manager, a change to the Incoterm, terms, payment term, LC, delivery
  date, port, a line's price or quantity, deleting a line and adding a line is refused;
- the team's own fields (score) still change;
- a manager's Choose clears the other quotation and is noted in its chatter;
- a confirmed order can be edited;
- the form shows the notice and no editable price or note.

They also checked Compare: the columns for both roles, the filters, and grouping by LC type.
They passed and were then deleted. The work database was upgraded with
`-u VendorBid,standard_group_demo`.

---

## 2026-12-17 (7): delivery date not later than the required date (VendorBid 20.0.1.56.0)

On the portal quotation form, the vendor's **delivery date cannot be later than the requisition's
required date**:

- The date picker stops at the required date, and the field says *Required by …: your delivery
  date cannot be later.*
- A later date is refused when the form is saved or sent, and when a draft is sent for review.
  The error shows both dates.
- Demo Quotations keep their delivery dates within the required date too.

![The delivery date field](img/2026-12-17/37_delivery_date_hint.png)

![A later date refused](img/2026-12-17/38_delivery_date_refused.png)

Tests on a throw-away database (`vb_test_work`, temporary HttpCase, then deleted) checked:

- the field's maximum;
- a later date refused, with nothing saved;
- the required date itself accepted;
- a late draft refused by Send for review;
- the 5 demo quotations all on or before the required date.

The work database was upgraded with `-u VendorBid`.

---

## 2026-12-17 (6): supplier's PO page like the requisition page, Demo button on the right, Compare for officers (standard_group_demo 20.0.2.72.0, VendorBid 20.0.1.54.0)

### Supplier's PO page (portal, Our Orders)

The PO page now looks and works like the requisition and quotation pages:

- **Header card** instead of Odoo's sidebar: Purchase Order P000xx with its status (Request for
  Quotation, Under approval, Confirmed, Cancelled), your reference, requisition, date and buyer.
  The total is on the right, with *Download / Print* below and the buyer's email. It stays at
  the top as a compact bar when scrolling.
- The **status cards** (order, PI, import LC, delivery, payment, claims) and *Action needed* stay.
- **Every section is a card** with a header bar in the website's colour and an icon: Order
  details, Pricing, Terms & Conditions, Payment terms, Proforma Invoice, Import LC, Claims.
- **Messages** sit in a card beside the page, or under it on a narrow screen.
- Like the requisition page: Fit to screen, blocks that can be made taller or shorter, and
  Reset layout.

![PO page](img/2026-12-17/31_po_portal_top.png)

![Sections as cards, messages beside](img/2026-12-17/32_po_portal_sections.png)

![Proforma Invoice section](img/2026-12-17/33_po_portal_pi.png)

![Narrow screen: messages under the page](img/2026-12-17/34_po_portal_narrow.png)

### Requisition: Demo Quotations on the right

The Demo Quotations button is now at the right end of the button bar, next to the status bar.

![Demo Quotations on the right](img/2026-12-17/35_demo_button_right.png)

### Compare for Procurement Officers

On a requisition's quotations, select two or more and press **Compare**. Procurement Officers can
do this now too, not only Managers. The screen compares the quotations line by line, product by
product.

**View only for officers** (VendorBid 20.0.1.55.0): there is no *Choose* / *Clear* and the
quantities cannot be edited; the server refuses them too. A Procurement Manager still gets
Odoo's comparison with *Choose* / *Clear*.

![An officer's view-only comparison](img/2026-12-17/36_officer_compare.png)

### Tests

On a throw-away database (`vb_test_work`) with all of `standard_group_demo`, temporary HttpCases
checked:

- the PO page: its markup, the messages beside the sections, normal and narrow screens, Fit to
  screen;
- the requisition's button bar;
- an officer comparing two demo quotations: the Compare button shows, the comparison opens and
  its lines can be read.

They passed and were then deleted. The work database was upgraded with
`-u VendorBid,standard_group_demo`.

---

## 2026-12-17 (5): Demo Quotations (VendorBid 20.0.1.53.0, standard_group_demo 20.0.2.71.0)

### What it does

For a demo, an open requisition gets its vendors' quotations in one click, without the vendors
logging in.

- **Settings > Procurement > Demo mode** turns it on. It is on in the StandardMH demo and can be
  switched off there. Settings > Procurement is now VendorBid's page, with the PO and LC
  settings of `standardmh_import_lc`.
- On a requisition open for quotations (Approved / Reopened), Procurement Officers see a
  **Demo Quotations** button.
- One click makes **5 quotations**, sent for review as if each vendor had used the portal. The
  Quotations count, the comparison, the scores (L1), the CS and its approval then work as usual.
  The requisition's chatter lists them. The reviewer gets no email for them.
- **Vendors**: those of the requisition's category who have not quoted yet, those with a price for
  its products first. When there are not enough, demo vendors from China, Malaysia and
  Bangladesh are made for it.
- **Each quotation is different**:
  - Prices around the vendors' prices, so there is a cheapest (L1) and a dearest.
  - From abroad: USD, CFR, CIF or FOB, an LC at sight or usance 90/120/180 days, a port of
    loading, and no VAT. An FOB offer adds a sea freight charge.
  - Local: EXW or DAP and a payment term.
  - Lead time, offer validity, mill, warranty, and sometimes the vendor's own specification.
- Each click adds 5 more vendors. The demo quotations are ticked in the comparison's **Demo**
  column. One or two quotations entered by hand on the portal sit next to them as usual.

### How to use

1. Open a requisition that is Approved (open for quotations) and press **Demo Quotations**, then
   confirm.

![Demo Quotations button](img/2026-12-17/28_demo_requisition_button.png)

2. The requisition's quotations open: compare, score, recommend, print the CS.

![Ten demo quotations (two clicks), cheapest first](img/2026-12-17/29_demo_quotation_list.png)

3. Turn it off in Settings > Procurement > Demo when it is not wanted.

![Settings > Procurement](img/2026-12-17/30_demo_settings_procurement.png)

### Tests

On a throw-away database (`vb_test_work`) with all of `standard_group_demo`, a temporary HttpCase
checked:

- the demo mode is on after install;
- 5 quotations sent, from 5 vendors, at 5 prices, version 1;
- two lines each, and no VAT on the imports;
- no reviewer email;
- the products' own vendors picked first;
- a second click makes 5 more, from new vendors.

It also took the screenshots above. It passed and was then deleted. The work database was
upgraded with `-u VendorBid,standardmh_import_lc,standard_group_demo`, which turned the demo
mode on.

---

## 2026-12-17 (4): theme removed (standard_group_demo 20.0.2.70.0)

The colours were better before, so the StandardMH theme of (3) is removed: the module
`standardmh_theme` is gone and `standard_group_demo` no longer depends on it. Where it was
installed, the update of `standard_group_demo` resets the website colours it had set, back to the
website's default ones, and marks the module uninstalled. The backend, the website and the
portal are back to Odoo's colours. The PO form changes of (3) (LC & Import tab, Requisition smart
button) stay.

Checked on the work database: after `-u standard_group_demo` the module is uninstalled, the
colour customisation is gone, and the compiled website and backend styles use Odoo's purple
(#714B67) again, with no red.

---

## 2026-12-17 (3): StandardMH theme, PO form LC & Import tab (standardmh_theme 20.0.1.0.0, VendorBid 20.0.1.52.0)

### StandardMH theme (new module `standardmh_theme`)

The colours of the StandardMH Group logo, red `#D02D1A` and black `#131313`, for internal users
and for vendors and customers. `standard_group_demo` depends on it, so the update installs it.

- **Backend (internal users)**: red primary buttons, darker red links and active states, and a red
  line under the main menu. Dark mode works too, with lighter reds.
- **Website and portal**: on install the website's colours are set to red, black, light grey and
  white, with a black footer. You can change them later in Website > Theme > Colors; the module
  does not set them again. Portal pages (`/my/...`) get a tinted page, white cards and red list
  headers. The requisition and quotation pages follow the same red.

![Portal: My Account](img/2026-12-17/18_theme_portal_home.png)

![Portal: requisition](img/2026-12-17/19_theme_portal_requisition.png)

![Portal: My Quotations](img/2026-12-17/20_theme_portal_quotations.png)

![Backend, light](img/2026-12-17/26_theme_backend_home_light.png)

![Backend, dark mode](img/2026-12-17/22_theme_backend_requisition_dark.png)

### PO form: LC & Import tab, Requisition smart button

- A new **LC & Import** tab after Products:
  - *Letter of Credit*: LC type, LC tenor, supplier PI status.
  - *Shipment*: Incoterm and its location (moved from Other Info), port of loading, C&F agent,
    claim tolerance.
- The requisition is a **smart button** (Requisition REQ000x) instead of a field. It shows only
  to Procurement Officers and Managers, the users who can open a requisition.
- The vendor's offer (lead time, offer validity, mill) stays in the right column.

![PO form](img/2026-12-17/23_theme_po_form.png)

![LC & Import tab](img/2026-12-17/24_theme_po_lc_import_tab.png)

![Requisition opened from the smart button](img/2026-12-17/25_theme_po_requisition_button.png)

The supplier's PO page on the portal, with the theme:

![Portal PO page](img/2026-12-17/27_theme_portal_po.png)

### Tests

On a throw-away database (`vb_test_work`): VendorBid with the theme, then all of
`standard_group_demo`. Temporary HttpCases checked:

- the website colours set on install;
- the LC & Import tab holding all its fields, from VendorBid, standardmh_import_lc,
  standard_group_demo and standardmh_purchase_claim;
- the Requisition button hidden from users outside Procurement and opening the requisition.

They also took the screenshots above. They passed and were then deleted. The work database was
upgraded with `-u standard_group_demo,VendorBid,standardmh_import_lc`, which installed the theme.

A named palette (`$o-color-palettes`) compiled to transparent colours. The theme therefore sets
the website's own colours, as the editor does.

---

## 2026-12-17 (2): questions tab removed, Fit to screen as its own module (VendorBid 20.0.1.51.0, portal_fit_to_screen 20.0.1.0.0)

### What changed

- The requisition's **Vendor Questions** tab (added in 20.0.1.50.0) is removed: the vendor's
  questions and the team's answers are already in the requisition's chatter. Answer there with
  *Send message*, as before.
- **Fit to screen / Normal width** is now its own module, `portal_fit_to_screen`. It depends on
  `portal` only, so it works on any portal page, with VendorBid or without. VendorBid depends on it,
  so the update installs it. It works as before: the toggle is in the breadcrumb's row, the
  header, page and footer widen, and the choice is kept in the browser. The saved choice starts
  again at Normal width, because the browser keeps it under a new name.

![Requisition, fit to screen (from the new module)](img/2026-12-17/15_requisition_fit_module.png)

![Addresses, fit to screen](img/2026-12-17/16_addresses_fit_module.png)

The requisition: no Vendor Questions tab, the question in the chatter.

![Requisition without the tab](img/2026-12-17/17_requisition_no_questions_tab.png)

### Tests

A fresh install on a throw-away database (`vb_test_work`) installs `portal_fit_to_screen` with
VendorBid. A temporary HttpCase checks the toggle, the `portal_fit:change` event, and that the
header and footer reach the full width. It also checks that the requisition form has no
questions tab. It passed and was then deleted. On the work database, `-u VendorBid` installed
the new module, ran the pre-migration (the tab's view is removed first, else the update fails)
and removed the old template.

---

## 2026-12-17: vendor Edit takes a quotation back, PO PDFs, questions tab, full width portal (VendorBid 20.0.1.50.0)

### What changed

- **Edit on a sent quotation** (on the quotation page or the requisition page) takes it back from
  the procurement team. It becomes the vendor's draft again: it leaves the requisition's
  *Quotations* smart button and count, and the Purchase > Requests for Quotation list, until the
  vendor presses *Send for review* again. The quotation's chatter notes it ("taken back by the vendor").
- **Vendor's PDFs**: a smart button on the PO, no longer a field inside the form. The PDFs are
  the PO's attachments, so they are filed in the order's Documents folder (Purchase Orders / P000xx).
- **Vendor Questions**: a tab on the requisition (date, vendor, quotation, question) instead of
  a smart button (removed again the same day: see (2) above). Answer from the chatter (Send message).
- **PO form**: LC type, LC tenor, lead time, offer validity, mill, port of loading moved to the
  right column, so both columns are about the same height.
- **Fit to screen / Normal width** on every portal page (requisitions, quotations, orders,
  addresses, documents, My Account...), in the breadcrumb's row. The website's header and footer
  widen with the page. One choice for all pages, kept in the browser.

### How to use

**1. The vendor sent its quotation.** The requisition page shows it is with the procurement team,
with an **Edit** button (no open form any more):

![Sent quotation on the requisition page](img/2026-12-17/01_requisition_sent_normal.png)

**2. Fit to screen** (top right, next to the breadcrumb): header, page and footer use the whole window.

![Fit to screen](img/2026-12-17/02_requisition_sent_fit.png)

![The footer widens too](img/2026-12-17/04_footer_fit.png)

The same toggle on every portal page:

![My account](img/2026-12-17/05_my_home_fit.png)

![Addresses](img/2026-12-17/06_my_addresses_fit.png)

![My quotations](img/2026-12-17/07_my_rfq_list_fit.png)

![Quotation page](img/2026-12-17/03_quotation_page_fit.png)

**3. Procurement side, while the quotation is sent**: the PO has the *Vendor's PDFs* smart button and
the offer terms in the right column.

![PO form](img/2026-12-17/09_po_form.png)

![Vendor's PDFs](img/2026-12-17/10_po_pdfs.png)

The requisition shows *Quotations 1* and the **Vendor Questions** tab:

![Vendor Questions tab](img/2026-12-17/11_requisition_questions_tab.png)

**4. The vendor presses Edit**: its quotation is a draft again (form with *Save draft* / *Send for review*):

![Draft after Edit](img/2026-12-17/12_after_edit_portal_draft.png)

The requisition now shows **Quotations 0**: the procurement team no longer sees it until it is sent again.

![Requisition after Edit](img/2026-12-17/13_after_edit_requisition.png)

### Tests (2026-12-17)

On a throw-away database (`vb_test_work`): a temporary HttpCase (question, send with PDF, Edit,
send again; the smart button and the RFQ list follow; views load) and the screenshots above,
both pass, then deleted. The work database was upgraded (`-u VendorBid`); a pre-migration removes the
old Vendor Questions smart-button view, without it the update failed. A vendor PDF added on a PO there was
filed in its Documents folder (checked, rolled back).

---

## 2026-12-10 (2): recommendation, CS and approval in order (VendorBid 20.0.1.39.0)

### How it works now

1. **Officer**: scores the quotations, selects the ones to put forward, *Recommend*. The
   requisition moves to Recommendation (no more quotations). Pressing Recommend again says the
   requisition is **already recommended**.
2. **Comparative Statement**: the button shows from the recommendation on (hidden before; the
   quotation list's button and Actions > Comparative Statement say to recommend first). Printing
   keeps the CS (v1, v2...) and starts the **CS approval steps** (demo: Farhana checks, Shahidul
   approves).
3. **Rejected CS**: the requisition goes back to Closed, its recommendation undone, and the officer
   who printed it gets a *Recommend again* activity: recommend (the same or other quotations),
   print, approval again.
4. **Approved CS**: the manager accepts one quotation (a justification when it is not L1). No more
   approval after that: the approved CS is printed again with that quotation marked
   **Approved**, and *Comparative Statement* gives this CS (no new version).

### Tests (2026-12-10)

Throw-away database with `standard_group_demo` (its CS approval steps installed): VendorBid,
`standardmh_import_lc` and `standard_group_demo` tests, 62, all pass. New: print only after the
recommendation, "already recommended", reject then recommend again (v2), accept then print (no new
version, Approved on the PDF). `test_ton_to_kg` is skipped when VendorBid is installed alone (its
receipts need `purchase_stock`, not a VendorBid dependency).

---

## 2026-12-10: supplier portal (claim tolerance, PO status cards)

### What changed

| # | Item | Result |
|---|---|---|
| 1 | NEW-05 rest: the vendor quotes its claim tolerance | Setting *Vendors Quote Their Tolerance* (Purchase settings, Supplier Claims). The quotation form on the portal asks the tolerance %, copied to the PO. `standardmh_purchase_claim` 20.0.1.1.0, `standard_group_demo` 20.0.2.66.0 (pushed) |
| 2 | Supplier's PO page: status cards | Six cards above the order: Order, Proforma Invoice, Import LC, Delivery, Payment, Claims, and an *Action needed* line. `standard_group_demo` 20.0.2.67.0 |
| 2b | Supplier's PO page: sections as cards | Order details, Pricing, Terms, Payment terms, Proforma Invoice, Import LC, Claims and Communication History each in a card of its own colour (header bar, tinted body, accent border, round icon); the cards rise in one after the other, lift on hover, the progress bars fill (CSS for this page only, no website theme; no animation with the browser's reduced motion). `standard_group_demo` 20.0.2.68.0 |
| 3 | Import LC on the portal | An LC without an issue date or number shows "-" (the details no longer shift). `standardmh_import_lc` 20.0.1.0.4 |
| 4 | `standardmh_import_lc` tests | They pass with the demo approval steps installed (the setUpClass access error). 20.0.1.0.3 (pushed) |

### 1. The vendor quotes its claim tolerance

Purchase > Configuration > Settings > Supplier Claims: *Vendors Quote Their Tolerance* (on in the
demo). The vendor's quotation form then has **Claim tolerance %**, prefilled with the vendor's own
tolerance (its contact's Purchase tab) or the company's:

![Claim tolerance on the quotation form](img/2026-12-10/01_portal_quotation_tolerance.png)

The quotation's PO keeps it (*Claim Tolerance (%)* on the PO, used by the shortage claims). The
vendor sees it on its quotation, and the managers in the requisition's quotation list (column
*Claim Tolerance (%)*) before they accept:

![The quotation page with the tolerance](img/2026-12-10/02_portal_quotation_view_tolerance.png)

### 2. Status cards on the supplier's PO page

Portal > Purchase Orders > an order. Each card gives one step at a glance and links to its section
below:

| Card | Shows |
|---|---|
| Order | RFQ, being approved, confirmed (date, amount), cancelled |
| Proforma Invoice | not uploaded (amber when the PO is against an LC), under review, amendment requested (amber), accepted |
| Import LC | not opened yet, at our bank, opened (amber until the shipping documents are uploaded), documents received, accepted (maturity), paid |
| Delivery | to ship, n % received (a bar), received |
| Payment | not billed yet, billed (amount due and date), partly paid, paid |
| Claims | none, n to answer (amber), under review, closed |

An RFQ shows the Order card only. Amber cards are listed in the **Action needed** line at the top.

Below the cards, every section of the page is a card too (header bar with an icon), so the page
reads as one design. Only this page is styled (`static/src/scss/portal_purchase.scss`); the
website's theme and Odoo's templates stay as they are.

The supplier has to act: amend its PI and answer a claim; 60 % delivered:

![PO page with actions for the supplier](img/2026-12-10/03_portal_po_status_actions.png)

Further on: PI and LC accepted, all received, billed:

![PO page, LC accepted](img/2026-12-10/04_portal_po_status_lc_accepted.png)

### Tests (2026-12-10)

On a throw-away database (`vb_test_work`), dropped afterwards: `standard_group_demo` 31 (with the
new `TestQuotedTolerance` and `TestPortalPoStatus`), `standardmh_import_lc` 21,
`standardmh_purchase_claim` 9, VendorBid's quotation currency tests: all pass.

---

## 2026-12-08: import receipt (NEW-09, NEW-03, NEW-05)

Branch `feature/import-receipt`, merged into `20.0` after the other developer's commit `cc2b53f`
(new modules `standardmh_website` and `standardmh_management_dashboard`: no file in common, no
conflict, nothing of theirs changed).

### What changed

| # | Item | Result |
|---|---|---|
| 1 | Fix List Part A, IMP-01..09 | Already done on 4 Dec (commit `8c0365b`). Checked in the code, tests pass. Marked in `docs/standardmh/01_Fix_List.md`. No code change. |
| 2 | NEW-09: bond licence deducted at the wrong step | It was deducted at **Customs Release & Dispatch**. Now at **Storage (into WH/Stock)**. `standardmh_bond_license` 20.0.1.4.0 / 20.0.1.4.1, `standard_group_demo` 20.0.2.62.0 |
| 3 | NEW-03: C&F reports, truck manifest, gate check | C&F reports as core documents, trucks on the Customs Release, Check Truck at the Gate Entry, mismatch report PDF + email. `standard_group_demo` 20.0.2.63.0 |
| 4 | NEW-05: damage / short claim | **New module `standardmh_purchase_claim`** (claims CLM/), gate mismatch and QC failure as sources, portal reply, credit note / replacement. `standard_group_demo` 20.0.2.64.0 |

Not done (on purpose): the claim tolerance on the supplier's portal quotation (VendorBid's portal,
the other developer's area). The management dashboard's "Open Claims" (the other developer's
module) still shows 0: it can now read `purchase.supplier.claim` (states draft, submitted,
supplier_replied).

### Step 0: after the push (Odoo.sh)

The push updates `standard_group_demo`, `standardmh_bond_license` and installs
`standardmh_purchase_claim` (a new dependency of `standard_group_demo`). If Apps does not show
*Supplier Claims (Shortage, Damage, Quality)* as installed after the build: Apps > *Update Apps
List*, search **Supplier Claims**, **Activate**.

What the update does to the existing data:

- Operation types: the C&F reports added to the import steps (Core), every import document set
  to optional (once).
- *Deduct Bond License*: on the main warehouse's **Storage**, off on Customs Release.
- New location **WH/Rejected**: the failure location of the reel and consumable quality checks.
- Halishahar C&F Agency and Karnaphuli Clearing & Forwarding tagged **C&F Agent**.

---

### NEW-09: the bond licence is deducted at Storage

Client rule: the bond balance goes down when the goods reach **WH/Stock**, not at shipment,
customs or the gate.

- Inventory > Configuration > Operation Types > *Storage*: **Deduct Bond License** is on (the
  company may choose another step: the box is on every internal operation type).
- A receipt from the vendor does not deduct when a later step of the goods deducts; a step does
  not deduct goods already deducted before (a transfer on the way when the box moved).
- A vendor return gives the balance back only for goods that were deducted (a reel rejected at
  quality control never reached the Storage: nothing to give back).

Shipment on Board: the bond licence column shows the balance (600,000 kg), nothing deducted yet.

![Shipment on Board with the C&F report activity](img/2026-12-08/01_shipment_on_board_cf_reports.png)

After the Storage step: Inventory > Bond Licenses > Deduction Ledger shows the receipt from the
**Storage transfer (WH/STOR/...)**, for the quantity stored (19,850 kg here: what the trucks
brought).

![Deduction ledger: deducted at Storage](img/2026-12-08/11_bond_deducted_at_storage.png)

---

### NEW-03: C&F reports, truck manifest, gate check

**1. C&F reports.** Each import step asks for the C&F agent's report as a **Core** document
(bold, first; the activity says "Upload (C&F report): ..."):

| Step | Core (C&F report) | Optional |
|---|---|---|
| Shipment on Board | Vessel Report | B/L, Commercial Invoice, Packing List, LC Copy, Insurance, CoO |
| Port Discharge | Berthing Report | IGM, Arrival Notice, Delivery Order |
| Customs Assessment | Clearance Report | Bill of Entry, Assessment Notice, Duty Challan |
| Customs Release & Dispatch | Delivery Report, Truck Report | Out of Charge, Port Gate Pass, Truck Challan |
| Gate Entry | | Weighbridge Slip, Gate Entry Slip |

All are optional (nothing blocks a step) until the client says which are mandatory (Q-15).
Edit the lists in Inventory > Configuration > Operation Types > *Documents to Upload*.

**2. C&F Agent on the PO.** Purchase order > *C&F Agent* (partners tagged C&F Agent). It shows on
the import transfers and receives the gate mismatch reports.

**3. Truck manifest.** Open the **Customs Release & Dispatch** transfer > tab **Trucks** > *Add a
line*: truck no., C&F challan, driver and mobile, dispatch time, the truck report, and the goods
(product, lot / reel, quantity, reels). The trucks cannot carry more than the transfer; less shows
a warning (more trucks may follow). Validate the transfer: the trucks go to the Gate Entry.

![Truck manifest on the Customs Release](img/2026-12-08/02_release_truck_manifest.png)

**4. Gate check.** Open the **Gate Entry** transfer > tab **Trucks**. For each truck:

1. **Arrived** when it reaches the gate.
2. Open the truck: enter the **Received** quantity and **Reels Received** per line (they start as
   the manifest), *Did Not Arrive*, *Damage Noted*, condition, photos.
3. **Check Truck**: as on the manifest = *Checked OK*; different = *Mismatch*.

![Gate entry: truck 2 arrived with one reel less](img/2026-12-08/03_gate_trucks_before_check.png)

A mismatch makes the **Gate Mismatch Report** (PDF, on the gate entry, so in the PO's Documents
folder, and in its chatter) and emails it to the C&F agent, the PO's buyer and the Procurement
Managers.

![The truck checked as a mismatch](img/2026-12-08/04_gate_truck_mismatch.png)

PDF: [05_gate_mismatch_report.pdf](img/2026-12-08/05_gate_mismatch_report.pdf)

**5. Validate the gate entry.** Every truck must be checked first. The gate receives what the
trucks brought (19,850 kg): Odoo then asks for a backorder (more to come) or none (closed short).

Transfers list: the *Trucks* column ("2 trucks, 2 arrived, 1 mismatch"); filter **Shipments with
mismatch**.

---

### NEW-05: supplier claims

Purchase > Orders > **Supplier Claims** (also Procurement > Supplier Claims).

**Tolerance.** Settings > Purchase > *Supplier Claims* (company default 0.5 %), the vendor's
Purchase tab, the PO (*Claim Tolerance*, from the vendor). For a **shortage** the tolerated
quantity is the expected quantity x tolerance: 20,000 kg x 0.5 % = 100 kg, so 150 kg short = 50 kg
claimed. Damaged or failed goods are claimed in full.

**Where a claim starts**

| Source | Button |
|---|---|
| Gate truck mismatch (NEW-03) | Gate Entry > **Create Shortage Claim** (as soon as a truck is a mismatch) |
| Receipt closed short (no backorder) | Receipt > **Create Shortage Claim** |
| Failed quality check (reel to **WH/Rejected**) | Quality check > **Create Claim**, or transfer > **Create Quality/Damage Claim** |
| By hand | Purchase order > **Create Claim** |

A button shows only above the tolerance and once per shortage; a lot is on one open claim only.

**1. Create the claim** from the gate entry:

![Create Shortage Claim on the gate entry](img/2026-12-08/06_gate_create_shortage_claim.png)

The draft claim: expected 20,000, received 19,850, claimed 150, within tolerance 100, **net 50 kg
= $35** at the PO's price.

![Draft shortage claim](img/2026-12-08/07_shortage_claim_draft.png)

**2. Submit to Supplier.** The supplier gets the claim PDF by email
([08_claim_pdf.pdf](img/2026-12-08/08_claim_pdf.pdf)) and sees the claim on the portal (its PO
page > *Claims*, and the claim page):

![The claim on the supplier's portal](img/2026-12-08/09_portal_claim_supplier.png)

**3. The supplier replies** on the portal: Accept, Reject (with a reason) or **Propose** an
amount, with a comment and files. The buyer is emailed; the claim is *Supplier Replied*. A reply
received by email: **Record Reply** on the claim.

![The supplier proposed USD 30](img/2026-12-08/10_claim_supplier_replied.png)

**4. Settle** (purchase managers): *Credit Note* / *Partial* (a vendor credit note for the
settled amount, linked to the PO's bill), *Replacement* (an RFQ for the net quantity, free or at
the PO's price) or *Rejected* (a reason). The supplier is emailed.

![Claim settled by a credit note](img/2026-12-08/12_claim_settled_credit_note.png)

![The vendor credit note](img/2026-12-08/13_credit_note.png)

**5. Return to Supplier** (damage, quality claims): a vendor return of the claimed lots from
where they are (WH/Rejected), so the stock, the PO's received quantity and the bond licence follow.

Claims list (kanban by state too; filters open, my claims, by type; group by supplier):

![Supplier claims](img/2026-12-08/14_claims_list.png)

Smart buttons *Claims* on the PO, the transfer and the vendor; the vendor shows its claim % of
purchases (scorecard).

---

### Tests (2026-12-08)

On a throw-away database (`vb_test_work`), never the real one: `standardmh_bond_license` 27,
`standardmh_purchase_claim` 7, `standard_group_demo` 13 (import operations, import bond, trucks,
import claims), all pass. The upgrade of a copy of the work database (`-u standard_group_demo`)
was checked too: the C&F reports added, the old documents optional, the Storage flagged.
`standardmh_purchase_claim` is installed by that update (a new dependency of `standard_group_demo`).
Everything installed together (with the other developer's `standardmh_website` and
`standardmh_management_dashboard`): 58 tests, the only errors are the 3 `setUpClass` of
`standardmh_import_lc` (an access error on `procurement.approval.step` when the demo data is
installed). They fail the same way on `origin/20.0` without this work: not caused here, to look
at separately.
