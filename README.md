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

`data/pkg_company_data.xml` loads the Bangladesh chart (BDT) on install and on every update
(`models/res_company.py`, 20.0.2.50.0), whatever the country of the database: it drops the
generic chart (USD) that Odoo would load after all modules, and switches a company left on
another chart while it has no journal item (Odoo refuses to change the currency after). The
local vendors' prices (Square, Bashundhara, Meghna Transport) are in BDT, the foreign ones in
USD at 122 BDT per USD (a rate added when missing).

## Sales settings: terms and credit limit

Set on install and on every update (`data/pkg_company_data.xml`, `models/res_company.py`,
20.0.2.49.0), like Sales / Invoicing > Settings:

- **Default Terms & Conditions** on, as a note: Standard Group's terms (price validity, payment by
  back-to-back L/C, specification, ±10 % quantity tolerance, delivery, 7-day claims, force
  majeure, Dhaka jurisdiction) are put on every new quotation and invoice.
- **Sales Credit Limit** on, default limit per customer 50 lakh BDT (41,000 in a USD company):
  a quotation or invoice over the customer's limit shows a warning (it does not block). Each
  customer can have their own limit (contact > Invoicing tab).

Only filled when empty: terms or a default limit changed in Odoo stay after an update.

## CRM pipeline

`data/pkg_crm_data.xml` (20.0.2.51.0), written on every update: **New > Estimation >
Proposition > Negotiation > Won** (Odoo's Qualified becomes Estimation; each stage's
requirements show as a tooltip). Lost is not a stage in Odoo: the lead's **Lost** button
archives it with a reason (carton reasons added: price higher than competitor, lead time,
specification/quality, LC/payment terms, buyer's order cancelled); the **Lost** filter lists them.
Saving a carton Estimation from a lead moves the lead to **Estimation** (forward only;
carton_estimation 20.0.1.14.0, its *Lead Stage at Estimation* setting, 20.0.2.52.0).

## Paper reels (liner and fluting)

One product, **Kraft Paper Reel** (Raw Materials), **imported only**: from China (Huaxin)
and Malaysia (Klang Valley), in **USD per ton**, and tracked **by lot: one lot per physical reel**.
The local mills (Shitalakshya, Rupsha) no longer supply the reels (the 20.0.2.26.0 update
removes their reel prices) and are gone from the data since 20.0.2.42.0.

### Variant matrix

Variants are *Paper Type x GSM x Deckle*. Attribute value exclusions keep only the real papers
(liner is 150/200 GSM, fluting 100/120 GSM), in 3 reel widths (42", 48", 54"): **12 variants**.
The deckle (reel width) does not change the price.

| Paper | Huaxin, China (USD/t, min. 1 t, 35 days) | Klang Valley, Malaysia (USD/t, min. 1 t, 21 days) |
| --- | ---: | ---: |
| Liner 150 GSM, every width | 700 | 715 |
| Liner 200 GSM, every width | 730 | 745 |
| Fluting 100 GSM, every width | 530 | 540 |
| Fluting 120 GSM, every width | 560 | 575 |

CIF Chattogram. Huaxin is first (cheaper: replenishment buys from it), Klang Valley second
(faster). At 122 BDT per USD, liner 150 is 85.4 BDT/kg from Huaxin.

### Units: ton and kg

| | Unit | Why |
| --- | --- | --- |
| Purchase | **ton** | the importers sell by the metric ton |
| Stock, costs, BoMs | **kg** | the product unit; costs are per kg, a BoM uses 27 kg, not a whole reel |
| One physical reel | **lot** | its actual weight and length |

- a PO of 20 t becomes a receipt of **20,000 kg** (expected)
- each reel is received as a **lot with its actual weight**: the reels may weigh 19,870 kg in all
- the bill follows the **received kg** (bill on received quantities): 19.87 t x 700 USD

Quantities have **4 decimals** (*Product Unit* precision) so the conversions do not round.

- lot name = our reel number (`R-26-0001`)
- lot quantity = **that reel's actual weight in kg**
- lot *Internal Reference* = the mill's own reel number; lot *Description* = length (m) and mill

The mills' reel units (*Reel - Shitalakshya (~500 kg)*, *Reel - Rupsha (~450 kg)*) stay for the
history.

### Valuation: FIFO, perpetual, by quantity

The *Raw Materials* category is valued in **FIFO** with **Perpetual (at invoicing)**
valuation, by quantity (not by lot since 20.0.2.86.0, Odoo's default: an import is valued from the
Shipment on Board, its lot numbers are created later, at the Gate Entry):

- the cost is **not maintained by hand**: each receipt values its reels at the purchase price,
  converted to BDT (e.g. 700 USD/t x 122 = 85.4 BDT/kg), and the product cost follows
- **first in, first out**: an MO is costed at the price of the oldest shipment still in stock,
  whichever reel it takes; the lot number still tells which shipment a reel came with
- the vendor bill goes to the stock valuation account, the customer invoice posts the cost of
  goods sold

No cost is loaded: a raw material's cost comes from its purchases (FIFO), and is 0 until its
first receipt. Until then the carton Estimation uses the first vendor's price, converted (e.g.
700 USD/t = 85.4 BDT/kg). The 20.0.2.20.0 update sets the cost of the raw materials never
received (and not in stock) to 0.

**USD rate:** the company (BDT) needs a USD rate, or 1 USD counts as 1 BDT. The module adds one
(122 BDT per USD, dated 2026-01-01) when there is none; turn on **Accounting > Settings >
Automatic Currency Rates** to keep it up to date.

### What else is loaded

- **No opening stock and no purchase order:** every reel is bought live from the UI (or from
  Inventory > Replenishment), so each one has its PO, receipt, lot and bill. The 13 opening reels
  of earlier versions (no purchase behind them) are counted to 0 by the 20.0.2.19.0 update; their
  lots stay, with their history.
- A reel's length = weight / (GSM x deckle width).
- **3 steps in the main warehouse** (20.0.2.43.0, set again on every update): receive, quality
  control, then store (Vendors > WH/Input > WH/Quality Control > WH/Stock); pick, pack, then
  deliver; pick components, manufacture, then store the products. Inventory settings: Storage
  Locations and Multi-Step Routes. Transfers already open keep their old route.
- **Import route** (20.0.2.44.0, `data/pkg_import_route_data.xml`): a PO to a foreign supplier
  (country not Bangladesh) receives with *Import: Shipment on Board*; each step done makes the
  next one: Vendors > Import/On Sea > Import/Chattogram Port Yard (Port Discharge) >
  Import/Customs Examination (Customs Assessment) > Import/Road Transit (Customs Release &
  Dispatch) > WH/Input (Gate Entry), then quality control and store. The Import locations are
  outside the warehouse (not in its on-hand stock); the reordering rules count the quantity on
  the way. A replenishment PO to a foreign supplier is on the route too; a local supplier's PO
  keeps the Receipts; an operation type chosen by hand on the PO stays. The GRN prints from the
  Gate Entry. Files of every step go to the PO's Documents folder.
- **Documents to upload** (20.0.2.45.0): each import step's operation type lists its documents
  (Inventory > Configuration > Operation Types > Documents to Upload, one per line); its transfer
  gets an Upload Document activity for each, for the PO's buyer, due on the scheduled date.
  Uploading from the activity marks it done and files the document in the PO's folder.
  Shipment on Board: B/L, Commercial Invoice, Packing List, LC Copy, Marine Insurance Cover
  Note, Certificate of Origin. Port Discharge: IGM, Arrival Notice, Delivery Order. Customs
  Assessment: Bill of Entry, Assessment Notice, Duty and Tax Payment Challan. Customs Release:
  Out of Charge, Port Gate Pass, Truck Challan. Gate Entry: Weighbridge Slip, Security Gate
  Entry Slip. The lists are set again on every update (edit them in the data file).
- **Bond license: only against an LC** (20.0.2.44.0): a PO with an LC Type (LC at sight or
  usance, local or foreign supplier) is checked at confirmation and deducted; a usual purchase
  (no LC Type) is not. The deduction is at the Storage step, into WH/Stock (20.0.2.62.0, NEW-09).

### Quality checks (WH/Quality Control)

The Quality Control step of every raw material receipt (imported or local) asks for its checks
(20.0.2.47.0, `quality_control`, `data/pkg_quality_data.xml`); the transfer is not validated
before they are done (a Quality Manager may skip them, as in Odoo), a failed check raises a
quality alert.

**Pass several checks at once** (20.0.2.65.0): select them in a Quality Checks list > Actions >
**Pass**. Pass/Fail and instruction checks pass; a measure passes only within its tolerance (the
measure entered first, e.g. Moisture 6 to 9 %; an empty deviation counts as 0, which is within it);
a picture only once taken. The others, and the checks done already, are left as they are and named
in the message with the reason.

| Check | Products | Per | Type |
| --- | --- | --- | --- |
| Reel condition (wrapper, water, core, edges, reel number) | Kraft paper reels | reel (lot) | Pass/Fail |
| Moisture | reels | sample reel | 6 to 9 % (norm 7.5) |
| GSM deviation | reels | sample reel | -4 to +4 % |
| Deckle width deviation | reels | sample reel | -3 to +3 mm |
| Strength test (bursting / RCT vs the mill test certificate) | reels | product | Pass/Fail |
| Packing, labels and certificate of analysis | starch, ink, wire | product | Pass/Fail |

### Lot numbers

Generate Lots (a receipt's Detailed Operations) fills the first lot number by itself, and it can
still be changed (to the supplier's reel number, for instance). Each variant has its own sequence
(20.0.2.46.0): the product's **Lot Code** (Inventory tab, Traceability), the attribute values'
codes (Lot Code on the attribute's values, else the value: 150, 42"), then the number:
`KPR-L-150-42-00001` (Kraft Paper Reel, Liner, 150 GSM, 42"), `KPR-F-100-48-00001`, `STA-00001`,
`INK-00001`, `WIR-00001`. Generating moves the sequence on (8 reels: 00001 to 00008, next 00009);
lots typed by hand leave it as it is. A new lot from the Lots menu takes the next number too. A
product without a Lot Code keeps Odoo's Custom Lot/Serial.

### Live demo (10 minutes)

1. **Purchase > New**: Dongguan Huaxin Kraft Paper, 20 t Liner 150 GSM 48". The PO is in **USD**
   (the vendor's currency), the price per ton comes from its price list (*Purchase* tab of the
   product). Confirm.
2. **Receipt** (smart button): the liner is expected as **20,000 kg**.
3. On the line, open the detailed operations and **enter each reel as a lot** with its own
   weight, e.g. `R-26-0101` 480 kg, `R-26-0102` 512 kg, `R-26-0103` 495 kg... (their total is
   rarely exactly 20,000 kg). **Validate** without backorder; the bill then charges the actual kg.
4. **Inventory > Products > Kraft Paper Reel**: stock **by variant** (liner/fluting, GSM, deckle).
5. **Inventory > Reporting > Stock**, grouped by *Lot/Serial Number*: stock **by reel**. Open a
   lot: weight, mill reel number, length and mill.
6. **Manufacturing order** consuming paper: on the component line, pick the **reel (lot)**
   actually loaded on the corrugator and its weight used.
7. On the reel's lot, **Traceability**: the receipt it came from and the MO that consumed it.
8. **Valuation**: the reels are valued at their PO price in BDT (Inventory > Reporting >
   Valuation).

## Other raw materials

Corrugation Starch, Flexo Ink - Black and Stitching Wire (*Raw Materials*, FIFO,
perpetual) from two local suppliers, **Square Group** (first, the cheapest) and **Bashundhara Group** (about
2-3 % dearer), **tracked by lot** (the vendor's batch number).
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

Their vendor prices are in USD. Paper reels come only from them (Huaxin first, sequence 10;
Klang Valley second); ink, wire and starch come after the local suppliers Square (sequence 10) and Bashundhara (15), at sequence 20:
replenishment buys those locally, an import is a PO to that vendor.

| Vendor | Product | Unit | Price (USD) | Min. qty | Lead time |
| --- | --- | --- | ---: | ---: | ---: |
| Huaxin (China) | Liner 150 / 200 GSM, every reel width | t | 700 / 730 | 1 t | 35 days |
| Huaxin (China) | Fluting 100 / 120 GSM, every reel width | t | 530 / 560 | 1 t | 35 days |
| Klang Valley (Malaysia) | Liner 150 / 200 GSM, every reel width | t | 715 / 745 | 1 t | 21 days |
| Klang Valley (Malaysia) | Fluting 100 / 120 GSM, every reel width | t | 540 / 575 | 1 t | 21 days |
| Straits (Singapore) | Flexo Ink - Black | t | 3,750 | 1 t | 21 days |
| Straits (Singapore) | Stitching Wire | t | 1,280 | 1 t | 21 days |
| Chonburi (Thailand) | Corrugation Starch | t | 590 | 1 t | 28 days |

Paper prices are CIF Chattogram. Ink, wire and starch are a little under Square's price, at
122 BDT per USD (about 4-5 % less). Every raw material is imported per metric ton and consumed
in kg, its unit (BoMs, stock, lots); the PO line converts (1 t = 1,000 kg received). Ink and wire
were per drum and coil before 20.0.2.48.0 (75 USD a 20 kg drum = 3,750 USD/t, 32 USD a 25 kg
coil = 1,280 USD/t). The local suppliers still sell by the pack; Ton is also a unit of the
consumables, to buy any of them per ton.

## Reordering rules

Every raw material has a reordering rule (`data/pkg_orderpoint_data.xml`, `noupdate`: levels
changed in Odoo stay). The rules are in the main warehouse's stock, in kg, by the Buy route,
trigger **Manual**: no RFQ is made by itself. When the forecast drops under the minimum, the
product is listed in **Inventory > Operations > Replenishment**; its **Order** button makes an RFQ
to the vendor up to the maximum, in whole units of that vendor (switch a rule to Auto for
the nightly scheduler to order it):

| Product | Min (kg) | Max (kg) | Vendor | Rounded to |
| --- | ---: | ---: | --- | --- |
| Liner 150 GSM, each reel width | 2,000 | 7,000 | Huaxin (China, USD) | ton |
| Liner 200 GSM, each reel width | 1,000 | 5,000 | Huaxin | ton |
| Fluting 100 GSM, each reel width | 2,000 | 7,000 | Huaxin | ton |
| Fluting 120 GSM, each reel width | 1,000 | 5,000 | Huaxin | ton |
| Corrugation Starch | 250 | 1,000 | Square | bag 25 kg |
| Flexo Ink - Black | 60 | 200 | Square | drum 20 kg |
| Stitching Wire | 50 | 250 | Square | coil 25 kg |

The importers sell from 1 t (20.0.2.48.0; 1 drum or 1 coil from 20.0.2.27.0); the 20.0.2.28.0 update lowers the
paper levels to these. With no stock, ordering all of them
gives 2 RFQs: Huaxin in USD (12 paper lines) and Square (starch, ink, wire). To buy the paper from
Malaysia instead, change the rule's vendor, or make the PO to Klang Valley. The 20.0.2.26.0 update
moves the paper rules from the local mills to Huaxin.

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
A module update keeps them: the data links its sizes, grades and plies to the carton's attribute
lines and never sets them (20.0.2.54.0; before, each update took the inserted sizes off: their
cartons were archived, or deleted when nothing used them. The update to 20.0.2.54.0 restores the
archived ones; a deleted one is inserted again from its saved estimation, *Insert into Product*).
The Ply (3, 5, 7) and Size (300x200x200, 400x300x300, 500x400x400 mm) values stay for it.

**Reel width (deckle): 42"** (1067 mm). The W + H side of the blank (400 mm) runs across the reel
(flutes vertical in the box), at least 30 mm is trimmed off the edges: 2 blanks across, trim
267 mm = 25.0 % (48": 2 across, 34.4 %; 54": 3 across, 12.5 %, the Estimation compares them).

| Variant | Liner (kg/100) | Fluting (kg/100) | Starch (kg/100) | Carton (kg) | Scrap (kg/carton) | Material cost (BDT/carton) | Price (BDT/carton) | Price (USD/carton) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 Ply 300x200x200 Standard (L150/F100) | 16.57 | 8.01 | 1.10 | 0.190 | 0.070 | 20.74 | 31 | 0.25 |
| 3 Ply 300x200x200 Heavy (L200/F120) | 22.09 | 9.61 | 1.10 | 0.242 | 0.089 | 27.72 | 42 | 0.34 |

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
cost at the mills' paper prices), **in USD**: the cartons are sold as deemed export (local
back-to-back LC, in USD), the BDT price at 122 BDT/USD (update 20.0.2.30.0 converted the
prices, the Estimation's too). The **Special Price List** (USD too) gives 5 % off it, for key accounts:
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

## standard_group_demo changes 20.0.2.58.0 / 20.0.2.59.0 (review of 4 Dec 2026)

- StandardMH Group: the company's name, and the old name replaced in the stored texts (terms,
  signatures, website name, purchase descriptions); BIN, Bond License, ERC, TIN and the advising
  bank (SWIFT) filled when empty; LC 120 Days from Acceptance; local buyer Rupsha Knit Fashions Ltd.
- Import documents as lines per operation type (Documents to Upload): Incoterms (marine insurance
  only for CFR, CPT, FOB, FCA, EXW), optional, due N days after the step start, the ETA or the PO
  confirmation. Made once from the former text lists.
- Quality checks of the reels and consumables per lot (move line).
- The warehouse named after the company; landed costs numbered LDC/; a landed cost from a vendor
  bill validated only once the bill is posted; MPS rows with another product's BoM cleared.

## standard_group_demo 20.0.2.61.0

- The Carton Box is packed in bundles of 25: the packaging unit *Bundle (25 pcs)* (`pkg_uom_bundle_25`,
  linked by `tools/gen_cartons.py`), counted on the Delivery Challan and the Packing List of
  `bd_proforma_invoice` (200 x 25 + 10 loose).
- A new database names the warehouse after the company too (the company is renamed after the
  import data ran).

## standard_group_demo 20.0.2.62.0 (NEW-09)

- The bond license is deducted when the goods are stored into WH/Stock: *Deduct Bond License* on
  the main warehouse's Storage operation type (set on every update), off on Customs Release &
  Dispatch (`standardmh_bond_license` 20.0.1.4.0 makes the step the company's choice).

## standard_group_demo 20.0.2.63.0 (NEW-03: C&F reports, truck manifest, gate check)

- **C&F reports**: the documents of the import steps have a *Core* flag, shown first and marked
  in the activity ("Upload (C&F report): ..."): Vessel Report (Shipment on Board), Berthing
  Report (Port Discharge), Clearance Report (Customs Assessment), Delivery Report and Truck
  Report (Customs Release & Dispatch). Added on every update when missing (by name). Every import
  document is optional until the client says which are mandatory (Q-15; migration 20.0.2.63.0).
- **C&F Agent** on the PO (partners tagged *C&F Agent*: Halishahar C&F Agency, Karnaphuli
  Clearing & Forwarding), shown on the import transfers.
- **Truck manifest** (`sg.import.truck`, `models/sg_import_truck.py`): the Trucks tab of the
  Customs Release & Dispatch transfer: truck no., driver and mobile, C&F challan, dispatch time,
  truck report, goods (product, quantity, reels / packages). The trucks carry no more
  than the transfer (an error), less is a warning (more trucks may follow).
- **Gate check**: the dispatch done, its trucks are on the Trucks tab of the Gate Entry. Per
  truck: Arrived, then the received quantity and reels per line, Did Not Arrive, Damage Noted,
  condition and photos; **Check Truck**: as on the manifest = Checked OK, else Mismatch: the Gate
  Mismatch Report (PDF) on the gate entry (so in the PO's Documents folder) and its chatter, and
  an email (template *Import: Gate Mismatch Report*) to the C&F agent, the PO's buyer and the
  Procurement Managers. Validate asks for every truck checked and receives what the trucks
  brought (per lot when the manifest gives it): less, Odoo's backorder question. The differences
  stay on the truck lines (`difference_qty`, `difference_reels`) for the claim (NEW-05).
- Transfers list: a *Trucks* column (trucks, arrived, mismatch); filter *Shipments with mismatch*.

## standard_group_demo 20.0.2.64.0 (NEW-05: supplier claims)

- Depends on `standardmh_purchase_claim` (its README). A gate entry with a truck checked as a
  mismatch offers *Create Shortage Claim* (manifest against received, per product, net of the PO's
  tolerance) before it is validated.
- **WH/Rejected** (`pkg_location_qc_rejected`, beside the stock: under Quality Control the QC >
  Stock push rule would store the rejected goods): the failure location of every quality point of
  the reels and consumables; the reel condition raises a damage claim.
- Procurement > Supplier Claims menu.
- `standardmh_bond_license` 20.0.1.4.1: a vendor return gives the bond balance back only for goods
  that were deducted (a reel rejected at QC never reached the Storage step).

## standard_group_demo 20.0.2.80.0 (transport of the import trucks)

- **On the truck** (Customs Release & Dispatch, Trucks tab): *Transport Agency* (partners tagged *Transport
  Agency*: Meghna, Dhaleshwari) and *Transport Charge* (the agency's price of Inbound Transport when it has
  one, editable).
- **Pay Transport**, on the Storage transfer once the goods are in WH/Stock, for users with billing rights: a
  dialog lists the trucks that brought the goods, with agency and charge (still editable; a truck can be left
  out). *Create Bill and Pay* makes and posts a vendor bill per agency (a line per truck), validates a landed
  cost for each, and opens Odoo's payment dialog. *Create Bill Only* stops before the payment.
- The landed cost goes on the Shipment on Board, the receipt that values the goods. The bill has no tax: the
  charge is what the agency gets. It is not a bill of the PO's goods, which the import LC pays.
- A truck that did not arrive is not paid. Once billed, a truck's agency and charge are locked: correct the bill.
- Tests: `tests/test_transport.py`.

## standard_group_demo 20.0.2.92.0 (payment of the C&F agent)

- **Pay C&F Agent**, beside *Pay Transport* on the Storage transfer once an import is in WH/Stock, for users with
  billing rights: a dialog asks for the agent (the PO's to start with, any partner tagged *C&F Agent*) and the
  amount in BDT. *Create Bill and Pay* makes and posts a vendor bill of **C&F Clearing**, validates its landed cost
  on the Shipment on Board (per kg, as the trucks' transport) and opens Odoo's payment dialog. *Create Bill Only*
  stops before the payment.
- One bill per shipment, whatever the number of transfers it came in with. A C&F Clearing bill entered by hand
  counts once it has a landed cost on the shipment.
- Goods missing at the gate take their share of it, as they do of the transport (the shortage's loss account).
- Tests: `tests/test_cnf_payment.py`.
