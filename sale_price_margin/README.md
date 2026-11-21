# Sales Price from Cost (`sale_price_margin`)

Select products or product variants. Then **Action > Update Sales Price**, and enter a margin
between 1 and 100 %. The new sales price is cost x (1 + margin), rounded to the Product Price
precision.

- **A product with one variant**: the new price becomes its **Sales Price**.
- **A variant of a product with several variants**: Odoo keeps one Sales Price per template, so
  its variants cannot each have their own. The new price becomes a **fixed price rule** for that
  variant on the chosen pricelist. An existing rule for the variant is updated: fixed price, no
  dates, minimum quantity up to 1. Otherwise a new rule is created. The default pricelist is the
  first one, the pricelist customers get. For Standard Group that is the "Standard Group Price
  List".
- **A product without a cost**: skipped. The notification says how many were skipped.
- **Currency**: the cost is in the company currency. It is converted when the pricelist's
  currency differs.

The action is shown to Sales Administrators only. The Sales Price column of the variant list
shows the template's shared price, so check a variant's own price on the pricelist (or on a
quotation).
