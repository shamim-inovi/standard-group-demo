# Sales Price from Cost (`sale_price_margin`)

Select products or product variants. Then **Action > Update Sales Price**, and enter a **Markup %**
between 1 and 100. The new sales price is cost x (1 + markup), rounded to the Product Price
precision.

- **Every product and variant gets it as its own Sales Price** (`lst_price`). In Odoo 20 each
  variant stores its Sales Price, so the variants of a product with several variants each get
  their own. A product with one variant also gets it as the product's Sales Price.
- **A product without a cost**: its Sales Price becomes **0**. The notification says how many.
- **Currency**: the cost is converted to the product's currency when they differ.

The action is shown to Sales Administrators only.

Odoo recomputes a variant's Sales Price (template Sales Price + attribute extra prices) when the
product's Sales Price or an attribute's extra price changes: run the action again after that. A
pricelist rule with a fixed price for the product (e.g. the carton prices on the "Standard Group
Price List") still wins on a quotation with that pricelist.
