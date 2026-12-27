# Carton Estimation (`carton_estimation`)

The **Estimation** button on a quotation (draft or sent) or a lead / opportunity estimates a corrugated carton (RSC).

1. **Input**: size L x W x H (mm, inside), ply, liner GSM, fluting GSM, reel width, quantity and
   markup on cost %.
2. **Live result**:
   - a drawing to scale (`models/carton_drawing.py`, SVG): the closed carton (L, W, H) and its
     blank, flat (joint, L, W, L, W panels, flaps, creases, slots, the blank size);
   - the paper cost per kg, liner and fluting: the reel's cost, else (not bought yet) its first
     vendor's price (Purchase tab: the importers, USD per ton) per kg at the exchange rate;
     editable for the estimate;
   - the blank;
   - the reel width and the edge trim;
   - the reel widths compared: blanks across, edge trim, scrap per 100 and cost per carton, the
     least scrap first. That one is the **Suggested** width;
   - the board used;
   - the board g/m²;
   - the carton weight;
   - the materials for 100 cartons;
   - the material cost;
   - the scrap value;
   - the cost and price per carton;
   - the estimated amount.
3. **Insert into Product**: the carton variant is created when it is new. It gets its BoM (for 100
   cartons), weight, internal reference, HS code, its drawing as its image (PNG; a variant with
   an image of its own keeps it) and Cost (Compute Price from BoM; the estimate's
   cost while the materials have no cost yet). It also gets a fixed price on the carton pricelist.
   The BoM gets the operations of another carton's BoM (work centers and times per 100), each
   material and the scrap at the same operation as there.
4. **Insert into Sale Order Line**: the same, then a quotation line with the quantity and the
   estimated price.
5. **Exchange rate**: when the carton is sold in another currency than the company's (the
   quotation's, else the carton pricelist's: USD for deemed export), the Estimation shows the
   rate (company currency per unit, e.g. BDT per USD): Odoo's latest rate (Accounting >
   Configuration > Currencies; the note says when it is not today's), editable for this estimate.
   No rate in Odoo: a warning, the user gives it. The vendor prices in that currency (the
   imported reels) and the price in it (shown under the BDT price, put on the pricelist and the
   quotation) follow the rate as it is changed.
6. **From a lead** (CRM, the lead's **Estimation** button): **Create Quotation** makes the lead's
   quotation (as Odoo's New Quotation: its customer, created from the lead's contact when missing,
   salesperson, team, tags) with the carton line, and opens it. The lead's Expected Revenue, when
   not set yet, becomes the estimated amount.

## A carton that exists already: its sales price, no estimation (20.0.1.20.0)

- **The same carton** = a variant of the carton product with the same size, ply, liner GSM and fluting GSM, all of
  them, by their numbers. The size alone is not enough: another ply or paper is a new carton, estimated.
- **Exists** means in the products (not archived), not in stock.
- **What is shown** instead of the estimate (20.0.1.23.0): the product's Sales Price, its cost, and the offer: the
  price per carton, its **margin** ((price - cost) / price) and the amount. **Price From** is one of three:
  - **Sales Price** (preselected): the variant's own, in the quotation's currency at the rate;
  - **Pricelist**: the price of the pricelist chosen (the customer's by default), its discount and the quantity's
    price included;
  - **Margin**: price = cost / (1 - margin), starting from the margin of the price shown before.
  The choice is for this offer only: the product's Sales Price and the pricelists stay. The customer sees the price
  only. The proposal and the quotation have that price, whatever pricelist the quotation has; a line added to a
  quotation by hand, without the Estimation, still gets the quotation's pricelist, and *Update Prices* on the
  quotation goes back to it. A carton with no Sales Price starts from the pricelist.
  Create Quotation saves no estimation, so the lead keeps its stage; its Expected Revenue, when not set, is the amount.
- **Its cost** (20.0.1.22.0): computed from the carton's BoM at that moment, as Odoo's Compute Price from BoM (a
  material without a cost: its vendor's price), shown with the margin the price leaves; a warning when the
  price is below the cost. Create Quotation, Insert and Send to Customer put it on the product's Cost. The sales
  price and the pricelist are never changed.
- **Send to Customer** (from a lead): the proposal at the price chosen, the same email as after an estimation. It is
  saved with the lead's estimations (`sales_price`), with the cost of the carton's own BoM at today's material
  prices (material, conversion, scrap, breakdown; no BoM: the formula's, 20.0.1.21.0), so the customer's offers, the chatter and
  Create Quotation (at the price sent, or the offer) work as for an estimation.
- **No price yet** (neither a Sales Price nor one on the pricelist): a message, and the carton is estimated.
- **Estimate it anyway**: the estimation as before, e.g. at new paper prices. It never changes the
  carton's sales price.
- The pricelist price of a carton created from the Estimation is rounded as the estimation's price, so the
  next quotation of it has the price of the first.

## Saved estimations and the customer's summary

- **Save** (and every Insert, Create Quotation or Send) keeps the estimation for the sales team:
  `carton.estimation`, `EST/00001`, with the inputs, the results, the cost breakdown, the reel
  widths compared and the drawing. Sales > Orders > Carton Estimations, and the **Estimations**
  smart button of the lead and the quotation. Saving again from the same Estimation updates it.
  Sales users read and create them, Sales managers delete them.
- **Insert into Product** on the saved estimation (while it has no carton product): the same as
  the Estimation's, the variant with its BoM and price (20.0.1.15.0).
- **Lead stage**: a new estimation of a lead moves the lead to the *Lead Stage at Estimation*
  (settings), forward only: a lead in a later stage, won or lost stays (20.0.1.14.0).
- **Send to Customer** (from a lead, or the saved estimation's form): the lead's email composer,
  a message in its chatter to its customer (created from the lead's contact when missing), with
  only the carton's description, quantity, price per piece, total price, weight per piece, total
  weight and the drawing (in the body and attached). Never the cost, the markup or the breakdown.
  The prices in the sale currency (USD for deemed export). Body:
  `views/carton_estimation_mail.xml`, editable in the composer before sending.
- **Chatter** on the saved estimation: the email of Send to Customer, once it is sent, and each
  customer's offer are logged there as notes. The email itself stays the lead's, so the customer's
  reply reaches the lead.

## The formula (as Odoo's "Compute Price from BoM")

This is the formula that made the demo cartons' BoMs (`tools/gen_cartons.py`). The two must stay
alike. For 3 ply 300x200x200 L150/F100 it gives liner 14.20, fluting 6.86, starch 0.95, ink
0.10 and wire 0.20 kg per 100 cartons, and a weight of 0.190 kg.

- **Board**:
  - ply: 3 = 2 liners + 1 fluting, 5 = 3 + 2, 7 = 4 + 3;
  - blank = (2 x (L + W) + 35 mm tab) x (W + H);
  - at least 30 mm is trimmed off the reel's edges;
  - the reel width: by default the suggested one, with the least edge trim (so the least scrap:
    the slots are the same in every width). The user can choose another one, for instance when
    that reel is short. Then a note gives the extra scrap and cost, and the BoM uses that width's
    reels. A new size or new papers bring back the suggested width;
  - board used = blank / (1 - trim).
- **Materials per carton**:
  - liner = board x liners x liner GSM;
  - fluting = board x flutings x fluting GSM x 1.45 (the waves);
  - starch = board x flutings x 2 glue lines x 10 g;
  - ink = 2 g per 0.861 m² of blank;
  - wire = 1 g per 100 mm of height.
- **Cost**:
  - Σ materials x their cost. The paper is the reel's cost (paper type + GSM + reel width), and
    the paper prices can be edited in the wizard.
  - A material not bought yet has no cost: its first vendor's price is used instead (by
    sequence, the local vendors first), per kg in the company currency.
  - Then minus the scrap's value: trim and slots x the scrap's Sales Price. This is the
    by-product's cost share, as in the BoM.
- **Price**: cost x (1 + markup). The markup is on the cost: 50 % is 33.3 % of the price.

## One new variant, not every combination

The carton's attributes create every variant. A new size or paper grade added to them would make
every combination with the other values. Instead:
- the value is added without creating variants;
- it is flagged `carton_estimated` on the template's attribute value;
- a combination with a flagged value is possible only when it is a variant already, or the one
  being estimated (override of `product.template._filter_combinations_impossible_by_config`).

So only the wanted variant is created, also when Odoo makes the variants again later.

Existing values are matched by their numbers, not by their names:
- a size "600x500x400 mm";
- a grade "... (L200/F120)".
New values are named the same way. The GSM choices are those of the paper reels of that paper type
(demo: liner 150/200, fluting 100/120). The reel widths offered are those with a reel of both
papers chosen, and wide enough for the blank.

## Settings

Go to **Sales > Configuration > Settings > Carton Estimation** and set:
- the carton product and its ply, size and paper grade attributes;
- the carton pricelist, the code prefix and the default markup on cost;
- the lead stage an estimation moves its lead to (empty: none);
- the paper reel product, the liner and fluting values, and its GSM and reel width attributes;
- the starch, ink, wire and scrap products.
`standard_group_demo` sets these for its cartons.

The products, variants, BoMs and pricelist rules are created as superuser, so a salesperson can
insert an estimated carton.

## Conversion cost, Sales Price and Expected Revenue

- **Conversion Cost** (machines and labour): the operations the new carton's BoM gets (another
  carton BoM's, `_copy_operations`), at their work centers' cost per hour, per carton. In the cost
  per carton, as Odoo's BoM cost has it, so the carton's cost (Compute Price from BoM) is the
  estimation's. The scrap's cost share applies to materials and conversion, as in Odoo.
- A carton created from the Estimation gets the estimation's price as its **Sales Price**.
- A saved estimation sets its lead's **Expected Revenue** (its amount); its quotation then sets it
  to the quotation's amount (our price or the customer's offer).

- 20.0.1.18.0: the Sales Price of a new carton is the customer's offer when one is registered;
  *Margin on Price* (as the sales order's Margin) beside the *Markup on Cost*, for our price and
  the offer.
- 20.0.1.19.0: every customer's offer is kept (`carton.estimation.offer`): the **Customer's Offers**
  smart button lists price, markup, margin, date and user. The latest one (by offer date, then the
  last recorded) is the estimation's Customer's Offer, the one Create Quotation takes. The popup
  shows the margin (profit / selling price) under the markup (profit / cost). The offer kept before
  the update becomes the first one of the list.
