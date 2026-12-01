# Bangladesh Proforma Invoice (`bd_proforma_invoice`)

Odoo 20. A Bangladesh-standard Proforma Invoice (PI) from a Sales Order. It is for a packaging
maker (deemed exporter) selling to garment factories against a local back-to-back LC.

- **Sales Order**: the **Generate PI** button gives the order its PI number (`PI/2026/0001`,
  restarting every year), sets the PI date and prints the PI.
- **Print menu**: **Proforma Invoice (BD)**. A PI without a number prints as "PROFORMA INVOICE
  (DRAFT)". The standard quotation report is unchanged.
- **Export / LC tab** on the order: the PI and LC fields, with defaults taken from the customer and
  the company.
- **Sales > Configuration > LC Documents**: the documents an LC can require.

Depends on `sale` and `stock_delivery`. `stock_delivery` provides the product's HS code.

## PI versions and Send PI

- **Generate PI** gives the number and issues **version 1**: the PDF is kept
  (`sale.order.pi.version`, its attachment) and downloaded. The order changed? **New PI Version**
  issues v2, v3... (same PI number, "Version: v2" printed). The **PI Versions** smart button lists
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
  order, which opens it, and the Export / LC tab (20.0.1.7.0). The Master PI's **Order Lines**
  tab lists the lines of all its orders (product, HS code, quantity, price, amount; 20.0.1.8.0).
- **Actions > Record Back-to-Back LC** (list or form, also a button on the Master PI): the LC the
  customer opened (number, date, opening bank, expiry, value) written on all the selected orders
  at once (one customer only), noted in their chatter. A warning shows when the LC value is not the
  orders' total. **LC Documents**: the LC copy (and amendments) uploaded there is attached to each
  order and its Master PI (chatter); with Order Document Folders, it lands in each order's
  Documents folder too.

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
| `sale.order` | `btb_lc_number`, `btb_lc_date`, `btb_lc_amount` | Char, Date, Monetary | The back-to-back LC received (the amount is the whole LC's) |
| `sale.order` | `country_of_origin_id` | Many2one `res.country` (default Bangladesh) | Country of origin |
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
