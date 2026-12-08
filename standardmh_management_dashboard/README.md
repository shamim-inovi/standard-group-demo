# StandardMH Management Dashboard

FR-57: one dashboard for management in Odoo's **Dashboards** app, *StandardMH > Management*,
for the sales, purchase and procurement managers.

| Scorecard / table | Source |
|---|---|
| Open pipeline (BDT), open opportunities; pipeline by stage (chart and table) | `crm.lead`, opportunities still pending |
| Open export LCs, maturing in 30 days (BDT); the list of those maturing | `sale.order` with a back-to-back LC (`bd_proforma_invoice`), export status not Paid |
| Open import LCs, maturing in 30 days (BDT); the list | `purchase.import.lc` (`standardmh_import_lc`) opened, documents received or accepted |
| Bond items with low balance; balances of the active licences | `bond.license.line` (`standardmh_bond_license`): remaining % under the item's Low Balance % |
| Supplier on-time delivery (overall and per vendor) | Odoo's `vendor.delay.report` (quantity received by the promised date) |
| Accepted price vs CS L1, orders that went to L1; per vendor | `purchase.order` confirmed after a Comparative Statement (`VendorBid`) |
| Open claims (count, value) | 0 until the claim model (NEW-05) exists |

Amounts are in the company currency (BDT): each record's currency converted at today's rate
(`sum_currency`).

Fields added for the dashboard (inheritance only, the other modules' code is not changed):

- `sg_matures_soon` on `sale.order` and `purchase.import.lc`: searchable, the maturity date is
  today or in the next 30 days (a spreadsheet domain is fixed, the flag follows today).
- `sg_low_balance` on `bond.license.line`: searchable, remaining % < Low Balance %.
- On `purchase.order`, stored when confirmed: `sg_cs_id` (the approved CS with the order, else the
  latest), `sg_landed_amount`, `sg_cs_l1_amount` (the CS's lowest normalised landed cost),
  `sg_price_vs_l1_pct` (averaged per vendor) and `sg_is_l1`.

The spreadsheet is generated: edit `tools/gen_management_dashboard.py` and run it, never the JSON.
A module update writes the dashboard again: a change made in the Dashboards app is lost, so copy the
dashboard to keep one.

When the claim model exists, replace the two `=0` KPIs (Open Claims, Open Claims Value) in the
script with a pivot on it.
