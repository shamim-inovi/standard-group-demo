# Sales Price from Cost (`sale_price_margin`)

Select products or product variants. Then **Action > Update Sales Price**, and enter a **Margin %**
between 1 and 99. The new sales price is cost / (1 - margin), rounded to the Product Price
precision: a margin of 30 % on a cost of 70 is a price of 100.

Until 20.0.1.2.0 the % was a markup, cost x (1 + markup). The same % now gives a higher price: 30 was 30 % on the
cost, a margin of 23.08 %.

- **Every product and variant gets it as its own Sales Price** (`lst_price`). In Odoo 20 each
  variant stores its Sales Price, so the variants of a product with several variants each get
  their own. A product with one variant also gets it as the product's Sales Price.
- **A product without a cost**: its Sales Price becomes **0**. The notification says how many.
- **Currency**: the cost is converted to the product's currency when they differ.

## On a pricelist: Action > Update Pricelist (20.0.1.4.0)

The same selection, with a **Pricelist** and a **Margin %**: each product's fixed price on that pricelist becomes
cost / (1 - margin), converted to the pricelist's currency at today's rate and rounded to the Product Price precision.

- **On the pricelist already**: its price is updated (a discount on that variant becomes a fixed price). **Not yet**: it
  is added, for the variant.
- **Prices for a larger quantity, a period or a packaging** stay; the window says how many products have one.
- **A wider rule** (the category, all products) stays for the other products, but the fixed price wins for these: e.g.
  on the "Special Price List", 5 % off the regular one, they no longer follow the regular price. The window says so.
- **A product without a cost** is skipped: its price stays.

Both actions are shown to Sales Administrators only.

Odoo recomputes a variant's Sales Price (template Sales Price + attribute extra prices) when the
product's Sales Price or an attribute's extra price changes: run the action again after that. A
pricelist rule with a fixed price for the product (e.g. the carton prices on the "Standard Group
Price List") still wins on a quotation with that pricelist.
