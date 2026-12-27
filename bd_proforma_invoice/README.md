# Bangladesh Proforma Invoice (`bd_proforma_invoice`)

Odoo 20. A Bangladesh-standard Proforma Invoice (PI) from a Sales Order. It is for a packaging
maker (deemed exporter) selling to garment factories against a local back-to-back LC.

- **Sales Order**: the **Generate PI** button gives the order its PI number (`PI/2026/0001`,
  restarting every year), sets the PI date and prints the PI.
- **Print menu**: **Proforma Invoice (BD)**. A PI without a number prints as "PROFORMA INVOICE
  (DRAFT)". The standard quotation report is unchanged.
- **Proforma Invoice tab** on the order: the PI's fields and the LC terms it asks for, with defaults taken from the customer and
  the company.
- **Sales > Configuration > LC Documents**: the documents an LC can require.

Depends on `sale` and `stock_delivery`. `stock_delivery` provides the product's HS code.

## PI versions and Send PI

- **Generate PI** gives the number and issues **version 1**: the PDF is kept
  (`sale.order.pi.version`, its attachment) and downloaded. **Generate PI** again
  issues v2, v3... (same PI number, "Version: v2" printed) only when anything printed on the PI
  changed (20.0.1.15.0: a fingerprint of the printed texts and logo, kept on the version, so the
  company's, banks', customer's and products' details count too); nothing changed,
  the latest version is printed again. The **PI Versions** smart button lists
  them, with their total, who issued them, a "What Changed" note and their PDF.
- **Send PI**: choose the version (the latest by default, a warning for an older one), then the
  email composer with that version's PDF attached and its total in the text.
- The Print menu's Proforma Invoice (BD) still prints the order as it is now (not kept).
- The kept PDF is downloaded as a report (*Proforma Invoice Version*, reusing the version's
  attachment, not printed again), so the order's form reloads at once with its PI number, date
  and PI Versions button (20.0.1.6.0; before, a download URL in the same tab left the form as
  it was, as if the PI had only been printed).

## Master PI and back-to-back LC (several orders)

- **Sales > Orders, list, select orders > Actions > Create Master PI**: one Proforma Invoice
  (`sale.master.pi`, numbered from the same PI sequence) for several orders of one customer, in one
  currency. Each order links to it (`master_pi_id`, once only). The PI prints the lines under a
  heading per order; the header joins the orders' references; the terms are the first order's,
  with every order's export LC and UD. **Sales > Orders > Master PIs** lists them.
  Each merged order shows its Master PI: a **Master PI** smart button (its PI number) on the
  order, which opens it, and the Proforma Invoice tab (20.0.1.7.0). The Master PI's **Order Lines**
  tab lists the lines of all its orders (product, HS code, quantity, price, amount; 20.0.1.8.0).
- **Record Back-to-Back LC** (button on the order, the Master PI and the LC; Actions menu of the
  orders list): the LC the customer opened, recorded on the **Export LC** record of the orders (see
  below), one for all of them, noted in their chatter. A warning shows when the LC value is not
  the orders' total. **LC Documents**: the LC copy (and amendments) uploaded there goes on the LC,
  and a copy on each order and its Master PI (chatter); with Order Document Folders, it lands in
  each order's Documents folder too.

## Deemed export: tax, maturity, PI and Mushok details

- **Zero-rated VAT**: the lines of a deemed export order take the company's *Deemed Export Tax*
  (company form; empty: the Bangladesh chart's "0 Export") in place of the products' taxes. A local
  sale keeps them.
- **Maturity**: acceptance date + the LC tenor; a payment term without LC terms: its own days
  (e.g. 90 days) from the acceptance.
- **PI**: the beneficiary's BIN, Bond License and ERC, the banks and SWIFT always printed ("-" when
  empty); delivery date (commitment date, else the expected date) and place of delivery (the
  delivery address) in the terms; the delivery charge line not counted in the total quantity.
- **Mushok 6.3**: in the company currency (BDT) at the invoice's rate, "In words" in BDT, the
  invoice currency as a reference line; refused (Generate and Print) without the seller's and the
  buyer's BIN; the vehicle from the deliveries (*Vehicle Type & No* on the delivery), the
  designation from the user's *Job Position* (user form).

## Deemed export flow (customer PO to payment)

- Each document uploaded on the order (customer PO), its LC (LC, UD, UP) or on the invoice
  (Mushok 6.3) is also posted as a note with a copy of the file (a file of the record, not of its
  field), so it is found with the record's attachments and, with Order Document Folders, filed in
  the order's Documents folder. The same content is copied once.

**Sale Type** on the order (*Deemed Export*, *Direct Export*, *Local Sale*), by default the
customer's. For a deemed export:

1. **Documents asked for in turn**: an *Upload Document* activity (to the salesperson) for each
   document when it is due, marked done as soon as its file is there; the customer PO on each
   order (one for all the orders of a Master PI, on the Export LC or on any of them), the LC, the UD
   and the UP **once, on the Export LC** (any can be uploaded earlier):

   | Document | Asked for when | Deadline |
   |---|---|---|
   | Customer PO (no in *Customer Reference*, date, file) | the order is a deemed export | 3 days |
   | Back-to-back LC copy | the LC record is opened (PI, Master PI or confirmation) | PI date + LC opening days (else 7 days) |
   | UD copy | the LC copy is uploaded | 7 days |
   | UP (Utilization Permission), collected by the seller | the UD copy is uploaded | 7 days |
   | Mushok 6.3, one per invoice (on the invoice, Other Info) | the invoice is posted | the invoice date |

2. **Mushok 6.3** (VAT tax invoice, rule 40 of the VAT and SD Rules 2016, issued by the seller):
   upload the one from your VAT software, or click **Generate Mushok 6.3** on the posted invoice:
   numbered (`MUSHOK/2026/00001`, sequence `account.move.mushok.bd`), printed in the NBR format
   (seller and buyer BIN, vehicle, the 11 columns: value, SD, VAT, total) and kept on the invoice.
   Print menu: *Mushok 6.3 (VAT Tax Invoice)*. Its labels are in the company's **Mushok 6.3
   Language** (Company > Export / LC tab): Bangla and English (default), Bangla or English. The
   Bangla font (Noto Sans Bengali, SIL OFL 1.1, `static/src/fonts`) ships with the module, so the
   PDF does not depend on the server's fonts.
3. **Status** of the **Export LC** (shown on the orders list too): *Documents Pending* > *Ready to
   Send* > *Sent to Buyer* > *Accepted* > *Paid* (all the invoices of its orders paid), with
   *Amendment Requested* when the buyer asks for a change. Ready when the LC, UD and UP copies are
   there and **every order** has its customer PO (one covers a Master PI), its whole delivery and its whole invoice, each
   invoice with its Mushok. The LC lists what is missing, after the order's number.
   - A delivery closed without a backorder is whole; a backorder still open is not.
   - A consolidated invoice counts for all its orders, and is sent once. A fully refunded invoice
     does not count: the order needs a new one.
   - A cancelled order stays listed and does not count.
   - A file that cannot be merged (Word, a damaged or protected PDF) is kept, and listed as missing.
4. **Send Documents** on the LC: one PDF, kept on the LC (each sending keeps its own), of the
   Master PI (or the orders' latest PI versions), the customer POs, the LC, the UD and the UP, the
   **Delivery Challan** and the **Packing List** of every delivery, every invoice, every Mushok
   and the posted shortage credit notes (images are converted to PDF pages), in the email
   composer to the buyer. A copy goes on each order. Sent, the LC waits for the buyer, and no
   order joins or leaves it (unless the buyer asks for an amendment).
5. **Buyer Accepted** (the acceptance date) or **Amendment Requested**: of the *Documents* (what
   to amend; send again once fixed), or a *Quantity mismatch*: what the buyer received, line by
   line (the delivered quantity by default). The shortage goes in the amendment text, on the
   order lines (*Received by Buyer*, *Short Received*) and, if asked, in a **draft credit note**
   at the order's prices, one per short order (*Shortage Credit Notes* on the LC and the order). The credit note is not
   linked to the order lines (that would make them invoiceable again) but to the order and to its
   last invoice; the documents wait until it is posted, then go again with it. The **maturity date** comes from the LC's type (else the payment term's): the acceptance date for an LC
   at sight, else its tenor from the acceptance date or the last delivery date.

### Export LC (Sales > Orders > Export LCs, `sale.export.lc`)

One record per LC, for one order (its own PI) or several (a Master PI); an order has one LC
(`sale.order.export_lc_id`). It is **opened before the LC arrives**, without a number, with the PI,
the Master PI or the confirmation of a deemed export order, and deleted when no order needs it any
more and nothing is in it. *Record Back-to-Back LC* fills it: number, date, type and tenor, value,
banks, expiry, tolerance, the LC copy and its amendments.

- The orders of a Master PI share one LC: their waiting records are merged (files and chatter
  kept); two different LC numbers are refused. The same number recorded for another order of the
  buyer adds that order to the LC.
- Filters: *Delivered, LC Not Received*, *LC Not Received*, expiry (30 days, expired, by month);
  search by buyer, order, Master PI, bank. No LC never blocks a delivery.
- *Create Master PI* opens the form of the LC, to fill it at once or leave it empty (nothing is
  required); a number typed there fills the empty terms as the PI asks for them.
- Smart buttons: *Export LC* on the order and the Master PI (*Record Back-to-Back LC* in their
  header until it is received); on the LC, its orders, PI (the Master PI or the PI versions),
  deliveries and invoices. The order's tab is *Proforma Invoice*: what the PI prints (the LC terms
  asked there stay as they are when the LC arrives).

### Delivery Challan and Packing List

Print menu of a delivery (`stock.picking`): **Delivery Challan (BD)** and **Packing List (BD)**,
a generic Bangladesh format until the client's samples come. Both: the company (logo, address,
BIN, Bond License), the buyer (address, BIN, Bond License), the challan no and date, the sales
order, customer PO, PI (or Master PI), back-to-back LC, end buyer, export LC, vehicle and driver.

- **Challan**: SL, goods (with the order line's description), HS code, unit, order qty,
  delivered qty, bundles (e.g. 200 x 25 + 10 loose); the receipt note and three signatures
  (prepared by, authorized, received by the buyer with seal and date).
- **Packing List**: quantity, pcs per bundle, bundles, loose, net weight (the product's weight),
  volume; total packages, net and gross weight (the delivery's *Gross Weight*, else the net).

The bundle is the product's **packaging** (Odoo 20: a unit in `uom_ids` of the same family, larger
than the move's unit, e.g. *Bundle (25 pcs)* on the Carton Box). Without one, no bundles.

## What Odoo already has (reused, not duplicated)

| Need | Existing field |
|---|---|
| BIN (company and customer) | `vat` (Tax ID). For Bangladesh it is labelled **BIN** (`res.country.vat_label` of `base.bd`). |
| TIN, Bond License, ERC, IRC | Odoo 20 **additional identifiers** (`res.partner.additional_identifiers`, keys `BD_TIN`, `BD_BOND`, `BD_ERC`, `BD_IRC`). They are synced to contacts, and the Char fields below read and write them. |
| SWIFT code | `res.partner.bank.bank_bic` |
| Bank name and branch address | `res.partner.bank.bank_name` and its address (`street`, `city`, ...). Odoo 20 has no `res.bank`, so every "bank" field is a `res.partner.bank` account. |
| HS code | `product.product.hs_code` (from `stock_delivery`). Shown on the order line as a related field. |
| Payment term, currency | `sale.order.payment_term_id`, `currency_id` (from the pricelist: use a USD pricelist) |
| Carton specification (size, ply, paper GSM) | The product's variant attributes (e.g. Ply, Size, Paper Grade): in the variant's name, printed on the PI. No extra fields. |
| Customer reference | `sale.order.client_order_ref`, printed as "Your Ref" |
| Amount in words | `res.currency.amount_to_text()` |

## New fields

| Model | Field | Type | Purpose |
|---|---|---|---|
| `res.partner` | `bd_tin` | Char (identifier `BD_TIN`) | TIN |
| `res.partner` | `bd_bond_license` | Char (identifier `BD_BOND`) | Bond License no |
| `res.partner` | `bd_erc` | Char (identifier `BD_ERC`) | ERC no |
| `res.partner` | `bd_irc` | Char (identifier `BD_IRC`) | IRC no |
| `res.partner` | `lc_opening_bank_id` | Many2one `res.partner.bank` | The customer's preferred LC opening bank (their account) |
| `res.partner` | `lc_document_ids` | Many2many `lc.required.document` | The customer's default required LC documents |
| `res.company` | `bd_tin`, `bd_bond_license`, `bd_erc`, `bd_irc` | Char (related to the company's partner) | The company's registrations (Export / LC tab) |
| `res.company` | `factory_address` | Text | Factory address, printed under the office address |
| `res.company` | `lc_advising_bank_id` | Many2one `res.partner.bank` | The default advising (beneficiary's) bank account |
| `res.partner.bank` | `branch_name` | Char | Branch |
| `res.partner.bank` | `routing_number` | Char (9 digits, checked) | Bangladesh Bank routing number |
| `account.payment.term` | `lc_type` | Selection: at sight / deferred-usance | Makes the term an LC payment term |
| `account.payment.term` | `lc_tenor_days` | Integer | Usance days |
| `account.payment.term` | `lc_tenor_basis` | Selection: date of acceptance / delivery date / challan date | What the tenor counts from |
| `sale.order.line` | `hs_code` | Char, related `product_id.hs_code` | HS code column on the lines and the PI |
| `sale.order` | `pi_number` | Char, readonly | PI number (sequence `sale.order.proforma.bd`) |
| `sale.order` | `pi_date` | Date | PI date |
| `sale.order` | `end_buyer_id` | Many2one `res.partner` | End buyer (the garment exporter's foreign buyer) |
| `sale.order` | `export_lc_number`, `export_lc_date` | Char, Date | Export LC / contract no and date |
| `sale.order` | `buyer_order_ref` | Char | Style / order ref |
| `sale.order` | `ud_number`, `ud_date` | Char, Date | UD (Utilization Declaration) no and date |
| `sale.order` | `lc_opening_bank_id` | Many2one `res.partner.bank` | Applicant's bank (default: the customer's) |
| `sale.order` | `lc_advising_bank_id` | Many2one `res.partner.bank` | Beneficiary's bank (default: the company's) |
| `sale.order` | `lc_open_days` | Integer | LC to be opened within X days of the PI date |
| `sale.order` | `delivery_lead_days` | Integer | Delivery within X days of LC receipt |
| `sale.order` | `lc_expiry_date` | Date | LC expiry date |
| `sale.order` | `lc_tolerance` | Float (%) | Quantity / value tolerance |
| `sale.order` | `partial_delivery` | Boolean (default yes) | Partial delivery allowed |
| `sale.order` | `lc_document_ids` | Many2many `lc.required.document` | Required documents (default: the customer's) |
| `sale.order` | `master_pi_id` | Many2one `sale.master.pi` | The Master PI the order is merged into |
| `sale.order` | `export_lc_id` | Many2one `sale.export.lc` | The Export LC. `btb_lc_*`, `ud_file`, `up_*`, `export_*`, `amendment_reason`, `acceptance_date`, `maturity_date` read it (related, not stored) |
| `sale.order` | `country_of_origin_id` | Many2one `res.country` (default Bangladesh) | Country of origin |
| `res.partner` | `sale_type` | Selection | Default Sale Type of their orders |
| `sale.order` | `sale_type` | Selection: Deemed Export / Direct Export / Local Sale | The deemed export flow applies to Deemed Export |
| `sale.order` | `customer_po_date`, `customer_po_file` | Date, Binary | The customer's PO (its number: `client_order_ref`) |
| `sale.export.lc` (new) | `lc_number`, `lc_type`, `tenor_days`, `lc_date`, `amount`, `opening_bank_id`, `advising_bank_id`, `expiry_date`, `tolerance`, `partner_id`, `master_pi_id`, `order_ids` | | The LC |
| `sale.export.lc` | `lc_file`, `ud_file`, `up_file`, `ud_number`, `ud_date`, `up_number`, `up_date` | Binary, Char, Date | Its documents |
| `sale.export.lc` | `export_status` | Selection, computed, stored | Documents Pending ... Paid |
| `sale.export.lc` | `export_stage`, `export_sent_date`, `amendment_reason` | Selection, Date, Text | The buyer's answers |
| `sale.export.lc` | `acceptance_date`, `maturity_date` | Date | Acceptance, and maturity from the LC tenor |
| `sale.export.lc` | `export_documents_id` | Many2one `ir.attachment` | The last document set (PDF) |
| `account.move` | `mushok_number`, `mushok_datetime`, `mushok_vehicle`, `mushok_file` | Char, Datetime, Char, Binary | Mushok 6.3 |
| `res.company` | `mushok_language` | Selection (both, bn, en) | The Mushok 6.3 labels |
| `stock.picking` | `bd_vehicle`, `bd_driver`, `bd_gross_weight` | Char, Char, Float | Vehicle (Mushok, challan), driver (challan), gross weight (packing list) |
| `sale.order` | `buyer_qty_recorded`, `shortage_credit_note_ids` | Boolean, Many2many `account.move` | The buyer's quantities recorded; the shortage credit notes |
| `sale.order.line` | `buyer_received_qty`, `buyer_short_qty` | Float, Float (computed) | What the buyer received; delivered minus received |
| `mail.activity` | `deemed_doc_key` | Char | Which document an activity asks for |
| `lc.required.document` (new) | `name`, `sequence`, `active` | Char, Integer, Boolean | Delivery Challan, Commercial Invoice, Packing List, Truck Receipt, Acknowledgement of Receipt, Beneficiary Certificate (data, `noupdate`) |

Access to `lc.required.document`: internal users can read it, Sales Administrators can manage it.

## The PI (A4 portrait, `web.basic_layout`)

- **Header (first page)**: the logo, then the company name, office and factory address,
  phone/email, BIN, Bond License and ERC.
- **Title**: "PROFORMA INVOICE".
- **Applicant**: the customer's name, address, BIN and Bond License. Next to it: PI no and date,
  our ref, your ref, end buyer, style/order and currency.
- **Banks**: the applicant's bank (bank, branch, address, SWIFT) and the beneficiary's bank (A/C
  name and no, bank, branch, address, routing no, SWIFT).
- **Lines**: SL | Description (the product, with its variant attributes, e.g. "Carton Box (5 Ply,
  400x300x300 mm, Heavy (L200/F120))", and the line description) | HS Code | Qty | Unit | Unit
  Price | Amount, in the order's currency. Then the total and the amount in words.
- **Terms**: built by `sale.order._get_pi_terms()` from the fields that are filled. Partial
  delivery and "The LC must mention the beneficiary's BIN and the HS code" always print.
- **Signature**: "For <company>", with room for the seal, and Authorized Signatory.
- **Footer (every page)**: the PI number and page x of y.

## Tests

Run `--test-tags /bd_proforma_invoice`. The tests cover:
- the identifiers;
- the routing number check;
- the HS code on the lines;
- the order defaults;
- PI numbering;
- the terms;
- the report HTML;
- the views.

## Changes (review of 4 Dec 2026)

- A Master PI merges only the orders of one delivery address.
- Mushok 6.3: whole quantities without decimals; the designation from the user's employee (job
  title), else the user's Job Position; one Mushok number per invoice (partial deliveries).

## Changes (20.0.1.13.0)

- Delivery Challan (BD) and Packing List (BD) on the deliveries, in the buyer's document set in
  place of Odoo's delivery slip.
- Amendment Requested > Quantity mismatch: the buyer's received quantities, the shortage credit
  note.
- Mushok 6.3 in Bangla and English (company setting). The clause reference reads "(ga) and (cha)"
  (গ, চ), as on the NBR form.
- The PI and the new reports: no hairlines around the borderless tables (wkhtmltopdf drew
  Bootstrap's zero-width solid borders).


## Changes (20.0.1.14.0)

- Orders list: **Delivered** ("6,000 / 10,000": the goods' delivered and ordered quantities, not
  the delivery charge, down payments or services) and **Invoiced** ("$ 3,400.00 / $ 8,500.00":
  `amount_invoiced`, taxes included and credit notes deducted, against the total). Green when
  complete, amber when partial; empty on quotations. Invoiced is computed, not stored (not
  sortable). Delivered is stored (`delivery_progress`, `delivered_percent`, 20.0.1.14.1): sorting
  by the column sorts by the delivered percentage (`_order_field_to_sql`), not by the text.

## Changes (20.0.1.16.0 to 20.0.1.19.0): the Export LC record

- The LC, its documents, its status and Send Documents moved from the sales order to
  `sale.export.lc`, once per LC (see *Export LC* above). The order's Export / LC tab is now
  *Proforma Invoice*.
- **Existing data** (`migrations/20.0.1.19.0/post-migrate.py`, at the update): one LC per Master PI, or
  per buyer and LC number; the oldest order's values and files, the others' different ones in the
  LC's chatter with an activity to check them; the status furthest behind. Every value and file is
  then looked up on the LCs: one missing stops the update. The order's old columns and files are
  left in the database (hidden) as a safety copy: remove them only in a later version.

## Changes (20.0.1.20.0)

- The orders of a Master PI share one customer PO: asked for once (one line in the missing list, one
  activity on the LC), uploaded on the Export LC or on any of the orders, and sent once. Without a
  Master PI, each order still has its own.
