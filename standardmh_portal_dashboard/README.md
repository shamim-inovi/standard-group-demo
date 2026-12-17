# Portal Dashboard (`standardmh_portal_dashboard`)

Odoo 20. `/my/dashboard`: a supplier's or a customer's numbers with the company on one portal page,
for a period, instead of going through each portal list. *My Account* has a **Dashboard** card
at the top.

- **Filters**:
  - *Period*: this month, last month, this quarter, this year, last 12 months, all time, or
    custom (from / to).
  - *Show*: supplier and customer, as a supplier, or as a customer. Shown only to a partner who
    is both.
- **As a supplier**:
  - requisitions open to the vendor and its quotations (sent, drafts, recommended, accepted);
  - purchase orders (amount, waiting for a bill, fully received);
  - bills, and what is still due, with the overdue ones;
  - payments to the supplier;
  - proforma invoices, import LCs and claims.

  Each card opens its list where there is one.
- **As a customer**: quotations, sales orders, invoices and what is still due (overdue), and
  payments.
- **Month by month**: ordered, billed or invoiced, and paid, for up to 12 months of the period. It
  is in the supplier's purchase currency (else the company's), other currencies converted at
  today's rate, with the period's totals. Hover a bar for its amount.
- Amounts show per currency. A refund counts negative. Payments count once paid or reconciled.

The numbers are read as superuser and always limited to the portal user's commercial partner
(`child_of`). Optional models (VendorBid's requisitions, `standardmh_import_lc`'s PIs and LCs,
`standardmh_purchase_claim`'s claims) appear when installed. Depends on website, portal,
purchase, sale and account. `standard_group_demo` depends on it.
