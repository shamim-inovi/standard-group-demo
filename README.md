# standard-group-demo

Odoo 20 (Enterprise) demo database for **Standard Group**, a Bangladesh corrugated carton
manufacturer.

Installing `standard_group_demo` loads everything as regular data (not demo data), so it also
loads on an Odoo.sh production build.

## Create the database in Bangladesh

The company must be in **Bangladesh before Accounting installs**, so Odoo picks the Bangladesh
chart of accounts and the company currency is **BDT** (all prices below are in BDT):

```sh
cd ~/opt/odoo
venv/odoo-20/bin/python server/odoo-20/odoo-bin db -c conf/standard_group.conf init standard_group-20 --country BD
venv/odoo-20/bin/python server/odoo-20/odoo-bin -c conf/standard_group.conf -i standard_group_demo
```

Then open <http://localhost:8073> (database `standard_group-20`, login `admin` / `admin`).
From the database manager, pick *Bangladesh* as the country when creating the database.

`data/pkg_company_data.xml` also loads the Bangladesh chart when the module is installed on a
database that already has Accounting. On a brand-new database created *without* a country, Odoo
loads its generic chart after all modules and overrides it: create the database as above.

## Paper reels (liner and fluting)

One product, **Kraft Paper Reel** (Raw Materials), bought from two paper mills and
tracked **by lot: one lot per physical reel**.

### Variant matrix

Variants are *Paper Type x GSM x Deckle*. Attribute value exclusions keep only the real papers
(liner is 150/200 GSM, fluting 100/120 GSM), in 3 reel widths (42", 48", 54"): **12 variants**. The deckle (reel width) does not
change the price per kg.

| # | Paper Type | GSM | Deckle | Shitalakshya (BDT/reel of 500 kg, 10 days) | Rupsha (BDT/reel of 450 kg, 14 days) |
| --- | --- | --- | --- | ---: | ---: |
| 1 | Liner | 150 | 42" | 45,500 | 41,850 |
| 2 | Liner | 150 | 48" | 45,500 | 41,850 |
| 3 | Liner | 150 | 54" | 45,500 | 41,850 |
| 4 | Liner | 200 | 42" | 47,500 | 43,425 |
| 5 | Liner | 200 | 48" | 47,500 | 43,425 |
| 6 | Liner | 200 | 54" | 47,500 | 43,425 |
| 7 | Fluting | 100 | 42" | 35,250 | 31,050 |
| 8 | Fluting | 100 | 48" | 35,250 | 31,050 |
| 9 | Fluting | 100 | 54" | 35,250 | 31,050 |
| 10 | Fluting | 120 | 42" | 37,250 | 32,850 |
| 11 | Fluting | 120 | 48" | 37,250 | 32,850 |
| 12 | Fluting | 120 | 54" | 37,250 | 32,850 |

Both mills sell from **10 reels** minimum. Per kg, Shitalakshya is cheaper on liner (91 vs 93
BDT/kg), Rupsha on fluting (69 vs 70.5).

### Units: reel and kg

| | Unit | Why |
| --- | --- | --- |
| Purchase | **the mill's reel** | *Reel - Shitalakshya (~500 kg)*, *Reel - Rupsha (~450 kg)*: each mill (brand) has its own reel weight |
| Stock, costs, BoMs | **kg** | the product unit; costs are per kg, a BoM uses 27 kg, not a whole reel |
| One physical reel | **lot** | its actual weight and length |

The reel weight in the unit is the mill's **nominal** weight; real reels vary. So:

- a PO of 20 Shitalakshya reels becomes a receipt of **10,000 kg** (expected)
- each reel is received as a **lot with its actual weight**: the 20 reels may weigh 9,933 kg
- the bill follows the **received kg** (bill on received quantities): 9,933 / 500 = **19.866
  reels** x 45,500 = 903,903 BDT, exactly the stock value (91 BDT/kg)

Quantities have **4 decimals** (*Product Unit* precision) so this conversion does not round.

- lot name = our reel number (`R-26-0001`)
- lot quantity = **that reel's actual weight in kg**
- lot *Internal Reference* = the mill's own reel number; lot *Description* = length (m) and mill

### Valuation: FIFO, perpetual, by lot

The *Raw Materials* category is valued in **FIFO** with **Perpetual (at invoicing)**
valuation, and the reel product is **valued by lot**:

- the cost is **not maintained by hand**: each receipt values its reels at the purchase price
  (price per reel / reel weight, e.g. 45,500 / 500 = 91 BDT/kg), and the product cost follows
- **each reel keeps its own cost**: an MO consuming reel `R-26-0003` is costed at that reel's price
- the vendor bill goes to the stock valuation account, the customer invoice posts the cost of
  goods sold

No cost is loaded: a raw material's cost comes from its purchases (FIFO), and is 0 until its
first receipt. Until then the carton Estimation uses the first vendor's price (e.g. 45,500 BDT
per 500 kg reel = 91 BDT/kg). The 20.0.2.20.0 update sets the cost of the raw materials never
received (and not in stock) to 0.

### What else is loaded

- **No opening stock and no purchase order:** every reel is bought live from the UI (or from
  Inventory > Replenishment), so each one has its PO, receipt, lot and bill. The 13 opening reels
  of earlier versions (no purchase behind them) are counted to 0 by the 20.0.2.19.0 update; their
  lots stay, with their history.
- A reel's length = weight / (GSM x deckle width).

### Live demo (10 minutes)

1. **Purchase > New**: Shitalakshya Kraft Mills, 20 reels Liner 150 GSM 48" and 12 reels Fluting
   120 GSM 48". The unit is **Reel - Shitalakshya (~500 kg)** and the price per reel comes from the
   mill's price list (*Purchase* tab of the product: both mills per variant). Confirm.
2. **Receipt** (smart button): the 20 reels of liner are expected as **10,000 kg**.
3. On the liner line, open the detailed operations and **enter each reel as a lot** with its own
   weight, e.g. `R-26-0101` 480 kg, `R-26-0102` 512 kg, `R-26-0103` 495 kg... (20 lots, their
   total is rarely exactly 10,000 kg). Same for the fluting. **Validate** without backorder;
   the bill then charges the actual kg (e.g. 19.866 reels).
4. **Inventory > Products > Kraft Paper Reel**: stock **by variant** (liner/fluting, GSM, deckle).
5. **Inventory > Reporting > Stock**, grouped by *Lot/Serial Number*: stock **by reel**. Open a
   lot: weight, mill reel number, length and mill.
6. **Manufacturing order** consuming paper: on the component line, pick the **reel (lot)**
   actually loaded on the corrugator and its weight used.
7. On the reel's lot, **Traceability**: the receipt it came from and the MO that consumed it.
8. **Valuation**: the reels are valued at **91 BDT/kg**, their PO price (Inventory > Reporting >
   Valuation).

## Other raw materials

Corrugation Starch, Flexo Ink - Black and Stitching Wire (*Raw Materials*, FIFO,
perpetual) from **Teesta Packaging Supplies Ltd**, **tracked by lot** (the vendor's batch number).
Bought by the pack, stocked and consumed in kg:

| Product | Purchase unit | Price (BDT) | = per kg |
| --- | --- | ---: | ---: |
| Corrugation Starch | Bag (25 kg) | 1,875 | 75 |
| Flexo Ink - Black | Drum (20 kg) | 9,600 | 480 |
| Stitching Wire | Coil (25 kg) | 4,125 | 165 |

No opening stock and no cost: buy them in the demo before the first MO.

## Foreign suppliers

Four import suppliers (fictitious, `data/pkg_vendor_foreign_data.xml`). Each is a vendor with
the Raw Materials product category, has the purchase currency **USD** (a PO to them is in USD) and
an export sales contact:

| Vendor | Country | Supplies | Contact |
| --- | --- | --- | --- |
| Dongguan Huaxin Kraft Paper Co., Ltd | China (Dongguan, Guangdong) | Kraft liner and fluting | Lin Mei, Export Sales Manager |
| Straits Packaging Supplies Pte Ltd | Singapore | Flexo printing ink, stitching wire (trading house) | Daniel Tan, Regional Sales Manager |
| Klang Valley Paperboard Sdn Bhd | Malaysia (Selangor) | Recycled kraft liner, testliner | Ahmad Faizal, Export Executive |
| Chonburi Tapioca Industry Co., Ltd | Thailand (Chon Buri) | Tapioca corrugating starch | Suda Wongchai, Export Manager |

Their vendor prices, in USD, come after the local vendors' (sequence 20): replenishment still buys
locally, an import is a PO to that vendor.

| Vendor | Product | Unit | Price (USD) | Min. qty | Lead time |
| --- | --- | --- | ---: | ---: | ---: |
| Huaxin (China) | Liner 150 / 200 GSM, every reel width | t | 700 / 730 | 20 t | 35 days |
| Huaxin (China) | Fluting 100 / 120 GSM, every reel width | t | 530 / 560 | 20 t | 35 days |
| Klang Valley (Malaysia) | Liner 150 / 200 GSM, every reel width | t | 715 / 745 | 15 t | 21 days |
| Klang Valley (Malaysia) | Fluting 100 / 120 GSM, every reel width | t | 540 / 575 | 15 t | 21 days |
| Straits (Singapore) | Flexo Ink - Black | Drum (20 kg) | 75 | 10 drums | 21 days |
| Straits (Singapore) | Stitching Wire | Coil (25 kg) | 32 | 40 coils | 21 days |
| Chonburi (Thailand) | Corrugation Starch | t | 590 | 25 t | 28 days |

Paper prices are CIF Chattogram. Every price is a little under the cheapest local vendor's, at
122 BDT per USD (China about 6 % less; Malaysia, Singapore and Thailand about 4-5 % less). For
example liner 150 GSM: Shitalakshya 91 BDT/kg = 746 USD/t, Huaxin 700, Klang Valley 715.

## Reordering rules

Every raw material has a reordering rule (`data/pkg_orderpoint_data.xml`, `noupdate`: levels
changed in Odoo stay). The rules are in the main warehouse's stock, in kg, by the Buy route,
trigger **Manual**: no RFQ is made by itself. When the forecast drops under the minimum, the
product is listed in **Inventory > Operations > Replenishment**; its **Order** button makes an RFQ
to the local vendor up to the maximum, in whole units of that vendor (switch a rule to Auto for
the nightly scheduler to order it):

| Product | Min (kg) | Max (kg) | Vendor | Rounded to |
| --- | ---: | ---: | --- | --- |
| Liner 150 GSM, each reel width | 2,000 | 7,000 | Shitalakshya (cheaper on liner) | reel ~500 kg |
| Liner 200 GSM, each reel width | 1,000 | 6,000 | Shitalakshya | reel ~500 kg |
| Fluting 100 GSM, each reel width | 2,000 | 6,500 | Rupsha (cheaper on fluting) | reel ~450 kg |
| Fluting 120 GSM, each reel width | 1,000 | 5,500 | Rupsha | reel ~450 kg |
| Corrugation Starch | 250 | 1,000 | Teesta | bag 25 kg |
| Flexo Ink - Black | 60 | 200 | Teesta | drum 20 kg |
| Stitching Wire | 50 | 250 | Teesta | coil 25 kg |

Max - min is at least the mills' minimum of 10 reels. With no stock, ordering all of them gives 3
RFQs: Shitalakshya (6 liner lines), Rupsha (6 fluting lines), Teesta (starch, ink, wire).
To buy abroad instead, change the rule's vendor, or make the PO to the foreign supplier.

## Transport: landed cost

**Inbound Transport** (service, *Is a Landed Cost*, split **By Quantity**) adds the transport of a
purchase to the stock value of its receipt. Transporter: **Meghna Transport Agency** (Dhaka),
3,000 BDT per truck trip. Make a PO to Meghna for 1 trip (the price comes from its vendor line),
set the trip received, create the bill, click **Create Landed Costs** on it, pick the receipt,
**Compute**, **Validate**. (A bill typed from scratch takes the product's Cost, 0: type the
price.) Our raw materials are all
stocked in kg, so *By Quantity* spreads it per kg: 3,000 BDT on 830 kg (80 ink, 500 starch, 250
wire) = 3.61 BDT/kg, e.g. starch 75 -> 78.61 BDT/kg. Entry: Dr 115100 / Cr 610010 Expense Clearing
(which the transporter's bill debits), so the transport ends up in stock, then in the MO cost.

## Carton Box: variants and BoMs

One finished product, **Carton Box** (*Finished Goods*, FIFO, perpetual), with **2 variants**
for now, each with its **own BoM** (per 100 cartons, quantities in kg): **3 Ply 300x200x200 mm**
(2 liners + 1 fluting) in two paper grades:

- **Standard:** liner 150 + fluting 100 GSM
- **Heavy:** liner 200 + fluting 120 GSM

More cartons come from the quotation's *Estimation* (Insert into Product), one variant at a time.
The Ply (3, 5, 7) and Size (300x200x200, 400x300x300, 500x400x400 mm) values stay for it.

**Reel width (deckle): 42"** (1067 mm). The W + H side of the blank (400 mm) runs across the reel
(flutes vertical in the box), at least 30 mm is trimmed off the edges: 2 blanks across, trim
267 mm = 25.0 % (48": 2 across, 34.4 %; 54": 3 across, 12.5 %, the Estimation compares them).

| Variant | Liner (kg/100) | Fluting (kg/100) | Starch (kg/100) | Carton (kg) | Scrap (kg/carton) | Material cost (BDT/carton) | Price (BDT/carton) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 Ply 300x200x200 Standard (L150/F100) | 16.57 | 8.01 | 1.10 | 0.190 | 0.070 | 20.74 | 31 |
| 3 Ply 300x200x200 Heavy (L200/F120) | 22.09 | 9.61 | 1.10 | 0.242 | 0.089 | 27.72 | 42 |

Materials are in **kg per 100 cartons**; *Carton* is the finished carton's weight
(the variant's Weight); *Scrap* is the edge trim plus the slots cut out, per carton; cost and price
are in **BDT per carton**. The BoM quantities come from the board run per carton:
(2 x (L + W) + 35 mm joint) x (H + W) / (1 - trim), x number of liners x GSM, and for fluting
x 1.45 take-up; starch 10 g/m2 per glue line, ink 2 g per 0.861 m2 of blank, wire 1 g per 100 mm
height. Volume (Logistics) = L x W x H of the erected box.

The 20.0.2.21.0 update removes the earlier 16 variants (5 and 7 ply, the other sizes) with their
BoMs and prices: deleted, or archived when a quotation, MO or stock move uses them. It loads the
two BoMs again (also when deleted by hand) and sets the two prices (33 and 42); 20.0.2.22.0 puts the Standard
back to fluting 100 GSM (its BoM again, price 31).

**Work centers and operations** (*Manufacturing > Configuration*, Work Orders on): every carton
BoM goes through four work centers, one operation each, times per 100 cartons:

| Work center (code) | Cost / hour | Operation | Minutes / 100 | Consumes |
| --- | ---: | --- | ---: | --- |
| Corrugator Line (CORR) | 3,000 BDT | Corrugating: reels to 3 ply board sheets, 50 m/min | 1.03 | liner, fluting, starch; the trim comes off here |
| Flexo Printer-Slotter (PRSL) | 1,500 BDT | Printing & Slotting: 1-colour print, crease, slot, 60 sheets/min | 1.67 | ink |
| Stitching Machine (STCH) | 300 BDT | Stitching: the joint, 10 cartons/min | 10.00 | stitching wire |
| Bundling & Packing (BNDL) | 200 BDT | Bundling: by 25, a minute a bundle | 4.00 | |

**Alternative work centers:** each step has a second, slower machine (or team); each is the
alternative of the other. Planning an MO (*Plan*) puts a work order on the alternative when it
finishes earlier there, the main machine being busy; the alternative's Time Efficiency stretches
the time:

| Main | Alternative (code) | Efficiency | Cost / hour |
| --- | --- | ---: | ---: |
| Corrugator Line | Semi-Auto Corrugator (Single Facer + Pasting) (CORR-2) | 50 % | 2,000 BDT |
| Flexo Printer-Slotter | Semi-Auto Printer + Rotary Slotter (PRSL-2) | 60 % | 1,000 BDT |
| Stitching Machine | Manual Stitcher (Pedal) (STCH-2) | 50 % | 200 BDT |
| Bundling & Packing | Bundling & Packing (Team B) (BNDL-2) | 100 % | 200 BDT |

E.g. four MOs of 2,000 planned together: the fourth runs on CORR-2 (41 min), PRSL-2 (56) and
STCH-2 (400).

About 1.57 BDT of conversion per carton on top of the materials (Compute Price from BoM). The work
centers have no setup time: Odoo would add it to every 100 cartons of the BoM cost; the work
orders record the real time, setup included, and the MO is costed with it. E.g. an MO of 2,000 x
3 Ply Standard: work orders of 21, 33, 200 and 80 minutes. A carton made by the Estimation gets
the same operations (copied from another carton's BoM).

**Made to order:** the Carton Box (all variants) has the **Replenish on Order (MTO)** route,
which the module unarchives. Confirming a sales order creates the MO for that variant and quantity,
with its BoM (Manufacture applies by itself: Odoo 20 picks it from the BoM). E.g. 2,000 x 3 Ply
300x200x200 Standard: an MO of 2,000 consuming 331.4 kg Liner 150 42" and 160.2 kg Fluting 100 42",
producing 139.4 kg Paper Trim Waste.

**Scrap as a by-product:** every BoM also produces **Paper Trim Waste** (kg, sold to paper
recyclers at 25 BDT/kg), the trim plus the slots: e.g. 6.97 kg per 100 cartons of 3 Ply
300x200x200 Standard. Its **cost share** is its resale value as a % of the MO's material cost
(about 7.5 %), so the scrap enters stock at what it sells for and the carton is costed net of it
(*Material cost* above is net). The module turns the By-Products setting on.

There is no stock: buy the reels of the BoM (Liner 150, Liner 200, Fluting 100 and Fluting 120, 42") and the
starch, ink and wire before the first MO.

**Sale price per variant** comes from the **Standard Group Price List** (about 1.5 x material
cost at the mills' paper prices). The **Special Price List** gives 5 % off it, for key accounts:
set it on the customer (*Sales & Purchase* tab). Both are for the finished goods only: raw
materials are not sold, and the 20.0.2.20.0 update removes any pricelist rule of theirs. A pricelist, because attribute extra prices only add up while
a carton's price multiplies (size x ply x grade). The module turns the Pricelists feature on.

The data file `data/pkg_carton_data.xml` and the pictures are generated by
`tools/gen_cartons.py` (sizes, grades, formulas and margin at the top): change the script and
run it again rather than editing the XML.

## Vendor bidding (VendorBid)

`VendorBid/` in this repository (VendorBid 18.0 by BJIT, LGPL-3, ported to Odoo 20, see its README) is
installed with the demo. Vendors register on the website (`/supplies/register`, email OTP), a
reviewer and an approver check the application, then the vendor gets a portal user. Requesters (portal)
or reviewers post an RFP (Request for Purchase), vendors bid on it from the portal (an RFQ), the
reviewer recommends, the approver accepts: the RFQ becomes the purchase order. Menu: Procurement.
Needs the Python libraries in `requirements.txt` (Odoo.sh installs them).

## After creating the database

Odoo creates the accounts after the module data loads, so set these by hand:

- *Raw Materials*: stock account **115100**
- *Finished Goods*: stock account **115300** (kept by the upgrade, set it on a new database)
- **115100** and **115300**: variation account **820040**
- carton costs, **after** the starch, ink and wire have a cost (first receipt): Inventory >
  Products > Product Variants, filter *Carton Box*, select all > Actions > *Compute Price from
  BoM* (an estimate from the BoM; the first MO's FIFO cost replaces it)
