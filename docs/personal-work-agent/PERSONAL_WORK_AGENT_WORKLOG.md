# Personal Work Agent: work log and manual

The work done by the personal work agent (the personal clone, `standard-group-demo`), one section
per day, newest first. Each section says what changed, then shows how to use it step by step,
with screenshots.

Screenshots are taken on a throw-away database: the StandardMH demo (`standard_group_demo`) plus
a few sample records added only for the pictures. They are in `img/<date>/`.

---

## 2026-12-24 (2): LC margin on the supplier, transport paid from the receipt

standardmh_import_lc 20.0.1.7.0, standard_group_demo 20.0.2.80.0.

### Fix 1. The LC margin has its supplier

**Cause.** The margin (10 % by default) was recorded without a partner, as money kept by the bank. The rest of
the LC was on the supplier.

**Now.** Both payments are on the supplier. The update also sets it on the margins already paid.

![The margin payment, with its supplier](img/2026-12-24/18_margin_supplier.png)

### 2. The transport agency, billed and paid

1. **Customs Release & Dispatch > Trucks**: on each truck, choose the **Transport Agency** and its **Charge**.

![Agency and charge on the truck](img/2026-12-24/10_truck_agency_charge.png)
![The Trucks tab, once paid](img/2026-12-24/11_trucks_tab.png)

2. When the goods are in WH/Stock, press **Pay Transport** on that Storage transfer.

![The button](img/2026-12-24/12_pay_transport_button.png)

3. Check the trucks and charges, then **Create Bill and Pay**.

![The dialog](img/2026-12-24/13_pay_transport_dialog.png)

4. Choose the journal and pay.

![The payment](img/2026-12-24/14_payment.png)

5. The bills (one per agency) are behind **Transport Bills**; each has its landed cost.

![Paid](img/2026-12-24/15_transport_paid.png)
![The bills](img/2026-12-24/16_transport_bills.png)
![A bill](img/2026-12-24/17_transport_bill.png)

## 2026-12-24: PO link, LC payments on the vendor bill, lot numbers made at the receipt

VendorBid 20.0.1.71.0, standardmh_import_lc 20.0.1.6.0, standard_group_demo 20.0.2.79.0.

### 1. The PO number is a link

**Requisition > Quotations**: click the number (*Quotation / PO*) to open the purchase order.

![Quotation list, number as a link](img/2026-12-24/01_quotation_number_link.png)
![The purchase order](img/2026-12-24/02_po_opened.png)

The supplier has the same link on its accepted quotation, on the portal.

![Portal link](img/2026-12-24/09_portal_po_link.png)

### 2. The LC is paid against the PO's vendor bill

**Cause.** The import LC recorded its payments without a bill.

**Now.** Accept (LC at sight) or Mark Paid (usance) makes the PO's bill when it is missing, posts it, and
matches the margin and the balance with it. No bill possible: the payment is refused, with the reason.

![The LC, paid](img/2026-12-24/03_lc_paid.png)
![The bill: 2 payments, its PO](img/2026-12-24/04_bill_paid_by_lc.png)
![The payment: its bill](img/2026-12-24/05_payment_shows_bill.png)

An LC paid before this version has a **Match with Vendor Bill** button.

### 3. Lot numbers made by the system at the receipt

1. On a receipt, press **Validate** (or **Create Lot Numbers**).

![The button](img/2026-12-24/06_receipt_create_lots_button.png)

2. Give the number of lots (for paper, the number of reels). The quantity is shared equally between them.

![The dialog](img/2026-12-24/07_lot_dialog.png)

3. **Create Lots and Validate** receives the goods. **Create Lots Only** keeps the receipt open, to enter each
   reel's real weight in Details.

![Received](img/2026-12-24/08_receipt_done.png)

(The sample order is 10,000 t, so its quantities are larger than real ones.)

## 2026-12-16 (10): the screen blinked on scroll (VendorBid 20.0.1.49.0)

**Cause.** The header stuck at the top and turned compact (shorter), so the page under it moved up. The
browser then moved the scroll back to keep what was on screen in place (scroll anchoring). The header
came unstuck, grew, and stuck again, in a loop: the blink.

**Fix.** The header no longer changes size. A compact copy (title, status, total, buttons) fades in at the top once the
header has scrolled under it. The copy takes no room on the page, so nothing moves.

![Compact bar, no blink](img/2026-12-16/23_compact_bar_no_blink.png)

**Tests:** the mouse wheel scrolled both pages 20 px at a time, 30 steps:
- the scroll position only went down the page, never back;
- the bar switched on once, and did not switch again at rest.

`VendorBid`, 27 tests, 0 failed.

## 2026-12-16 (9): breadcrumb, sticky header, full-height chatter, height grip (VendorBid 20.0.1.48.0)

- **Breadcrumb** widens with *Fit to screen* too.

![Fit to screen with the breadcrumb](img/2026-12-16/20_fit_breadcrumb.png)

- **Quotation / requisition title frozen on scroll.** The header card stays at the top. Once stuck it turns compact:
  title, status, total and the Edit / Send for review buttons. It sits under the website's header.
- **Chatter at the window's height.** Beside the page, the chatter fills the window's height. Its title ("Questions and
  messages") stays, and the messages scroll inside it.

![Sticky header and full-height chatter](img/2026-12-16/21_sticky_header_full_height_chatter.png)

- **Height grip at the bottom middle.** The browser's corner resizer cannot be moved with CSS, so it is
  replaced by our own grip in the middle of the block's bottom edge. Blocks side by side in one row
  have no height grip, because their height follows the row and the corner resizer did nothing there. The
  header and the chatter beside the page have none either.

![Height grip](img/2026-12-16/22_height_grip_bottom_middle.png)

**Tests:**
- Headless Chrome at 1700 px:
  - the breadcrumb is 1700 px wide;
  - after a 700 px scroll the header is stuck at 58 px (under the site header);
  - the chatter stays in view (54 px to 877 px on a 1000 px window);
  - no block in a row has a grip;
  - dragging a grip by 120 px made the block 180 to 300 px tall, saved, with the grip following the edge.
- At 1100 px the chatter is under the page and has its own grip.
- `VendorBid`, 27 tests, 0 failed.

## 2026-12-16 (8): fit to screen, and the chatter beside the page (VendorBid 20.0.1.47.0)

**Fit to screen.** The pages had empty space on the left and right. The cause was Bootstrap's `container` in
our own templates. The website theme's Page Layout cannot change it, so this needed code. A toggle at the
top right switches between **Normal width** (as before, the default) and **Fit to screen** (the whole window). The
browser remembers the choice for both pages.

![Normal width](img/2026-12-16/16_normal_width.png)

![Fit to screen](img/2026-12-16/17_fit_to_screen_chatter_side.png)

**Chatter beside or under the page, as in Odoo's own forms.** When the page is at least 1200 px wide, the
questions block sits on the right and stays in view on scroll. When the page is narrower, it sits under
the page. Zooming the browser, the window's width and the Fit to screen toggle all decide the place.

![Chatter on the right](img/2026-12-16/18_chatter_side.png)

![Chatter at the bottom on a narrow window](img/2026-12-16/19_chatter_bottom.png)

**Tests:**
- Screenshots at 1700 px, normal width and fit to screen: the chatter is on the right.
- Screenshot at 1100 px: the chatter is at the bottom.
- The split drag test still passes: 563 | 563 to 363 | 763, kept after a reload, back after a reset.
- `VendorBid`, 27 tests, 0 failed.

## 2026-12-16 (7): blocks side by side can be dragged wider or narrower (VendorBid 20.0.1.46.0)

When two or more blocks share a row, a thin bar sits in the gap between them. On the quotation page these
are the four date cards, Terms and the totals, and the PDF and Versions. Hover the bar to see it in full height
in the palette colour, then drag it left or right. Each block keeps at least 20 % of the row. The widths stay after a reload, and *Reset
layout* puts them back with the heights. On a narrow screen, where the blocks stack, there is no bar.
The requisition form has no blocks side by side, so it has no bar.

![Blocks side by side](img/2026-12-16/15_side_by_side_resize.png)

**Tests:**
- Real mouse drag in headless Chrome: PDF | Versions went from 563 | 563 px to 363 | 763 px.
- The widths were the same after a reload.
- At 600 px wide, the stacked blocks had no handle and kept their full width.
- Reset layout brought back 563 | 563.
- `VendorBid`, 27 tests, 0 failed.

## 2026-12-16 (6): the vendor's question in a bubble (VendorBid 20.0.1.45.0)

On the requisition, the vendor's question was plain text: it was posted as a note, and Odoo
draws a bubble only for messages. It is now a message, in a bubble like the procurement team's.
Under the question is a line with the quotation's link and "reply to this message to answer the
vendor". The requisition's followers get it in their inbox. The update turns the older questions
into bubbles too, without sending anything again.

![Question in a bubble](img/2026-12-16/14_question_bubble.png)

**Tests:** `VendorBid` and a temporary test, 28 tests, 0 failed. The temporary test checked the message type, that the
vendor does not follow the requisition, a reply forwarded, and the migration on an older note.

## 2026-12-16 (5): the officer's answer did not reach the vendor (VendorBid 20.0.1.44.0)

**Problem.** An officer answered a vendor's question with *Send message* on the requisition. The
vendor is not a follower of the requisition and sees only its quotation, so the answer stayed there.

**Now.** *Send message* on the requisition goes to the vendor's quotation:

- to the vendor whose question the message replies to (*Reply* on its question);
- otherwise to the only vendor who asked;
- with several vendors and no reply, to nobody. A note then lists their quotations, to answer
  each one from there.

*Log note* stays internal. The vendor sees the answer on its quotation page and gets an email.

![Answer on the vendor's page](img/2026-12-16/12_answer_on_vendor_page.png)

A *Vendor Questions* button on the requisition opens the quotations whose vendor wrote, drafts
included. A draft is not counted under *Quotations*.

![Vendor Questions button](img/2026-12-16/13_vendor_questions_button.png)

On Odoo.sh the update flags the quotations that already have a vendor message, P00028 among them.
The answer already sent on REQ0011 ("what is your question?") stays on the requisition. Send it
again, or answer from P00028.

**Tests:** `VendorBid` and a temporary test, 28 tests, 0 failed. The temporary test covered one vendor, a Log note, two
vendors, and a reply to one vendor's question. The local upgrade ran the migration without errors.

## 2026-12-16 (4): blocks the vendor can resize (VendorBid 20.0.1.43.0)

On the requisition page and on the quotation page, every block has a blue handle in its bottom
right corner. Drag it up to make the block shorter (its content then scrolls) or down to make it
taller.

- The browser remembers the heights for that page.
- *Reset layout* (top right, shown once something was resized) gives every block its own height again.
- Only the height changes; the width stays as it is, so the columns do not break.

![Resizable blocks](img/2026-12-16/10_resizable_blocks.png)

**Test (headless Chrome, real mouse drag):** the *Your prices* block went from 286 px to 136 px.
After a reload it was still 136 px, and *Reset layout* brought it back to 286 px.

## 2026-12-16 (3): fixes from the demo, and a clearer form (VendorBid 20.0.1.42.0)

**1. Line totals and *Add a charge* did nothing on Odoo.sh.** The browser used the old
`portal.js` from its cache. The file is now loaded with its version in the URL, so a new
version is always fetched.

![Live totals](img/2026-12-16/06_live_totals.png)

**2. The reviewer did not see the vendor's question.** A question now also appears in the
requisition's chatter, with a link to the vendor's quotation. Who raised the requisition, and its
reviewer, get an *Answer the vendor's question* activity. They answer in the quotation's
chatter (*Send message*), and the vendor sees the answer on its quotation page and by email.

![Question on the requisition](img/2026-12-16/07_question_on_requisition.png)

**3. The product columns were hard to tell apart, and the white looked plain.** Both pages, the
requisition form and the quotation page, now follow Facebook's design, in the **website's own
colours** (its palette, *Website > Edit > Theme*):

- a light page (the palette's light colour) with white cards, rounded and lightly shadowed;
- the palette's first colour for buttons, links, step numbers and totals;
- block headers as in Facebook's logo: a box in that colour with white text, and the step number
  white with a figure in that colour; column headers in a lighter shade with white text;
- one grey band per product, with the *Unit price* and *Line total* columns tinted blue;
- the quantity in a pill;
- a blue *Your offer* badge (the text turns yellow once something is written).

![Styled form](img/2026-12-16/08_form_styled.png)

![Styled quotation page](img/2026-12-16/09_quotation_page_styled.png)

With Odoo's default palette (purple, as in the pictures above) the pages are purple. If the first
colour of the palette is changed to Facebook's blue (#1877F2), the pages turn blue:

![Facebook blue palette](img/2026-12-16/11_palette_facebook_blue.png)

The colours are CSS variables of the website (`--o-color-1`, `--o-color-3`). The lighter shades
are mixed from them in the browser. Facebook's blue is used only if a website has no palette.

A question asked before this version stays only on the quotation (P00028 on Odoo.sh). Open it
from *Purchase > RFQs*.

**Tests:** `VendorBid`, 27 tests, 0 failed. A temporary test for the question flow passed. Browser checks as in the pictures.

## 2026-12-16 (2): lead time, offer validity, mill, port of loading (VendorBid 20.0.1.41.0)

The vendor fills in four more fields, all optional, under *Delivery and terms*:

- *Lead time* (days);
- *Offer valid until*;
- *Manufacturer / mill*;
- *Port of loading*.

![Form](img/2026-12-16/04_offer_fields_form.png)

They appear in these places:

- the vendor's quotation page;
- the PO (next to the LC fields);
- the requisition's quotation list (*Lead time* and *Offer valid until* shown; *Mill* and *Port of loading* in the optional columns);
- each version;
- the Comparative Statement, as one row each.

![Quotation page](img/2026-12-16/05_offer_fields_page.png)

**Tests:** `VendorBid` all and a temporary test, 28 tests, 0 failed. Full demo `TestQuotedTolerance` and the temporary test, 5 tests, 0 failed.

## 2026-12-16: the vendor's quotation on the portal (VendorBid 20.0.1.40.0)

**What changed**

- The Delivery and Tax % columns are gone from the quotation form.
- Under each product the vendor can describe its product when it differs from the requirement.
- The vendor adds charges (freight, marine insurance...) under the products. The form shows Subtotal, Charges and Total.
- *Save draft* keeps the quotation hidden from the procurement team. *Send for review* sends it.
- The vendor can keep editing until the quotation is recommended or cancelled. Every save is a new version (v1, v2...).
- The vendor uploads its own quotation PDF, once or several times. Each upload is a new revision.
- The vendor asks questions on the requisition page and on the quotation page. The officer
  who raised the requisition gets them and answers from the PO's chatter.

**Step 1.** The vendor opens the requisition from *My Account > Purchase Requisitions* and
fills in:

- the unit prices;
- what is different about its product, if anything;
- the charges (*Add a charge*);
- the terms;
- the PDF, if it has one.

Then it clicks *Save draft* or *Send for review*. At the bottom is *Questions about this requisition*.

![Quotation form](img/2026-12-16/01_quotation_form.png)

**Step 2.** The quotation page shows:

- the status and the version;
- *Edit*, and *Send for review* while it is a draft;
- the products, with what the vendor offers in yellow;
- the charges and the total;
- the PDF revisions, with *Upload a revision*;
- the versions;
- the messages with the procurement team.

![Quotation page](img/2026-12-16/02_quotation_page.png)

**Step 3.** In Odoo the quotation shows *Sent by the Vendor*, *Sent On* and the PDFs. The
*Vendor Versions* tab lists each version, and opening one shows its snapshot. The chatter
holds the questions, the versions and the changes.

![Backend](img/2026-12-16/03_backend_versions.png)

**Notes**

- The requisition's quotation list, the score and the CS only count quotations the vendor has sent.
  The Purchase app's RFQ list still shows drafts too, with *Sent by the Vendor* unticked.
- When the vendor changes a quotation after sending it, the next CS print makes a new CS version.
- The claim tolerance glue (`standard_group_demo`) copies the tolerance only when the quotation
  is created, not when the vendor edits it. That code belongs to the other developer and was left as it is.

**Tests**

| Run | Result |
|---|---|
| `VendorBid`, all, plus a temporary portal test (draft, edit, send, versions, PDF, question, not a PDF) | 27 tests, 0 failed |
| Full demo: `TestQuotedTolerance` (claim glue), `TestQuotationIncoterm`, the portal test | 7 tests, 0 failed |
| Browser (headless Chrome) | as in the pictures, no error |

## 2026-12-10 (3): the dashboard renamed

`standardmh_management_dashboard` 20.0.1.2.0, one commit on `20.0`: the push updates it on Odoo.sh.

The dashboard's names no longer carry the company's name. In the Dashboards app's left menu,
*STANDARDMH > Management* is now **IMPORT / EXPORT > LC & Trade Overview**. The module is shown in
Apps as **Import / Export Dashboard**. Its technical name stays `standardmh_management_dashboard`
(renaming it needs a data migration). The steps of the sections below are the same under the new
names.

Tests: the dashboard's 10 tests on a fresh database, 0 failed; the names checked after install.

---

## 2026-12-10 (2): pass several quality checks at once

`standard_group_demo` 20.0.2.65.0, one commit on `20.0`: the push updates it on Odoo.sh.

### What changed

The quality checks of a receipt (WH/Quality Control) had to be opened and passed one by one. Now a
list of quality checks has **Actions > Pass**: it passes all the selected checks that can be passed,
and says which ones it left and why.

| Check type | Passed by Actions > Pass when |
|---|---|
| Pass/Fail (Reel condition, Strength test, Packing) | always |
| Measure (Moisture, GSM deviation, Deckle width deviation) | the measure is within the tolerance. Enter the measure first. An empty deviation (GSM, Deckle) counts as 0, which is within it. An empty Moisture (0 %) is not. |
| Picture | the picture is taken |
| Already passed or failed | never: left as it is |

### Flow

**Step 1.** Open the quality checks: the **Quality Checks** button on the Quality Control transfer
(WH/QC/...), or Quality > Quality Control > Quality Checks. Tick the checks, or the box in the
header for all. Open **Actions** and click **Pass**.

![Actions > Pass](img/2026-12-10/07_qc_actions_pass.png)

**Step 2.** The checks are passed, with your name and the time. The message names the checks left,
and why. Here the second Moisture check had no measure: open it, enter the measure, then pass or
fail it.

![Checks passed](img/2026-12-10/08_qc_passed.png)

A failed check is still done one by one (Fail on the check): Odoo then asks for the failure
location (WH/Rejected), and the claim follows from it.

### Tests

| Run | Result |
|---|---|
| `standard_group_demo` (all its tests, with the new `TestQualityBulkPass`) | 15 tests, 0 failed |
| Browser | 6 checks selected, Actions > Pass: 5 passed, the Moisture without a measure left with the reason |

---

## 2026-12-10: dashboard filters and clickable cards, website logo from the company

One commit on `20.0`: `standardmh_management_dashboard` 20.0.1.1.0, `standardmh_website`
20.0.1.1.0. Both are already installed on Odoo.sh: the push updates them, no install needed.

### What changed

| Problem | Fix |
|---|---|
| The dashboard's cards could not be clicked | Each card opens the records it counts (a list), with the dashboard's filters applied |
| No filter on top, the values did not follow any filter | Five filters: **Period**, **Customer / Vendor**, **Salesperson / Buyer**, **Product**, **Bond Licence**. Every card, chart and table follows them |
| A filter typed in the search bar showed no chip, so it could not be seen or removed | Odoo 20 refreshes the chips only for some filter changes. A small patch refreshes them after every change, on every dashboard |
| Open Claims always showed 0 | The claim module is merged now: the cards count the open claims (draft, submitted, supplier replied) and their net claimable amount |
| The website showed a carton image with the company name, not the company's logo | The website now shows the company's logo (Settings > Companies). When the company's logo changes, the website follows. The carton image is removed from the company and the website at the update |

### Flow 1: filter the dashboard

**Step 1.** Open Dashboards > *StandardMH > Management*. The search bar and the Period button are
at the top.

![Dashboard with filters](img/2026-12-10/01_dashboard_filters.png)

**Step 2.** Type a name in the search bar, for example a vendor. Choose which filter it is for:
Customer / Vendor, Salesperson / Buyer, Product or Bond Licence.

![Filter options](img/2026-12-10/02_filter_search.png)

**Step 3.** Press Enter. The chip shows the filter and every card follows it. Here, for the vendor
Klang Valley, the sales cards are 0, and *Price vs CS L1* shows only its own orders (2.2 %, 1 of 2).
Click **x** on the chip to remove the filter.

![Filter applied](img/2026-12-10/03_filter_applied.png)

Each filter applies only where the data has that field: the Bond Licence filter changes only the
bond cards, and the Product filter does not change the pipeline (opportunities have no product).

**Step 4.** The **Period** button (All time by default) filters by date: the opportunity's creation,
the sales order date, the import LC's issue date, the PO's confirmation, the receipt date, the
claim date. The bond licence balances do not change with the period.

![Period filter](img/2026-12-10/05_period_filter.png)

### Flow 2: open the records behind a card

Click a card. Its records open as a list, with the same filters. Here, *Price vs CS L1* with the
Klang Valley filter opens its 2 purchase orders. *Dashboards* in the breadcrumb goes back.

![Card opens the records](img/2026-12-10/04_card_opens_records.png)

| Card | Opens |
|---|---|
| Open Pipeline, Open Opportunities | Pipeline (opportunities still open) |
| Open Export LCs, Export LCs Due in 30d | Sales Orders with the back-to-back LC |
| Open Import LCs, Import LCs Due in 30d | Import LCs |
| Bond Items Low | The licence items under their low balance % |
| Supplier On-Time | The receipts per vendor and product |
| Price vs CS L1, Orders to L1 | Purchase Orders confirmed after a CS |
| Open Claims, Open Claims Value | Supplier Claims |

### Flow 3: the website logo

Upload the logo in Settings > Companies > StandardMH Group (the picture at the top left). The
website shows it. Below, a test logo uploaded on the company.

![Website with the company logo](img/2026-12-10/06_website_company_logo.png)

A website can still have its own logo (Website > Configuration > Settings > Logo). That logo is
kept, and the company's is not copied over it.

### Tests

| Run | Result |
|---|---|
| `standardmh_management_dashboard` + `standardmh_website` | 13 tests, 0 failed (new: every card is linked to its records, every filter's field exists and filters, the website logo follows the company, a website's own logo is kept, the old carton logo is removed) |
| Browser, full demo with sample data | all 12 cards open their list without an error; the vendor filter, its chip and its removal; Period = Last Month; the website header with the company's logo |

---

## 2026-12-08: Fix List check, supplier portal branding, management dashboard

Branch `feature/sales-procurement-dashboard`, merged into `20.0` as one commit.

### What changed

| # | Item | Result |
|---|---|---|
| 1 | Fix List Part A: CRM-01..04, SAL-01..11 | Already done on 4 Dec (commit `8c0365b`). Checked: 43 tests of `carton_estimation` and `bd_proforma_invoice` pass. No code change. |
| 2 | Fix List Part A: PRC-01, 03..10, 12 | Already done on 4 Dec (VendorBid 20.0.1.38.0). Checked: 7 tests pass. No code change. |
| 2 | PRC-02: the portal showed Odoo's sample content | **New module `standardmh_website`**: footer, header phone/email and logo of StandardMH Group |
| 2 | PRC-11: countdown to a quotation deadline | Partly done. The label "until the required date" is in place. The deadline waits for the client's answer (Q-02). |
| 3 | FR-57: one management dashboard | **New module `standardmh_management_dashboard`**: Dashboards > StandardMH > Management |

Only new files were added: the two modules, `tools/gen_management_dashboard.py` and this folder.
`standard_group_demo`, the root `README.md` and `docs/standardmh/` were left as they were, so the
other developer's work (NEW-09, NEW-03, the claims) merges without a conflict. Details:
[HANDOFF_feature-sales-procurement-dashboard.md](HANDOFF_feature-sales-procurement-dashboard.md).

### Step 0 (once, on Odoo.sh): install the two modules

A push updates the modules that are already installed. A **new** module must be installed once:

1. Open Odoo.sh > the production database > log in as admin.
2. Turn on developer mode (Settings > Activate the developer mode), then Apps > *Update Apps List*.
3. In Apps, remove the *Apps* filter and search **StandardMH**.
4. Click **Activate** on *StandardMH Website* and on *StandardMH Management Dashboard*.

![Apps: the StandardMH modules](img/2026-12-08/04_apps_standardmh_modules.png)

(Picture from the test database, where both are already installed. On Odoo.sh they show an
*Activate* button until installed.)

### Flow 1: the supplier portal (PRC-02)

**Step 1.** Open the website without logging in, as a supplier does.

![Portal home](img/2026-12-08/01_portal_home.png)

- Top left: the StandardMH Group logo, instead of "Your Logo".
- Top right: the company's phone (+880 2 5506 3300), instead of "+1 555-555-5556".

**Step 2.** Scroll to the footer.

![Portal footer](img/2026-12-08/02_portal_footer.png)

- *Supplier Portal*: Home, Become a Supplier (registration), Purchase Requisitions, My Account,
  Contact us.
- *About StandardMH Group*: a short company text, instead of Odoo's sample text.
- *Connect with us*: the company's address, email and phone.
- The copyright reads "StandardMH Group".

**Step 3.** To change what the website shows, change the company: Settings > Companies >
StandardMH Group, *General Information* tab (address, phone, email). The website follows. Nothing
on the website is typed by hand.

![Company contact](img/2026-12-08/03_company_contact.png)

A logo uploaded here (or on the website) replaces the StandardMH logo and is kept on updates.

### Flow 2: the management dashboard (FR-57)

**Who sees it:** Sales Managers, Purchase Managers and Procurement Managers.

**Step 1.** Open the **Dashboards** app. In the left menu, *STANDARDMH > Management* is at the top.

![Dashboard scorecards](img/2026-12-08/05_dashboard_scorecards.png)

**Step 2.** Read the 12 scorecards (amounts in BDT; LCs in USD are converted at today's rate):

| Scorecard | What it counts |
|---|---|
| Open Pipeline / Open Opportunities | Opportunities not yet won or lost: expected revenue and count |
| Open Export LCs | Confirmed sales orders with a back-to-back LC whose export status is not Paid |
| Export LCs Due in 30d | The same, with the maturity date today or in the next 30 days |
| Open Import LCs / Import LCs Due in 30d | Import LCs opened at the bank and not paid (opened, documents received, accepted), and those maturing in 30 days |
| Bond Items Low | Items of active bond licences under their Low Balance % |
| Supplier On-Time | Quantity received by the promised date (0 % in the picture: nothing received yet) |
| Price vs CS L1 | For orders confirmed after a Comparative Statement: how far the accepted landed cost is above the CS's lowest offer, on average |
| Orders to L1 | How many of those orders went to the lowest offer |
| Open Claims / Open Claims Value | 0 until the claim module is merged |

**Step 3.** *Sales Pipeline by Stage*: the chart shows expected revenue per CRM stage. Click
**Table** (top right of the card) for the numbers.

![Pipeline graph](img/2026-12-08/07_pipeline_graph.png)

![Pipeline table](img/2026-12-08/06_pipeline_table.png)

**Step 4.** Scroll down to the LCs and the bond licence.

![LCs and bond](img/2026-12-08/08_lcs_and_bond.png)

- *Export LCs Due in 30 Days*: order, customer, LC number, value, maturity, export status. The
  earliest maturity comes first.
- *Import LCs Due in 30 Days*: the same for import LCs (empty in the sample).
- *Bond Licence Balances*: each item of the active licences, the lowest remaining % first.
  *Low Balance* = TRUE under the item's threshold. In the sample, Fluting Medium Paper has 7 % left
  under a 10 % threshold.

**Step 5.** Click the expand icon (↗, top right of a card) to see it full screen. Click *Exit
fullscreen* to come back.

![Bond licence full screen](img/2026-12-08/09_bond_fullscreen.png)

**Step 6.** At the bottom are the suppliers.

![Suppliers](img/2026-12-08/10_suppliers.png)

- *Supplier On-Time %*: one bar per vendor.
- *Price vs CS (L1)*, per vendor: the orders compared in a CS, how many went to L1, and the
  average % above L1. In the sample, Klang Valley won one order at L1 and one 4.4 % above it,
  which averages 2.18 %.

**Notes**

- To change the dashboard, copy it in the Dashboards app and edit the copy. A module update
  rewrites the original. For a permanent change, edit `tools/gen_management_dashboard.py`, run
  it, and bump the module.
- *Share* (top right) sends a read-only link of the dashboard.

### Tests

| Run | Result |
|---|---|
| `carton_estimation` + `bd_proforma_invoice` | 43 tests, 0 failed |
| `VendorBid` TestProcurementRules | 7 tests, 0 failed |
| `standardmh_management_dashboard` | 6 tests, 0 failed |
| Full demo + `standardmh_website` + `standardmh_management_dashboard` | website and dashboard tests, 0 failed |
| Browser (headless Chrome) | portal and dashboard as in the pictures, no error |
