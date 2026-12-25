[![License: LGPL v3](https://img.shields.io/badge/License-LGPL%20v3-blue.svg)](https://www.gnu.org/licenses/lgpl-3.0)

> **Odoo 20 port** of VendorBid 18.0 (BJIT Limited, LGPL-3), version 20.0.1.0.0. What changed:
>
> - **Security**: `ir.model.access.csv` and the record rules are merged into `security/ir.access.csv`
>   (Odoo 20's `ir.access`); the groups belong to a `res.groups.privilege`. The "portal: own
>   partner" rule is dropped (Odoo already limits portal users to their own commercial partner).
> - **Bank**: Odoo 20 has no `res.bank`. The bank's name and SWIFT/BIC are fields of the account
>   (`bank_name`, `bank_bic`), `acc_number`/`acc_holder_name` became `account_number`/`holder_name`;
>   the IBAN is a field added on `res.partner.bank`.
> - **Renamed fields**: users `groups_id` -> `group_ids` (`all_group_ids` to search with implied
>   groups), PO line `product_uom` -> `uom_id`, `taxes_id` -> `tax_ids`, PO `notes` -> `note`;
>   `res.partner` lost `mobile` and `company_type` (`is_company` is computed).
> - **Binary fields** are read as a `BinaryValue` and written as base64 text, no longer bytes:
>   `utils/schemas.py` converts at both ends (`to_odoo_binary`, `from_odoo_binary`).
> - **Portal home cards** are `portal.entry` records (`data/portal_entry_data.xml`), shown to
>   suppliers or requesters by `models/portal_entry.py`.
> - **Dashboard** ported to Owl 3 (`proxy`, signals, `useProps`, `this.` in templates) and Odoo's own
>   Chart.js bundle (no CDN). jQuery is no longer in Odoo: the registration page uses the copy in
>   `static/lib/jquery`.
> - **Manager activities** (20.0.1.21.0): besides the email, each Procurement Manager gets an
>   activity due in 3 days, notified in Odoo: *Requisition Approval* when a requisition is
>   submitted, *Quotation Acceptance* when quotations are recommended (not for the manager who
>   raised it, maker-checker). The decision marks it done (Approved / Rejected / Accepted by ...);
>   back to draft drops it. Activity types in `data/mail_activity_type_data.xml`.
> - **Quotation currency** (20.0.1.22.0): a vendor quotes in its own currency (*Supplier
>   Currency*, Purchase tab of the vendor), or another active one chosen on the portal
>   (dropdown at "Your prices"); the quotation is in it. Quotations in different currencies
>   compare in the company's at today's rate: the Comparative Statement shows each vendor's
>   currency, a "Grand total in BDT" row and the rate, ranks L1/L2 and the lowest unit prices
>   in BDT; the requisition's quotation list has a company-currency total; the system score
>   converts the prices. Accepting a quotation sets the requisition's currency.
> - **Vendors told not to wait** (20.0.1.23.0): deleting an announced (approved onward)
>   requisition emails the vendors who quoted (quotation cancelled) and the invited ones who did
>   not (withdrawn, do not quote); accepting a quotation emails the vendors of the others
>   (*not selected this time*). Templates `email_template_requisition_withdrawn_invited`,
>   `email_template_quotation_not_selected`.
> - Routes: `type='json'` -> `'jsonrpc'`; the OTP routes are `readonly=False` (`auth='none'` routes
>   are read-only by default). QWeb `t-esc` -> `t-out`, `get_param` -> `get_str`.
> - Python libraries: `pydantic`, `email-validator` (in the repository's `requirements.txt`).


# Supplies (Procurement Management System)

This Odoo project implements an Odoo 17 solution for supplier registration, RFP creation, and quotation management. It is designed as a containerized application for ease of development and production deployment. This repository includes all necessary Docker, Nginx, and configuration files.

## Table of Contents

- [Supplies (Procurement Management System)](#supplies-procurement-management-system)
  - [Table of Contents](#table-of-contents)
  - [Overview](#overview)
  - [Dependencies](#dependencies)
  - [Prerequisites](#prerequisites)
  - [Installation](#installation)
    - [Method 1: Simple Run](#method-1-simple-run)
    - [Method 2: Build the Image](#method-2-build-the-image)
  - [Odoo Setup](#odoo-setup)
  - [Customization](#customization)
  - [Additional Notes](#additional-notes)
  - [Release Notes](#release-notes)
    - [v1.0.0 (Initial Release) - 2025-02-25](#v100-initial-release---2025-02-25)

## Overview

This project is built on Odoo 17 and is containerized using Docker. It integrates with Nginx as a reverse proxy to ensure smooth request handling and security. The solution leverages additional Python libraries, including Pydantic 2 and the Pydantic email validator, and depends on the wkhtml2pdf binary. The project is intended to run on Ubuntu 24.

## Dependencies

- **Odoo 18**
- **wkhtml2pdf Binary**
- **Ubuntu 24**
- **Additional Python Libraries:**
  - Pydantic 2
  - Pydantic email validator

## Prerequisites

- [Docker](https://www.docker.com/get-started)
- [Docker Compose](https://docs.docker.com/compose/install/)
- Git for cloning repositories

## Installation

### Method 1: Simple Run

1. **Clone the Supplies Repository:**

   ```bash
   git clone --branch main --single-branch https://github.com/rnium/supplies.git supplies
   ```

2. **Pull the Prebuilt Image:**

   ```bash
   docker-compose pull
   ```

3. **Run the Containers in Detached Mode:**

   ```bash
   docker-compose up -d
   ```

### Method 2: Build the Image

1. **Clone the Docker Branch:**

   ```bash
   git clone --branch supplies-docker --single-branch https://github.com/rnium/supplies.git supplies-docker
   ```

2. **Enter the Directory:**

   ```bash
   cd supplies-docker
   ```

3. **Clone the Supplies Repository:**

   Inside the `supplies-docker` directory, run:

   ```bash
   git clone --branch rony_30207_final_project --single-branch https://github.com/rnium/supplies.git supplies
   ```

4. **Prepare the Enterprise Code:**

   Copy your Odoo 17 enterprise code into the current folder and rename the folder to `enterprise` (as expected by the Dockerfile).

5. **Build the Docker Image:**

   ```bash
   docker-compose build
   ```

6. **Start the Containers:**

   ```bash
   docker-compose up
   ```

## Odoo Setup

After the containers are running, follow these steps to complete the Odoo configuration:

1. **Create a New Database:**
   - Open your web browser and navigate to your Odoo instance (usually at `http://localhost:80`).
   - On the database management screen, click **"Create Database"**.
   - Fill in the required details such as the master password, database name, email, password, and company information.
   - Click **"Create Database"** to proceed.

2. **Install the 'Supplies' Module:**
   - Once logged into Odoo, navigate to the **Apps** menu.
   - If you don’t see the Supplies module, click on **"Update Apps List"** to refresh the available modules.
   - Search for **"Supplies"**.
   - Click **"Install"** next to the Supplies module.

3. **User Management:**
   - Navigate to **Settings > Users & Companies > Users**.
   - Create new user accounts as needed.
   - Assign appropriate groups to each user:
     - **Reviewer:** For users responsible for reviewing supplier registrations and quotations.
     - **Approver:** For users with final approval rights over supplier registrations and RFPs.
   - Configure additional user settings and access rights as required.

## Customization

- **Nginx Configuration:**  
  You can customize the `nginx.conf` file to meet your requirements. For production deployment, ensure you configure the server hostname and implement other necessary security optimizations.

- **Odoo Configuration:**  
  The `odoodocker.conf` file is available for adjustments. Modify it according to your deployment environment or performance needs.

- **Docker Compose:**  
  Feel free to edit the `docker-compose.yml` file to change service configurations, add volumes, or update environment variables.

## Additional Notes

- **Production Deployment:**  
  When deploying to production, it is recommended to review and adjust the Nginx settings for SSL termination, load balancing, and other security measures.

- **Further Customizations:**  
  Users can extend and customize other configuration files and services (such as the Odoo enterprise code and additional libraries) based on their project needs.

## Release Notes

### v1.0.0 (Initial Release) - 2025-02-25
- Released the initial version of the Supplies (Procurement Management System).
- Implemented supplier registration with email OTP verification.
- Developed the two-step verification process for supplier account creation.
- Introduced RFP creation, publication, and quotation management features.
- Configured Docker containerization, Nginx reverse proxy, and Odoo 17 integration.
- Provided basic user management with roles for Reviewer and Approver.
- Established core dependencies including wkhtml2pdf, Pydantic 2, and Pydantic email validator.
- Licensed under GNU LGPL-3.0.

## Changes 20.0.1.72.0 (Demo Quotations: prices close to the real one)

- **Demo Quotations** prices are random within 4 % of a reference price, for each product:
  1. the unit price a vendor quoted itself on the requisition (sent, not cancelled, not a demo
     quotation; the lowest of several);
  2. else the product's cost;
  3. else 1,200 USD, per ton for a product bought by weight, else per the requisition's unit.
  The vendors' price lists are no longer used.
- The reference is converted to the requisition's unit and to each vendor's currency, at today's rate.
- Every demo quotation has its own price, also after several clicks. One is at least 1.5 % below the
  reference, in CFR, CIF or DAP (never FOB or EXW, where the freight comes on top), so the vendor's own
  quotation is not the lowest offer (L1) and accepting it asks why.

## Changes 20.0.1.70.0 (CS approved: the managers told to accept)

- A CS approved by every step (or with no step) emails the Procurement Managers who decide (not
  who raised the requisition), template *CS Approved: Accept a Quotation* with its quotations and
  the PDF, and gives each a Quotation Acceptance activity on the requisition (the one from the
  recommendation brought up to date). Test: `test_approved_tells_the_managers`.

## Changes 20.0.1.69.0 (Send CS for Approval: the requisition's button)

- **Send CS for Approval** is a button on the requisition, shown once quotations are recommended
  (hidden while a CS waits for approval or once one is approved): it sends the CS of the
  recommended quotations, nothing to select. The quotation list's *Actions > Send CS for
  Approval* is removed; *Print > Comparative Statement* stays, and the requisition's
  *Comparative Statement* button now prints the PDF only (no version).
- Nothing is printed when sending: a success message says the CS went for approval and which
  approver was emailed (the next ones are emailed when their step comes).
- A CS waiting for approval refuses a new one (any selection) until it is approved or rejected.
- The approvers are emailed (template *CS Approval Request*, the CS PDF attached) when their step
  comes, whatever their notification preference; before, only an activity was scheduled, which
  emails a user only when they receive notifications by email (the demo managers: in Odoo).
- Tests: `test_send_emails_approver_no_print`, `test_pending_refuses_a_new_version`,
  `test_requisition_print_button_prints_only`.

## Changes 20.0.1.68.0 (the vendor's terms stay on the purchase order; usance days only)

- The purchase order made from a vendor's quotation (a requisition's, being approved, confirmed or
  locked) keeps what the vendor gave: partner, currency, Incoterm, payment terms, LC type and
  tenor, offer details, lines (product, quantity, unit, price, discount, taxes, description) are
  read-only in the form and refused on the server for the procurement team (an alert says to ask
  the vendor for a revised quotation). The planned dates still move with the receipts (Odoo writes
  them), and a receipt of a product not on the order still adds its line (`bypass_move_update`).
  Test: `test_accepted_po_keeps_vendor_terms`.
- Portal quotation: the tenor (days) is asked only for a usance LC (shown, required) and hidden
  for an LC at sight or no LC (`portal.js`); a usance LC without its days is refused on save.

## Changes 20.0.1.67.0 (the vendor lock does not stop a new quotation's lines)

- A quotation created with its requisition and lines in one go (not as superuser) was refused by
  the vendor lock of 20.0.1.58.0, which is meant for changes to an existing quotation. The
  create now runs with `vb_allow_vendor_edit`, and the records come back without it. Found by
  `standardmh_import_lc`'s test of the requisition's Accept with PO approval on.

## Changes 20.0.1.66.0 (no CS sent for approval twice)

- *Actions > Send CS for Approval* (`action_vb_send_cs_for_approval`) refuses:
  - when the requisition's CS is already approved (*already approved: no need to send it for
    approval again*; Print > Comparative Statement prints it);
  - when the same CS already waits for approval (it names whom it waits for).

  A changed selection after a rejection still makes a new version. Test
  `test_cs_approval.test_send_again_refused`.

## Changes 20.0.1.65.0 (Accept asks first)

- The manager's *Accept* asks for confirmation first: the quotation becomes the requisition's
  purchase order, the other quotations are cancelled and their vendors told they were not
  selected, and this cannot be undone. The confirmation comes before the justification wizard
  for a quotation that is not L1.

## Changes 20.0.1.64.0 (the CS badge opposite the number)

- The CS approval badge sits on the requisition number's line, at its right (top right of the
  form). The title row takes the form's width (`mw-100`) and does not wrap. When the Accepted or
  Rejected ribbon is in the corner, the badge leaves room for it.

## Changes 20.0.1.63.0 (CS approval as a badge on the requisition)

- Under the requisition's number, a badge shows its latest Comparative Statement's approval:
  *CS awaiting approval* (amber) with the CS (REQ… / CS vN) and whom it waits for, *CS
  approved* (green) or *CS rejected* (red). This is a badge only: the requisition's stages are
  unchanged.
- `supplies.rfp.vb_cs_status` / `vb_cs_last_id` / `vb_cs_waiting_for`, from the latest CS
  version that is not superseded. Test `test_cs_approval.test_cs_status_badge`.

## Changes 20.0.1.62.0 (CS: Print menu, Actions > Send CS for Approval)

- **Print > Comparative Statement**: the PDF of the selected quotations, nothing kept nor sent
  for approval (`action_vb_print_cs`, server action `action_server_print_cs_pdf`, binding
  `report`). Once accepted it gives the approved CS.
- **Actions > Send CS for Approval** (was *Comparative Statement (CS)*): the CS kept as a version
  of the requisition's CS and sent to the CS approval steps, its PDF downloaded
  (`action_print_comparative_statement`). The quotations list has no *Comparative Statement*
  button any more. The requisition's own CS button does what Send CS for Approval does.
- Both: recommended quotations of one requisition only (`_vb_check_cs_quotations`), for
  Procurement Officers and Managers (`group_ids`).

## Changes 20.0.1.61.0 (Recommend asks first)

- *Recommend* asks for confirmation first: once recommended, quotations cannot be added to or
  removed from the recommendation, and it goes straight to the approval process.

## Changes 20.0.1.60.0 (after the recommendation: Recommended button, CS of the recommended)

- Once the requisition is recommended (Recommendation, Accepted) the quotations list has no
  *Recommend* button: `action_view_all_rfq` puts `vb_recommended` in the context, and the button
  reads `context.get('vb_recommended')`.
- A **Recommended** smart button on the requisition (`vb_recommended_count`,
  `action_view_recommended`) lists the recommended quotations only, to compare, print their CS
  and accept one.
- The **Comparative Statement** shows recommended quotations only. Selecting a quotation that is
  not recommended and printing the CS is refused, and the message names it. The requisition's
  CS button and its AI summary take the recommended quotations (`_cs_quotations`).
- Tests: `test_procurement_rules.test_recommended_only_after_recommending` and
  `test_cs_approval.test_recommended_only`. The CS tests recommend two quotations.

## Changes 20.0.1.59.0 (score before recommending)

- *Recommend* in the requisition's quotations is refused while one of the selected quotations has
  no score from the officer (*Your score* is 0). The message names the unscored ones; the
  requisition stays open and nothing is recommended. Score them, then recommend.
- Test `test_procurement_rules.test_score_before_recommending`. The other tests score before
  they recommend.

## Changes 20.0.1.58.0 (what the vendor gave is read-only for the procurement team)

- While a requisition's quotation is compared (`vb_vendor_locked`: `rfp_id`, state RFQ / RFQ
  sent), the PO form makes read-only what the vendor gave on the portal:
  - vendor, currency, payment terms, delivery date;
  - Incoterm and its location, LC type and tenor;
  - lead time, offer validity, mill, port of loading;
  - terms and conditions, and the lines (and the claim tolerance, `standard_group_demo`).
  A notice says the vendor changes them with Edit on the portal.
- The server refuses it too: `purchase.order.write` on those fields (`VB_VENDOR_FIELDS`), and
  the lines' create, write (`VB_VENDOR_LINE_FIELDS`) and unlink. The portal and Demo Quotations
  write as superuser. Once the order is confirmed it is the team's, as in Odoo.
- A manager's *Choose* / *Clear* in Compare still clear quantities (context
  `vb_allow_vendor_edit`), and each quotation's chatter says who cleared which products.

## Changes 20.0.1.57.0 (Compare: Incoterm, LC, payment terms)

- Compare (the line-by-line comparison) shows each quotation's **Incoterm**, **LC Type** and
  **Payment Terms** (optional columns, shown), and the **LC Tenor** (optional, hidden). The view
  for managers and the officers' view-only one both have them.
- They are fields of the line: `purchase.order.line.vb_incoterm_id`, `vb_lc_type`,
  `vb_lc_tenor_days`, `vb_payment_term_id`, related to the quotation and stored so they can be
  grouped.
- Search: by Incoterm, Payment Terms and LC Type. Filters *LC at sight*, *Usance LC* and *No LC*.
  Group by Incoterm, LC Type or Payment Terms. All of this is on the PO lines' search view, so
  it also applies to other PO line lists.

## Changes 20.0.1.56.0 (delivery date not later than the required date)

- On the portal quotation form the vendor's delivery date cannot be later than the requisition's
  required date. The date field has that maximum, and the hint says so.
- The server checks it too: saving or sending the form, and *Send for review* of a draft
  (`purchase.order._vb_check_delivery_date`, from `_vb_vendor_confirm`). The error gives both
  dates in the user's format.
- Demo Quotations never deliver after the required date: the date is capped and the lead time
  follows.

## Changes 20.0.1.54.0 (Demo Quotations on the right, Compare for officers)

- The requisition's **Demo Quotations** button is the last one of the header, at the right end
  of the button bar, next to the status bar (`static/src/scss/requisition_form.scss`: the bar
  takes the free room when the button is there).
- **Compare** (the requisition's quotations, two or more selected) is open to Procurement
  Officers too, not only to Managers. Since 20.0.1.55.0 officers only view it: their comparison
  is `purchase_order_line_compare_view_only`, with no *Choose* / *Clear* and no quantities edited.
  `purchase.order.line.action_choose` and `action_clear_quantities` refuse them on a
  requisition's quotations. Managers keep Odoo's comparison.

## Changes 20.0.1.53.0 (demo mode: Demo Quotations)

- **Demo mode** (Settings > Procurement > Demo, per company, `res.company.vb_demo_mode`). Open
  requisitions (Approved / Reopened) get a **Demo Quotations** button for Procurement Officers.
- One click makes **5 vendors' quotations**, sent for review as from the portal: a version, sent,
  the vendor following them. The requisition's Quotations count, the comparison, the scores, the
  CS and the approval then work as with real quotations. There is no reviewer email; a summary
  goes in the requisition's chatter. Each click adds 5 more vendors.
- **Vendors**: those of the requisition's category without a quotation on it yet, mixed. Where
  there are fewer than 5, demo vendors are made for it: China, Malaysia and Bangladesh names from
  the registration demo (`utils/demo_data.py`). Abroad they quote in USD.
- **Each quotation**:
  - Prices spread around the reference: the vendor's price list for the product, else any
    vendor's, else the product's cost or price. The factors are 0.93 to 1.09, so there is an L1
    and a dearest offer.
  - From abroad: CFR, CIF or FOB, an LC at sight or usance (90/120/180 days), a port of loading,
    and no VAT. An FOB offer adds a sea freight charge.
  - Local: EXW or DAP and one of the company's payment terms.
  - Lead time, offer validity, mill, warranty, and sometimes the vendor's own specification.
- Demo quotations are marked (`purchase.order.vb_is_demo`, the *Demo* column of the comparison).
  Vendors still quote by hand on the portal next to them.
- Settings > Procurement is now VendorBid's page; `standardmh_import_lc` adds its PO and LC
  blocks to it.

## Changes 20.0.1.52.0 (PO form: LC & Import tab, requisition smart button)

- PO form: a **LC & Import** tab after Products. *Letter of Credit* has the LC type and tenor
  (and the supplier PI's state, from `standardmh_import_lc`). *Shipment* has the Incoterm and
  its location (moved from Other Info), the port of loading (and the C&F agent and the claim
  tolerance, from `standard_group_demo`). Other modules add theirs to the groups `vb_lc_group` /
  `vb_shipment_group`.
- The requisition is a smart button (*Requisition* REQ000x); the field stays hidden in the form.
  The vendor's offer (lead time, validity, mill) stays in the right column.

## Changes 20.0.1.51.0 (no questions tab, fit to screen in its own module)

- The requisition's *Vendor Questions* tab is gone: the vendors' questions and the answers are in
  the requisition's chatter already. A pre-migration removes its view before the update.
- Fit to screen / Normal width moved to its own module, `portal_fit_to_screen` (a dependency);
  the requisition and quotation pages re-lay their blocks on its `portal_fit:change` event.

## Changes 20.0.1.50.0 (Edit takes a sent quotation back, PDFs and questions)

- **Edit** on a sent quotation (the quotation page or the requisition page) takes it back from
  the procurement team: a draft again (`_vb_vendor_withdraw`, noted in its chatter), off the
  requisition's Quotations smart button and count, and off Purchase > Requests for Quotation
  (the action's domain `vb_vendor_confirmed`), until the vendor sends it again. The requisition
  page no longer opens the form of a sent quotation: a card with Edit instead.
- The vendor's quotation PDFs are a smart button on the PO (*Vendor's PDFs*), no longer a field
  in the form; they are attachments of the PO, so `order_document_folder` files them in its
  Documents folder.
- Vendor questions: a *Vendor Questions* tab on the requisition (the messages, newest first)
  instead of the smart button.
- PO form: the vendor's offer terms (LC type, tenor, lead time, offer validity, mill, port of
  loading) in the right column, so both columns are alike.
- *Fit to screen* / *Normal width* on every portal page (requisitions, quotations, orders,
  addresses, documents, My Account...), in the breadcrumb's row (`static/src/js/portal_fit.js`,
  in `web.assets_frontend`): the website's header, the page and the footer all widen. One choice
  for every page, kept in the browser (`vb_layout:fit`); the template `vb_portal_fit_layout`
  (inherits `portal.frontend_layout`) applies it before the page shows, so it does not jump.
  The requisition and quotation pages re-lay their blocks on the `vb:fit` event.
- Migration 20.0.1.50.0 (pre): the old Vendor Questions smart-button view is deleted before the
  update (else the requisition form is validated with it and fails).

## Changes 20.0.1.49.0 (no blink on scroll)

- 20.0.1.48.0 made the header itself sticky and shrank it once stuck. The page below moved up, the
  browser's scroll anchoring moved the scroll back, the header came unstuck and grew again, and the screen
  blinked. Now the header stays as it is, and a compact copy of it (`.o_vb_headbar`, a sticky bar of
  no height, so it takes no room) fades in at the top once the header's title row is under it.
  `overflow-anchor: none` on the page as well.

## Changes 20.0.1.48.0 (sticky header, full-height chatter, height grip)

- *Fit to screen* widens the breadcrumb too (`portal.portal_layout`'s `div.o_portal.container`).
- The page's header (title, status, total, Edit / Send for review) stays at the top on scroll
  (`.o_vb_head`, sticky). Once stuck it turns compact: the subtitle and the banners hide, the action buttons stay.
  It sits under the website's header when that one is fixed (`--vb-top`, measured on scroll).
- Beside the page, the chatter takes the window's height, but never more than the page. Its title stays in place and the
  messages scroll inside. The side column is as tall as the page, and the chatter is sticky in it.
- The height handle is a grip at the middle of a block's bottom edge (`.o_vb_height_handle`, pointer
  events). It replaces the browser's corner resizer, which CSS cannot move. Blocks side by side in a row have
  no height handle (they take the row's height), and neither do the header and the chatter beside the page.

## Changes 20.0.1.47.0 (fit to screen, chatter beside the page)

- A *Fit to screen* / *Normal width* toggle sits above the requisition form and the quotation page
  (`portal.js`, `o_vb_fit_toggle`). It switches the page and the portal layout's column from
  `container` to `container-fluid`, so the empty space on the left and right goes. The choice is kept in
  the browser for both pages (`vb_layout:fit`). Normal width is the default.
- The questions (chatter) sit beside the page when it is at least 1200 px wide, and under it otherwise,
  as in Odoo's own forms: the page's blocks are wrapped in `.o_vb_main` and the chatter in
  `.o_vb_side`. A container query on `.o_vb_fb` places them, so zooming the page, a narrower window or
  the toggle each decides the place. Beside the page, the chatter stays in view on scroll (sticky).
- `portal.js?v=20.0.1.47.0`.

## Changes 20.0.1.46.0 (blocks side by side: drag the split)

- When blocks share one row, as on the quotation page (the four date cards, Terms | totals, PDF | Versions),
  a handle in the gap between them drags the split left or right (`portal.js`, `o_vb_col_handle`).
  The other blocks of the row keep their width. Each block keeps at least 20 % of the row.
- The widths are kept in the browser per page (`vb_layout:<path>:w`), next to the heights, and
  *Reset layout* forgets both. When the window is too narrow and the blocks stack, the handles hide and
  the saved widths are not applied.
- `portal.js?v=20.0.1.46.0`, so the browsers and the Odoo.sh CDN load the new script.

## Changes 20.0.1.45.0 (vendor questions in a bubble)

- The vendor's question copied on the requisition is a message (`mt_comment`), not a note. Odoo's
  chatter draws a bubble only for messages, so it now looks like the procurement team's messages.
  The requisition's followers (internal users) are notified, and the vendor never follows the
  requisition (`mail_post_autofollow=False`). Below the question: "On quotation P000xx · reply to
  this message to answer the vendor".
- Migration 20.0.1.45.0 turns the older copies (notes) into messages; nothing is sent again.

## Changes 20.0.1.44.0 (answers from the requisition reach the vendor)

- *Send message* on the requisition (not *Log note*) goes to the vendor who asked, on its
  quotation, the vendor's only thread (`supplies.rfp.message_post`). It goes to the vendor whose question copy
  the message replies to, or to the only vendor who asked. With several vendors and no reply, it
  goes to nobody, and a note links their quotations to answer from. Attachments are copied.
- `purchase.order.vb_has_questions` marks a quotation whose vendor wrote. A *Vendor Questions*
  button on the requisition opens those quotations, drafts included.
- Migration 20.0.1.44.0 flags the quotations that already had vendor messages and makes their
  vendors followers.

## Changes 20.0.1.43.0 (resizable blocks)

- On the vendor's requisition and quotation pages every block (card) can be made taller or shorter
  with its corner handle (scrolling inside when shorter). The heights are kept in the browser, per
  page (`localStorage`); *Reset layout* forgets them. Height only: a width change would break the
  columns. `portal.js` is loaded on the quotation page too.

## Changes 20.0.1.42.0 (portal fixes and look)

- `portal.js` is loaded with `?v=<version>`: browsers and the Odoo.sh CDN kept the old file (line
  totals stayed 0.00, *Add a charge* did nothing). Bump the `?v=` with the file.
- A vendor's message on its quotation (a question) is copied as a note on the requisition, with
  a link to the quotation. The requisition's creator and reviewer get one "Answer the vendor's
  question" activity on the quotation; the vendor follows the quotation, so the answer reaches it.
- The requisition and quotation pages are styled after Facebook, in the website palette's colours
  (`vb_portal_quotation_style`, scoped to `.o_vb_fb`; `--o-color-1` and `--o-color-3`, the tints mixed
  with `color-mix`, Facebook's blue only without a palette): a light page, white cards, block and
  column headers in the primary colour with white text (as Facebook's logo), one band per product, the unit price and line total columns tinted,
  the quantity as a pill, a "Your offer" badge, and the totals in a box.
- An empty specification on an edited quotation lost its field: QWeb drops an element whose `t-out` is
  False. Write `or ''`.

## Changes 20.0.1.41.0 (more of the vendor's offer)

- The vendor gives on the portal, all optional: lead time (days, production and shipment),
  offer valid until, manufacturer / mill and port of loading (`vb_lead_time_days`,
  `vb_offer_validity`, `vb_mill`, `vb_port_of_loading` on the PO). They appear on the
  quotation page, the PO, the requisition's quotation list, each version and the CS. They are
  part of the CS fingerprint, so a change makes a new CS version.

## Changes 20.0.1.40.0 (the vendor's quotation on the portal)

- No Delivery and Tax % columns on the portal any more. A local vendor's lines take the
  product's purchase taxes, an import none. The `delivery_charge` field stays for older quotations.
- On each product line the vendor writes its own specification when its product differs from
  the requirement (`purchase.order.line.vb_vendor_spec`): shown on the portal, the PO lines and
  each version.
- Charges under the product lines (freight, marine insurance, inland transport, packing,
  documentation, other): lines of the service *Quotation Charge* (`vb_charge_type`), with
  Subtotal (products), the charges and Total. They count in the total and the CS. A quoted
  freight or insurance charge replaces the landed-cost estimate of the Incoterm.
- Save draft / Send for review: a portal quotation is the vendor's draft
  (`vb_vendor_confirmed` False), outside the requisition's quotations, until the vendor sends
  it. The reviewer is emailed then. A POST without the button (an older form) sends it at once.
- The vendor edits the same quotation (the form prefilled) until it is recommended, accepted or
  cancelled, or the requisition closes. Edit from the quotation page.
- Versions: every save or PDF upload is a new version (v1, v2...) with a snapshot of its lines,
  terms and total (`vb.quotation.version`, the PO's *Vendor Versions* tab, and the portal page).
- Quotation PDF: uploaded with the form or from the quotation page, each upload a revision
  (`vb_quotation_pdf_ids`, PDF only, up to 10 MB, posted in the chatter).
- Questions: the vendor asks the procurement team from the requisition page and the quotation page (portal
  chatter of its quotation; a question before quoting opens an empty draft). The requisition's
  creator and reviewer follow the quotation, so they get the questions.

## Changes 20.0.1.39.0 (recommendation, CS and approval in order)

- The officer scores, selects quotations and recommends them (the call for quotations closes).
  Recommending a requisition already recommended says so (it is recommended again only after a
  rejected CS); a new recommendation replaces the earlier selection.
- The Comparative Statement is printed once quotations are recommended (the button is hidden
  before; the list's button and the Actions menu say to recommend first), then goes through the
  CS approval steps.
- A rejected CS sends the requisition back to Closed, its recommendation undone, and gives the
  officer who printed it a "Recommend again" activity: recommend, print, approval again.
- After the manager accepts a quotation (on an approved CS) no more approval: the approved CS is
  printed again with that quotation marked **Approved**; Print gives that CS, no new version.

## Changes 20.0.1.38.0 (review of 4 Dec 2026)

- Invitation email: required date, Incoterm, items and quantities, and a button to the
  requisition on the portal.
- Only a Procurement Manager accepts a quotation (checked on the server too); the officer scores
  and recommends.
- Accepting a quotation that is not the lowest offer (L1) asks for a justification, kept on the
  requisition (*Why not the lowest offer*) and in its chatter.
- Printing the Comparative Statement closes an approved / reopened requisition (no more quotes);
  since 20.0.1.39.0 the CS comes after the recommendation, which closes it.
- System score against the requisition's other quotations: price (normalised landed cost) 45,
  delivery date 25, credit (usance LC tenor or payment days) 15, warranty 15; the breakdown and
  L1 in the quotation list.
- Landed Cost (normalised): the total in the company currency plus the estimated marine
  insurance (CFR, CPT, FOB, FCA, EXW) and freight (FOB, FCA, EXW), rates on the company form
  (Procurement page).
- An LC type on the quotation sets the payment term (LC at sight, Usance LC N days) unless the
  term picked has the same days.
- Imports (a vendor abroad): no VAT on the quotation or the PO lines, the portal's tax field
  replaced by "No VAT (import)"; a local vendor's tax %: a purchase tax, price excluded.
- Labels: requisition Total (tax excl.) with its currency, quotation totals tax incl., no sum on
  the company-currency column; the portal counts the days until the required date.

## 20.0.1.71.0

- The requisition's quotations list: the number (*Quotation / PO*) opens the quotation, or the purchase
  order it became. On the vendor's portal, an accepted quotation links to its purchase order.
