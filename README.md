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
(liner is 150/200 GSM, fluting 100/120 GSM): **16 variants**. The deckle (reel width) does not
change the price per kg.

| # | Paper Type | GSM | Deckle | Cost (BDT/kg) | Shitalakshya (BDT/reel of 500 kg, 10 days) | Rupsha (BDT/reel of 450 kg, 14 days) |
| --- | --- | --- | --- | ---: | ---: | ---: |
| 1 | Liner | 150 | 42" | 92 | 45,500 | 41,850 |
| 2 | Liner | 150 | 48" | 92 | 45,500 | 41,850 |
| 3 | Liner | 150 | 54" | 92 | 45,500 | 41,850 |
| 4 | Liner | 150 | 60" | 92 | 45,500 | 41,850 |
| 5 | Liner | 200 | 42" | 96 | 47,500 | 43,425 |
| 6 | Liner | 200 | 48" | 96 | 47,500 | 43,425 |
| 7 | Liner | 200 | 54" | 96 | 47,500 | 43,425 |
| 8 | Liner | 200 | 60" | 96 | 47,500 | 43,425 |
| 9 | Fluting | 100 | 42" | 70 | 35,250 | 31,050 |
| 10 | Fluting | 100 | 48" | 70 | 35,250 | 31,050 |
| 11 | Fluting | 100 | 54" | 70 | 35,250 | 31,050 |
| 12 | Fluting | 100 | 60" | 70 | 35,250 | 31,050 |
| 13 | Fluting | 120 | 42" | 74 | 37,250 | 32,850 |
| 14 | Fluting | 120 | 48" | 74 | 37,250 | 32,850 |
| 15 | Fluting | 120 | 54" | 74 | 37,250 | 32,850 |
| 16 | Fluting | 120 | 60" | 74 | 37,250 | 32,850 |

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

The cost per kg in the variant matrix is only the **starting cost**: it values the opening reels
(which have no purchase behind them), then FIFO takes over.

### What else is loaded

- **Opening stock:** 13 reels (365 to 780 kg each, 7,198 kg in total, BDT 609,398) of Liner 150 48",
  Liner 200 48", Fluting 120 48", Fluting 100 42" and Liner 150 54".
  Length = weight / (GSM x deckle width).
- **No purchase order:** purchases are made live from the UI.

The opening stock is loaded once (`noupdate`): upgrading the module never resets it.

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
8. **Valuation**: the new reels are valued at **91 BDT/kg** (the PO price), the opening reels at
   92; the product cost is now the FIFO blend (Inventory > Reporting > Valuation).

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

Max - min is at least the mills' minimum of 10 reels. With the opening stock, ordering all of
them gives 3 RFQs: Shitalakshya (6 liner lines), Rupsha (7 fluting lines), Teesta (starch, ink, wire).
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

One finished product, **Carton Box** (*Finished Goods*, FIFO, perpetual), with
**Ply x Size x Paper Grade = 3 x 3 x 2 = 18 variants**, each with its **own BoM** (per 100
cartons, quantities in kg):

- **Ply:** 3 ply = 2 liners + 1 fluting, 5 ply = 3 + 2, 7 ply = 4 + 3
- **Size (L x W x H, inside):** 300x200x200, 400x300x300, 500x400x400 mm
- **Paper Grade:** Standard = liner 150 + fluting 100 GSM, Heavy = liner 200 + fluting 120 GSM

**Reel width (deckle) per size:** the one with the least edge trim. The W + H side of the blank
runs across the reel (flutes vertical in the box), at least 30 mm is trimmed off the edges:

| Size (blank) | 42" | 48" | 54" | 60" | BoM uses |
| --- | --- | --- | --- | --- | --- |
| 300x200x200 (1035 x 400 mm) | 2 across, 25.0 % | 2, 34.4 % | **3, 12.5 %** | 3, 21.3 % | **54"** |
| 400x300x300 (1435 x 600 mm) | 1, 43.8 % | 1, 50.8 % | **2, 12.5 %** | 2, 21.3 % | **54"** |
| 500x400x400 (1835 x 800 mm) | **1, 25.0 %** | 1, 34.4 % | 1, 41.7 % | 1, 47.5 % | **42"** |

| Variant | Liner (kg/100) | Fluting (kg/100) | Starch (kg/100) | Carton (kg) | Scrap (kg/carton) | Material cost (BDT/carton) | Price (BDT/carton) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 Ply 300x200x200 Standard | 14.20 | 6.86 | 0.95 | 0.190 | 0.033 | 18.56 | 28 |
| 3 Ply 400x300x300 Standard | 29.53 | 14.27 | 1.97 | 0.397 | 0.066 | 38.45 | 58 |
| 3 Ply 400x300x300 Heavy | 39.38 | 17.13 | 1.97 | 0.506 | 0.084 | 51.32 | 77 |
| 5 Ply 400x300x300 Standard | 44.30 | 28.55 | 3.94 | 0.663 | 0.110 | 62.40 | 94 |
| 7 Ply 500x400x400 Heavy | 156.64 | 102.20 | 11.75 | 2.004 | 0.710 | 219.37 | 329 |

(5 of the 18.) Materials are in **kg per 100 cartons**; *Carton* is the finished carton's weight
(the variant's Weight); *Scrap* is the edge trim plus the slots cut out, per carton; cost and price
are in **BDT per carton**. The BoM quantities come from the board run per carton:
(2 x (L + W) + 35 mm joint) x (H + W) / (1 - trim), x number of liners x GSM, and for fluting
x 1.45 take-up; starch 10 g/m2 per glue line, ink 2 g per 0.861 m2 of blank, wire 1 g per 100 mm
height. Volume (Logistics) = L x W x H of the erected box.

**Made to order:** the Carton Box (all variants) has the **Replenish on Order (MTO)** route,
which the module unarchives. Confirming a sales order creates the MO for that variant and quantity,
with its BoM (Manufacture applies by itself: Odoo 20 picks it from the BoM). E.g. 2,000 x 5 Ply
400x300x300 Standard: an MO of 2,000 consuming 886 kg Liner 150 54" and 571 kg Fluting 100 54",
producing 220.2 kg Paper Trim Waste.

**Scrap as a by-product:** every BoM also produces **Paper Trim Waste** (kg, sold to paper
recyclers at 25 BDT/kg), the trim plus the slots: e.g. 3.31 kg per 100 cartons of 3 Ply
300x200x200 Standard. Its **cost share** is its resale value as a % of the MO's material cost
(4 to 8 %), so the scrap enters stock at what it sells for and the carton is costed net of it
(*Material cost* above is net). The module turns the By-Products setting on.

The opening reels are mostly 48": only *Liner 150 54"* and *Fluting 100 42"* match a BoM. Buy the
54" / 42" reels in the demo before the first MO, or change the reel on the MO's component line.

**Sale price per variant** comes from the **Standard Group Price List** (about 1.5 x material
cost at the opening paper costs). A pricelist, because attribute extra prices only add up while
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
- the opening entry for the reels (Dr 115100 / Cr 300100, BDT 609,398) from the Accounting
  dashboard, *Review Chart of Accounts*
