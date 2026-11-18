# Paper Reel Raw Material (Liner and Fluting): Prompt for Claude Code

You are an Odoo demo-data specialist. In THIS existing demo-data module, add the
paper raw material for a corrugated carton manufacturer: liner and fluting paper,
with variants by paper type, GSM and deckle, bought in tons and received as reels.

## 0. Before you start
- Read the existing module first (`__manifest__.py`, data files, load order) and
  follow its conventions. Add new files; don't duplicate existing records. If the
  module already has separate paper products (for example "Kraft Liner Paper 150 GSM"),
  replace them with this single template and update every reference (BoM lines,
  vendor prices, stock, POs) to the new variants.
- Target version: **Odoo 20**. Confirm it, then inspect the installed source before writing records.
  Verify every model, field, selection value and xml id. Pay extra attention to:
  - `uom` structure (categories/relative units changed in recent versions)
  - product packaging: in recent versions packagings may be modelled as UoMs
    instead of `product.packaging`; use whatever this version supports
  - `product.template.attribute.exclusion` (attribute value exclusions)
  - `stock.lot` fields (`ref`, `note`) and `product.template.tracking`
  Never guess a field name.

## Hard constraints
- NO Python, NO custom fields, NO view changes. Only XML/CSV data on standard models.
- New xml ids prefixed `pkg_`. Install/upgrade on a test database and fix every error.

## 1. Product template
"Kraft Paper Reel", category "Raw Materials / Paper", storable, purchasable,
not sellable, tracked **by lot** (each physical reel is one lot).

## 2. Attributes (all `create_variant = always`)
- **Paper Type:** Liner, Fluting
- **GSM:** 100, 120, 150, 200
- **Deckle (inch):** 42", 48", 54", 60"

Not every combination is real. Use attribute value exclusions so only these
combinations exist:
- Liner: 150, 200 GSM
- Fluting: 100, 120 GSM
That gives 2 types × 2 GSM × 4 deckles = **16 variants**. If exclusions can't
remove the invalid combinations in this version, use `create_variant = dynamic`
and create only the 16 valid variants explicitly, then report what you did.

Set a realistic cost per variant (BDT/kg scale): liner costs more than fluting,
and higher GSM costs slightly more per kg. Deckle doesn't change the per-kg price.

## 3. Units of measure
- **Stock / inventory UoM:** kg
- **Purchase UoM:** Ton (1 ton = 1000 kg, same category as kg). Vendor prices
  are per ton.
- **Reel:** a reel is the physical package, but each reel has a DIFFERENT weight
  and length. So:
  - Do NOT model a reel as a fixed UoM conversion for costing or stock.
  - If this version supports packagings, add an indicative "Reel (~500 kg)"
    packaging only for display/ordering hints, and say clearly in the README that
    the real weight comes from the lot.
  - The actual reel is the **lot**: lot name = reel number (e.g. `R-24-0001`),
    lot quantity = that reel's actual weight in kg. Record reel length (meters)
    and mill name in the lot's `ref` or `note` field (no custom fields).

## 4. Vendors and purchasing
- 2 paper mill vendors (companies), each with `product.supplierinfo` per variant
  (price per ton, min qty e.g. 5 ton, lead time 7–14 days).
- 1 confirmed purchase order: 10 ton of Liner 150 GSM 48" and 6 ton of
  Fluting 120 GSM 48".
- Receive it in data if the version allows creating lots on receipt from data;
  otherwise leave it ready to receive in the live demo and document the steps:
  enter each reel as a lot with its own weight, e.g. 10 ton liner arrives as
  reels of 480, 512, 495 ... kg (varying weights that add up to the ordered qty).

## 5. Opening stock
Opening inventory per lot (reel) for a few variants, each reel with a different
weight (roughly 350–800 kg) and a length/mill note in the lot. Use the inventory
mechanism this version supports.

## 6. Connection to manufacturing
If the module has a carton BoM, point its paper lines to the correct variants
(liner/fluting, GSM) using one default deckle (48"). Quantities stay in kg.
Mention in the README that in a live MO the user picks which reel (lot) was
consumed, which gives reel-level component traceability.

## 7. Deliverables
1. Updated module, installs/upgrades cleanly.
2. README section: variant matrix (16 rows), UoM explanation (ton → kg, reel = lot),
   and a short live-demo script: PO in ton → receive reels as lots with different
   weights → stock by variant and by reel → MO consumes a specific reel →
   traceability report.
3. List every assumption you made.
